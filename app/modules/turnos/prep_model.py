"""prep_model.py — what sections a preparation has and what they're called.

An entry from `webdata/estudios-preparacion.json` is read in FIVE different
places (the service page, the appointment wizard, "Subí tu orden", "Mis
solicitudes" and the emails), and until 2026-07-29 each one had its own idea
of what to show: one hid the instructions when `sin_preparacion` was true,
another didn't, and none knew about the newer sections. This module is the
single answer to "what does this preparation say"; each surface only
decides how to draw it.

Twin in the browser: `prep.mjs` (named exports, same functions and same
titles — keep the Spanish public function names (antes/resumen/ayuno/
secciones/vacia) and the SECCIONES keys identical to prep.mjs and to the
JSON data's own field names; that's what makes the pair copy-pasteable).
`tests/prep-modelo.test.mjs` runs both implementations against the same
inputs and compares — parity is the whole point of the pair, so if you
touch one, touch the other.

Import-safe, no dependencies: imported by patient_web/site_*.py and notifications.py,
and neither one can break because of this module.
"""

import html as _html
import re
import unicodedata

# Order in which a preparation is read aloud, which is the order it's drawn
# in. `traer` (what to bring) sits right after `antes` (before coming)
# because packing things IS something you do before leaving the house.
SECCIONES = (
    ("antes",         "Antes de venir",   "normal"),
    ("traer",         "Qué llevar",       "normal"),
    ("avisar",        "Avisá al llegar si", "aviso"),
    ("no_hace_falta", "No hace falta",    "no"),
    ("despues",       "Después",          "normal"),
)

# Text for an entry that truly has nothing to say.
SIN_NADA = "No necesita preparación especial."


