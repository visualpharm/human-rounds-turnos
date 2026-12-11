"""When a period the patient asks is not open for booking yet (usability round 38, J6).

«No hay horarios libres la semana siguiente a la que viene» was said of a week
the patient window did not reach yet, while the calendar of the same service
said «Los turnos del lunes 14 de diciembre se habilitan el martes 8 de
diciembre, 08:00». The chat's line about an empty period now asks the agenda
the same question (`site_slot_lines.period_opening`) and says that sentence
instead of «nothing free».

It also lays out the code's line over the slot cards against the model's own
lines (`over_the_cards`, usability round 42, F4): the answer to the day asked
first, the sentence announcing the cards right over them."""
import re

from app.core import i18n

_PERIODS = ("today", "tomorrow", "this_week", "next_week", "week_after_next")


def opens_later(sid, clave, lang=None):
    """The calendar's sentence for the first day of the period `clave` that
    service `sid` works and the window does not reach yet, in `lang`; ''
    when the period is open (then it really has nothing free)."""
    if clave not in _PERIODS or not sid:
        return ""
    from app.modules.chat import chat_facts, chat_tools
    from app.patient_web import site_catalog, site_slot_lines
    token = None
    try:
        s = site_catalog._service_by_id(str(sid))
        if not s:
            return ""
        if lang:
            _, token = i18n.bind_lang(lang)
        desde, hasta = chat_facts._period_days(clave, chat_tools._hoy_local())
        return site_slot_lines.period_opening(s, desde, hasta) or ""
    except Exception:  # noqa: BLE001 — the sentence is extra; «nothing free» stays
        return ""
    finally:
        if token is not None:
            i18n.unbind(token)


def service_opens(s, lang=None):
    """The calendar's sentence for a service with no free slot whose agenda
    opens later — «Los turnos del viernes 11 de diciembre se habilitan el
    jueves 10 de diciembre, 08:00.» (`site_slot_lines._opens_text`, the same
    opening `_next_opening` gives the page's «Se habilitan desde …») — in
    `lang`; '' when nothing opens on a known date. The chat offered to file a
    request for such a service and filed nothing (usability round 44, E)."""
    from app.patient_web import site_availability, site_slot_lines
    token = None
    try:
        if lang:
            _, token = i18n.bind_lang(lang)
        ap = site_availability._next_opening(s, None, None, with_day=True)
        if not ap or ap.get("estado") != "fecha" or not ap.get("para"):
            return ""
        return site_slot_lines._opens_text(ap["para"], ap["dia"], ap.get("hora") or None)
    except Exception:  # noqa: BLE001 — the sentence is extra
        return ""
    finally:
        if token is not None:
            i18n.unbind(token)


def opens_reply(s, sid, lang=None):
    """The chat's whole answer for a service whose agenda opens later, or
    None: the service and its centre, the calendar's sentence
    (`service_opens`) and, last, the page's own next step — «Contanos tu
    caso», `/service/<id>/book?slots=1`, the link of the page's «No hay turnos
    disponibles · Se habilitan desde …» band. The bare sentence named no
    service, no centre and no way forward (usability round 45, J3). `texto`
    is the reply, `abre` the bare sentence, `servicio`/`servicio_href` the
    label and page the reply names, `accion` the next step."""
    abre = service_opens(s, lang)
    if not abre:
        return None
    from app.modules.chat import chat_tools
    lang = lang or i18n.active()
    nombre = chat_tools._servicio_reservado(s, sid, lang)["servicio"]
    etiqueta = " — ".join(p for p in (nombre, chat_tools._centros_nombre(lang).get(s.get("centro"))) if p)
    caso = i18n.t_or("service.noslots.case_label", "Contanos tu caso", lang)
    texto = i18n.t_or("assistant.opens_later_reply",
                      "{service}: todavía no hay turnos libres. {opens}\nSi no podés esperar hasta entonces: {case}.",
                      lang, service=etiqueta, opens=abre, case=caso)
    return {"texto": texto, "abre": abre, "servicio": etiqueta, "servicio_href": f"/service/{sid}",
            "accion": {"texto": caso, "url": f"/service/{sid}/book?slots=1"}}


