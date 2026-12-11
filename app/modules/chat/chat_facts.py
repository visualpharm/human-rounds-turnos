"""Facts the CODE writes into a chat answer, never the model (usability round 30).

Three times the model was handed the truth and asked to repeat it, and three
times a filter tried to catch what it got wrong: the hours of a service (a
day left out, «11.40» beside the page's «11:40»), the patient's own turnos (a
cancelled one first, the wrong centre and hour) and the sentence that
announces times nobody shows. Each filter passed its tests on fixture lines
and failed on the live prose. Here the code prints the fact itself, from the
same source the pages print it from, and removes the model's copy:

- `hours_block` (`hours_parts`): the page's weekly hours of the services the
  turn asked about, every day, as the page's week card writes them
  (`site_page_service.service_hours_lines`, carried by the tools as `semana`).
  Only when a tool says the hours were asked (`pide_horario`) and never on a
  turn that booked or cancelled. It replaces only the model's hours — a
  sentence's other fact (an address, a phone, «Dra. …») stays, and the block
  goes under the lead-in line.
- `own_turnos_block`: the patient's turnos straight from the database rows
  read this turn by `my_requests`, the active ones first, and only when this
  message asked for the list; one item of the list the patient saw (`cual`),
  a centre's phone (`telefono`) or the cancelled ones (`cancelados`) instead
  when the tool says so (round 31, J3/J8). A sentence of the model about one
  of the patient's turnos is rewritten from fresh rows
  (`own_rows_in_prose`, round 31, J1). It keeps the hours block and the
  cards' lead-in it is given; it replaces only its own part.
- `phone_block`: a centre's phone and WhatsApp, as its page prints them,
  when a lookup was called with `telefono=true` (round 31, J5).
- `weekday_parts`: one weekday of hours printed earlier, its weekly hours
  then its dated openings (round 31, J9); `period_lead`: a period asked with
  nothing free in it is said before the nearest cards (round 31, J12).
- `final_check`: the last step of every answer on every channel — no marker
  of the known grammar reaches the patient (other brackets stay), and no
  sentence ends announcing what is not under it. «No free times» only after a
  lookup of a bookable service that worked; a failed lookup gets the failure
  wording, a walk-in service only loses the hanging colon.
"""

import re
from datetime import datetime

from app.core import i18n
from app.core import clock as core_clock
from app.modules.chat import chat_opening
from app.modules.chat import chat_tools


# ---- the patient's turnos ---------------------------------------------------

def is_open_request(fila, ahora=None):
    """True for a request still ahead of the patient: pending or approved,
    with its time not yet passed (one with no readable time counts as ahead).
    Whether the time passed is `chat_tools.turno_ya_paso`, the one comparison
    the `my_requests` tool's «Confirmado» asks too. A pending one whose asked
    time passed is closed, as the account page files it under the past ones
    with «No llegó a confirmarse» (`turno_pasado`, appointment-card.mjs; review
    of round 31, finding 10)."""
    estado = str((fila or {}).get("estado") or "").strip().lower()
    ahora = ahora or core_clock.now()
    if estado == "pendiente":
        if fila.get("turno_pasado") is True:
            return False
        return not chat_tools.turno_ya_paso(fila.get("turno_dt") or fila.get("turno_pedido"), ahora)
    if estado != "aprobada":
        return False
    return not chat_tools.turno_ya_paso(fila.get("turno_dt"), ahora)


_ACTION_TOOLS = ("request_appointment", "cancel_request")


def turnos_changed(tools):
    """True when a tool of this turn booked, cancelled or changed one of the
    patient's turnos: a request it made (`ok` with its `solicitud_id`), or an
    action result saying it cancelled or changed one (`cancelada`,
    `cambiada`). Today `cancel_request` only hands the patient the turno's page
    (`confirmation_required`), so only a booking sets it; the widget announces
    the change to the account page on it (review of round 31, finding 7)."""
    for nombre, hecho in tools or []:
        if nombre not in _ACTION_TOOLS or not isinstance(hecho, dict) or hecho.get("error"):
            continue
        if hecho.get("ok") and hecho.get("solicitud_id") is not None:
            return True
        if hecho.get("cancelada") is True or hecho.get("cambiada") is True:
            return True
    return False


def _requests_of_the_turn(tools):
    """`(rows, with_past)` of the `my_requests` calls of this turn, or
    `(None, False)` when none ran."""
    filas, anteriores, corrio = [], False, False
    for nombre, resultado in tools or []:
        if nombre != "my_requests" or not isinstance(resultado, dict) or resultado.get("error"):
            continue
        corrio = True
        anteriores = anteriores or resultado.get("anteriores") is True
        vistos = {f.get("id") for f in filas}
        for fila in resultado.get("solicitudes") or []:
            if isinstance(fila, dict) and (fila.get("id") is None or fila.get("id") not in vistos):
                filas.append(fila)
    return (filas if corrio else None), anteriores


def _row_text(fila, con_paciente):
    """«- Medicina general · CAPS Ostende · Ana Pérez · martes 15 de diciembre,
    12:20 · Confirmado»: the fields of the account's card, in its order, each
    as the tool already wrote it in the conversation's language."""
    partes = [fila.get("servicio"), fila.get("centro"), fila.get("medico_asignado"),
              fila.get("cuando"), fila.get("estado_texto")]
    if con_paciente:
        partes.append(fila.get("paciente_nombre"))
    return "- " + " · ".join(str(p).strip() for p in partes if str(p or "").strip())


def _distinct(filas, con_paciente=False):
    """The rows once each, by id and by what the line shows: the same slot
    booked again and cancelled again is two requests but one line to the
    patient (usability round 32, J9)."""
    salida, vistos = [], set()
    for fila in filas:
        claves = {("id", fila.get("id")) if fila.get("id") is not None else None,
                  ("linea", _row_text(fila, con_paciente))} - {None}
        if claves & vistos:
            continue
        vistos |= claves
        salida.append(fila)
    return salida


def _sort_key(fila):
    return str(fila.get("turno_dt") or fila.get("turno_pedido") or fila.get("created") or "")


def _my_requests_ask(tools):
    """What THIS turn's `my_requests` asked: `{"cual", "elegido",
    "telefono", "cancelados", "mas"}` merged over its calls."""
    pedido = {}
    for nombre, resultado in tools or []:
        if nombre != "my_requests" or not isinstance(resultado, dict) or resultado.get("error"):
            continue
        for clave in ("cual", "elegido"):
            if resultado.get(clave) and clave not in pedido:
                pedido[clave] = resultado[clave]
        if resultado.get("pide_telefono") is True:
            pedido["telefono"] = True
        if resultado.get("cancelados") is True:
            pedido["cancelados"] = True
            pedido["mas"] = int(resultado.get("cancelados_mas") or 0)
    return pedido


def shown_order(tools, ahora=None):
    """The request ids in the order the own-turnos list of this turn printed
    them (open ones, then the closed ones when they were printed), or None
    when no list was printed. `chat_agent._save_shown` stores it, so «the
    second one» of a later turn is the second the patient saw (round 31, J3)."""
    filas, anteriores = _requests_of_the_turn(tools)
    pedido = _my_requests_ask(tools)
    if filas is None or pedido.get("cual") or pedido.get("telefono"):
        return None
    con_paciente = len({str(f.get("paciente_dni") or "") for f in filas}) > 1
    abiertas, cerradas = (_distinct(p, con_paciente) for p in _split(filas, ahora))
    if pedido.get("cancelados"):
        orden = _distinct(filas)
    else:
        orden = abiertas + (cerradas if anteriores else [])
    return [f.get("id") for f in orden if isinstance(f.get("id"), int)]


def _split(filas, ahora=None):
    ahora = ahora or core_clock.now()
    abiertas = sorted((f for f in filas if is_open_request(f, ahora)),
                      key=lambda f: (not f.get("turno_dt"), _sort_key(f)))
    cerradas = sorted((f for f in filas if not is_open_request(f, ahora)), key=_sort_key, reverse=True)
    return abiertas, cerradas


def centre_numbers(fila, idioma=None):
    """«Teléfono: 011 4000-0001 · WhatsApp: 2254 60-2222»: a centre's numbers
    exactly as its page prints them (`chat_tools._telefonos_del_centro`), or
    ""; written by the code, never the model (round 31, J5)."""
    partes = []
    if str(fila.get("centro_telefono") or "").strip():
        partes.append(i18n.t_or("assistant.centre_phone", "Teléfono: {number}", idioma,
                                number=fila["centro_telefono"]))
    if str(fila.get("centro_whatsapp") or "").strip():
        partes.append(i18n.t_or("assistant.centre_whatsapp", "WhatsApp: {number}", idioma,
                                number=fila["centro_whatsapp"]))
    return " · ".join(partes)