def normalize(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


def keyword_in(k, t):
    """True if the normalized keyword `k` starts a word of the normalized text
    `t` — «tac» names a tomography in «tac de cerebro» but not inside
    «rehabilitacion» (usability round 6: kinesiology showed the CT guide).
    Only the start is pinned, so a plural or a longer word still matches
    («ecografias», «otoemisiones»). Twin: matchPrep in service.mjs."""
    return bool(k) and re.search(r"(?<![a-z0-9])" + re.escape(k), t or "") is not None


def _field_list(e, key):
    v = e.get(key)
    return [str(x) for x in v if str(x or "").strip()] if isinstance(v, list) else []


def antes(e):
    """`antes` is the new name for what was called `preparacion` until
    2026-07-29. The old name lives on inside the ai_json of requests from
    before that day, so it's still read the same way."""
    return _field_list(e, "antes") or _field_list(e, "preparacion")


def resumen(e):
    """The line that says how much preparation there ACTUALLY is ('casi no
    hay que prepararse'), before the list of items. '' if the entry doesn't
    carry one."""
    return str(e.get("resumen") or "").strip()


# "Water" in the ten shipped languages, as a whole word: agua/water/eau/acqua/
# wasser (and plurals), the ru/uk stem \u0432\u043e\u0434 at a word start (not inside
# a longer word such as "is carried out"), the ja/zh character \u6c34 except before
# \u66dc (Wednesday). Same pattern,
# letter for letter, in static/platform/prep.mjs (WATER_RE). Escapes, not
# Cyrillic/CJK literals (tests/test_no_cyrillic.py).
WATER_RE = r"(?:^|[^a-z\u0400-\u04ff])(?:(?:agua|water|eau|acqua|wasser)[sx]?(?![a-z])|\u0432\u043e\u0434)|\u6c34(?!\u66dc)"
_WATER = re.compile(WATER_RE)


def _mentions_water(s):
    # Accents off but non-ASCII kept (normalize() would drop Cyrillic and CJK).
    t = "".join(ch for ch in unicodedata.normalize("NFD", str(s or ""))
                if not unicodedata.combining(ch)).lower()
    return bool(_WATER.search(t))


def _tr(key, es, lang, **v):
    """The catalog text for `key` in `lang`, the Spanish `es` when no language
    is asked for (mails and callers that hold their own language). Lazy import:
    this module stays import-safe."""
    if not lang:
        for k, x in v.items():
            es = es.replace("{" + k + "}", str(x))
        return es
    from app.core import i18n
    return i18n.t_or(key, es, lang, **v)


def _es_uno(horas):
    try:
        return float(str(horas).strip().replace(",", ".")) == 1
    except ValueError:
        return False


def ayuno(e, lang=None):
    """{"hay", "texto", "nota"} — fasting is only announced when it IS a
    requirement. When it isn't needed, that fact already travels as a
    `no_hace_falta` item: announcing it again up top would say it twice. The
    `nota` (caveats like 'sólo el transesofágico pide ayuno') is kept in
    both cases, because it's the one thing that saves someone whose referral
    says exactly the rare variant."""
    ay = e.get("ayuno") or {}
    nota = str(ay.get("nota") or "").strip()
    if not ay.get("required"):
        return {"hay": False, "texto": "", "nota": nota}
    horas = ay.get("horas")
    if horas:
        uno = _es_uno(horas)
        texto = _tr("upload.ayuno.hours_one" if uno else "upload.ayuno.hours",
                    "Ayuno de {horas} hora." if uno else "Ayuno de {horas} horas.", lang, horas=horas)
    else:
        texto = _tr("upload.ayuno.fasting", "Se hace en ayunas.", lang)
    # Don't say "podés tomar agua" twice in a row: if `antes` or the fasting
    # note already explains it in more detail ("agua, hasta 2 horas antes"),
    # the detail wins (usability round 4 J53: an unconditional «Podés tomar
    # agua» above a 2-hour limit).
    if not _mentions_water(nota) and not any(_mentions_water(p) for p in antes(e)):
        if ay.get("agua_permitida") is True:
            texto += " " + _tr("upload.ayuno.water_ok", "Podés tomar agua.", lang)
        elif ay.get("agua_permitida") is False:
            texto += " " + _tr("upload.ayuno.water_not", "Tampoco tomes agua.", lang)
    return {"hay": True, "texto": texto, "nota": nota}


# Service modes that attend only with an order (catalog.SERVICE_MODES).
ORDER_MODES = ("solicitud_con_orden", "walkin_con_orden")


def _orden_line(e, requerida):
    orden = e.get("orden") if isinstance(e, dict) else None
    if not isinstance(orden, dict):
        return ""
    return str(orden.get("requerida" if requerida else "opcional") or "").strip()


def traer(e, orden_requerida=False):
    """«Qué llevar» with the guide's order line, which lives in its own field
    `orden` {opcional, requerida} — both are pack content, translated like
    every other field (pack_l10n). On a service that attends only with an
    order the required wording goes FIRST; anywhere else (no service known,
    a service without an order) the optional one goes last (round 5 J3,
    2026-11-27: «si te la dieron» on a service that turns you away without it)."""
    items = _field_list(e, "traer")
    linea = _orden_line(e, orden_requerida)
    if not linea:
        return items
    return [linea] + items if orden_requerida else items + [linea]


def para_modo(e, modo, servicio=None, lang=None, dni=True):
    """The entry as a service of mode `modo` shows it: `traer` already carries
    the right order line and `orden` is gone, so every surface downstream
    (secciones, cuerpo_html, the mails, WhatsApp) reads one plain list. An
    entry without `orden`, or anything that isn't an entry, comes back as is.

    With the service itself (`servicio`, its catalog row) the guide is read
    for THAT service (usability round 47, J3 + J4; `para_servicio`); an
    empty row (a service the catalog does not know) reads nothing. `dni`:
    whether «Qué llevar» gets the owner's DNI here — `para_lista` adds it once
    for a list of guides."""
    if not isinstance(e, dict):
        return e
    out = e
    if isinstance(e.get("orden"), dict):
        out = {k: v for k, v in e.items() if k != "orden"}
        out["traer"] = traer(e, modo in ORDER_MODES)
    return para_servicio(out, servicio, lang, dni=dni) if isinstance(servicio, dict) and servicio else out


def dni_texto(para=None, lang=None):
    """The DNI line of «Qué llevar»: «Tu DNI», or on a turno for another
    person, `para` their given name, «DNI de Benjamín y el tuyo» — the account
    holder comes too and brings their own (usability round 48, J5). One whole
    phrase, the name a variable."""
    if para:
        return _tr("upload.prep.bring_dni_for", "DNI de {nombre} y el tuyo", lang, nombre=para)
    return _tr("upload.prep.bring_dni", "Tu DNI", lang)


def para_lista(entradas, modo, servicio=None, lang=None, para=None):
    """`para_modo` over the guides of ONE appointment (a multi-study order):
    «Tu DNI» goes once, at the head of the first «Qué llevar», never under
    every study (code review of round 47, R6). `para`: the given name of the
    person the turno is for when that is not the account holder; then the
    line is `dni_texto(para)`, a guide's DNI-only line goes in any wording
    (it said nothing of whose) and a DNI line that says more stays under the
    named one (code review of round 48, R2). Twin of prep.mjs paraLista."""
    entradas = list(entradas or [])
    out = [para_modo(e, modo, servicio, lang, dni=False) for e in entradas]
    if not (isinstance(servicio, dict) and servicio):
        return out
    dni = dni_texto(para, lang)
    if para:
        # The guide's own DNI-only line goes, whatever its wording or language
        # («DNI», «Tu DNI.», «Your DNI (national ID card)», «DNI（身分証明書）»):
        # its words, glosses in brackets aside, are all words of the catalog's
        # «Tu DNI» (code review of round 48, R2). A line that says more stays.
        vocab = _dni_vocab(lang)
        for i, e in enumerate(out):
            if isinstance(e, dict) and "traer" in e:
                items = _field_list(e, "traer")
                quedan = [x for x in items if not _solo_dni(x, vocab)]
                if quedan != items:
                    out[i] = dict(e, traer=quedan)
        # whose DNI is said once, by the named line itself: a kept DNI line
        # («DNI del chico o partida de nacimiento») does not stand in for it
        clave = _pliegue(dni)
        if any(_pliegue(x) == clave for e in out if isinstance(e, dict) for x in _field_list(e, "traer")):
            return out
    elif any(_tiene_dni(_field_list(e, "traer"), dni) for e in out if isinstance(e, dict)):
        return out
    # The first guide that had a «Qué llevar» of its own, also when the
    # species filter emptied it (para_servicio's own rule for one guide).
    for i, e in enumerate(out):
        if isinstance(e, dict) and isinstance(entradas[i], dict) and _field_list(entradas[i], "traer"):
            out[i] = dict(e, traer=[dni] + _field_list(e, "traer"))
            break
    return out


# Every list section of a guide, `preparacion` being the old name of `antes`.
_LIST_KEYS = ("antes", "preparacion", "traer", "avisar", "no_hace_falta", "despues")
# The service's own words a guide line is checked against.
_SERVICE_TEXT = ("descripcion", "cartel", "nota", "horario_nota")
# The species a service is for: the catalog's `especie` values (the same
# closed set animal_booking reads and service.mjs especieDelServicio).
ESPECIES = ("perro", "gato")


def _pliegue(s):
    """`s` folded for comparing: compatibility forms unfolded (fullwidth
    brackets and digits), marks off, lowercase, one space — in every script,
    Cyrillic and CJK kept (normalize() drops them). The same fold as prep.mjs
    `pliegue` (code review of round 48, N2)."""
    t = "".join(ch for ch in unicodedata.normalize("NFKD", str(s or ""))
                if unicodedata.category(ch) != "Mn").lower()
    return " ".join(t.split())


def _palabras(s):
    """Words of `s` folded (`_pliegue`), letters and digits of any script. The
    same split as prep.mjs's `palabras`."""
    return [w for w in re.split(r"[\W_]+", _pliegue(s)) if w]


def _es_numero(w):
    return re.fullmatch(r"[0-9]+", w) is not None


def _tiempos_del_servicio(servicio):
    """[(words it leans on, number, w1, w2, sentence)] — every «<number>
    <word> <word>» the service's own text states («llegada 30 minutos
    antes»), read clause by clause (code review of round 48, R1): the words
    of its own clause (split on «,» and «;»), and across a colon those of the
    heading right before it when that heading states no number of its own
    («Atención por orden de llegada: vení 30 minutos antes»). «Ayuno de 8
    horas; podés tomar agua hasta 2 horas antes» gives the 2 the words of
    the water clause only. `sentence` tells which sentence it came from."""
    out = []
    for k in _SERVICE_TEXT:
        for n_or, oracion in enumerate(re.split(r"[.!?]+(?:\s|$)", str(servicio.get(k) or ""))):
            for clausula in re.split(r"[,;]", oracion):
                previa = []
                for trozo in clausula.split(":"):
                    ws = _palabras(trozo)
                    todo = previa + ws
                    for i in range(len(previa), len(todo) - 2):
                        if i >= 1 and _es_numero(todo[i]) and not _es_numero(todo[i - 1]) \
                                and not _es_numero(todo[i + 1]):
                            out.append((tuple(todo), todo[i], todo[i + 1], todo[i + 2], (k, n_or)))
                    previa = [] if any(_es_numero(w) for w in ws) else ws
    return out


def _misma_raiz(a, b):
    """«Llegá» and «llegada»: the same first four letters (and no digit)."""
    return len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4] and not _es_numero(a)


