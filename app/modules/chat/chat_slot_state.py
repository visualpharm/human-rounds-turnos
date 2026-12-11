"""What a conversation's slot search holds between turns (usability round 34).

Round 33 read every weekday the patient named from the ONE message that named
it, and only while a booking proposal waited: «el viernes no puedo» filtered
that answer, and the next one («¿y el lunes?», «geht es auch früher?») came
from the whole grid again, Friday included (J3). The period asked («nächste
Woche») lived only in the model's argument of that call, so a call without it
listed tomorrow under «next week» (J6) and a later call forgot the week (J7).

Here the search is a state of the conversation, kept with it as a metadata
row (role `slot_search`, never a conversation role, so it never reaches a
model, a panel or a summary), for one service, while it is fresh
(`chat_tools.PROPOSAL_TTL_S`, as a proposal is):

- `excluidos`: the weekdays the patient ruled out («el viernes no puedo»);
  a weekday asked again later comes back («¿y el viernes?»);
- `periodo`, `franja`: the period and part of the day asked, kept until a
  new one is asked;
- `dia`: the weekday last asked, which «other times» keeps;
- `paciente`: the DNI of the person the search is for (the holder or one
  in their care, `chat_tools.person_of_the_search`), whose limit the
  answer says and whom a code-made proposal books;
- `pagina`: the service page the search was made on (`chat_page`): a
  service the patient chose on a page stays the subject there (code review
  of round 39, finding 1).

Every availability answer of that service reads it (`chat_tools._tool_slots`),
the model's call and the code's own (`other_day_answer`) alike: the cards,
the lead sentence and the booking read the same filtered list, computed once.
"""
import contextlib
import contextvars
import re
import unicodedata

# the turn being answered: its message, channel and conversation key
_TURN = contextvars.ContextVar("chat_slot_turn", default=None)

ROLE = "slot_search"


@contextlib.contextmanager
def turn(texto, canal, clave):
    """The block of one chat turn: `message()` and `conversation()` read it."""
    token = _TURN.set({"texto": str(texto or ""), "canal": canal, "clave": clave})
    try:
        yield
    finally:
        _TURN.reset(token)


def message():
    """The patient's message of the turn being answered, or ""."""
    actual = _TURN.get()
    return (actual or {}).get("texto") or ""


def conversation(invocation=None):
    """`(channel, key)` of the conversation: the tool call's own, else the
    turn's, else `(None, None)` (an MCP call has no conversation)."""
    canal = getattr(invocation, "channel", None)
    clave = getattr(invocation, "conversation_key", None)
    if canal and clave:
        return canal, clave
    actual = _TURN.get() or {}
    return actual.get("canal"), actual.get("clave")


def _fold(texto):
    """NFKC, casefold, accents gone, spaces collapsed — but a kana keeps its
    voicing mark: «だめ» stays «だめ», never «ため» (code review of round 34,
    finding 2)."""
    plano = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", str(texto or "")).casefold())
    plano = "".join(c for c in plano if not unicodedata.combining(c) or c in "゙゚")
    return " ".join(unicodedata.normalize("NFC", plano).split())


def weekdays_of(texto):
    """`(asked, ruled_out)`: the weekdays (0 = Monday) a message asks for, in
    the order written, and the ones it turns down. One clause at a time (a
    stop or an adversative parts them, `chat_tools._RE_DAY_CLAUSE`): a clause
    with a denial word of the ten shipped languages (`chat_facts._RE_DENIAL`)
    rules its weekdays out — the patient refusing the day — any other clause
    asks for them. A QUESTION never rules a day out, denial or not: «¿No hay
    nada el lunes?», «¿el lunes no tenés nada?» ask for Monday (code review
    of round 34, finding 1); a clause is a question when a «?» closes it or a
    «¿» opens it. The weekday names are the closed class of the `date.day.*`
    catalogs (`chat_agent.weekdays_in_order`), no list of this module."""
    from app.modules.chat import chat_agent, chat_facts, chat_tools
    plano = _fold(texto)
    # the clauses with the marks that part them: [clause, mark, clause, mark, …]
    partes = re.split("(" + chat_tools._RE_DAY_CLAUSE.pattern + ")", plano)
    pedidos, fuera = [], set()
    for i in range(0, len(partes), 2):
        clausula = partes[i] or ""
        try:
            nombrados = chat_agent.weekdays_in_order(clausula)
        except Exception:  # noqa: BLE001 — no weekday read
            return [], set()
        if not nombrados:
            continue
        pregunta = (i + 1 < len(partes) and partes[i + 1] == "?") or (i > 0 and partes[i - 1] == "¿")
        if not pregunta and chat_facts._RE_DENIAL.search(clausula):
            fuera.update(nombrados)
        else:
            pedidos.extend(d for d in nombrados if d not in pedidos)
    return pedidos, fuera - set(pedidos)