def _item_text(fila, idioma):
    """One turno of the list, on its own: what, when and state, where, the
    centre's numbers."""
    lineas = [" · ".join(str(p).strip() for p in (fila.get("servicio"), fila.get("centro"),
                                                   fila.get("medico_asignado")) if str(p or "").strip()),
              " · ".join(str(p).strip() for p in (fila.get("cuando"), fila.get("estado_texto"))
                         if str(p or "").strip()),
              str(fila.get("centro_direccion") or "").strip(),
              centre_numbers(fila, idioma)]
    return "\n".join(l for l in lineas if l)


def _phone_text(fila, idioma):
    cabeza = " — ".join(p for p in (str(fila.get("centro") or "").strip(),
                                     str(fila.get("centro_direccion") or "").strip()) if p)
    numeros = centre_numbers(fila, idioma)
    if not numeros:
        numeros = i18n.t_or("assistant.centre_no_phone",
                            "La página del centro no publica un teléfono.", idioma)
    return "\n".join(p for p in (cabeza, numeros) if p)


def _phone_of_the_centre_named(filas, mensaje, idioma):
    """The phone answer's ONE centre when the message names one (round 32,
    J2: «el teléfono del CAPS Norte» got the Hospital of the nearest row):
    a row of the patient's at that centre, else the centre as its page
    prints it; None when the message names no centre."""
    from app.modules.chat import chat_tools
    slugs = chat_tools.centros_nombrados(mensaje, idioma) if str(mensaje or "").strip() else []
    if not slugs:
        return None
    propia = next((f for f in filas if f.get("centro_slug") in slugs), None)
    return propia or chat_tools.centro_fila(slugs[0], idioma)


def _one_turno_answer(filas, pedido, texto, idioma, ahora, anteriores=False, mensaje=""):
    """The answer about ONE turno of the list — the item asked by its
    position, or the numbers of the centre the message names (else of the
    nearest open turno's centre) — instead of the list again (round 31,
    J3/J5). With no list still on the screen the position counts the rows the
    list would print: the open ones, and the closed ones only when they were
    asked for (`anteriores`; code review of round 31, finding 8), each row
    once, as the list prints them (`_distinct`; code review of round 32,
    finding 9)."""
    con_paciente = len({str(f.get("paciente_dni") or "") for f in filas}) > 1
    abiertas, cerradas = (_distinct(p, con_paciente) for p in _split(filas, ahora))
    if pedido.get("telefono") and not pedido.get("cual") and pedido.get("elegido") is None:
        centro = _phone_of_the_centre_named(filas, mensaje, idioma)
        if centro:
            return "\n\n".join(p for p in (_phone_text(centro, idioma), _closing_question(texto, filas)) if p)
    elegido = None
    if pedido.get("elegido") is not None:
        elegido = next((f for f in filas if f.get("id") == pedido["elegido"]), None)
    if elegido is None and pedido.get("cual"):
        orden = abiertas + (cerradas if anteriores else [])
        if pedido["cual"] <= len(orden):
            elegido = orden[pedido["cual"] - 1]
    if elegido is None and pedido.get("telefono"):
        elegido = (abiertas or cerradas or [None])[0]
    if elegido is None:
        return None
    bloque = _phone_text(elegido, idioma) if pedido.get("telefono") and not pedido.get("cual") \
        else _item_text(elegido, idioma)
    pregunta = _closing_question(texto, filas)
    return "\n\n".join(p for p in (bloque, pregunta) if p)


def _cancelled_answer(filas, pedido, texto, idioma):
    """«¿cuál cancelé?»: the person's own cancelled requests the tool kept
    (latest first, five at most), then where the rest are (round 31, J8).
    Each row keeps who cancelled it as its card says it («Cancelada por vos»,
    «Cancelada por el centro»), under a heading that claims neither (review of
    round 31, finding 3): the centre's cancels are the patient's turnos too."""
    from app.modules.chat import chat_tools
    filas = _distinct(filas)
    if not filas:
        bloques = [i18n.t_or("assistant.own_turnos_cancelled_none", "No tenés turnos cancelados.", idioma)]
    else:
        bloques = ["\n".join([i18n.t_or("assistant.own_turnos_cancelled", "Turnos cancelados", idioma)]
                             + [_row_text(f, False) for f in filas])]
    if pedido.get("mas"):
        bloques.append(i18n.t_or("assistant.own_turnos_cancelled_more",
                                 "Los anteriores están en {place}.", idioma,
                                 place=chat_tools._etiqueta_seccion("nav.my_appointments", "Mis turnos", idioma)))
    pregunta = _closing_question(texto, filas)
    if pregunta:
        bloques.append(pregunta)
    return "\n\n".join(bloques)


def own_turnos_block(texto, tools, idioma=None, ahora=None, conservar=(), con_tarjetas=False,
                     mensaje=""):
    """The answer about the patient's turnos, written from the rows
    `my_requests` read this turn; `texto` unchanged when it did not run, or
    when this turn booked or cancelled (the receipt is that answer).

    The active turnos go first, the nearest first, with service, centre,
    professional, day and hour and state; the cancelled, rejected and past
    ones only when the person asked for them (`anteriores`), the most recent
    first; none active says «No tenés turnos activos». The model's text goes:
    every line of it about the turnos was its own copy. Only this block's
    own part is replaced (review of round 30, finding 7): the blocks in
    `conservar` (the weekly hours `hours_parts` printed) stay after it, and
    with slot cards on the screen (`con_tarjetas`) the line that leads them
    stays last — the model's own announcing line, else the catalog's
    `assistant.slots_lead`. A closing question with no number and no service
    of the rows stays after the list.

    The list is printed only when THIS message asks for it (round 31, J3) —
    a turn that confirmed a proposal booked, so it gets the receipt; a
    question about one item of it («the second one», its phone: `cual`,
    `telefono`) is answered about that item, and «which did I cancel»
    (`cancelados`) with the cancelled ones only."""
    filas, anteriores = _requests_of_the_turn(tools)
    if filas is None or any(n in _ACTION_TOOLS for n, _r in tools or []):
        return texto
    ahora = ahora or core_clock.now()
    pedido = _my_requests_ask(tools)
    if pedido.get("cancelados"):
        return _cancelled_answer(filas, pedido, texto, idioma)
    if pedido.get("cual") or pedido.get("telefono"):
        uno = _one_turno_answer(filas, pedido, texto, idioma, ahora, anteriores, mensaje)
        if uno:
            return uno
        if pedido.get("cual"):
            # a position past the list: the model's own question, never the
            # whole list in its place (code review of round 31, finding 8)
            return texto
    con_paciente = len({str(f.get("paciente_dni") or "") for f in filas}) > 1
    abiertas, cerradas = (_distinct(p, con_paciente) for p in _split(filas, ahora))
    bloques = []
    if abiertas:
        bloques.append("\n".join(
            [i18n.t_or("assistant.own_turnos_active", "Tus turnos activos", idioma)]
            + [_row_text(f, con_paciente) for f in abiertas]))
    else:
        bloques.append(i18n.t_or("assistant.own_turnos_none", "No tenés turnos activos.", idioma))
    if anteriores and cerradas:
        bloques.append("\n".join(
            [i18n.t_or("assistant.own_turnos_closed", "Cancelados y pasados", idioma)]
            + [_row_text(f, con_paciente) for f in cerradas]))
    bloques.extend(b.strip() for b in conservar or () if str(b or "").strip())
    pregunta = _closing_question(texto, filas)
    if pregunta:
        bloques.append(pregunta)
    if con_tarjetas:
        bloques.append(_cards_lead(texto, idioma))
    return "\n\n".join(bloques)


# a phone-like run of digits the model wrote: the code writes the numbers
_RE_PHONE_RUN = re.compile(r"\+?\d[\d\s().-]{5,}\d")


def _centres_asked_numbers(tools):
    """The centre rows of this turn's lookups that were called with
    `telefono=true` (`pide_telefono`), once per centre, in the tools' order."""
    filas, vistos = [], set()

    def andar(valor, hondo=0):
        if hondo > 5:
            return
        if isinstance(valor, dict):
            href = str(valor.get("centro_href") or "")
            if href.startswith("/center/") and valor.get("centro") and href not in vistos:
                vistos.add(href)
                filas.append(valor)
            for v in valor.values():
                if isinstance(v, (dict, list)):
                    andar(v, hondo + 1)
        elif isinstance(valor, list):
            for v in valor:
                andar(v, hondo + 1)

    for nombre, resultado in tools or []:
        if nombre in _LOOKUPS and isinstance(resultado, dict) and resultado.get("pide_telefono") is True:
            andar(resultado)
    return filas


def phone_centres(tools, pedido="", texto=""):
    """The centre rows whose numbers a phone turn prints, or [] when no
    lookup of this turn asked for them. ONE centre (round 32, J8: «the
    Maternity Center's phone» got every clinic's): the one the message
    names, else the ones the answer names, else the first the lookup
    returned. The hours a phone turn prints are this centre's only (round
    33, J8)."""
    filas = _centres_asked_numbers(tools)
    if not filas:
        return []
    return ([f for f in filas if _named(f.get("centro"), pedido)]
            or [f for f in filas if _named(f.get("centro"), texto)] or filas[:1])