def with_the_next_step(texto, tools, turnos=None, ultima=""):
    """(texto, paso): the turn's answer carrying the opening reply of its
    last tool result that has one (`habilita_paso`, from `opens_reply`), and
    that reply — or (texto, None). The model was told to say the sentence
    and said it bare, or said something of its own; either way the reply
    stands in the answer once (usability round 45, J3). Complete is the
    calendar's sentence AND the step on the last line; anything less — a
    lone «Contanos tu caso» too (review of round 45, R5) — loses the bare
    sentence and the step's own line and gets the whole reply at the end,
    the model's other lines above it (R6). `ultima`, the pending proposal's
    question, stays the last line, so the next «sí» answers it (round 32,
    finding 6; review of round 45, R7). A turn with slot cards or a filed
    request has its own way forward."""
    from app.core import text_fold
    paso = None
    for name, result in tools or []:
        if not isinstance(result, dict):
            continue
        if name == "request_appointment" and result.get("ok"):
            return texto, None
        if name in ("available_appointments", "request_appointment") and isinstance(result.get("habilita_paso"), dict):
            paso = result["habilita_paso"]
    if not paso or turnos:
        return texto, None
    texto = str(texto or "").strip()
    ultima = str(ultima or "").strip()
    if ultima and ultima in texto:
        texto = texto.replace(ultima, "").strip()
    else:
        ultima = ""
    paso_norm = text_fold.ascii_words(paso["accion"]["texto"])
    lineas = texto.split("\n")
    completa = bool(paso["abre"]) and paso["abre"] in texto and bool(lineas) and \
        paso_norm in text_fold.ascii_words(lineas[-1])
    if not completa:
        if paso["abre"]:
            texto = texto.replace(paso["abre"], "")
        resto = [ln.rstrip() for ln in texto.split("\n")
                 if paso_norm not in text_fold.ascii_words(ln)]
        resto = [ln for ln in resto if re.search(r"\w", ln) or not ln.strip()]
        texto = re.sub(r"\n{3,}", "\n\n", "\n".join(resto)).strip()
        texto = "\n\n".join(p for p in (texto, paso["texto"]) if p)
    return "\n\n".join(p for p in (texto, ultima) if p), paso


def over_the_cards(linea, encima, debajo, dia_pedido=False):
    """The code's line over the slot cards, with the model's own lines around
    it. The model's lines (`encima`: a greeting, what the service is) go
    above the sentence that announces the cards, so the cards stay right
    under it (usability round 35, F11). When the line answers a day the
    patient asked (`dia_pedido`), the code's own fact before that sentence —
    «Jueves: Nutrición no tiene horarios libres.» — goes above the model's
    lines, for it is the answer: «Si te sirve, puedo buscar Nutrición en
    otro centro.» printed first (usability round 42, F4). An empty period
    keeps the greeting first. `debajo` (a closing question) stays after the
    line."""
    from app.modules.chat import chat_facts
    arriba = "\n".join(encima).strip()
    abajo = "\n".join(debajo).strip()
    frases = chat_facts.sentences(str(linea or "").strip())
    if not arriba or not dia_pedido or len(frases) < 2:
        return "\n\n".join(p for p in (arriba, linea, abajo) if p)
    hecho = cjk_joined(" ".join(frases[:-1]))
    return "\n\n".join(p for p in (hecho, arriba, frases[-1], abajo) if p)


_RE_CJK_GAP = re.compile(r"(?<=[。！？]) +(?=\S)")


def cjk_joined(texto):
    """`texto` with no space after a Japanese or Chinese full stop. The
    sentence splitter cuts there with no space (`chat_facts.sentences`,
    review of round 42, finding 5), and the code that drops a sentence joins
    the rest with one; those languages write none."""
    return _RE_CJK_GAP.sub("", str(texto or ""))


def period_lead(sid, clave, lang=None):
    """«Los turnos del … se habilitan …. Estos son los más cercanos:» or ''."""
    abre = opens_later(sid, clave, lang)
    if not abre:
        return ""
    return i18n.t_or("assistant.period_opens_later", "{opens} Estos son los más cercanos:", lang, opens=abre)