def day_in_a_question(texto):
    """True when a clause of the message that names a weekday or a date is a
    question — «¿hay algo para el miércoles 9?», «el lunes ¿tenés?» — read
    clause by clause as `weekdays_of` reads them: «El lunes me caí y me duele
    la rodilla.» names a day in a statement (code review of round 40, 3)."""
    from app.modules.chat import chat_agent, chat_tools
    partes = re.split("(" + chat_tools._RE_DAY_CLAUSE.pattern + ")", _fold(texto))
    for i in range(0, len(partes), 2):
        pregunta = (i + 1 < len(partes) and partes[i + 1] == "?") or (i > 0 and partes[i - 1] == "¿")
        if not pregunta:
            continue
        try:
            if chat_agent.weekdays_in_order(partes[i] or "") or chat_tools.date_asked(partes[i] or ""):
                return True
        except Exception:  # noqa: BLE001 — no day read
            return False
    return False


def load(canal, clave, sid=None):
    """The fresh search state of the conversation (of service `sid` when
    given), or {}."""
    if not canal or not clave:
        return {}
    from app.modules.chat import chat_store, chat_tools
    try:
        estado = chat_store.chat_metadata_get(canal, clave, ROLE) or {}
    except Exception:  # noqa: BLE001 — unknown state is no state
        return {}
    try:
        at = float(estado.get("at") or 0)
    except (TypeError, ValueError):
        at = 0
    if not at or chat_tools.clock_time() - at > chat_tools.PROPOSAL_TTL_S:
        return {}
    if sid and estado.get("servicio_id") != sid:
        return {}
    return estado


def save(canal, clave, sid, excluidos, periodo, franja, dia, paciente=None, pagina=None):
    """Keeps the search of service `sid` for the next turns (`paciente`: the
    DNI it is for, `chat_tools.person_of_the_search`, None when not clear;
    `pagina`: the service page the search was made on, `chat_page.service()`,
    so a service chosen there stays chosen — `chat_page.turn`); silent when
    the store is down (the answer of this turn is already right)."""
    if not canal or not clave or not sid:
        return
    from app.modules.chat import chat_store, chat_tools
    try:
        chat_store.chat_save_message(canal, clave, {
            "role": ROLE, "servicio_id": sid, "excluidos": sorted(set(excluidos or ())),
            "periodo": periodo, "franja": franja, "dia": dia, "paciente": paciente,
            "pagina": pagina or None, "at": chat_tools.clock_time()})
    except Exception:  # noqa: BLE001
        pass


# the parts of the day, by their key in the catalog (`assistant.period.<key>`)
_PARTS = (("morning", "a la mañana"), ("afternoon", "a la tarde"))


def part_asked(texto, idioma=None):
    """The part of the day a message asks («morning», «afternoon») or None,
    read like the period (`chat_facts._period_asked`): from the catalog's own
    phrase in the conversation's language, never a list of this module.
    «a la mañana» / «in the morning» is matched by its noun phrase («la
    mañana», «the morning»: the last two words of a phrase of three or
    more), so «¿algo de la mañana?» and «the first one in the morning» both
    read it; a shorter phrase is matched whole. Without it the part of the
    day came only from the model's argument, and «¿no tenés alguno de la
    mañana?» got afternoon times with no word (usability round 35, F4)."""
    from app.core import i18n
    plano = " " + " ".join(re.findall(r"\w+", _fold(texto))) + " "
    if not plano.strip():
        return None
    hallados = []
    for clave, defecto in _PARTS:
        frase = " ".join(re.findall(r"\w+", _fold(i18n.t_or(f"assistant.period.{clave}", defecto, idioma))))
        palabras = frase.split(" ")
        nucleo = " ".join(palabras[-2:]) if len(palabras) >= 3 else frase
        if nucleo and " " + nucleo + " " in plano:
            hallados.append(clave)
    return hallados[0] if len(hallados) == 1 else None


# the first / earliest slot, by its key in the catalog (`assistant.slot.<key>`)
_FIRST = (("first", "el primero"), ("earliest", "el más temprano"))


def first_asked(texto, idioma=None):
    """True when a message asks for the FIRST / earliest slot («¿el primero
    del jueves?», «Can I have the earliest one on Thursday?») — what the
    availability tool's `primero` answers and a plain «that day's times»
    does not (usability round 35, F3). Read from the catalog's own phrases
    in the conversation's language (and the two hand-kept ones), like the
    part of the day (`part_asked`), never a list of this module: every word
    of a phrase longer than three letters («primero», «earliest») is in the
    message as a whole word or its other gender («la primera»); a phrase
    with no space (Japanese, Chinese) is found inside the message. Any other
    word of the message changes nothing (code review of round 35, finding
    1: «¿Tenés turnos el jueves?» went to the model for «tenes»)."""
    from app.core import i18n
    from app.modules.chat import chat_tools
    plano = _fold(texto)
    palabras = set(re.findall(r"\w+", plano))
    if not palabras:
        return False
    junto = plano.replace(" ", "")
    for idioma_frase in dict.fromkeys((idioma, "es", "en")):
        for clave, defecto in _FIRST:
            frase = _fold(i18n.t_or(f"assistant.slot.{clave}", defecto, idioma_frase))
            if not frase:
                continue
            if " " not in frase:
                if frase in junto:
                    return True
                continue
            llenas = [p for p in re.findall(r"\w+", frase) if len(p) > 3]
            if llenas and all(p in palabras or chat_tools._other_gender(p) in palabras for p in llenas):
                return True
    return False