def phone_block(texto, tools, pedido="", idioma=None):
    """The answer to «what is the centre's phone?» with the numbers written
    by the code, as the centre's page prints them (round 31, J5): one entry
    per centre — «Centre — address», then «Teléfono: … · WhatsApp: …» — for
    the centres the message names, else the ones the answer names, else the
    first one (round 32, J8). The
    model's sentences holding a phone-like number or a placeholder go; the
    rest stays above. `texto` unchanged when no lookup of this turn asked for
    the numbers (`telefono=true`)."""
    if any(n in _ACTION_TOOLS for n, _r in tools or []):
        return texto
    nombradas = phone_centres(tools, pedido, texto)
    if not nombradas:
        return texto
    bloques = []
    for fila in nombradas:
        slug = str(fila.get("centro_href") or "")[len("/center/"):]
        bloques.append(_phone_text(dict(fila, centro_direccion=chat_tools._direccion_del_centro(slug)),
                                   idioma))
    lineas = []
    for linea in str(texto or "").split("\n"):
        quedan = [f for f in sentences(linea)
                  if not _RE_PHONE_RUN.search(f) and not re.search(r"\[[^\[\]\d\n]{2,30}\d{1,3}\]", f)]
        if quedan or not linea.strip():
            lineas.append(" ".join(quedan))
    _drop_hanging_heading(lineas)
    resto = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    return "\n\n".join(p for p in [resto] + bloques if p)


def _cards_lead(texto, idioma):
    """The line over the slot cards: the model's last prose line ending in a
    colon, else the catalog's lead-in."""
    from app.modules.chat import chat_agent
    for linea in reversed(str(texto or "").split("\n")):
        if (linea.strip() and chat_agent._RE_ANNOUNCES.search(linea)
                and not chat_agent._RE_LIST_ITEM.match(linea)):
            return linea.strip()
    return i18n.t_or("assistant.slots_lead", "Estos son los horarios libres:", idioma)


def _closing_question(texto, filas):
    """The model's last paragraph when it is a question that states nothing
    of the rows: no digit, no service of theirs."""
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", str(texto or "")) if p.strip()]
    if not parrafos:
        return ""
    ultimo = parrafos[-1]
    if not ultimo.rstrip().endswith(("?", "？")) or re.search(r"\d", ultimo) or "\n" in ultimo:
        return ""
    plano = _norm(ultimo)
    if any(_norm(f.get("servicio")) and _norm(f.get("servicio")) in plano for f in filas):
        return ""
    return ultimo


_RE_CLOCK = re.compile(r"(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)")


_MONTHS_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
              "septiembre", "octubre", "noviembre", "diciembre")
_MONTHS_EN = ("january", "february", "march", "april", "may", "june", "july", "august",
              "september", "october", "november", "december")


def month_names(numero):
    """The folded names of month `numero` (1..12): Spanish («setiembre» too),
    English and every shipped language's `date.month_full.<n>`."""
    nombres = {_MONTHS_ES[numero - 1], _MONTHS_EN[numero - 1]}
    if numero == 9:
        nombres.add("setiembre")
    try:
        for lang in i18n.available_locales():
            nombre = _norm(i18n.t_or(f"date.month_full.{numero}", "", lang))
            if nombre:
                nombres.add(nombre)
    except Exception:  # noqa: BLE001 — the Spanish and English names still read
        pass
    return nombres


# a sentence that says something about a turno the patient holds: its state,
# or that it is theirs
_RE_OWN_STATE = re.compile(
    r"confirmad|confirmed|cancelad|cancelled|canceled|pendiente|pending|aprobad|approved"
    r"|rechazad|rejected|reservaste|reservad[oa]|booked|\btus? turnos?\b|\byour appointments?\b"
    r"|\btenes (?:un )?turno")


def _states_own(plano):
    return bool(_RE_OWN_STATE.search(plano))


def _full_date(plano, fecha):
    """True when the folded sentence `plano` (its clocks out) names the date
    `fecha` whole: day and month («15 de diciembre», «15/12»), or weekday and
    day («martes 15»)."""
    if re.search(rf"(?<!\d)0?{fecha.day}\s*[/.-]\s*0?{fecha.month}(?!\d)", plano):
        return True
    if not re.search(rf"(?<!\d)0?{fecha.day}(?!\d)", plano):
        return False
    palabras = set(re.findall(r"\w+", plano))
    if palabras & month_names(fecha.month):
        return True
    from app.modules.chat import chat_agent
    dias = chat_agent._day_words()
    return any(dias.get(p) == fecha.weekday() for p in palabras)


def names_own_row(frase, fila, con_tarjetas=False):
    """True when a sentence restates one of the patient's rows: its hour, and
    its whole date, or its service, or its day of the month with a word of the
    turno's state or ownership. A loose number is no date («Hay 15 lugares a
    las 10:20»), and with slot cards on the screen (`con_tarjetas`) a sentence
    that states no state nor ownership is about the times offered, not a
    turno of the patient's (round 31 review 4; round 41 review 5)."""
    dt = str((fila or {}).get("turno_dt") or "")
    hora = dt[11:16]
    if not re.fullmatch(r"\d\d:\d\d", hora):
        return False
    horas = {f"{int(m.group(1)):02d}:{m.group(2)}" for m in _RE_CLOCK.finditer(frase)}
    if hora not in horas:
        return False
    plano = _norm(_RE_CLOCK.sub(" ", frase))
    estado = _states_own(plano)
    if con_tarjetas and not estado:
        return False
    try:
        fecha = datetime.fromisoformat(dt[:10]).date()
    except ValueError:
        fecha = None
    if fecha and _full_date(plano, fecha):
        return True
    servicio = _norm(fila.get("servicio"))
    if servicio and servicio in _norm(frase):
        return True
    return bool(estado and fecha and re.search(rf"(?<!\d)0?{fecha.day}(?!\d)", plano))


def own_rows_in_prose(texto, filas, idioma=None, ahora=None, con_tarjetas=False):
    """`(texto, bloque)`: every sentence of the model's prose that states one
    of the patient's own turnos goes, and `bloque` holds those turnos as the
    code writes them from the rows read THIS turn — the state included. The
    model is never the author of a turno's state: «Ya tenés un turno
    confirmado … a las 12:20» over a turno cancelled on the account page was
    the answer (round 31, J1). `bloque` is "" when no sentence named one.
    `con_tarjetas`: slot cards are on the screen, see `names_own_row`."""
    filas = [f for f in filas or [] if isinstance(f, dict)]
    if not filas or not _RE_CLOCK.search(str(texto or "")):
        return texto, ""
    nombradas, lineas = [], []
    for linea in str(texto or "").split("\n"):
        frases = sentences(linea)
        quedan = []
        for frase in frases:
            propias = [f for f in filas if names_own_row(frase, f, con_tarjetas)]
            if propias:
                nombradas.extend(f for f in propias if f not in nombradas)
            else:
                quedan.append(frase)
        if len(quedan) == len(frases):
            lineas.append(linea)
        elif quedan:
            lineas.append(" ".join(quedan))
    if not nombradas:
        return texto, ""
    con_paciente = len({str(f.get("paciente_dni") or "") for f in filas}) > 1
    abiertas, cerradas = (_distinct(p, con_paciente) for p in _split(nombradas, ahora))  # once (r42 F3)
    bloques = []
    if abiertas:
        bloques.append("\n".join([i18n.t_or("assistant.own_turnos_active", "Tus turnos activos", idioma)]
                                 + [_row_text(f, con_paciente) for f in abiertas]))
    if cerradas:
        bloques.append("\n".join([i18n.t_or("assistant.own_turnos_closed", "Cancelados y pasados", idioma)]
                                 + [_row_text(f, con_paciente) for f in cerradas]))
    resto = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    return resto, "\n\n".join(bloques)


# ---- the hours of a service -------------------------------------------------

def _rows_with_week(tools):
    """`(rows, asked)`: every tool row that carries a service's weekly hours
    (`semana`), once per service and centre, in the tools' order; `asked`
    when a tool was called with `horario=true`."""
    filas, vistos, pedido = [], set(), [False]

    def andar(valor, hondo=0):
        if hondo > 5:
            return
        if isinstance(valor, dict):
            if valor.get("pide_horario") is True:
                pedido[0] = True
            semana = valor.get("semana")
            if isinstance(semana, list) and semana and valor.get("nombre"):
                clave = (str(valor.get("nombre")), str(valor.get("centro") or ""))
                if clave not in vistos:
                    vistos.add(clave)
                    filas.append(valor)
            for v in valor.values():
                if isinstance(v, (dict, list)):
                    andar(v, hondo + 1)
        elif isinstance(valor, list):
            for v in valor:
                andar(v, hondo + 1)

    for _nombre, resultado in tools or []:
        andar(resultado)
    return filas, pedido[0]