def _con_tiempo_del_servicio(linea, tiempos):
    """`linea` with the service's number when it is the clause the service's
    own text states with another number: «Llegá 10 minutos antes.» under
    «… de llegada 30 minutos antes» reads «Llegá 30 minutos antes.» — on
    every surface, the mail and WhatsApp too, which never print the
    service's text (code review of round 47, R1). The same clause only (R5):
    one clause, one word before the number whose root starts a word of the
    clause the service's number is in (`_tiempos_del_servicio`), whatever
    verb says the number («Atención por orden de llegada: vení 30 minutos
    antes», usability round 48, J2), then the same two words — «Turnos cada
    20 minutos de lunes» is not «Llegá 15 minutos de anticipación», «Podés
    tomar agua 2 horas antes» is not «Ayuná 8 horas antes.». When a sentence
    that states the clause gives that same pair of words another number too
    («30 minutos antes, o 10 minutos antes si ya tenés número»), or the
    guide's own one, the line stays as written."""
    texto = str(linea or "")
    if not tiempos or re.search(r"[,;:]", texto.strip().rstrip(".")):
        return linea
    ws = _palabras(texto)
    if len(ws) < 4 or not _es_numero(ws[1]):
        return linea
    par = (ws[2], ws[3])
    oraciones = {o for (ctx, n, a, b, o) in tiempos
                 if (a, b) == par and any(_misma_raiz(ws[0], w) for w in ctx)}
    nums = {n for (ctx, n, a, b, o) in tiempos if (a, b) == par and o in oraciones}
    if len(nums) != 1 or ws[1] in nums:
        return linea
    return re.sub(rf"(?<![0-9]){ws[1]}(?![0-9])", nums.pop(), texto, count=1)