def first_named(texto, idioma=None):
    """True when a message NAMES the first slot as the catalog phrases it —
    the phrase's words in a row («dame el primero de la tarde», «la primera
    del jueves», «the earliest one»), a short word (the article) standing for
    any short word, a long one for itself or its other gender. Stricter than
    `first_asked`, which routes a turn to the model: this one turns a slot
    search into the proposal of its first slot (usability round 36, J7), so
    «¿hay algo más temprano?» (an earlier time, `antes`) is not it.

    The phrase stands for a SLOT only when nothing or a qualifier of the slot
    follows it in its clause (`_qualifies_the_slot`: a weekday, a part of the
    day, a period — «de la tarde del jueves», «on Thursday»), and never in a
    clause that turns it down («el primero no me sirve»; a question still
    asks). «Es la primera vez que voy», «the first time» and «la primera
    consulta» name no slot, and the search they came with was answered with
    a proposal (code review of round 36, finding 3)."""
    from app.core import i18n
    from app.modules.chat import chat_facts, chat_tools
    plano = _fold(texto)
    if not re.search(r"\w", plano):
        return False
    junto = plano.replace(" ", "")
    partes_texto = re.split("(" + chat_tools._RE_DAY_CLAUSE.pattern + ")", plano)
    clausulas = []
    for i in range(0, len(partes_texto), 2):
        pregunta = (i + 1 < len(partes_texto) and partes_texto[i + 1] == "?") \
            or (i > 0 and partes_texto[i - 1] == "¿")
        clausula = partes_texto[i] or ""
        if pregunta or not chat_facts._RE_DENIAL.search(clausula):
            clausulas.append(re.findall(r"\w+", clausula))
    for idioma_frase in dict.fromkeys((idioma, "es", "en")):
        for clave, defecto in _FIRST:
            frase = _fold(i18n.t_or(f"assistant.slot.{clave}", defecto, idioma_frase))
            if not frase:
                continue
            if " " not in frase:
                # a script with no spaces (Japanese, Chinese): found inside
                if frase in junto:
                    return True
                continue
            partes = re.findall(r"\w+", frase)

            def _igual(p, m):
                if len(p) <= 3:
                    return len(m) <= 3
                return m in (p, chat_tools._other_gender(p))
            for palabras in clausulas:
                for i in range(len(palabras) - len(partes) + 1):
                    if all(_igual(p, m) for p, m in zip(partes, palabras[i:i + len(partes)])) \
                            and _qualifies_the_slot(palabras[i + len(partes):], idioma):
                        return True
    return False


# What may follow «el primero» and still leave it the first SLOT, folded:
# «dame el primero que tengas» read nothing after it and proposed nothing
# (usability round 37, P1). A short explicit list, the one the brief allows:
# what the agenda HAS — never «vez», «consulta» or a noun.
_SLOT_FOLLOWERS = tuple(tuple(f.split()) for f in (
    "que tengas", "que tenes", "que tengan", "que haya", "que hay", "disponible", "libre",
    "you have", "you ve got", "available", "free"))


def _qualifies_the_slot(resto, idioma=None):
    """True when the words after «el primero» in its clause leave it a slot:
    none, or a qualifier of the slot reached through at most two short words
    («de la tarde», «del jueves», «one on Thursday»). The qualifier is the
    first word whose removal changes what the words read — the weekdays
    (`chat_agent.weekdays_in_order`), the part of the day (`part_asked`), the
    period (`chat_facts._period_asked`): «vez que voy», «time I go»,
    «consulta que tengo» read nothing, or reach it through a noun («vez que
    voy el martes»). The one word list is `_SLOT_FOLLOWERS`, what the agenda
    has («que tengas», «disponible»; round 37, P1)."""
    from app.modules.chat import chat_agent, chat_facts
    if not resto:
        return True
    if any(resto[:len(f)] == list(f) for f in _SLOT_FOLLOWERS):
        return True

    def lectura(palabras):
        texto = " ".join(palabras)
        return (tuple(chat_agent.weekdays_in_order(texto)), part_asked(texto, idioma),
                chat_facts._period_asked(texto, idioma))
    try:
        completa = lectura(resto)
        if completa == ((), None, None):
            return False
        for j in range(len(resto)):
            if lectura(resto[:j] + resto[j + 1:]) != completa:
                return j <= 2 and all(len(p) <= 3 for p in resto[:j])
    except Exception:  # noqa: BLE001 — nothing read, no slot named
        return False
    return False