_RE_SENTENCE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=[^\s」』）)])")
# The one place that knows a period is not the end of a sentence (review of
# round 30, finding 10; usability round 33, J9; code review of round 33,
# finding 7): only a known abbreviation's period. A title, an address word or
# a single letter («Dra.», «Ave.», «St.», «z. B.», «p. ej.») never ends one;
# a unit or «etc.» ends one unless what follows goes on — a lowercase word or
# a digit («… 12 hs. y de 14 a 18 hs. Sin turno.»). After any other word the
# period ends the sentence, whatever follows («con PAMI. 10 minutos antes…»).
# A digit.digit («15.00») never splits: a space must follow, but «。！？» need none (r42 review 5).
_RE_ABBREVIATION = re.compile(r"(?<![^\W\d_])([^\W\d_]+|n°|nº)\.$")
_ABBREVIATIONS_HARD = frozenset((
    "dra", "dr", "sra", "srta", "sr", "lic", "prof", "ing", "mr", "mrs", "ms", "st", "ave", "av",
    "avda", "nro", "n°", "nº", "tel", "dto", "depto", "str", "bzw", "ca", "aprox", "approx", "ej",
    "vgl", "sto", "sta",
    # ru/uk: ul (street), tel, pr (avenue), dr (doctor)
    "\u0443\u043b", "\u0442\u0435\u043b", "\u043f\u0440", "\u0434\u0440"))
_ABBREVIATIONS_SOFT = frozenset(("h", "hs", "hrs", "etc", "usw", "ecc", "min"))
_RE_CLAUSE = re.compile(r"([,;]\s+)")
# what an all-hours sentence may carry besides them: a phone, a professional,
# an address
_RE_OTHER_FACT = re.compile(
    r"(?<!\d)(?:\d[\s-]?){6,}\d|(?<![^\W\d_])(?:dra|dr|lic)\.\s*[^\W\d_]"
    r"|(?<![^\W\d_])(?:av|avda|calle)\.?\s+(?:[^\W\d_]+\.?\s+){1,3}\d+", re.IGNORECASE)


def _abbreviation_goes_on(antes, pieza):
    """True when `antes` ends in a known abbreviation's period that does not
    end the sentence before `pieza` (`_ABBREVIATIONS_HARD` always; the soft
    ones when `pieza` starts lowercase or with a digit)."""
    m = _RE_ABBREVIATION.search(antes)
    if not m:
        return False
    palabra = m.group(1).casefold()
    if palabra in _ABBREVIATIONS_SOFT:
        inicio = pieza.lstrip()[:1]
        return bool(inicio) and (inicio.islower() or inicio.isdigit())
    return len(palabra) == 1 or palabra in _ABBREVIATIONS_HARD


def sentences(linea):
    """The sentences of a prose line: THE splitter of the chat code (usability
    round 33, J9 — whoever drops or trims sentences works on these whole
    ones). A period ends no sentence after a known abbreviation
    (`_abbreviation_goes_on`): «(Harbor Ave.» was kept while «789) … +54 …»
    went with the phone."""
    salida = []
    for pieza in _RE_SENTENCE.split(str(linea or "")):
        if salida and _abbreviation_goes_on(salida[-1], pieza):
            salida[-1] += " " + pieza
        else:
            salida.append(pieza)
    return salida


def _cut_hours(frase, con_turnos):
    """A sentence that states hours without them: its hours clauses go when it opens with a clause that has none
    («La Dra. Uno atiende en Av. Bunge 123, los lunes de 16 a 17 h.» keeps «La Dra. Uno atiende en Av. Bunge 123.»),
    unless that is one word, a connector («Además», round 40, J3): all goes, but a lone yes or no stays («No.», review
    of round 40, 5); one opening with the hours and going on with another fact stays; all hours goes ("") unless …"""
    from app.modules.chat import chat_agent
    partes = _RE_CLAUSE.split(frase)
    clausulas = [p for i, p in enumerate(partes) if i % 2 == 0]
    separadores = [p for i, p in enumerate(partes) if i % 2 == 1]
    con_horas = [_hours_in(c, con_turnos) for c in clausulas]
    if not con_horas[0]:
        texto = clausulas[0]
        for sep, clausula, horas in zip(separadores, clausulas[1:], con_horas[1:]):
            # a clause that names a weekday and says nothing else is a piece of the hours the
            # block prints: it goes with them, never «montags, an Montag, keine …» (round 32, J7)
            dias = chat_agent._days_named(chat_agent._sin_dias_del_mes(clausula))
            if not horas and not (dias and not _RE_OTHER_FACT.search(clausula)):
                texto += sep + clausula
        if texto == clausulas[0] and len(texto.split()) < 2 and not (
                _RE_DENIAL.fullmatch(u := chat_tools._confirm_fold(texto)) or u in chat_tools._YES_WORDS):
            return ""
        final = frase.rstrip()[-1:] if frase.rstrip()[-1:] in ".!?。" else ""
        texto = texto.rstrip().rstrip(",;").rstrip()
        if final and not texto.endswith(final):
            texto += final
        return texto
    if not all(con_horas) or _RE_OTHER_FACT.search(frase):
        return frase
    return ""


def _hours_in(texto, con_turnos):
    """True when a piece of the answer states hours of attention: two hours in
    clock position («de 16 a 17 h», «8:00 a 12:00»), or a weekday with one
    («los jueves desde las 16 h»). With slot cards on the screen a weekday and
    one clock is a slot, not hours: only two hours count then."""
    from app.modules.chat import chat_agent
    plano = chat_agent._sin_dias_del_mes(texto)
    horas = chat_agent._clock_position_hours(plano)
    if len(horas) >= 2:
        return True
    return bool(horas) and not con_turnos and bool(chat_agent._days_named(plano))


def _without_model_hours(texto, con_turnos):
    """`(lines, first)`: the answer's lines without the model's own hours —
    a list item that states hours goes whole, a prose sentence that does
    loses its hours (`_cut_hours`, sentences by `sentences`), a heading left
    over nothing goes too — and the index where the block goes: where the
    first removed line was, or right AFTER the first line that kept part of
    itself (its lead-in stays above the block), or None."""
    from app.modules.chat import chat_agent
    salida, primero = [], None

    def quitado():
        _drop_hanging_heading(salida)
        return len(salida) if primero is None else min(primero, len(salida))

    for linea in str(texto or "").split("\n"):
        if chat_agent._RE_LIST_ITEM.match(linea):
            if _hours_in(linea, con_turnos):
                primero = quitado()
                continue
            salida.append(linea)
            continue
        quedan, cambio = [], False
        for frase in sentences(linea):
            if not _hours_in(frase, con_turnos):
                quedan.append(frase)
                continue
            cortada = _cut_hours(frase, con_turnos)
            cambio = cambio or cortada != frase
            if cortada:
                quedan.append(cortada)
        if not quedan:
            primero = quitado()
            continue
        salida.append(" ".join(quedan))
        if cambio and primero is None:
            primero = len(salida)
    return salida, primero


def _drop_hanging_heading(lineas):
    """Pops a heading ending in a colon (and the blank lines under it) left at
    the end of `lineas` over a list that went."""
    from app.modules.chat import chat_agent
    while lineas and not lineas[-1].strip():
        lineas.pop()
    if lineas and chat_agent._RE_ANNOUNCES.search(lineas[-1]):
        lineas.pop()


def _named(nombre, *textos):
    plano = _norm(nombre)
    return bool(plano) and any(plano in _norm(t) for t in textos)


def hours_block(texto, tools, pedido="", turnos=(), idioma=None, escrito=None):
    """The answer with the page's weekly hours printed by the code
    (`hours_parts`), or `texto` untouched when they were not asked."""
    partes = hours_parts(texto, tools, pedido, turnos, idioma, escrito)
    if partes is None:
        return texto
    return "\n\n".join(p for p in partes if p)


_LOOKUPS = ("search_services", "available_appointments")


def _only_lookups(tools):
    """True when the turn only looked services up — no other kind of request."""
    nombres = [n for n, _r in tools or []]
    return bool(nombres) and all(n in _LOOKUPS for n in nombres)


def hours_shown(tools, bloque, idioma=None):
    """`[{"nombre", "centro"}]` of the services whose weekly hours this turn
    printed in `bloque`: stored with the answer for the next turn
    (`hours_parts`' `previo`)."""
    filas, _asked = _rows_with_week(tools)
    bloque = str(bloque or "")
    return [{"nombre": str(f.get("nombre") or ""), "centro": str(f.get("centro") or ""),
             "servicio_id": str(f.get("servicio_id") or "")}
            for f in filas if bloque and _service_hours(f, idioma, con_nombre=False) in bloque]


# a word denying, on folded text, in the ten shipped languages (Cyrillic as escapes);
# the «neither» words too: «tampoco», «neither», «nor», «nemmeno», «tampouco», «だめ»,
# «無理» (code review of round 34, finding 2: «El lunes tampoco puedo» asked Monday)
_RE_DENIAL = re.compile(
    r"\b(?:no|nunca|ningun\w*|ni|not|never|no\s+one|n't|nein|nicht|kein\w*|nie|non|nao|nem|pas|"
    r"jamais|mai|tampoco|neither|nor|nemmeno|neanche|neppure|tampouco|"
    r"\u043d\u0435|\u043d\u0435\u0442|\u043d\u0438|\u043d\u0456)\b|n't|"
    r"ない|ません|だめ|ダメ|無理|不|没")