def _raiz(w):
    w = w[:-1] if w.endswith("s") else w
    return w[:-1] if w[-1:] in ("a", "o") else w


def _de_otra_especie(linea, otras):
    """True when the first clause of `linea` names one of `otras` (stems of
    the other species of ESPECIES): «Al gato, contenido: …» on the dog's
    service; «Esterilización: …» or «El día del turno» name none."""
    primera = re.split(r"[,;:.]", str(linea or ""), maxsplit=1)[0]
    return any(_raiz(w) in otras for w in _palabras(primera))


def _tiene_dni(items, dni):
    clave = _pliegue(dni)
    return any("dni" in _palabras(x) or _pliegue(x) == clave for x in items)


def _sin_glosa(s):
    """`s` folded, without what it says in brackets («DNI (national ID card)»
    → «dni»; the fullwidth ones unfold to plain brackets first)."""
    return re.sub(r"\([^()]*\)", " ", _pliegue(s))


def _dni_vocab(lang):
    """The words a DNI-only line of «Qué llevar» is made of: «DNI» and the
    catalog's own «Tu DNI» in `lang` and in Spanish (the guide may not be
    translated yet), brackets and all."""
    vocab = {"dni"}
    for x in ("Tu DNI", _tr("upload.prep.bring_dni", "Tu DNI", lang)):
        vocab.update(_palabras(x))
    return vocab


def _solo_dni(linea, vocab):
    """True when `linea`, glosses in brackets aside, says nothing but the DNI
    (every word of it is in `vocab`)."""
    ws = _palabras(_sin_glosa(linea))
    return bool(ws) and set(ws) <= vocab