# a word asking about hours, on folded text, in the ten shipped languages
_RE_HOURS_ASK = re.compile(
    r"\b(?:horas?|horarios?|abren?|cierran?|atienden?|hasta|desde|"
    r"hours?|times?|opens?|closes?|until|schedule|when|"
    r"uhr|uhrzeit\w*|wann|geoffnet|offen|bis|zeit\w*|sprechstunde\w*|"
    r"abre|quando|ate|"
    r"heures?|horaires?|ouvre|ferme|quand|jusqu\w*|"
    r"ore|orari\w*|apre|chiude|quando|fino)\b|"
    r"\u0447\u0430\u0441|\u0432\u0440\u0435\u043c|\u043a\u043e\u0433\u0434\u0430|"
    r"\u043e\u0442\u043a\u0440\u044b|\u0433\u043e\u0434\u0438\u043d|\u043a\u043e\u043b\u0438|"
    r"\u0432\u0456\u0434\u043a\u0440\u0438|"
    r"時|何時|いつ|営業|点|时间|几点|开门|营业")


def asks_hours(mensaje):
    """True when the message asks about opening hours or a time («a qué hora
    abre el lunes?», «wann am Montag?»), not about something else on that day
    («¿el lunes voy en ayunas?»; code review of round 32, finding 5)."""
    from app.modules.chat import chat_agent
    return bool(_RE_HOURS_ASK.search(chat_agent._norm_text(mensaje)))


def weekday_parts(texto, tools, pedido, recientes, idioma=None):
    """`(before, block, after)` for a question about ONE weekday of hours the
    chat printed earlier («el lunes que me dijiste en Valeria, a qué hora
    era?»), or None. The model answered from memory with the one-off Monday
    and lost the weekly Monday hours (usability round 31, J9): the code prints
    that weekday as the page does — its weekly hours first, then its dated
    openings — and the model's hours go.

    Only when the message names exactly one weekday, the turn looked nothing
    up with its hours and did no action, and one of `recientes` (the services
    whose hours the chat printed, `hours_shown`) is the one meant: the centre
    or service the message names, else the only one. Whatever the model wrote
    of that day: «Ich habe keinen Mittwoch genannt» over a Wednesday the chat
    printed (usability round 32, J3) — a weekday the chat printed is never
    denied, so every sentence of the model stating hours, naming another
    weekday, or denying this one goes whole, and the day's lines are the
    answer. Any other sentence about that day stays («Sí, el lunes vení en
    ayunas»; code review of round 32, finding 5)."""
    from app.modules.chat import chat_agent
    if any(n in _ACTION_TOOLS for n, _r in tools or []) or _rows_with_week(tools)[0]:
        return None
    dias = chat_agent._days_named(chat_agent._sin_dias_del_mes(str(pedido or "")))
    if len(dias) != 1:
        return None
    filas = [r for r in recientes or [] if isinstance(r, dict) and r.get("servicio_id")]
    elegidas = [r for r in filas if _named(r.get("centro"), pedido)] or filas
    if len(elegidas) > 1:
        elegidas = [r for r in elegidas if _named(r.get("nombre"), pedido)] or elegidas
    if len(elegidas) != 1:
        return None
    fila = elegidas[0]
    lineas = [str(l).strip() for l in chat_tools.weekday_lines(fila["servicio_id"], next(iter(dias)), idioma)
              if str(l).strip()]
    if not lineas:
        return None
    bloque = _service_hours({**fila, "semana": lineas}, idioma)
    antes, despues, visto = [], [], False
    for linea in str(texto or "").split("\n"):
        quedan = []
        for frase in sentences(linea):
            plano = chat_agent._sin_dias_del_mes(frase)
            nombrados = chat_agent._days_named(plano)
            if (_hours_in(frase, False) or (nombrados - dias)
                    or (nombrados and _RE_DENIAL.search(chat_agent._norm_text(frase)))):
                visto = True
                continue
            quedan.append(frase)
        if quedan:
            (despues if visto else antes).append(" ".join(quedan))
    _drop_hanging_heading(antes)
    return "\n".join(antes).strip(), bloque, "\n".join(despues).strip()


def hours_parts(texto, tools, pedido="", turnos=(), idioma=None, escrito=None, previo=None,
                centros=None):
    """`(before, block, after)`: the answer split around the page's weekly
    hours printed by the code, or None when it does not act.

    It acts only when a tool of this turn was called with `horario=true`
    (`pide_horario`), and never on a turn that booked, cancelled or changed a
    turno — its sentence is the receipt, not hours (review of round 30,
    finding 5). The services printed are the ones with weekly hours that the
    answer or the message names, else all of them up to three. The model's
    hours go, wherever it wrote them, and each service's lines go where the
    first of them was — after the lead-in that line kept, or before a
    closing question, or at the end — under «Servicio — Centro», one line per
    day as the page's card writes them (`semana`, already in the
    conversation's language).

    `escrito` is the model's text before the clock lists were cut
    (`chat_agent._strip_slot_restatements`): which service it named is read
    there.

    `previo`: the services whose hours the previous answer printed
    (`hours_shown`, stored with it). An elliptical follow-up that only changes
    the centre («Und im Maternity Center?») looks up the same service at
    another centre without the argument: the hours go on (round 31, J6).

    `centros`: on a phone turn, the centre rows whose numbers print
    (`phone_centres`). The hours printed are those centres' only, and the
    elliptical follow-up does not act — a phone question about one centre
    printed another clinic's hours (usability round 33, J8)."""
    filas, asked = _rows_with_week(tools)
    if centros is not None:
        previo = None
        suyos = {_norm(c.get("centro")) for c in centros if isinstance(c, dict)}
        filas = [f for f in filas if _norm(f.get("centro")) in suyos]
    if filas and not asked and previo and _only_lookups(tools):
        vistos = {(_norm(p.get("nombre")), _norm(p.get("centro"))) for p in previo if isinstance(p, dict)}
        nombres = {n for n, _c in vistos}
        otras = [f for f in filas if _norm(f.get("nombre")) in nombres
                 and (_norm(f.get("nombre")), _norm(f.get("centro"))) not in vistos]
        if otras:
            filas, asked = otras, True
    if not filas or not asked or any(n in _ACTION_TOOLS for n, _r in tools or []):
        return None
    fuente = str(texto or "") if escrito is None else str(escrito or "")
    con_turnos = bool(turnos)
    nombradas = [f for f in filas if _named(f.get("nombre"), fuente, pedido)] or filas
    if len(nombradas) > 1:
        # one service at several centres: the centres named decide
        con_centro = [f for f in nombradas if _named(f.get("centro"), fuente, pedido)]
        nombradas = con_centro or nombradas
    nombradas = nombradas if len(nombradas) < len(filas) else []
    elegidas = nombradas or filas[:3]
    sola = len(elegidas) == 1 and _cards_name_it(elegidas[0], turnos)
    bloque = "\n\n".join(_service_hours(f, idioma, con_nombre=not sola) for f in elegidas)
    lineas, primero = _without_model_hours(texto, con_turnos)
    while lineas and not lineas[-1].strip():
        lineas.pop()
    if primero is None:
        primero = len(lineas)
        if lineas and lineas[-1].rstrip().endswith(("?", "？")):
            primero = len(lineas) - 1
    antes = "\n".join(lineas[:primero]).strip()
    despues = "\n".join(lineas[primero:]).strip()
    return antes, bloque, despues


def _week_in(fila, idioma=None):
    """The lines of the row's weekly card in the answer's language: the tools
    write them in the page's, and a German answer printed the Spanish «Lunes
    a viernes, de 7 a 10» (usability round 31, J11)."""
    semana = [str(l).strip() for l in fila.get("semana") or [] if str(l).strip()]
    escrito = str(fila.get("semana_idioma") or "")
    if idioma and escrito and _primary(idioma) != _primary(escrito) and fila.get("servicio_id"):
        from app.modules.chat import chat_tools
        otra = [str(l).strip() for l in chat_tools.semana_en(fila["servicio_id"], idioma) if str(l).strip()]
        semana = otra or semana
    return semana


def _primary(lang):
    return str(lang or "").split("-")[0].split("_")[0].lower()


def _service_hours(fila, idioma=None, con_nombre=True):
    """«Servicio — Centro» over one line per day of the weekly card; without
    the name when the cards right above already print it (round 31, J11)."""
    cabeza = str(fila.get("nombre") or "").strip()
    centro = str(fila.get("centro") or "").strip()
    if centro and _norm(centro) not in _norm(cabeza):
        cabeza = f"{cabeza} — {centro}"
    lineas = ["- " + l for l in _week_in(fila, idioma)]
    return "\n".join(([cabeza] if con_nombre else []) + lineas)


def _cards_name_it(fila, turnos):
    """True when every slot card of the answer is of this row's service: the
    cards print its name as their heading, so the hours under them go without
    it — the name once, never above and below the cards (round 31, J11)."""
    nombres = {_norm(t.get("nombre")) for t in turnos or () if isinstance(t, dict) and t.get("nombre")}
    return len(nombres) == 1 and _norm(fila.get("nombre")) in nombres


# ---- a period with nothing free ----------------------------------------------

# The periods a message asks slots for, by their key in the catalog
# (`assistant.period.<key>`), with the Spanish and English spellings a
# message uses besides the catalog's own; folded by `_norm`.
_PERIODOS = (
    # the week after next (usability round 34, J7): read from the model's
    # `periodo` argument and the catalog's own phrase only, first so that
    # «übernächste Woche» is never read as «nächste Woche»
    ("week_after_next", ()),
    ("next_week", ("la semana que viene", "la proxima semana", "la semana proxima", "next week")),
    ("this_week", ("esta semana", "this week")),
    ("today", ("hoy", "today", "esta manana", "this morning")),
    ("tomorrow", ("manana", "tomorrow")),
)
# «mañana» in its morning sense: after an article, a demonstrative or a
# preposition («a la», «en la», «esta», «por la», «cada», «toda») or paired with
# another part of the day («tarde o mañana») — never tomorrow (review of round
# 31, finding 9). «mañana a la mañana» is still tomorrow, and so is «el de
# mañana»: «de» after an article names the day («el/la/los/las de mañana»),
# «de» elsewhere the part of it («un turno de mañana»). ONE guard for the
# period asked and for a model's question restating a slot (`chat_agent.
# _restates`, code review of round 34, finding 9).
_MORNING_BEFORE = r"".join(rf"(?<!\b{w} )" for w in (
    "la", "las", "por", "esta", "en", "cada", "toda", "una", "tarde o", "tarde y",
    "noche o", "noche y")) + r"(?<!(?<!\bel )(?<!\bla )(?<!\blos )(?<!\blas )\bde )"
_RE_MANANA = re.compile(r"(?<!\w)manana(?!\w)")
_RE_TOMORROW = re.compile(_MORNING_BEFORE + r"(?<!\w)manana(?!\w)")


def without_the_morning(plano):
    """`plano` (folded: no accents, lower case) with every «mañana» in its
    morning sense (the ones `_MORNING_BEFORE` keeps from being tomorrow)
    blanked, so what is left names days only: «el de la mañana a las 08:00»
    names no day, «mañana a la mañana» names tomorrow once."""
    plano = str(plano or "")
    return _RE_MANANA.sub(lambda m: m.group(0) if _RE_TOMORROW.match(plano, m.start()) else " ", plano)
_DEFAULT_PERIOD = {"week_after_next": "la semana siguiente a la que viene",
                   "next_week": "la semana que viene", "this_week": "esta semana",
                   "today": "hoy", "tomorrow": "mañana"}


def _period_asked(pedido, idioma=None):
    """The key of the period the message asks for, or None. «mañana» in its
    morning sense (`_MORNING_BEFORE`) is not tomorrow; «esta mañana» is today."""
    plano = _norm(pedido)
    for clave, frases in _PERIODOS:
        propia = _norm(i18n.t_or(f"assistant.period.{clave}", _DEFAULT_PERIOD[clave], idioma))
        for frase in {propia, *frases}:
            if not frase:
                continue
            antes = _MORNING_BEFORE if clave == "tomorrow" else ""
            if re.search(antes + r"(?<!\w)" + re.escape(frase) + r"(?!\w)", plano):
                return clave
    return None


def _period_days(clave, hoy):
    from datetime import timedelta
    if clave == "today":
        return hoy, hoy
    if clave == "tomorrow":
        return hoy + timedelta(days=1), hoy + timedelta(days=1)
    if clave == "this_week":
        return hoy, hoy + timedelta(days=6 - hoy.weekday())
    lunes = hoy + timedelta(days=7 - hoy.weekday())
    if clave == "week_after_next":
        lunes += timedelta(days=7)
    return lunes, lunes + timedelta(days=6)


_DEFAULT_PERIOD_PART = {
    "today_morning": "hoy a la mañana", "today_afternoon": "hoy a la tarde",
    "tomorrow_morning": "mañana a la mañana", "tomorrow_afternoon": "mañana a la tarde",
    "this_week_morning": "esta semana a la mañana", "this_week_afternoon": "esta semana a la tarde",
    "next_week_morning": "la semana que viene a la mañana",
    "next_week_afternoon": "la semana que viene a la tarde",
    "week_after_next_morning": "la semana siguiente a la que viene, a la mañana",
    "week_after_next_afternoon": "la semana siguiente a la que viene, a la tarde",
    "morning": "a la mañana", "afternoon": "a la tarde",
}


def _period_of_the_tools(tools):
    """`(period, part_of_day, empty)` the model passed to
    `available_appointments` this turn (round 32, J6), or None."""
    for nombre, resultado in tools or []:
        if (nombre == "available_appointments" and isinstance(resultado, dict)
                and (resultado.get("periodo") or resultado.get("franja"))):
            return resultado.get("periodo"), resultado.get("franja"), resultado.get("periodo_vacio") is True
    return None


def _no_others_of_the_tools(tools):
    """`(period, part_of_day, same)` of this turn's lookup for OTHER times
    (`otros`) that found none besides the ones shown (usability round 33,
    J6), or None. `same` is True when nothing else is free at all and the
    cards are the shown ones again (code review of round 33, finding 8)."""
    for nombre, resultado in tools or []:
        if (nombre == "available_appointments" and isinstance(resultado, dict)
                and resultado.get("otros") is True
                and (resultado.get("mismos") is True or resultado.get("periodo_vacio") is True)):
            return resultado.get("periodo"), resultado.get("franja"), resultado.get("mismos") is True
    return None


def asked_no_others(tools):
    """True when this turn asked for other times and none is left: the
    answer says so first, with or without cards (`period_lead`)."""
    return _no_others_of_the_tools(tools) is not None


def _period_phrase(clave, franja, idioma):
    """«la semana que viene», «mañana a la mañana», «a la tarde»: ONE whole
    phrase of the catalog per period and part of the day, never glued."""
    if clave and franja:
        nombre = f"{clave}_{franja}"
        return i18n.t_or(f"assistant.period.{nombre}", _DEFAULT_PERIOD_PART[nombre], idioma)
    if franja:
        return i18n.t_or(f"assistant.period.{franja}", _DEFAULT_PERIOD_PART[franja], idioma)
    return i18n.t_or(f"assistant.period.{clave}", _DEFAULT_PERIOD[clave], idioma)


def period_lead(texto, pedido, turnos, idioma=None, hoy=None, tools=None, escrito=None):
    """The answer led by «No hay horarios libres la semana que viene. Estos
    son los más cercanos:» when the period asked has no slot, or None. The
    model offered 15 and 17 Dec to «el primero de la semana que viene» (7–13
    Dec) as if they matched (usability round 31, J12): the code says it
    first. The model's lines that name the period or announce the cards go;
    its other lines stay under.

    The period is the one the model passed to `available_appointments`
    (`periodo`, `franja`; round 32, J6), read from the tool's own result —
    it filtered the cards and knows when nothing was in it, in any language.
    Only a turn without that argument falls back to the Spanish and English
    period words of the message (round 31).

    A lookup for OTHER times (`otros`) with nothing left besides the ones
    shown says «No hay otros horarios libres …» instead — with no cards too
    (usability round 33, J6: «¿qué otros horarios hay esa semana?» got the
    same four again)."""
    from datetime import date
    del_tool = _period_of_the_tools(tools)
    sin_otros = _no_others_of_the_tools(tools)
    if sin_otros:
        clave, franja, mismos = sin_otros
        periodo = _period_phrase(clave, franja, idioma) if (clave or franja) else ""
        frases = {_norm(periodo)} | ({_norm(f) for f in dict(_PERIODOS)[clave]} if clave else set())
        if mismos and turnos and not periodo:
            # nothing else is free: the shown ones again, said as such
            linea = i18n.t_or("assistant.no_other_times_same",
                              "No hay otros horarios libres. Siguen libres los que ya te mostré:", idioma)
        elif mismos and turnos:
            linea = i18n.t_or("assistant.period_no_others_same",
                              "No hay otros horarios libres {period}. Siguen libres los que ya te mostré:",
                              idioma, period=periodo)
        elif not periodo:
            linea = i18n.t_or("assistant.no_other_times", "No hay otros horarios libres por ahora.", idioma)
        elif turnos:
            linea = i18n.t_or("assistant.period_no_others",
                              "No hay otros horarios libres {period}. Estos son los más cercanos:",
                              idioma, period=periodo)
        else:
            linea = i18n.t_or("assistant.period_no_others_none",
                              "No hay otros horarios libres {period}.", idioma, period=periodo)
        return _led_by(linea, texto, frases, escrito, encima=False)
    if del_tool:
        clave, franja, vacio = del_tool
        if not vacio or not turnos:
            return None
        periodo = _period_phrase(clave, franja, idioma)
        frases = {_norm(periodo)} | ({_norm(f) for f in dict(_PERIODOS)[clave]} if clave else set())
    else:
        clave = _period_asked(pedido, idioma)
        if not clave or not turnos:
            return None
        hoy = hoy or core_clock.now().date()
        _desde, hasta = _period_days(clave, hoy)
        dias = []
        for t in turnos:
            try:
                dias.append(date.fromisoformat(str((t or {}).get("dia") or "")[:10]))
            except ValueError:
                continue
        # «nothing in the period» is said only from a source that FILTERED by
        # it: a search row marked by `chat_tools._slots_of_the_message`
        # (`periodo_filtrado`, `periodo_filtrado_vacio`; usability round 35,
        # F2). Cards with no such mark (the gateway's, a search the period
        # did not reach) are the NEAREST times and prove nothing about the
        # period (code review of round 35, finding 2): only when the first of
        # them is past it is it known to have nothing (round 31)
        marcadas = {}
        for nombre, resultado in tools or []:
            if nombre != "search_services" or not isinstance(resultado, dict):
                continue
            for fila in resultado.get("resultados") or []:
                if isinstance(fila, dict) and fila.get("periodo_filtrado") == clave and fila.get("servicio_id"):
                    marcadas[str(fila["servicio_id"])] = fila.get("periodo_filtrado_vacio") is True
        sids = {str((t or {}).get("servicio_id") or "") for t in turnos}
        if sids and "" not in sids and sids <= set(marcadas):
            if not all(marcadas[s] for s in sids):
                return None
        elif not dias or min(dias) <= hasta:
            return None
        periodo = i18n.t_or(f"assistant.period.{clave}", _DEFAULT_PERIOD[clave], idioma)
        frases = {_norm(periodo), *(_norm(f) for f in dict(_PERIODOS)[clave])}
    # a period the window does not reach yet says when it opens (round 38, J6)
    sids = {str(r.get("servicio_id") or "") for n, r in tools or [] if n == _LOOKUPS[1] and isinstance(r, dict)}
    linea = (len(sids) == 1 and chat_opening.period_lead(sids.pop(), clave, idioma)) or i18n.t_or(
        "assistant.period_empty", "No hay horarios libres {period}. Estos son los más cercanos:", idioma,
        period=periodo)
    return _led_by(linea, texto, frases, escrito)