def para_servicio(e, servicio, lang=None, dni=True):
    """The guide as ONE service shows it (usability round 47 and its review):
    - J3: the one-clause arrival line the service's own text states with
      another number says the service's number («Llegá 10 minutos antes»
      under «… llegada 30 minutos antes» → «Llegá 30 minutos antes»);
    - J4: on a service for one species (`especie`, one of ESPECIES), a line
      whose first clause names another species goes (a guide shared by
      «Castración de perro» and «… de gato»), and, with `dni`, a «Qué
      llevar» with no DNI line starts with the owner's «Tu DNI».
    Reading the result again changes nothing."""
    if not isinstance(e, dict) or not isinstance(servicio, dict):
        return e
    tiempos = _tiempos_del_servicio(servicio)
    otras = set()
    especie = str(servicio.get("especie") or "").strip().lower()
    if e.get("animales") and especie in ESPECIES:
        otras = {_raiz(x) for x in ESPECIES if x != especie}
    out = dict(e)
    for k in _LIST_KEYS:
        if k not in e:
            continue
        items = _field_list(e, k)
        quedan = [_con_tiempo_del_servicio(x, tiempos) for x in items if not (otras and _de_otra_especie(x, otras))]
        if quedan != items:
            out[k] = quedan
    if dni and _field_list(e, "traer"):
        dni = _tr("upload.prep.bring_dni", "Tu DNI", lang)
        if not _tiene_dni(_field_list(out, "traer"), dni):
            out["traer"] = [dni] + _field_list(out, "traer")
    return out


def secciones(e, lang=None):
    """[{clave, titulo, items, tono}] — only the ones that have something.
    `tono` is for whoever draws it: 'no' are things NOT to do and 'aviso'
    are conditions the person has to mention."""
    if not isinstance(e, dict):
        return []
    out = []
    for clave, titulo, tono in SECCIONES:
        items = antes(e) if clave == "antes" else traer(e) if clave == "traer" else _field_list(e, clave)
        if items:
            out.append({"clave": clave, "titulo": _tr("upload.prep.section." + clave, titulo, lang), "items": items, "tono": tono})
    return out


def vacia(e):
    """True if there's truly nothing to tell the person."""
    if not isinstance(e, dict):
        return True
    ay = ayuno(e)
    return not (secciones(e) or ay["hay"] or ay["nota"] or resumen(e))


def _esc(s):
    return _html.escape("" if s is None else str(s), quote=True)


def cuerpo_html(e, tras_ayuno="", lang=None):
    """How a preparation is DRAWN, the one markup every web surface that
    shows the whole preparation uses (the service page, its /preparation
    page and the wizard's «Cómo prepararte» card): the summary, the fasting,
    then each section as a bold heading over its list — a single item is a
    sentence, not a one-bullet list. The `prep-*` classes are styled once, in
    the page CSS. Twin: `prep.mjs`'s `cuerpoHtml` (same string, pinned by
    tests/prep-modelo.test.mjs) — the product owner 26.10: on «Solicitud enviada» the
    headings «Antes de venir», «Qué llevar» did not even look bold.

    `tras_ayuno` is markup the caller puts right under the fasting hours
    (the «seguí tu orden» line, usability round 9 J122), only when there are
    any."""
    if not e:
        return ""
    partes = []
    res = resumen(e)
    if res:
        partes.append(f'<p class="prep-resumen">{_esc(res)}</p>')
    ay = ayuno(e, lang)
    if ay["hay"]:
        partes.append(f'<div class="prep-key">{_esc(ay["texto"])}</div>')
        if tras_ayuno:
            partes.append(tras_ayuno)
    if ay["nota"]:
        partes.append(f'<p class="prep-nota">{_esc(ay["nota"])}</p>')
    secs = []
    for sec in secciones(e, lang):
        if len(sec["items"]) == 1:
            items = (f'<p class="prep-single prep-single--{sec["tono"]}">'
                     f'{_esc(sec["items"][0])}</p>')
        else:
            lis = "".join(f"<li>{_esc(i)}</li>" for i in sec["items"])
            items = f'<ul class="prep-list">{lis}</ul>'
        secs.append(f'<section class="prep-sec prep-sec--{sec["tono"]}">'
                    f'<h3 class="prep-sec-h">{_esc(sec["titulo"])}</h3>'
                    f'{items}</section>')
    if secs:
        partes.append('<div class="prep-cols">' + "".join(secs) + "</div>")
    return "".join(partes)


# Tier 2 batch D dependency-direction fix (see notifications/send.py's own
# comment): notifications/ is a domain package and must never statically
# import a module, even one as "import-safe, no dependencies" as this one
# (module docstring above) — so this module registers ITSELF there instead,
# the allowed direction (a module importing a domain package). Runs once,
# at import time (preparation.py imports this unconditionally at boot).
import sys
from app.notifications import send as _notifications_send
_notifications_send.register_turnos(prep_model=sys.modules[__name__])