def _slot_result(tools):
    """This turn's `available_appointments` result with cards, or None."""
    for nombre, resultado in tools or []:
        if (nombre == "available_appointments" and isinstance(resultado, dict)
                and resultado.get("turnos")):
            return resultado
    return None


def _denies_a_card_day(frase, dias_de_tarjetas):
    """True when a sentence holds a denial and names the weekday of a card
    shown under it («… el martes …, pero no tengo horarios concretos de ese
    día» over Tuesday cards, usability round 34, J2)."""
    from app.modules.chat import chat_agent, chat_tools
    plano = chat_tools._confirm_fold(frase)
    if not _RE_DENIAL.search(plano):
        return False
    try:
        dias = chat_agent._day_words()
    except Exception:  # noqa: BLE001 — no weekday read
        return False
    return any(dias.get(p) in dias_de_tarjetas for p in re.findall(r"\w+", plano))


def _names_a_day_not_shown(frase, fechas):
    """A sentence naming a date no card shows: its day, and its month or weekday when named (`_read_dates`;
    round 36, J2; review, finding 6: «el 4 de enero» over a 4 December card); a denial stays."""
    from app.modules.chat import chat_agent, chat_tools
    if _RE_DENIAL.search(chat_tools._confirm_fold(frase)):
        return False
    try:
        leidas = chat_agent._read_dates(frase)
    except Exception:  # noqa: BLE001 — no day read
        return False
    return any(not any(f.day == dia and mes in (None, f.month) and sem in (None, f.weekday()) for f in fechas)
               for dia, mes, sem in leidas)


def search_lead(texto, tools, turnos, idioma=None, escrito=None):
    """The answer over the cards of a slot search, led by the code, or None
    (usability round 34). The sentence comes from the same result the cards
    and the booking read (`chat_tools.slot_answer_line`), never the model's:

    - the patient already holds the turno the booking limit allows
      (`limite_turnos`, the booking's own rule): that turno first, with its
      way to move it, then the cards — the model's text, which offered a
      second booking, or «check back in a few days», goes (J7);
    - a weekday asked (`dia_semana_pedido`): the code's line for that day
      first; the model's sentences naming it or announcing the cards go (J5);
    - always: a sentence of the model that denies a weekday a card shows
      goes («no tengo horarios concretos de ese día» over Tuesday cards, J2),
      and so does one naming a day of the month no card shows (round 36, J2)."""
    from datetime import date
    from app.modules.chat import chat_agent, chat_tools
    resultado = _slot_result(tools)
    if not resultado or not turnos:
        return None
    dias_tarjetas, fechas = set(), set()
    for t in turnos:
        try:
            fecha = date.fromisoformat(str((t or {}).get("dia") or "")[:10])
        except ValueError:
            continue
        dias_tarjetas.add(fecha.weekday())
        fechas.add(fecha)
    detalle = str((resultado.get("limite_turnos") or {}).get("detalle") or "")
    dia = resultado.get("dia_semana_pedido")
    # the period asked had nothing, or the days ruled out left nothing: the
    # code's sentence leads whatever else this lead does — the limit, the
    # model's denial dropped — never only the cards under it (code review of
    # round 34, findings 4 and 5: `chat_full` reads `period_lead` only when
    # this lead is None)
    clave = resultado.get("periodo") if resultado.get("periodo") in dict(_PERIODOS) else None
    vacio = resultado.get("periodo_vacio") is True and bool(clave or resultado.get("franja"))
    sin_dias = resultado.get("excluidos_vacio") is True
    # the part of the day asked had nothing (usability round 35, F4)
    sin_franja = resultado.get("franja_vacia") is True and bool(resultado.get("franja"))
    dice = dia is not None or vacio or sin_dias or sin_franja
    linea = chat_tools.slot_answer_line(resultado, idioma) if dice else ""
    frases_periodo = set()
    if dia is None and (vacio or sin_franja):
        frases_periodo = ({_norm(_period_phrase(clave, resultado.get("franja"), idioma))}
                          | ({_norm(f) for f in dict(_PERIODOS)[clave]} if clave else set()))
    if detalle:
        if not linea:
            linea = i18n.t_or("assistant.limit_cards",
                              "Para cambiarlo de día, estos son los horarios libres:", idioma)
        # every sentence of the model goes; the blocks the code printed from
        # rows («Tus turnos activos» and its rows) stay (round 33, J2)
        return _led_by("\n\n".join((detalle, linea)), texto, set(), escrito,
                       tambien=lambda _f: True)

    def _niega(f):
        return _denies_a_card_day(f, dias_tarjetas) or _names_a_day_not_shown(f, fechas)
    if dia is None:
        # only the model's sentences that deny a card's day go; nothing else moves
        del_modelo = str(escrito if escrito is not None else texto or "")
        niega = any(_niega(f) for renglon in del_modelo.split("\n") for f in sentences(renglon))
        if not niega and not sin_dias and not sin_franja:
            return None
        if linea:
            return _led_by(linea, texto, frases_periodo, escrito, tambien=_niega)
        return (_led_by("", texto, set(), escrito, tambien=_niega, anuncios=False)
                or i18n.t_or("assistant.slots_lead", "Estos son los horarios libres:", idioma))
    try:
        frases = {p for p, pos in chat_agent._day_words().items() if pos == dia}
    except Exception:  # noqa: BLE001
        frases = set()
    if resultado.get("dia_fuera_del_periodo") and clave:
        # the code says the period had no such day: the model's sentences
        # naming the period go too (code review of round 35, finding 5)
        frases |= {_norm(_period_phrase(clave, None, idioma))} | {_norm(f) for f in dict(_PERIODOS)[clave]}
    return _led_by(linea, texto, frases, escrito, tambien=_niega, encima="dia")


def _led_by(linea, texto, frases, escrito, tambien=None, anuncios=True, encima=True):
    """`linea` first, then the answer without the model's sentences that name
    the period (`frases`) or announce the cards (`anuncios`), or that
    `tambien` takes out."""
    from app.modules.chat import chat_agent
    # Only what the MODEL wrote goes (`escrito`, its text before the code's
    # blocks): the blocks the code printed from the rows — «Tus turnos
    # activos:» and its rows, the phone, the proposal — are facts, and a row
    # «mañana, 08:00» names the period too (usability round 33, J2: the list
    # printed its heading with no row under it).
    # Compared word by word without the clock times, which the slot pass may
    # have taken out of the model's sentence in between.
    def _plano(t):
        return " ".join(re.findall(r"\w+", _norm(_RE_CLOCK.sub(" ", str(t or "")))))
    del_modelo = " " + _plano(escrito) + " " if escrito is not None else None

    def _va(f):
        if del_modelo is not None and " " + _plano(f) + " " not in del_modelo:
            return False
        return bool((anuncios and chat_agent._RE_ANNOUNCES.search(f))
                    or any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", _norm(f)) for p in frases if p)
                    or (tambien is not None and tambien(f)))
    quedan = []
    for renglon in str(texto or "").split("\n"):
        partes = [f for f in sentences(renglon) if not _va(f)]
        if " ".join(partes).strip():
            quedan.append(" ".join(partes))
    if encima and str(linea or "").rstrip().endswith((":", "：")) and quedan:
        # the cards go right under the line that announces them, so the
        # model's own lines (the greeting, what the service is) go above it,
        # never under the cards; a question it ends with stays last
        # (usability round 35, F11: «¡Hola! …» printed after every card).
        # Not on «no other times» (`encima=False`): the model wrote its line
        # believing there were others, and the code's fact leads.
        def _arriba(r):
            propio = del_modelo is None or " " + _plano(r) + " " in del_modelo
            return propio and not r.rstrip(" *_)»\"'").endswith(("?", "？"))
        from app.modules.chat import chat_opening  # the day asked leads (r42 F4)
        return chat_opening.over_the_cards(linea, [r for r in quedan if _arriba(r)],
                                           [r for r in quedan if not _arriba(r)], encima == "dia")
    resto = "\n".join(quedan).strip()
    return "\n\n".join(p for p in (linea, resto) if p)


# ---- the last step ----------------------------------------------------------

_SEARCH_TOOLS = ("search_services", "available_appointments", "request_appointment")
_leftover_marker = []


def _re_leftover_marker():
    """A marker of the grammar the model wrote that the parser did not take:
    «[options A | B]», «[login ]», «[titel Termin]» — a label of
    `chat_agent.MARKER_LABELS`, the parser's own list, first inside the
    brackets. «[70-110]», «[1] Hospital» or a markdown link «[text](url)»
    are not markers (review of round 30)."""
    if not _leftover_marker:
        from app.modules.chat import chat_agent
        _leftover_marker.append(re.compile(
            r"[ \t]*\[\s*(?:" + chat_agent.MARKER_LABELS + r")(?![^\W\d_])[^\[\]\n]{0,200}\](?!\()",
            re.IGNORECASE))
    return _leftover_marker[0]


def strip_markers(texto):
    """The text without a leftover marker of the grammar (usability round 30,
    J8). Any other bracket, and the spacing, stay as written."""
    texto = str(texto or "")
    limpio, n = _re_leftover_marker().subn("", texto)
    if not n:
        return texto
    return re.sub(r"\n{3,}", "\n\n", limpio).strip()


# a word for times or appointments in the ten shipped languages (Cyrillic as escapes)
_RE_TIMES_WORD = re.compile(
    r"horari|turno|\bhoras?\b|hor\u00e1rio|\btimes?\b|appointment|\bslots?\b|rendez|cr\u00e9neau|"
    r"orari|appuntament|termin|uhrzeit|\u0432\u0440\u0435\u043c|\u0437\u0430\u043f\u0438\u0441|"
    r"\u0447\u0430\u0441|\u0447\u0430\u0441\u0438|\u6642\u9593|\u4e88\u7d04|\u65f6\u95f4|\u9884\u7ea6",
    re.IGNORECASE)


def _search_outcome(tools):
    """How this turn's looking for a service or its times went (review of
    round 30, finding 3): "ok" when a lookup of a bookable service answered,
    "walkin" when the only service looked up is attended by arrival order
    (its rows say `se_pide_por_aca: false`, or the booking tool refused it
    with `por_orden_de_llegada`), "failed" when the lookups crashed
    (`fallo_interno`) or refused, "" when no lookup ran. A refusal of the
    booking tool that is not a walk-in («ese horario ya no está») says
    nothing of the lookup and is left out."""
    from app.modules.chat import chat_agent
    vistos = set()
    for nombre, resultado in tools or []:
        if nombre not in _SEARCH_TOOLS:
            continue
        if not isinstance(resultado, dict) or resultado.get(chat_agent.TOOL_FAILED):
            vistos.add("failed")
        elif resultado.get("por_orden_de_llegada") is True:
            vistos.add("walkin")
        elif resultado.get("error"):
            if nombre != "request_appointment":
                vistos.add("failed")
        else:
            filas = [resultado] + [f for f in resultado.get("resultados") or [] if isinstance(f, dict)]
            banderas = [f.get("se_pide_por_aca") for f in filas if "se_pide_por_aca" in f]
            if banderas and not any(b is True for b in banderas):
                vistos.add("walkin")
            else:
                vistos.add("ok")
    for estado in ("ok", "walkin", "failed"):
        if estado in vistos:
            return estado
    return ""


def _with_failure(antes, idioma):
    """`(text, link)`: what is left of the answer and, under it, the wording
    the chat already says when its tools fail (`assistant.unavailable`, as
    `chat_agent._outage` writes it), with the services section as the link."""
    servicios = chat_tools._etiqueta_seccion("chat.link_home", "Servicios y turnos", idioma)
    centros = chat_tools._etiqueta_seccion("home.centers.heading", "Centros de salud", idioma)
    aviso = i18n.t_or(
        "assistant.unavailable",
        "Por ahora no podemos responderte por chat. Mirá los horarios y sacá tu turno en {services}; "
        "los datos de cada sede están en {centers}.",
        idioma, services=servicios, centers=centros)
    return (str(antes or "") + "\n\n" + aviso).strip(), {"label": servicios, "href": "/"}


def final_check(texto, tools, idioma=None, sigue=False, con_enlaces=False):
    """`(text, link)`: the answer as it leaves, on every channel — the LAST
    step over the final text and the final cards (usability round 30, J5).

    No bracket marker is left (`strip_markers`). A line ending in a colon
    must have what it announces under it: a list right below it, or — the
    last line only — the cards, options, login button, confirmation or
    receipt the screen puts after the text (`sigue`). The one other answer
    that may end at a colon is one over a link chip when no tool looked for a
    service or its times this turn («Primero subí la orden médica:» over its
    chip). Any other announcing sentence goes, and when the answer is about
    times — a search ran this turn, or the cut line speaks of times — and
    none of it is left, the code says where the free times are: the page of
    the one service of this turn, or the services section, with its link. A
    cut line about anything else, with no search, stays as a sentence."""
    from app.modules.chat import chat_agent, chat_opening
    texto = chat_opening.cjk_joined(strip_markers(texto))
    lineas = texto.split("\n")
    busco = any(n in _SEARCH_TOOLS for n, _r in tools or [])
    busqueda = _search_outcome(tools)
    quedan, cortadas = [], 0
    for i, linea in enumerate(lineas):
        if not chat_agent._RE_ANNOUNCES.search(linea):
            quedan.append(linea)
            continue
        siguiente = next((l for l in lineas[i + 1:] if l.strip()), None)
        if siguiente is not None:
            # a list under it, or the cards go there (the widget puts them
            # under the last such line), or prose that is not the closing
            # question of an empty announcement
            if (chat_agent._RE_LIST_ITEM.match(siguiente) or sigue
                    or not siguiente.rstrip().endswith(("?", "？"))):
                quedan.append(linea)
                continue
        elif sigue or (con_enlaces and not busco):
            quedan.append(linea)
            continue
        cortadas += 1
        if not busco and not _RE_TIMES_WORD.search(linea):
            # «Primero subí la orden médica:» — no times announced: a sentence
            quedan.append(chat_agent._RE_ANNOUNCES.sub(".", linea.rstrip()))
            continue
        corte = max(linea.rfind(". "), linea.rfind("! "), linea.rfind("? "), linea.rfind("。"))
        resto = linea[:corte + 1].rstrip() if corte >= 0 else ""
        if resto:
            quedan.append(resto)
        elif busqueda == "walkin":
            # nothing to book there: the announcement ends as a sentence
            quedan.append(chat_agent._RE_ANNOUNCES.sub(".", linea.rstrip()))
    if not cortadas:
        return texto, None
    antes = re.sub(r"\n{3,}", "\n\n", "\n".join(quedan)).strip()
    if busqueda == "walkin":
        return antes, None
    if busqueda == "failed":
        return _with_failure(antes, idioma)
    sin_turnos = not chat_agent._slots_de_las_tools(tools)[0]
    if antes and not (busco and sin_turnos and not sigue):
        return antes, None
    servicio = chat_agent._servicio_del_turno(tools, texto)
    if servicio:
        nombre, href = servicio
        remedio = i18n.t_or(
            "assistant.no_times_to_show",
            "No tengo horarios libres para mostrarte acá. Los que hay están en la página de {place}.",
            idioma, place=nombre)
    else:
        nombre = chat_tools._etiqueta_seccion("chat.link_home", "Servicios y turnos", idioma)
        href = "/"
        remedio = i18n.t_or(
            "assistant.no_times_to_show_section",
            "No tengo horarios libres para mostrarte acá. Buscá el servicio en {place} y ahí están los que hay.",
            idioma, place=nombre)
    return (antes + "\n\n" + remedio).strip(), {"label": nombre, "href": href}


def _norm(texto):
    return chat_tools._norm_i18n(str(texto or ""))
