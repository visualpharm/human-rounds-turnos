"""chat_tools.py — registro COMPARTIDO de herramientas del asistente de Sana
Turnos: buscar servicios, ver turnos disponibles, pedir/cancelar un turno,
"mis solicitudes", reconocer la identidad de la cuenta (whoami), leer los
"resultados de laboratorio" propios (my_lab_results) y leer una orden médica
(analyze_order). Dos consumidores comparten este único
registro en vez de triplicar la lógica:

  mcp_api.py     — el conector MCP (protocolo JSON-RPC, auth por Bearer)
  chat_agent.py — el motor de chat multi-turno (tool-calling de OpenRouter,
                  usado por el widget del sitio y por WhatsApp)

Cada tool es una función `fn(usuario, args, context) -> dict` — `usuario` YA
resuelto por el canal (Bearer / sesión web / teléfono matcheado — nunca sale
del body). Booking and cancellation call the canonical transport-free
operations directly; no request facade crosses into the booking module.
`TOOLS` es la lista de specs {name,title,description,
inputSchema} en JSON-Schema; cada consumidor la traduce a su wire format
(mcp_api la sirve tal cual en tools/list; chat_agent la envuelve en
{"type":"function","function":{...}} para el body de OpenRouter).

`analyze_order` corre su propio enfriamiento escalonado por identidad
(ai_cooldown.py, pedido por el responsable del producto 2026-07-23: "protect image analysis
with an escalating per-identity cooldown, on top of the existing coarse
limits") ANTES de gastar el análisis — `analizar_orden_para` es la función
que centraliza esa puerta, y la reusa también whatsapp_chat.py para las
fotos de orden que llegan por WhatsApp.
"""

import contextlib
import functools
import json
import re
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urlparse
from urllib.parse import urlencode
from time import time as clock_time

from app.ai import ai_cooldown
from app.core import clock as core_clock

# How long a booking proposal, and a slots answer «otros» leaves out, stays live.
PROPOSAL_TTL_S = 600
from app.core import search_exclusions
from app.core import text_fold
from app.modules.chat import chat_slot_state
from app.modules.chat import chat_store
from app.core import ids as _ids
from app.cuentas import claim_gate

_MODO_HUMANO = {
    "solicitud": "turno programado (se pide por acá; el hospital lo confirma)",
    "solicitud_con_orden": "turno programado que requiere ORDEN MÉDICA (se puede pedir por acá si ya se analizó la orden con analyze_order; si no, se sube en la web)",
    "walkin": "sin turno: por orden de llegada, en el horario de atención",
    "walkin_con_orden": "sin turno: por orden de llegada, llevando la orden médica",
}


def _como_se_atiende(s):
    """How the assistant describes a service's access. A service whose
    appointment is handed out at an admission desk is not «come in today»:
    the assistant says where the appointment is given, and never offers one."""
    from app.patient_web import site_catalog
    c = site_catalog.admission_center(s)
    if c:
        # Read by the model and, in the order reply, pasted into a line the
        # patient sees: a plain sentence, no instruction to the model.
        orden = ", con la orden médica" if site_catalog.requires_referral(s.get("modo")) else ""
        return (f"con turno para otro día, que se pide en persona en la admisión de "
                f"{c['name']}{orden}; no se saca por acá")
    # A booked service with `auto_confirmar` confirms the chosen time at once
    # (booking_create._step_auto_confirmation): not «the hospital confirms it»
    # (usability round 6 J86). Same-day walk-in openings keep the walk-in wording.
    if s.get("auto_confirmar") and s.get("modo") == "solicitud":
        return "turno programado (se saca por acá eligiendo un horario y queda confirmado en el momento)"
    if s.get("auto_confirmar") and s.get("modo") == "solicitud_con_orden":
        return ("turno programado que requiere ORDEN MÉDICA (se puede pedir por acá si ya se analizó la orden "
                "con analyze_order; si no, se sube en la web); el horario elegido queda confirmado en el momento")
    return _MODO_HUMANO.get(s.get("modo"), s.get("modo"))


def _con_turno_de_admision(s):
    from app.patient_web import site_catalog
    return bool(site_catalog.admission_center(s))


def _nota_sin_reserva(s):
    """Why `get_slots`/`book` have nothing to offer for a service that takes
    no booking here."""
    cierre = _cierre_de(s)
    if cierre:
        return ("este servicio no atiende por ahora: " + cierre["titulo"] + ". "
                + cierre["texto"])
    if _con_turno_de_admision(s):
        return "este servicio no reserva turnos por acá: " + _como_se_atiende(s)
    return "este servicio no reserva turnos: se atiende por orden de llegada en el horario de atención"


_OPENAI_FILE_HOST_SUFFIX = ".oaiusercontent.com"
_FILE_DOWNLOAD_TIMEOUT = 20


@dataclass(frozen=True)
class ToolInvocation:
    """Domain-only execution metadata shared by tool consumers."""

    mcp_ai_guarded: bool = False
    client_ip: str | None = None
    channel: str | None = None
    conversation_key: str | None = None
    # Only the trusted transport sets this after a deterministic patient reply.
    confirmed_booking: dict | None = None
    # The conversation's language (chat_agent's turn language); None = the request's.
    language: str | None = None


def _openai_file_schema():
    """Shape required by ChatGPT's `_meta["openai/fileParams"]` contract.

    MCP itself keeps tool arguments as JSON. ChatGPT resolves an image attached
    to the conversation into this short-lived file reference, which lets this
    server receive real scans without forcing the model to copy megabytes of
    base64 into a tool call.
    """
    return {
        "type": "object",
        "properties": {
            "download_url": {"type": "string"},
            "file_id": {"type": "string"},
            "mime_type": {"type": "string"},
            "file_name": {"type": "string"},
        },
        "required": ["download_url", "file_id"],
        "additionalProperties": False,
    }


def _iso(v):
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


# ---- idioma del catálogo ---------------------------------------------------
#
# Las tools leían catalog.services()/catalog.doctors() en crudo — texto del
# pack, nunca pasado por pack_l10n.localize() como sí hace patient_web/site_*.py
# desde 2026-08-04. Resultado: un visitante en inglés (idioma resuelto por
# i18n.active(), la MISMA cookie/nav switcher que ve el navegador) mandaba
# una consulta en inglés contra un catálogo que seguía en español — ni
# "gynecologist" aparecía en la ficha de Ginecología, ni el modelo podía
# devolver un nombre en inglés aunque la traducción ya estuviera en caché.
#
# `_es_activo()` es el atajo que mantiene el camino en español byte a byte
# igual: cuando el idioma activo coincide con el del pack (instalación de un
# solo idioma, o nadie tocó el selector) estas funciones son no-ops y todo
# el resto de este archivo corre exactamente como antes de este cambio.

def _idioma_activo():
    try:
        from app.core import i18n
        return i18n.active()
    except Exception:  # noqa: BLE001
        return None


def _es_activo(lang=None):
    try:
        from app.core import translate
        lang = lang if lang is not None else _idioma_activo()
        return translate._primary(lang) == translate._primary(translate.pack_language())
    except Exception:  # noqa: BLE001 — sin poder resolverlo, no tocar nada
        return True


def _nombres_localizados(servicios, lang=None):
    """id -> nombre en el idioma activo. `translate.cached_text()` semantics
    heredadas de pack_l10n.localize(): nunca llama al modelo durante una
    conversación en curso, y una entrada sin traducir en caché degrada al
    nombre del pack (nunca vacío). {} en español — nada que traducir."""
    if _es_activo(lang):
        return {}
    try:
        from app.core import pack_l10n
        localizados = pack_l10n.localize("servicios", servicios, lang)
        return {s.get("id"): loc.get("nombre") for s, loc in zip(servicios, localizados)}
    except Exception:  # noqa: BLE001
        return {}


def nombre_servicio(s, lang=None):
    """THE name of a service on every chat surface — the proposal, its
    confirmation label, the receipt, the cards and the own rows: the one in
    the conversation's language, else the pack's (usability round 32, J7:
    «Dentistry general» in the proposal, «General dentistry» in the receipt)."""
    s = s or {}
    return ((_nombres_localizados([s], lang) or {}).get(s.get("id"))
            or s.get("nombre") or s.get("id") or "")


def _especialidades_localizadas(medicos, lang=None):
    """Igual que `_nombres_localizados` pero para `especialidad` de medicos.py
    — el único campo de un profesional que es contenido (su nombre de persona
    nunca se traduce, pack_l10n.FIELDS lo excluye a propósito)."""
    if _es_activo(lang):
        return {}
    try:
        from app.core import pack_l10n
        localizados = pack_l10n.localize("medicos", medicos, lang)
        return {str(m.get("id") or ""): loc.get("especialidad")
                for m, loc in zip(medicos, localizados)}
    except Exception:  # noqa: BLE001
        return {}


def _stems_compatibles(query_stems, hay_stems):
    """True cuando CADA stem de la consulta tiene un correlato compatible en
    el stemming del contenido — igual o uno prefijo del otro desde 4
    caracteres. La misma tolerancia que ya usaba el bonus de ranking por
    nombre, generalizada acá al gate completo de búsqueda en un idioma no
    canónico (donde el contains literal de siempre ya no alcanza: "gynecologist"
    nunca es substring de "Gynecology"). The prefix needs four characters on
    BOTH sides: «de» in «Castración de gato» was a prefix of «dermatologia», so
    a conversation in English or German searching the pack's own «Dermatología»
    got all 47 services in alphabetical order (usability round 33, J10)."""
    return all(
        any(h == p or (min(len(p), len(h)) >= 4 and (h.startswith(p) or p.startswith(h)))
            for h in hay_stems)
        for p in query_stems
    )


# ---- catálogo -----------------------------------------------------------------

def _centros_nombre(lang=None):
    """slug -> nombre de centro. Localized off the pack's own language via
    pack_l10n (centros.name/nombre is translatable content since 2026-09-11):
    before, the demo pack's English centre names went straight into ru/pt
    tool output and prose (residual leak 2). Same cache-only contract as
    `_nombres_localizados` — a centre without a cached translation degrades
    to the pack's own spelling, never empty."""
    try:
        from app.patient_web import catalog
        if _es_activo(lang):
            return {c.get("slug"): c.get("name") for c in catalog.centers()}
        from app.core import pack_l10n
        filas = pack_l10n.localize("centros", catalog.centers(), lang)
        return {f.get("slug"): f.get("name") for f in filas}
    except Exception:  # noqa: BLE001
        return {}


def _slots_de(s):
    """Los turnos elegibles del servicio, aplanados [{dia,hora},...] — la MISMA
    fuente que la grilla del wizard (site_availability._appointments_for_service),
    con toda su ventana de reserva, como el calendario «Otras fechas» del
    wizard (`whole_window`): con el corte de los primeros seis días, «el jueves
    de la semana que viene» o «la semana siguiente» no tenían ningún horario
    aunque la reserva los aceptaba (ronda 34 de usabilidad, J5/J7). Las
    tarjetas siguen siendo pocas (`_turnos_humanos`)."""
    try:
        from app.modules.turnos import booking_horizon
        from app.patient_web import site_availability
        with site_availability.whole_window():
            data = site_availability._appointments_for_service(s) or {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for m in data.get("medicos") or []:
        for t in m.get("turnos") or []:
            if t.get("dia") and t.get("hora") and not booking_horizon.elapsed(t["dia"], t["hora"]):
                out.append({"dia": t["dia"], "hora": t["hora"]})
    out.sort(key=lambda t: (t["dia"], t["hora"]))
    return out


def _turnos_humanos(slots, todo_el_periodo=False):
    """Offer useful choices instead of consecutive machine-generated slots.

    The first two available dates get two well-separated options, preferring
    clock times that were not already shown for the previous date.  Repeating
    the same 08:00 / 11:40 pair on both days looks machine-generated and gives
    the patient less useful choice even when the diary contains alternatives.
    The complete availability remains authoritative in _slots_de() for booking.

    `todo_el_periodo`: the slots are those of a period the patient named
    («la semana que viene»), and EVERY day of it with free times gets its
    options, the weekend included — two days of a named week dropped its
    Saturday with five free times (usability round 36, J3).
    """
    por_dia = {}
    for slot in slots:
        dia = slot.get("dia")
        if dia:
            por_dia.setdefault(dia, []).append(slot)
    elegidos = []
    horas_usadas = set()
    for dia in sorted(por_dia)[:None if todo_el_periodo else 2]:
        day = sorted(por_dia[dia], key=lambda item: item.get("hora") or "")
        if len(day) == 1:
            picks = day
        else:
            disponibles = [item for item in day
                           if item.get("hora") not in horas_usadas]
            # Prefer a distinct early and late time on the second date.  If the
            # diary has no alternatives, fall back to the real endpoints rather
            # than inventing or hiding availability.
            base = disponibles if len(disponibles) >= 2 else day
            picks = [base[0], base[-1]]
        for item in picks:
            row = dict(item)
            try:
                from app.patient_web import site_schedule
                row["fecha_etiqueta"] = site_schedule._friendly_date(
                    row.get("dia"))
                row["etiqueta"] = site_schedule._friendly_date(
                    row.get("dia"), row.get("hora"))
            except Exception:  # noqa: BLE001 - ISO fields still remain usable
                pass
            elegidos.append(row)
            horas_usadas.add(row.get("hora"))
    return elegidos


def _tramos_texto(tramos):
    return " y ".join(f"{a} a {b}" for a, b in tramos)


def _lectura_de_agenda(s):
    """`(ventanas, fuentes)` of the service (`site_page_service.agenda_reading`),
    read ONCE per tool row and handed to every reader below: the published
    hours, the slots' own days and the dated openings each used to walk the
    whole doctors' catalogue on their own, per search result. `(None, None)`
    when they cannot be read."""
    try:
        from app.patient_web import site_page_service
        return site_page_service.agenda_reading(s)
    except Exception:  # noqa: BLE001 — the hours are extra; the slot is the fact
        return None, None


def _agenda_de(s):
    """The agendas the service books from; None when they cannot be read: the
    readers then answer empty."""
    return _lectura_de_agenda(s)[1]


def _una_lectura_de_avisos(fn):
    """A tool call reads the notices file once, however many rows it builds
    (`site_catalog.notices_once`, bound at call time: this module is imported
    before the patient site)."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        from app.patient_web import site_catalog
        return site_catalog.notices_once(fn)(*args, **kwargs)
    return wrapper


def _en_el_idioma_de_la_conversacion(fn):
    """A catalog tool reads and writes in the CONVERSATION's language
    (`ToolInvocation.language`), never the page's: every name, centre, day
    label and hour line of its result is written there by the one writer
    (`nombre_servicio` / `_nombres_localizados`). The page in Spanish under an
    English or German chat printed «Cardiología» on the cards and «Pediatría —
    Maternity Center» over the hours (usability round 33, J10). Without a
    language (a call from outside the chat) the request's stays bound."""
    @functools.wraps(fn)
    def wrapper(usuario, args, invocation=None, *rest, **kwargs):
        lang = getattr(invocation, "language", None)
        if not lang:
            return fn(usuario, args, invocation, *rest, **kwargs)
        from app.core import i18n
        _lang, token = i18n.bind_lang(lang)
        try:
            return fn(usuario, args, invocation, *rest, **kwargs)
        finally:
            i18n.unbind(token)
    return wrapper


def _horas_del_dia(s, dia, fuentes=None):
    """The hours the service books on one date (`service_day_hours`), `{}`-like
    empty when the schedule cannot be read: the slot stays offered without them."""
    try:
        from app.patient_web import site_page_service
        return site_page_service.service_day_hours(s, dia, fuentes=fuentes)
    except Exception:  # noqa: BLE001 — the hours are extra; the slot is the fact
        return {"tramos": [], "extra": []}


def _con_horas_del_dia(s, turnos, fuentes=None):
    """Each offered slot gets `horario_del_dia`, the hours of ITS date, and
    `fecha_extra` when its hour falls outside what the service usually books
    that weekday: the assistant read «los martes desde las 13» over a Tuesday
    08:00 it was offering (usability round 25, J1)."""
    por_dia = {}
    for turno in turnos:
        dia = turno.get("dia")
        if dia not in por_dia:
            por_dia[dia] = _horas_del_dia(s, dia, fuentes)
        horas = por_dia[dia]
        if horas["tramos"]:
            turno["horario_del_dia"] = _tramos_texto(horas["tramos"])
        hora = turno.get("hora") or ""
        if any(a <= hora < b for a, b in horas["extra"]):
            turno["fecha_extra"] = True
    return turnos


def _fechas_extra(s, fuentes=None, lang=None):
    """`[{fecha, etiqueta, horario}]`: the dated openings the service page lists
    under its weekly hours (`_service_extra_dates`). `etiqueta` is a date the
    assistant copies into its reply: in the conversation's language (`lang`),
    not the page's."""
    from app.core import i18n
    token = None
    try:
        from app.patient_web import site_page_service, site_schedule
        if lang:
            _, token = i18n.bind_lang(lang)
        por_fecha = {}
        for f in site_page_service._service_extra_dates(s, fuentes=fuentes):
            por_fecha.setdefault(f["fecha"], []).append((f["desde"], f["hasta"]))
        return [{"fecha": fecha, "etiqueta": site_schedule._friendly_date(fecha),
                 "horario": _tramos_texto(tramos)} for fecha, tramos in sorted(por_fecha.items())]
    except Exception:  # noqa: BLE001 — same: extra data
        return []
    finally:
        if token is not None:
            i18n.unbind(token)


def _horario_de_turnos(s, fuentes=None):
    """The weekly hours of the appointments as the service page words them, ''
    when the agenda says nothing."""
    try:
        from app.patient_web import site_page_service
        return site_page_service._horario_de_agenda(s, fuentes=fuentes) or ""
    except Exception:  # noqa: BLE001
        return ""


def _con_agenda(info, s, turnos, lang=None, fuentes=None):
    """A result that OFFERS slots gets the hours behind them: each slot's own
    day, the weekly hours the booking keeps and the dated openings outside
    them (usability round 25, J1). One read of the service's agendas for the
    three (`fuentes` when the row already read them); a result with no slot to
    offer carries none of it."""
    if not turnos:
        return turnos
    if fuentes is None:
        fuentes = _agenda_de(s)
    if fuentes is None:
        return turnos
    _con_horas_del_dia(s, turnos, fuentes)
    semanal = _horario_de_turnos(s, fuentes)
    if semanal:
        info["horario_de_turnos"] = semanal
    fechas = _fechas_extra(s, fuentes, lang)
    if fechas:
        info["fechas_extra"] = fechas
    return turnos


def _base_url():
    from app.core import site_identity
    return site_identity.base_url()


def _estado_sin_turno(horario, lang=None, edad=None, s=None):
    """What the walk-in sign says now, in the listing's own words
    (site_listing_render.walkin_state): `ahora` «Atiende ahora hasta las 13:00»
    / «Mañana de 8 a 13» with `cerrado_ahora`, and `feriado_hoy` (its name) on a site holiday —
    the raw `horario` alone read as «come in today» on a holiday. `lang`: the
    conversation's language when the caller knows it (the sentence lands in
    a reply written in it), else the active one. `edad`: the age of the
    person the search is for (`_age_of_the_search`): a child's reads the
    sign's children's group alone (usability round 37, P2). `s`: the
    service, read as its page and its search row read it
    (`site_availability.walkin_reading`: its closures, its doctors' leave);
    the bare sign skipped them and named a closed Monday (round 38, J4)."""
    from app.core import i18n
    from app.modules.turnos import site_holidays
    from app.patient_web import site_availability, site_base, site_listing_render
    out = {}
    token = None
    try:
        if lang:
            _, token = i18n.bind_lang(lang)
        w = (site_availability.walkin_reading(s, edad=edad)
             if (s or {}).get("modo") in ("walkin", "walkin_con_orden")
             else site_listing_render.walkin_state(horario, edad=edad))
        if w:
            out["ahora"] = w["texto"]
            # the closed phrase is only the next window («Mañana de 8 a 13»):
            # say it is closed now, the words no longer do
            if not w.get("open"):
                out["cerrado_ahora"] = True
    except Exception:  # noqa: BLE001 — the reading is extra; the sign's text stays
        pass
    finally:
        if token is not None:
            i18n.unbind(token)
    try:
        feriado = site_holidays.name_for(site_base._today_art().isoformat())
        if feriado:
            out["feriado_hoy"] = feriado
    except Exception:  # noqa: BLE001 — same: the holiday's name is extra
        pass
    return out


def _horario_publicado(s, lang=None, lectura=None):
    """`(texto, semanal, semana)`: the hours of a service as its page prints them
    (`site_page_service.service_hours_text`: the weekly text and the dated
    openings under it) in the conversation's language, and the weekly hours in
    the pack's language, which is what the «now» sign parses. Every hour the
    chat tells of a service comes from here: the pack's raw «Martes de 13Hs»
    went out beside a page that said until 15:30 and one more date (usability
    round 26, J1). `semana`: the same hours as the lines of the page's weekly
    card, every day, then the dated openings (`service_hours_lines`) — what the
    chat prints itself under an answer about when the service attends
    (usability round 30, J1). `('', '', [])` when the page prints no hours of
    the service. `lectura`: the row's `_lectura_de_agenda`, so the roster is
    walked once."""
    from app.core import i18n
    token = None
    ventanas, fuentes = lectura or (None, None)
    try:
        from app.patient_web import site_page_service
        semanal = site_page_service.shown_hours(s, fuentes=fuentes)
        if lang:
            _, token = i18n.bind_lang(lang)
        return (site_page_service.service_hours_text(s, semanal, ventanas=ventanas), semanal,
                site_page_service.service_hours_lines(s, semanal, ventanas=ventanas))
    except Exception:  # noqa: BLE001 — an unreadable agenda leaves the posted text
        crudo = str((s or {}).get("horario") or "")
        return crudo, crudo, [crudo] if crudo else []
    finally:
        if token is not None:
            i18n.unbind(token)


def semana_en(servicio_id, lang):
    """The lines of a service's weekly card (`semana`) in `lang`: the tools
    run in the page's language, and a German answer printed «Lunes a viernes,
    de 7 a 10» under German cards (usability round 31, J11). [] when the
    service or its hours cannot be read."""
    try:
        from app.patient_web import site_catalog
        s = site_catalog._service_by_id(str(servicio_id or ""))
        if not s or not lang:
            return []
        return list(_horario_publicado(s, lang)[2] or [])
    except Exception:  # noqa: BLE001 — the caller keeps the lines it had
        return []


def weekday_lines(servicio_id, weekday, lang=None):
    """`site_page_service.weekday_hours_lines` of a service in `lang`: one
    weekday's weekly hours, then its dated openings (round 31, J9)."""
    from app.core import i18n
    token = None
    try:
        from app.patient_web import site_catalog, site_page_service
        s = site_catalog._service_by_id(str(servicio_id or ""))
        if not s:
            return []
        if lang:
            _, token = i18n.bind_lang(lang)
        return site_page_service.weekday_hours_lines(s, weekday)
    except Exception:  # noqa: BLE001 — the model's answer stays as it was
        return []
    finally:
        if token is not None:
            i18n.unbind(token)


def _aviso_de(s):
    """`{"titulo", "texto"}` of the notice the service's page opens with, None
    without one (`site_catalog.service_notice`; in the pack's language)."""
    try:
        from app.patient_web import site_catalog
        return site_catalog.service_notice(s)
    except Exception:  # noqa: BLE001 — an unreadable notices file adds nothing
        return None


def _cierre_de(s):
    """The notice that marks the service as temporarily not given
    (`site_catalog.service_closure`), None without one."""
    try:
        from app.patient_web import site_catalog
        return site_catalog.service_closure(s)
    except Exception:  # noqa: BLE001 — an unreadable notices file closes nothing
        return None


def linea_de_horario(fila, con_ahora=True):
    """What a line the CODE writes says of a tool row's hours (the outage
    reply, the first-step reply, the order orientation): `horario` with
    «(ahora)», and BEFORE it the title of the notice for a service that is not
    booked here and whose page opens with one. The notice is said first and
    hides nothing: it is a title and a text, with no field that says the
    service is not given."""
    horario = str(fila.get("horario") or "").strip()
    ahora = str(fila.get("ahora") or "").strip() if con_ahora else ""
    horas = f"{horario} ({ahora})" if horario and ahora else horario or ahora
    aviso = fila.get("aviso")
    if isinstance(aviso, dict) and aviso.get("titulo") and not fila.get("se_pide_por_aca"):
        titulo = str(aviso["titulo"]).strip()
        if not horas:
            return titulo
        return f"{titulo if titulo[-1:] in '.!?' else titulo + '.'} {horas}"
    return horas


def _telefonos_del_centro(centro_slug):
    """`{"centro_telefono", "centro_whatsapp"}` of a center as its pages print
    them under «Dónde» (`site_centers._center_call_links`: the phone through
    `_phone_text`, the WhatsApp through `format.tel_text`); only the ones the
    center has. The chat said it had no phone for a clinic whose service page
    showed one (usability round 30, J9)."""
    try:
        from app.core import format as fmt
        from app.patient_web import site_centers
        c = site_centers._centers_by_slug().get(centro_slug) or {}
        out = {}
        if str(c.get("phone") or "").strip():
            out["centro_telefono"] = site_centers._phone_text(c["phone"])
        if str(c.get("whatsapp") or "").strip():
            out["centro_whatsapp"] = fmt.tel_text(c["whatsapp"])
        return out
    except Exception:  # noqa: BLE001 — an unreadable centers file adds nothing
        return {}


def centros_nombrados(texto, lang=None):
    """The slugs of the centres a text names — by the pack's name or the one
    in the conversation's language (`_centro_nombrado`), in catalog order."""
    plano = text_fold.ascii_words(texto)
    salida = []
    for nombres in (_centros_nombre("es"), _centros_nombre(lang)):
        for slug, nombre in nombres.items():
            if slug and slug not in salida and _centro_nombrado(nombre, plano):
                salida.append(slug)
    return salida or _centro_por_su_palabra_comun(plano, lang)


def _centro_por_su_palabra_comun(plano, lang=None):
    """`[slug]` of the ONE centre a common centre word of the text heads or
    ends («el hospital» → «Hospital de Pinamar», «the hospital» →
    «Sampleton Hospital»); [] when no such word, or when two centres carry it
    at an edge of their names («CAPS», «Clinic», «Centro»). The common words
    (`_PALABRAS_DE_CENTRO`) never tell centres apart inside a name, so «el
    hospital» named no centre and the search listed every CAPS's Medicina
    general for «un clínico en el hospital» (usability round 34, J1)."""
    palabras = set((plano or "").split()) & _PALABRAS_DE_CENTRO
    if not palabras:
        return []
    for nombres in (_centros_nombre("es"), _centros_nombre(lang)):
        for palabra in palabras:
            con_ella = [slug for slug, nombre in nombres.items()
                        if slug and palabra in [(text_fold.ascii_words(nombre).split() or [""])[i] for i in (0, -1)]]
            if len(con_ella) == 1:
                return con_ella
    return []


def centro_fila(centro_slug, lang=None):
    """A centre as the phone answer prints it: `{"centro", "centro_direccion",
    "centro_telefono", "centro_whatsapp"}` from its page (round 32, J2)."""
    return {"centro": _centros_nombre(lang).get(centro_slug) or _centros_nombre("es").get(centro_slug) or "",
            "centro_direccion": _direccion_del_centro(centro_slug),
            **_telefonos_del_centro(centro_slug)}


def numeros_publicos():
    """Every phone and WhatsApp number the site publishes — each center's and
    the site's help line: `pii.Scrubber.allow` lets them reach the model as
    they are (usability round 31, J4)."""
    try:
        from app.core import site_identity
        from app.patient_web import site_centers
        numeros = [c.get(k) for c in (site_centers._centers_by_slug() or {}).values()
                   for k in ("phone", "whatsapp") if str(c.get(k) or "").strip()]
        numeros.append(site_identity.get("help_whatsapp"))
        return [str(n) for n in numeros if str(n or "").strip()]
    except Exception:  # noqa: BLE001 — without the list the sweep stays as it was
        return []


def _preparacion_de(s, lang=None):
    """What the service's page says under «Cómo prepararte» — the summary,
    the fasting and each section («Antes de venir», «Qué llevar», …) with
    its items — from the very entry the page reads
    (`site_preparation.service_prep`), in `lang`; None when the page shows
    none. The chat answered «no tengo esa información» about what to bring
    while the page listed «Qué llevar» (usability round 44, F)."""
    from app.core import i18n
    from app.modules.turnos import prep_model
    from app.patient_web import site_preparation
    token = None
    try:
        if lang:
            _, token = i18n.bind_lang(lang)
        prep = site_preparation.service_prep(s)
        if not prep or prep_model.vacia(prep):
            return None
        idioma = lang or i18n.active()
        out = {"secciones": [{"titulo": x["titulo"], "items": x["items"]}
                             for x in prep_model.secciones(prep, idioma)]}
        resumen = prep_model.resumen(prep)
        if resumen:
            out["resumen"] = resumen
        ayuno = prep_model.ayuno(prep, idioma)
        texto = " ".join(t for t in (ayuno["texto"], ayuno["nota"]) if t)
        if texto:
            out["ayuno"] = texto
        return out
    except Exception:  # noqa: BLE001 — the guide is extra; the row stays
        return None
    finally:
        if token is not None:
            i18n.unbind(token)


def _info_servicio(s, centros, con_slots=False, nombres=None, lang=None, edad_de=None, guia=True):
    """`nombres` es el mapa id -> nombre localizado que arma la búsqueda
    (`_nombres_localizados`) — nunca se recalcula acá adentro: esta función
    corre una vez por resultado y no tiene sentido pagar el lookup de nuevo
    por cada uno. {} o None cuando el visitante está en el idioma del pack:
    devuelve exactamente `s.get("nombre")`, como siempre. `lang`: el idioma
    de la conversación para la frase `ahora` (_estado_sin_turno). Sin
    `nombres` (una sola fila, `available_appointments`) el nombre lo escribe
    `nombre_servicio` en ese idioma: la tarjeta decía «Cardiología» bajo una
    respuesta en inglés (usability round 33, J10). `edad_de(sid)`: the age of
    the person the search is for, asked only of a walk-in (round 37, P2).
    `guia`: the page's preparation guide (`preparacion`) — only on the row
    the model answers about (the single-service answer, a search's first
    row), never a lookup per row of a list (code review of round 44, 6)."""
    from app.patient_web import site_availability
    reservable = site_availability._offers_appointments(s)
    sid = s.get("id")
    centro_slug = s.get("centro")
    info = {
        "servicio_id": sid,
        "nombre": ((nombres or {}).get(sid) or s.get("nombre")) if nombres is not None
        else nombre_servicio(s, lang),
        "centro": centros.get(centro_slug) or centro_slug,
        "como_se_atiende": _como_se_atiende(s),
        "requiere_orden": s.get("modo") in (
            "solicitud_con_orden", "walkin_con_orden"),
        "se_pide_por_aca": reservable,
        "href": f"/service/{sid}",
    }
    if centro_slug:
        info["centro_href"] = f"/center/{centro_slug}"
        info.update(_telefonos_del_centro(centro_slug))
    if reservable:
        info["turno_href"] = f"/service/{sid}/book"
    if s.get("sede"):
        info["sede"] = s["sede"]
    edad = s.get("edad") or {}
    if edad.get("min") is not None or edad.get("max") is not None:
        info["edad"] = edad
    preparacion = _preparacion_de(s, lang) if guia else None
    if preparacion:
        info["preparacion"] = preparacion
    # The hours of a service whose appointment is given at an admission desk
    # are for people who already hold it: handed to the assistant they read
    # as «come in then».
    aviso = _aviso_de(s)
    if aviso:
        info["aviso"] = aviso
    con_turnos = con_slots and reservable and not info["requiere_orden"]
    # a notice that closes the service (`closed`) leaves no hours and no
    # «now» to quote: the assistant says the notice and nothing else
    cierre = _cierre_de(s)
    cerrado = bool(cierre)
    if cerrado:
        info["cerrado"] = True
        info["aviso"] = cierre  # the closing notice, not another one that came first
    con_horario = not cerrado and not _con_turno_de_admision(s)
    # one walk of the roster for the hours, the slots' days and the dated openings
    lectura = _lectura_de_agenda(s) if (con_horario or con_turnos) else (None, None)
    if con_horario:
        # the hours as the service's page prints them, never the pack's raw
        # text; «now» is read from the same weekly hours. A notice hides
        # neither: nothing in it says the service is not being given.
        texto, semanal, semana = _horario_publicado(s, lang, lectura if lectura[1] is not None else None)
        if texto:
            info["horario"] = texto
            if semana:
                info["semana"] = semana
                # the language those lines were written in (round 31, J11)
                info["semana_idioma"] = lang or _idioma_activo()
            if not reservable:
                info.update(_estado_sin_turno(semanal, lang, edad_de(sid) if edad_de else None, s))
    if s.get("modo") == "solicitud_con_orden" and not cerrado:
        info["como_seguir"] = f"/service/{s.get('id')}/book (subir la orden médica, o analyze_order acá mismo)"
    if con_turnos:
        # Un turno real, YA en el resultado de la búsqueda, para que el
        # modelo pueda ofrecer horarios concretos sin una segunda llamada a
        # available_appointments (responsable del producto, 2026-08-06: la búsqueda sola dejaba
        # cotizar horas sin ningún dato estructurado detrás — ver
        # chat_agent._slots_de_las_tools). `solicitud_con_orden` queda afuera
        # a propósito: ese servicio no se reserva sin pasar por la orden, la
        # puerta de entrada (_general_medicine_entry_path) es quien decide
        # si corresponde prometer un horario ahí.
        # from the period and part of the day the message asks, by the one
        # filter of the availability answer: «para la semana que viene» listed
        # tomorrow (usability round 35, F2)
        # and the weekdays ruled out, every day of a named period (round 36, J3/J6)
        del_pedido, todo_el_periodo = _slots_of_the_message(_slots_de(s), lang, info, s.get("id"))
        turnos_reales = _con_agenda(info, s, _turnos_humanos(del_pedido, todo_el_periodo),
                                    lang, lectura[1])
        for turno in turnos_reales:
            turno["href"] = f"/service/{sid}/book?slot={turno.get('dia')}T{turno.get('hora')}"
        if turnos_reales:
            info["proximos_turnos"] = turnos_reales
    return info


def _info_medico(m, centros, especialidades=None):
    """Patient-safe doctor data for the chat.

    The public profile remains the source of truth for schedules and details.
    `especialidades` es el mapa id -> especialidad localizada
    (`_especialidades_localizadas`); el NOMBRE de la persona nunca se toca —
    pack_l10n.FIELDS lo excluye a propósito, un profesional se llama igual en
    cualquier idioma.
    """
    mid = str(m.get("id") or "").strip()
    centro_slugs = []
    for item in m.get("centros") or []:
        slug = str((item or {}).get("centro") or "").strip()
        if slug and slug not in centro_slugs:
            centro_slugs.append(slug)
    principal = str(m.get("centro") or "").strip()
    if principal and principal not in centro_slugs:
        centro_slugs.insert(0, principal)
    return {
        "medico_id": mid,
        "nombre": m.get("nombre"),
        "especialidad": (especialidades or {}).get(mid) or m.get("especialidad"),
        "centros": [centros.get(slug) or slug for slug in centro_slugs],
        "href": f"/doctor/{mid}" if mid else "/doctors",
    }


@_una_lectura_de_avisos
def _general_medicine_entry_path(services, centros, limit=2, nombres=None, lang=None):
    """Concrete first step when a specialty requires a medical referral.

    The public network's bureaucracy is deterministic: a patient without an
    order starts in Medicina general.  Put a small, real choice of bookable
    times directly in the search result so the model can lead with action
    instead of describing the limitation or asking permission to look again.

    The "medicina general" match below is INTENTIONALLY against `services`'
    raw (un-localized) `nombre` — it is a code-coupled identity check, the
    same class of thing pack_l10n.py's own docstring flags for `horario`:
    comparing it to a localized display string would silently stop matching
    for every non-canonical language. `nombres` (id -> localized nombre) only
    reaches the DISPLAY side, via `_info_servicio` and the `especialidad`
    label below.
    """
    bookable = []
    walkins = []
    for service in services or []:
        if text_fold.ascii_words(service.get("nombre")) != "medicina general":
            continue
        info = _info_servicio(service, centros, nombres=nombres, lang=lang, guia=False)
        if info.get("requiere_orden"):
            continue
        if info.get("se_pide_por_aca"):
            choices = _turnos_humanos(_slots_de(service))
            if choices:
                bookable.append((info, choices))
        elif info.get("horario"):
            walkins.append({
                "nombre": info.get("nombre"),
                "centro": info.get("centro"),
                "horario": info.get("horario"),
                "ahora": info.get("ahora"),
                "href": info.get("href"),
            })
            if info.get("aviso"):
                walkins[-1]["aviso"] = info["aviso"]

    options = []
    # First offer one real time per centre, then a second one.  This is more
    # useful than 4 consecutive slots from the first diary.
    round_index = 0
    while len(options) < limit and any(round_index < len(rows) for _, rows in bookable):
        for info, rows in bookable:
            if round_index >= len(rows):
                continue
            slot = rows[round_index]
            options.append({
                "servicio_id": info.get("servicio_id"),
                "nombre": info.get("nombre"),
                "centro": info.get("centro"),
                "dia": slot.get("dia"),
                "hora": slot.get("hora"),
                "etiqueta": slot.get("etiqueta"),
                "href": info.get("href"),
            })
            if len(options) >= limit:
                break
        round_index += 1

    # Una key FIJA sobre el texto literal, no el nombre de un servicio
    # puntual: dos filas "Medicina general" en centros distintos cachean su
    # traducción por separado (pack_l10n.key es por id), así que tomar
    # `bookable[0][0]["nombre"]` haría depender el label de CUÁL fila llegó
    # primera al armar `bookable` — inconsistente entre corridas y, en el
    # peor caso, entre dos turnos de la misma respuesta (code review,
    # 2026-08-05). Una sola key = una sola traducción, sin importar cuántas
    # filas de "Medicina general" tenga el pack.
    especialidad_label = "Medicina general"
    try:
        from app.core import translate
        especialidad_label = translate.cached_text(
            "chat_tools.especialidad_medicina_general", "Medicina general",
            lang if lang is not None else _idioma_activo())
    except Exception:  # noqa: BLE001 — degrada al literal español
        pass

    return {
        "especialidad": especialidad_label,
        "motivo": ("La especialidad requiere orden médica. Si la persona todavía "
                   "no la tiene, Medicina general es el primer paso y puede emitir "
                   "la derivación."),
        "turnos": options,
        "sin_turno": walkins[:2],
    }


def _etiquetas_de_especialidad():
    """[(label, /d/<cluster>)] for every specialty this installation has.

    A specialty is named in three shapes in a real answer — the specialty
    ("Pediatría"), the professional ("Pediatra") and, when the visitor is not
    reading Spanish, its translation — and all three lead to the same
    specialty page. The list is built per call because the language is
    request-scoped: a module-level constant would freeze the first visitor's
    language for everyone (see docs/architecture/i18n.md).
    """
    salida = []
    try:
        from app.patient_web import catalog
        from app.patient_web import site_catalog
        clusters = {str((c or {}).get("id") or "")
                    for c in site_catalog._clusters()}
    except Exception:  # noqa: BLE001 — links are an enhancement, never a gate
        return salida
    traducir = None
    try:
        from app.core import pack_l10n
        from app.core import translate
        lang = _idioma_activo()
        pack_lang = translate.pack_language()
        if translate._primary(lang) != translate._primary(pack_lang):
            def traducir(nombre):
                return translate.cached_text(
                    pack_l10n.key("especialidades", nombre, "nombre"),
                    nombre, lang, pack_lang=pack_lang)
    except Exception:  # noqa: BLE001 — degrades to the Spanish name
        traducir = None
    for item in catalog.specialties() or []:
        nombre = str((item or {}).get("nombre") or "").strip()
        cluster = str((item or {}).get("cluster") or "").strip()
        if not nombre or cluster not in clusters:
            continue
        href = f"/d/{cluster}"
        etiquetas = [nombre]
        try:
            from app.patient_web import site_doctors
            profesional = site_doctors._specialty_as_doctor(nombre)
            if profesional and profesional != nombre:
                etiquetas.append(profesional)
        except Exception:  # noqa: BLE001
            pass
        if traducir:
            try:
                traducido = traducir(nombre)
                if traducido and traducido != nombre:
                    etiquetas.append(traducido)
            except Exception:  # noqa: BLE001
                pass
        for etiqueta in etiquetas:
            salida.append((etiqueta, href))
    # Longest first: "Medicina general" must win over a shorter specialty
    # whose name is contained in it.
    salida.sort(key=lambda par: -len(par[0]))
    return salida


def _enlaces_de_especialidades(respuesta_norm, add):
    for etiqueta, href in _etiquetas_de_especialidad():
        if text_fold.ascii_words(etiqueta) in respuesta_norm:
            add(etiqueta, href)


def _norm_i18n(s):
    """`text_fold.ascii_words` for text that is NOT necessarily Latin.

    `text_fold.ascii_words` encodes to ASCII and drops whatever doesn't fit, which turns
    the Russian "My requests" into "" — fine while every label it compared was Spanish, useless
    for the localized section names a Russian or Japanese answer actually
    contains. This folds accents and case without deleting the alphabet."""
    return " ".join(text_fold.strip_accents(str(s or "")).casefold().split())


# The site sections the assistant names by their screen name, and the catalog
# key each name is rendered from. The model speaks these names in the
# CONVERSATION language (ai/prompts.py says so, and `_system_prompt` hands it
# the current language's spellings), so the injector has to recognise them in
# that language too — until 2026-09-11 it only matched the Spanish, which is
# why an English, Russian or Portuguese answer carried a raw "Mis solicitudes"
# with no link on it.
_SECCIONES = (
    ("nav.my_appointments", "Mis turnos", "/my-requests"),
    # The tab's former Spanish name (renamed 2026-11-05): a prompt edited in
    # the panel before the rename still makes the model say it, and the
    # section keeps its link. Its localized label is the line above's.
    ("nav.my_appointments", "Mis solicitudes", "/my-requests"),
    ("account.mine.lab.default_study", "Laboratorio", "/account#labs"),
    ("nav.upload_order", "Subí tu orden", "/upload-order"),
    ("nav.account.dependents", "Personas a cargo", "/account/dependents"),
    ("page.doctors.title", "Médicos y profesionales", "/doctors"),
    ("home.centers.heading", "Centros de salud", "/centers"),
    ("nav.my_account", "Mi cuenta", "/account"),
    ("nav.sign_in", "Ingresar", "/account"),
)


def _secciones_localizadas(lang=None, solo_localizadas=False):
    """[(label, href)] in `lang` (default: the active request language) —
    longest label first so a long section name wins over a shorter name contained
    in it. Built per call: the language is request-scoped and a module constant
    would freeze the first visitor's (docs/architecture/i18n.md, defect
    class 1)."""
    lang = lang or _idioma_activo()
    salida = []
    vistos = set()
    upload_order = _upload_order_offered()
    for clave, castellano, href in _SECCIONES:
        if href == "/upload-order" and not upload_order:
            continue
        etiquetas = [castellano]
        try:
            from app.core import i18n
            localizada = i18n.t_or(clave, castellano, lang)
            if solo_localizadas and not _es_activo(lang):
                # The name as the visitor's screen spells it — what the model
                # is handed to say. Matching keeps both spellings.
                etiquetas = [localizada]
            else:
                etiquetas.append(localizada)
        except Exception:  # noqa: BLE001 — links are an enhancement
            pass
        for etiqueta in etiquetas:
            etiqueta = str(etiqueta or "").strip()
            norm = _norm_i18n(etiqueta)
            if not norm or (norm, href) in vistos:
                continue
            vistos.add((norm, href))
            salida.append((etiqueta, href))
    salida.sort(key=lambda par: -len(par[0]))
    return salida


def _upload_order_offered():
    """«Subí tu orden» exists as a destination only while the installation reads orders
    (TURNOS_AI_REFERRAL_READING): switched off, the chat links no section to /upload-order,
    the same as the site's menu, teaser and search."""
    from app.ai import ai_referral
    return ai_referral.reading_enabled()


def _etiqueta_seccion(clave, castellano, lang=None):
    """A section label in the CONVERSATION's language — every app-owned chip
    the answer attaches resolves here, never a raw Spanish literal. Same
    `t_or` + canonical-fallback contract as `_secciones_localizadas` (the
    `_SECCIONES` keys are the shared vocabulary); before 2026-09-11 a
    Portuguese or Russian booking turn closed with literal "Mis turnos" /
    "Mi cuenta" chips (residual leak 3 of the 2026-09-11 simulation)."""
    try:
        from app.core import i18n
        return i18n.t_or(clave, castellano, lang)
    except Exception:  # noqa: BLE001 — links are an enhancement
        return castellano


def _paginas(lang=None):
    """[(row in the visitor's language, raw row)] of the pack's informational
    pages (enlaces: telemedicina, zoonosis, donar sangre…). Names come from
    the translated fields of the pack in `lang` (cache only, never the model);
    a page without a cached translation keeps the pack's own spelling."""
    try:
        from app.core import pack_l10n
        from app.core import site_identity
        from app.patient_web import site_centers
        crudas = [r for r in site_centers._links(localize=False)
                  if isinstance(r, dict) and str(r.get("href") or "").startswith("/")
                  and not str(r.get("href") or "").startswith("//")]
        if not _upload_order_offered():
            crudas = [r for r in crudas if not site_centers._is_upload_order(r)]
        localizadas = site_identity.expand(
            pack_l10n.localize("enlaces", crudas, lang))
        return list(zip(localizadas, crudas))
    except Exception:  # noqa: BLE001 — pages are an enhancement of a search
        return []


def _paginas_de_la_busqueda(consulta, palabras, query_stems, stemmer, es_activo, lang):
    """The pages a search query leads to: every query word is in the page's
    name or search words (in the visitor's language or the pack's), same gate
    as the services above."""
    salida = []
    for loc, cruda in _paginas(lang):
        exc = [text_fold.ascii_words(e) for e in (cruda.get("palabras_excluidas") or [])
               if text_fold.ascii_words(e)]
        if exc and search_exclusions.is_excluded(consulta, palabras, exc):
            continue
        campos = [cruda.get("nombre"), loc.get("nombre")]
        for fila in (cruda, loc):
            campos.extend(fila.get("palabras") or [])
        hay = text_fold.ascii_words(" ".join(str(c or "") for c in campos))
        gate = all(p in hay for p in palabras)
        if not gate and not es_activo:
            gate = _stems_compatibles(query_stems, [stemmer(t) for t in hay.split()])
        if gate:
            salida.append({
                "nombre": str(loc.get("nombre") or cruda.get("nombre") or ""),
                "descripcion": str(loc.get("descripcion") or ""),
                "href": str(loc.get("href") or cruda.get("href")),
            })
    return salida[:3]


def _enlaces_de_paginas(resultados_tools, respuesta, add, lang):
    """The pages the search handed over, and any page the answer names."""
    for name, result in (resultados_tools or []):
        if name == "search_services" and isinstance(result, dict):
            for p in result.get("paginas") or []:
                add(p.get("nombre"), p.get("href"))
    respuesta_norm = _norm_i18n(respuesta)
    for loc, cruda in _paginas(lang):
        nombre = str(loc.get("nombre") or "").strip()
        if nombre and re.search(
                r"(?<!\w)" + re.escape(_norm_i18n(nombre)) + r"(?!\w)",
                respuesta_norm):
            add(nombre, str(loc.get("href") or cruda.get("href")))


def localizar_nombres(texto, lang=None):
    """`texto` with the Spanish spelling of every section and specialty the
    visitor's language has its own name for replaced by that name. The model
    copies the Spanish it saw in a prompt or a tool result into an English
    answer; a link's label is the entity's name in the visitor's language,
    not the word the model happened to use. No-op in the pack's language."""
    texto = str(texto or "")
    if not texto or _es_activo(lang):
        return texto
    pares = {}
    try:
        from app.core import i18n
        for clave, castellano, _href in _SECCIONES:
            pares[castellano] = i18n.t_or(clave, castellano, lang)
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.core import pack_l10n
        from app.core import translate
        from app.patient_web import catalog
        pack_lang = translate.pack_language()
        for item in catalog.specialties() or []:
            nombre = str((item or {}).get("nombre") or "").strip()
            if nombre:
                pares[nombre] = translate.cached_text(
                    pack_l10n.key("especialidades", nombre, "nombre"),
                    nombre, lang, pack_lang=pack_lang)
    except Exception:  # noqa: BLE001
        pass
    pares = {es: loc for es, loc in pares.items()
             if es and loc and _norm_i18n(es) != _norm_i18n(loc)}
    if not pares:
        return texto
    por_minuscula = {es.casefold(): loc for es, loc in pares.items()}
    patron = re.compile(
        r"(?<!\w)(" + "|".join(re.escape(es) for es in
                               sorted(pares, key=len, reverse=True)) + r")(?!\w)",
        re.IGNORECASE)
    return patron.sub(lambda m: por_minuscula.get(m.group(1).casefold(), m.group(1)),
                      texto)


def _tokens(s):
    return " " + " ".join(re.findall(r"\w+", _norm_i18n(s))) + " "


@_una_lectura_de_avisos
def published_hours(textos, lang=None, limite=4):
    """`_info_servicio` rows (with `horario`) for the services the patient
    NAMED, read from the catalog without any model — what the chat can still
    say when the assistant is down (QA P18, 2026-10-25).

    `textos` newest first; the first one naming something wins. A service
    matches by its own name, or by the specialty it belongs to («dermatología»,
    «dermatólogo», its translation) when the service's name starts with it.
    Never raises: [] on any failure."""
    try:
        from app.patient_web import catalog
        from app.patient_web import site_doctors
        servicios = [s for s in catalog.services()
                     if s.get("horario") and not _con_turno_de_admision(s)]
        centros = _centros_nombre(lang)
        nombres = _nombres_localizados(servicios, lang)
        especialidades = []
        for item in catalog.specialties() or []:
            nombre = str((item or {}).get("nombre") or "").strip()
            if not nombre:
                continue
            etiquetas = {nombre, site_doctors._specialty_as_doctor(nombre)}
            especialidades.append((_tokens(nombre), [_tokens(e) for e in etiquetas if e]))
        for texto in textos or []:
            hay = _tokens(texto)
            if not hay.strip():
                continue
            elegidos = []
            for s in servicios:
                propio = [_tokens(s.get("nombre")), _tokens(nombres.get(s.get("id")))]
                nombre_s = _tokens(s.get("nombre"))
                for raiz, etiquetas in especialidades:
                    if nombre_s.startswith(raiz):
                        propio.extend(etiquetas)
                if any(e.strip() and len(e.strip()) >= 4 and e in hay for e in propio):
                    elegidos.append(s)
            if elegidos:
                return [_info_servicio(s, centros, nombres=nombres, lang=lang, guia=False)
                        for s in elegidos[:limite]]
    except Exception:  # noqa: BLE001 — hours are an enhancement of a degraded reply
        return []
    return []


def _acumulador_de_enlaces():
    """(enlaces, add): the list being built and the one way into it. `add`
    says whether the link went in."""
    enlaces = []
    etiquetas = set()

    def add(label, href):
        # Deduped by LABEL, not by destination: the service and the centre
        # where it is offered are two different words in the same sentence and
        # both deserve their link, even though they open the same page. One
        # label can only mean one destination, and the first (most specific)
        # one wins. Compared with `_norm_i18n`: `text_fold.ascii_words` drops whatever is not
        # ASCII, so every Russian, Ukrainian, Japanese or Chinese label was ""
        # and only the first chip of such an answer survived.
        label = str(label or "").strip()
        href = str(href or "").strip()
        etiqueta = _norm_i18n(label)
        if not label or not href.startswith("/") or etiqueta in etiquetas:
            return False
        etiquetas.add(etiqueta)
        enlaces.append({"label": label, "href": href})
        return True

    return enlaces, add


def _filas_de_resultado(name, result):
    if name in ("search_services", "search_doctors"):
        return result.get("resultados") or []
    if name == "available_appointments":
        return [result]
    return []


def _enlaces_de_filas(name, filas, respuesta_norm, add):
    mencionadas = [
        fila for fila in filas
        if isinstance(fila, dict) and text_fold.ascii_words(fila.get("nombre")) and
        text_fold.ascii_words(fila.get("nombre")) in respuesta_norm
    ]
    if mencionadas:
        filas = mencionadas
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        nombre = fila.get("nombre")
        centro = fila.get("centro")
        etiqueta = f"{nombre} — {centro}" if nombre and centro else nombre
        # A centre named inside a service answer is the patient's route to
        # that service at that centre, not to the generic centre page.
        # E.g. "Hospital de Pinamar" in a cardiology answer opens
        # /service/cardiologia-hospital.
        if name == "search_services":
            add(centro or etiqueta, fila.get("href"))
        else:
            add(etiqueta, fila.get("href"))
            add(centro, fila.get("centro_href"))


def _enlaces_de_puerta_de_entrada(result, add):
    entry = result.get("puerta_de_entrada") or {}
    for option in entry.get("turnos") or []:
        if not isinstance(option, dict):
            continue
        label = " — ".join(filter(None, (
            option.get("nombre"), option.get("centro"))))
        add(label, option.get("href"))
    for option in entry.get("sin_turno") or []:
        if not isinstance(option, dict):
            continue
        label = " — ".join(filter(None, (
            option.get("nombre"), option.get("centro"))))
        add(label, option.get("href"))


def _servicio_reservado(s, sid, lang=None):
    """The booked service's own name and page, so the answer's «Medicina general» opens THAT
    centre's service and not the specialty (round 29 J9). `servicio` is the name in the
    conversation's language (`_nombres_localizados`, what `localizar_nombres` writes into
    the answer), `servicio_es` the catalog's own: an answer in Portuguese says «Clínica
    geral» and never matched the Spanish name (code review of round 29)."""
    propio = s.get("nombre") or sid
    local = _nombres_localizados([s], lang).get(sid) if lang else None
    return {"servicio": local or propio, "servicio_es": propio, "servicio_href": f"/service/{sid}"}


def _enlaces_de_apertura(result, add):
    """The opening reply's links (`chat_opening.opens_reply`, usability round
    45, J3): the service named in it opens its page, its last line the
    page's «Contanos tu caso»."""
    paso = result.get("habilita_paso")
    if not isinstance(paso, dict):
        return
    add(paso.get("servicio"), paso.get("servicio_href"))
    add((paso.get("accion") or {}).get("texto"), (paso.get("accion") or {}).get("url"))


def without_opening_links(enlaces, resultados_tools, paso=None):
    """`enlaces` without the chips `_enlaces_de_apertura` added for an
    opening reply that is not in the answer: the chips go with the reply's
    text, never without it. `paso` is the reply `chat_opening.
    with_the_next_step` kept (None when the turn has slot cards or a filed
    request). Over another service's cards a «Contanos tu caso» chip led into
    the case form of a service the answer did not name (review of round 45,
    R4)."""
    etiquetas, pasos = set(), set()
    for _name, result in resultados_tools or []:
        otro = result.get("habilita_paso") if isinstance(result, dict) else None
        if not isinstance(otro, dict) or otro == paso:
            continue
        etiquetas.add((otro.get("servicio_href"), otro.get("servicio")))
        pasos.add((otro.get("accion") or {}).get("url"))
    if not pasos:
        return enlaces
    return [e for e in enlaces
            if e.get("href") not in pasos and (e.get("href"), e.get("label")) not in etiquetas]


def _enlaces_de_cuenta(name, result, add, lang, respuesta_norm=""):
    if result.get("confirmation_required") and name in ("request_appointment", "cancel_request"):
        add(result.get("confirmation_label"), result.get("href"))
    if name == "request_appointment" and result.get("ok"):
        servicio = str(result.get("servicio") or "")
        nombres = {text_fold.ascii_words(n) for n in (servicio, str(result.get("servicio_es") or "")) if n}
        if servicio and result.get("servicio_href") and \
                any(n and n in (respuesta_norm or "") for n in nombres):
            add(servicio, result.get("servicio_href"))
        # The turno just made opens its own page; without one, the list.
        propio = str(result.get("href") or "")
        if result.get("solicitud_id") is not None and propio.startswith("/request/"):
            add(_etiqueta_seccion("ai.booking.receipt_link", "Ver el turno", lang), propio)
        else:
            add(_etiqueta_seccion("nav.my_appointments", "Mis turnos", lang),
                "/my-requests")
    elif name == "request_appointment" and isinstance(result.get("accion"), dict):
        # a refusal's next step (`chat_refusal`, round 33 J1): the wizard's link
        add(result["accion"].get("texto"), result["accion"].get("url"))
        _enlaces_de_apertura(result, add)
    elif name == "available_appointments" and isinstance(result.get("habilita_paso"), dict):
        _enlaces_de_apertura(result, add)
    elif name == "available_appointments" and isinstance(
            (result.get("limite_turnos") or {}).get("accion"), dict):
        # the turno that holds the limit, moved from its own link (round 34, J7)
        accion = result["limite_turnos"]["accion"]
        add(accion.get("texto"), accion.get("url"))
    elif name == "my_requests":
        add(_etiqueta_seccion("nav.my_appointments", "Mis turnos", lang),
            "/my-requests")
    elif name == "my_lab_results":
        add(_etiqueta_seccion("account.mine.lab.default_study",
                              "Laboratorio", lang), "/account#labs")
    elif name == "whoami":
        add(_etiqueta_seccion("nav.my_account", "Mi cuenta", lang),
            "/account")


def _enlaces_de_tools(resultados_tools, respuesta_norm, add, lang):
    """The links the tools of this turn hand over, in the order they ran."""
    for name, result in (resultados_tools or []):
        if not isinstance(result, dict):
            continue
        if name == "search_doctors":
            add(_etiqueta_seccion("page.doctors.title",
                                  "Médicos y profesionales", lang),
                result.get("directorio_href") or "/doctors")
        _enlaces_de_filas(name, _filas_de_resultado(name, result),
                          respuesta_norm, add)
        if name == "search_services":
            _enlaces_de_puerta_de_entrada(result, add)
        _enlaces_de_cuenta(name, result, add, lang, respuesta_norm)


# words of a centre's name that do not tell one centre from another
_PALABRAS_DE_CENTRO = frozenset(("caps", "centro", "centros", "salud", "hospital", "sala", "salita",
                                 "atencion", "primaria", "municipal", "comunitario", "clinica",
                                 "center", "health", "clinic"))


def _centro_nombrado(centro, *textos_norm):
    """True when a folded text names the centre: its whole name, or one word
    of it that tells it apart («Valeria» for «CAPS Valeria del Mar»)."""
    plano = text_fold.ascii_words(centro)
    if not plano:
        return False
    palabras = [p for p in plano.split() if len(p) >= 5 and p not in _PALABRAS_DE_CENTRO]
    for t in textos_norm:
        if any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", t or "") for p in [plano] + palabras):
            return True
    return False


def _enlaces_de_servicios_nombrados(resultados_tools, respuesta_norm, add, pedido_norm=""):
    # A service the answer NAMES is a destination too, not just the centre
    # where it is offered: "Medicina general" opens the service, "Pediatría"
    # opens the specialty. A name offered at several centres opens the
    # service of the ONE centre the answer — else the message — names
    # («Pediatría» in a Valeria answer opened the group page /d/pediatria,
    # usability round 31, J10; round 29's `_servicio_reservado` did it only
    # for the booked service); with no centre or several, its specialty page
    # below.
    destinos = {}
    for name, result in (resultados_tools or []):
        if name not in ("search_services", "available_appointments") or not isinstance(result, dict):
            continue
        # Keyed by the NORMALISED name: "Medicina general" at three CAPS and a
        # "Medicina General" at the hospital are the same word to the reader.
        for fila in _filas_de_resultado(name, result):
            if not isinstance(fila, dict):
                continue
            nombre = str(fila.get("nombre") or "").strip()
            href = str(fila.get("href") or "")
            if name == "available_appointments":
                # a slot row's href may carry the slot; the page is the service
                href = href.split("?", 1)[0].split("#", 1)[0]
                if not href.startswith("/service/"):
                    continue
            if nombre and href.startswith("/"):
                destinos.setdefault(text_fold.ascii_words(nombre), (nombre, {}))[1][href] = \
                    str(fila.get("centro") or "")
    for clave, (nombre, hrefs) in destinos.items():
        if not clave or clave not in respuesta_norm:
            continue
        if len(hrefs) == 1:
            add(nombre, next(iter(hrefs)))
            continue
        for texto_norm in (respuesta_norm, pedido_norm):
            del_centro = [h for h, c in hrefs.items() if _centro_nombrado(c, texto_norm)]
            if del_centro:
                if len(del_centro) == 1:
                    add(nombre, del_centro[0])
                break


def _enlaces_de_centros(texto, respuesta, add, lang):
    # A named centre or the emergency department may be answered without a
    # tool call. Resolve those destinations against the catalog in code.
    hay = text_fold.ascii_words(f"{texto or ''} {respuesta or ''}")
    try:
        from app.core import site_identity
        from app.patient_web import catalog
        from app.patient_web import site_centers
        centros_localizados = _centros_nombre(lang)
        for centro in catalog.centers():
            nombre = centro.get("name")
            slug = centro.get("slug")
            if not (nombre and slug):
                continue
            if text_fold.ascii_words(nombre) in hay:
                add(nombre, site_centers.center_href(slug))
            # The answer may name the centre in the CONVERSATION's language
            # (centros.name is translatable since 2026-09-11) — link that
            # spelling too, with its own label.
            localizado = centros_localizados.get(slug)
            if localizado and text_fold.ascii_words(localizado) in hay:
                add(localizado, site_centers.center_href(slug))
        if "guardia" in hay or "emergencia" in hay:
            hospital = str(site_identity.get("hospital") or "").strip()
            main_center = str(site_identity.get("main_center") or "").strip()
            if hospital and main_center:
                add(hospital, f"/center/{main_center}")
    except Exception:  # noqa: BLE001 — links are an enhancement
        pass


def _enlaces_de_secciones(respuesta, add, lang):
    """The sections the answer names in the conversation language; returns the
    destinations that got a link."""
    # A section the answer names IN THE CONVERSATION LANGUAGE gets its real
    # destination. One link per section: the first (longest) label that matches
    # wins, so an English answer gets "My requests" and not also a phantom
    # Spanish twin pointing at the same page.
    secciones = set()
    mencionado_i18n = _norm_i18n(respuesta)
    for etiqueta, href in _secciones_localizadas(lang):
        if href in secciones or _norm_i18n(etiqueta) not in mencionado_i18n:
            continue
        if add(etiqueta, href):
            secciones.add(href)
    return secciones


def _enlaces_de_navegacion(texto, respuesta, secciones, add, lang):
    intent = text_fold.ascii_words(texto)
    mentioned = text_fold.ascii_words(respuesta)
    # Strict content-link contract: if the assistant names a site section,
    # return the application-owned destination even when the model did not
    # call the matching search tool in that turn.
    if "/doctors" not in secciones and any(term in mentioned for term in
           ("medicos y profesionales", "directorio de medicos", "lista de profesionales")):
        add(_etiqueta_seccion("page.doctors.title",
                              "Médicos y profesionales", lang), "/doctors")
    if "/upload-order" not in secciones and "subi tu orden" in mentioned and _upload_order_offered():
        add(_etiqueta_seccion("nav.upload_order", "Subí tu orden", lang),
            "/upload-order")
    if "/centers" not in secciones and any(
            term in mentioned for term in ("centros de salud", "lista de centros")):
        add(_etiqueta_seccion("home.centers.heading",
                              "Centros de salud", lang), "/centers")
    if any(term in mentioned for term in ("estudios y diagnostico", "lista de estudios")):
        add(_etiqueta_seccion("nav.studies", "Estudios", lang), "/d/diagnostico")
    if any(term in mentioned for term in ("talleres y grupos", "lista de talleres")):
        add(_etiqueta_seccion("nav.groups", "Talleres", lang), "/d/grupos")
    if ("/upload-order" not in secciones and _upload_order_offered() and "orden" in intent and any(
            term in intent for term in ("sub", "adjunt", "archivo", "foto", "pdf"))):
        add(_etiqueta_seccion("nav.upload_order", "Subí tu orden", lang),
            "/upload-order")
    if "/account" not in secciones and any(term in intent for term in
           ("contrasena", "iniciar sesion", "ingresar", "mi cuenta")):
        add(_etiqueta_seccion("nav.sign_in", "Ingresar", lang), "/account")
    if "/my-requests" not in secciones and any(term in intent for term in
           ("cancelar", "mis turnos", "mis solicitudes", "cambiar la fecha",
            "reprogramar")):
        add(_etiqueta_seccion("nav.my_appointments",
                              "Mis turnos", lang), "/my-requests")


def enlaces_para(texto, respuesta, resultados_tools=None, limite=12, lang=None):
    """Build safe, app-owned links from catalog/tool data, never model URLs.

    `lang` is the CONVERSATION's language (chat_agent locks it to the first
    user message), which is not always the page's: someone browsing in Spanish
    can hold the chat in Portuguese. It decides which spelling of a section
    name the answer is searched for."""
    enlaces, add = _acumulador_de_enlaces()

    respuesta_norm = text_fold.ascii_words(respuesta)
    _enlaces_de_tools(resultados_tools, respuesta_norm, add, lang)
    _enlaces_de_servicios_nombrados(resultados_tools, respuesta_norm, add,
                                    text_fold.ascii_words(texto))
    _enlaces_de_paginas(resultados_tools, respuesta, add, lang)
    _enlaces_de_especialidades(respuesta_norm, add)
    _enlaces_de_centros(texto, respuesta, add, lang)
    secciones = _enlaces_de_secciones(respuesta, add, lang)
    _enlaces_de_navegacion(texto, respuesta, secciones, add, lang)
    try:
        limite = max(1, int(limite or 12))
    except (TypeError, ValueError):
        limite = 12
    if not enlaces:
        add(_etiqueta_seccion("chat.link_home", "Servicios y turnos", lang), "/")
    return enlaces[:limite]


# ---- tools ----------------------------------------------------------------------

# The person asked which days or hours a service attends: the code prints the
# page's weekly card under the answer (usability round 30, J1).
_HORARIO_ARG = {
    "type": "boolean",
    "description": ("true si la persona pregunta qué días u horarios atiende el servicio. "
                    "En el chat del sitio la aplicación imprime debajo de tu respuesta el "
                    "horario de la página, todos los días: no lo escribas vos, decí una sola "
                    "línea de entrada y lo que no sea horario. El resultado trae los días en "
                    "`semana`."),
}
# The person asked for the phone / WhatsApp / how to call a centre: the code
# writes the numbers the centre's page shows (usability round 31, J5).
_TELEFONO_ARG = {
    "type": "boolean",
    "description": ("true si la persona pregunta el teléfono, el WhatsApp o cómo llamar o "
                    "escribir al centro. La aplicación escribe debajo de tu respuesta los "
                    "números de la página del centro: no los escribas vos."),
}
# The age of the person the search is for, when the person said it: a walk-in
# sign that splits its hours by age reads only that person's group
# (usability round 37, P2). Read by the model in any language.
_EDAD_ARG = {
    "type": "integer",
    "description": ("Edad en años de la persona para quien es la búsqueda, solo si la "
                    "dijeron (ej. 'mi hijo de 6 años' → 6)."),
}
# The period and the part of the day the person asked slots for, read by the
# model in any language and passed as an argument: the code filters the cards
# by it and says first when it has nothing (usability round 32, J6: «tomorrow
# morning» started with today, «nächste Woche» got the cards of «morgen
# Vormittag»). No per-language word list decides it.
_PERIODOS_ARG = ("today", "tomorrow", "this_week", "next_week", "week_after_next")
_FRANJAS_ARG = ("morning", "afternoon")
# «any»: the person leaves the period or part of the day asked before (code
# review of round 34, finding 8); never a period of its own
_ANY = "any"
_PERIODO_ARG = {
    "type": "string", "enum": list(_PERIODOS_ARG) + [_ANY],
    "description": ("el período por el que la persona pregunta, en cualquier idioma: hoy, "
                    "mañana, esta semana, la semana que viene, la semana siguiente a esa "
                    "(week_after_next). Los horarios salen sólo de ese "
                    "período; si no hay ninguno, la aplicación lo dice y muestra los más "
                    "cercanos. La aplicación recuerda el período pedido antes: si la persona "
                    "ya no lo quiere («el primero que haya», «cualquier día»), pasá any. "
                    "Sin período pedido, no lo pases."),
}
_FRANJA_ARG = {
    "type": "string", "enum": list(_FRANJAS_ARG) + [_ANY],
    "description": ("la parte del día que la persona pide: morning (antes de las 13) o "
                    "afternoon (desde las 13); any si deja la que pidió antes. Sin parte "
                    "del día pedida, no lo pases."),
}
_FRANJA_DESDE_LAS = "13:00"
_OTROS_ARG = {
    "type": "boolean",
    "description": ("true cuando la persona pide OTROS horarios que los que ya vio en esta "
                    "conversación, en cualquier idioma («¿qué otros hay?», «andere Zeiten»). "
                    "La aplicación saca los que ya mostró; si no queda ninguno en el período, "
                    "lo dice primero."),
}
_ANTES_ARG = {
    "type": "boolean",
    "description": ("true cuando la persona pide algo MÁS TEMPRANO que lo que ya vio, en "
                    "cualquier idioma («¿hay algo antes?», «geht es auch früher?»). La "
                    "aplicación muestra sólo los horarios anteriores al primero mostrado, en "
                    "los días que la persona no descartó."),
}
_PRIMERO_ARG = {
    "type": "boolean",
    "description": ("true cuando la persona pide EL PRIMERO, el más temprano, del día, la "
                    "parte del día o el período que nombra, en cualquier idioma («el primero "
                    "de la mañana», «¿el primero del jueves?», «the earliest one on "
                    "Thursday»). Pasá también el día o la parte del día si los nombra. La "
                    "aplicación busca ese único horario y lo propone ella misma: no "
                    "escribas otra hora."),
}


def _shown_slots_of(sid, invocation):
    """`{(dia, hora)}` of the slot cards of service `sid` in the LAST slots
    answer of this conversation that showed that service's cards
    (`chat_store.chat_shown_slots`), while it is fresh (`PROPOSAL_TTL_S`), or
    an empty set off a conversation or when it cannot be read: «otros»
    excludes them (usability round 33, J6). Not every card ever shown: an
    answer from an hour ago, or two answers back, is no «those» of «other
    times than those» (code review of round 33, finding 8)."""
    inv = invocation or ToolInvocation()
    if not inv.channel or not inv.conversation_key:
        return set()
    try:
        respuestas = chat_store.chat_shown_slots(inv.channel, inv.conversation_key)
    except Exception:  # noqa: BLE001 — unknown counts as nothing shown
        return set()
    propio = f"/service/{sid}/"
    for respuesta in respuestas or []:
        suyas = {(str(c.get("dia") or "")[:10], str(c.get("hora") or "")[:5])
                 for c in respuesta.get("slots") or []
                 if c.get("servicio_id") == sid
                 or (not c.get("servicio_id") and propio in str(c.get("href") or ""))}
        if not suyas:
            continue
        at = respuesta.get("at")
        if at is None or clock_time() - at > PROPOSAL_TTL_S:
            return set()
        return suyas
    return set()


def _slot_search(sid, args, invocation, lang):
    """The search one availability answer of service `sid` is computed from
    (usability round 34, J3/J5/J6/J7): the model's arguments first, then the
    patient's own message of the turn, then what the conversation asked of
    this service before (`chat_slot_state`):

    - `excluidos`: the weekdays ruled out before or now («el viernes no
      puedo»), less any asked now («¿y el viernes?») or passed as `dia_semana`;
    - `periodo`: the argument, else the period the message names
      (`chat_facts._period_asked`, in the conversation's language), else the
      one asked before — a model call with no `periodo` after «nächste Woche»
      listed tomorrow (J6);
    - `franja`: the argument, else the part of the day the message names
      (`chat_slot_state.part_asked`), else the one asked before unless a new
      period or the first slot (`primero`) was asked (round 35, F4) — a bare
      weekday keeps it (code review of round 35, finding 6); the model's
      `"any"` drops it, and another service has a state of its own;
    - `dia`: the weekday passed, else the first the message asks; «other
      times» keeps the one asked before; a new period, or «earlier», drops it.

    Returns those plus `conversacion` = `(channel, key)` to keep it under."""
    from app.modules.chat import chat_facts
    canal, clave = chat_slot_state.conversation(invocation)
    estado = chat_slot_state.load(canal, clave, sid)
    mensaje = chat_slot_state.message()
    pedidos, fuera = chat_slot_state.weekdays_of(mensaje) if mensaje else ([], set())
    dia = args.get("dia_semana")
    if not (isinstance(dia, int) and not isinstance(dia, bool) and 0 <= dia <= 6):
        dia = None
    excluidos = {d for d in (estado.get("excluidos") or ()) if isinstance(d, int)}
    excluidos = (excluidos | fuera) - set(pedidos) - ({dia} if dia is not None else set())
    periodo = args.get("periodo") if args.get("periodo") in _PERIODOS_ARG else None
    if not periodo and mensaje and args.get("periodo") != _ANY:
        try:
            periodo = chat_facts._period_asked(mensaje, lang)
        except Exception:  # noqa: BLE001 — no period read from the message
            periodo = None
    nuevo_periodo = bool(periodo) and periodo != estado.get("periodo")
    # `periodo: "any"` / `franja: "any"`: the model clears what was asked
    # before (code review of round 34, finding 8)
    if args.get("periodo") != _ANY:
        periodo = periodo or (estado.get("periodo") if estado.get("periodo") in _PERIODOS_ARG else None)
    franja = args.get("franja") if args.get("franja") in _FRANJAS_ARG else None
    if not franja and mensaje and args.get("franja") != _ANY:
        # the part of the day the message names, read like its period
        # (usability round 35, F4)
        franja = chat_slot_state.part_asked(mensaje, lang)
    # the FIRST slot: the model's argument, or the message asking it — «bueno
    # dame el primero de la tarde del jueves» got the Thursday's list from a
    # call without `primero` (usability round 36, J7); read like the part of
    # the day, from the catalog's own phrases in a row (`chat_slot_state.
    # first_named`: «¿hay algo más temprano?» is an earlier time, not the first)
    primero = args.get("primero") in (True, "true") or bool(
        mensaje and args.get("primero") not in (False, "false") and args.get("antes") not in (True, "true")
        and chat_slot_state.first_named(mensaje, lang))
    if args.get("franja") != _ANY and not franja and not nuevo_periodo and not primero:
        # a new period, or the FIRST slot asked, that does not repeat it
        # leaves the part of the day asked before: «a la mañana» stayed on
        # «la semana siguiente» and on «¿el primero del jueves?» (F4). A bare
        # weekday follow-up keeps it: «¿Hay algo a la mañana?» then «¿y el
        # lunes?» is Monday morning (code review of round 35, finding 6)
        franja = estado.get("franja") if estado.get("franja") in _FRANJAS_ARG else None
    if dia is not None and mensaje and not pedidos and periodo and not _a_date_named(mensaje):
        # a weekday the patient never named is the model's, not the
        # patient's: over a named period it cut «¿y a la tarde?» after «la
        # semana que viene» to the three weekdays the model called one by
        # one, Saturday and Sunday gone (usability round 37, J3) — the
        # period's every allowed day stays, and a day ruled out stays out
        excluidos |= {d for d in (estado.get("excluidos") or ()) if isinstance(d, int)} & {dia}
        excluidos |= fuera & {dia}
        dia = None
    if dia is None and pedidos:
        dia = pedidos[0]
    if (dia is None and args.get("otros") in (True, "true") and not nuevo_periodo
            and isinstance(estado.get("dia"), int)):
        dia = estado["dia"]
    fecha = date_asked(mensaje) if mensaje else None
    if fecha is not None:
        # a date the patient names is that date: it replaces the weekday the
        # model passed or the one saved, and the period — «¿y el 22 a la
        # mañana?» got Friday's cards again (usability round 38, J2)
        dia, periodo = fecha.weekday(), None
        excluidos.discard(dia)
    return {"excluidos": excluidos, "periodo": periodo, "franja": franja, "dia": dia, "primero": primero,
            "fecha": fecha, "paciente": estado.get("paciente"), "mensaje": mensaje,
            "conversacion": (canal, clave)}


def date_asked(mensaje):
    """The concrete date the patient's message names («el 22», «el martes
    22», «el 4 de enero»), read by the chat's one date reader
    (`chat_agent._read_dates`): the first such day from today on, in the
    month named or else this month or the next. None when no date is named.

    In a slot search a lone number that is no clock and no quantity
    (`_read_numbers`: no hour, no unit after it), 1 to 31, is a day of the
    month too, but only right after an article (`_RE_DAY_ARTICLE`): «¿y el
    22 a la mañana?» has no month and no weekday, and the shared reader
    leaves it out so that a reply's «sí, el 20» stays a question of its own;
    «a las 9 o 10», «tipo 4», «2 turnos», «tiene 5» and «10 sesiones» name
    no day (code review of round 38, finding 1).

    A weekday named with the day is part of the date: «¿y el lunes 4?» said
    on Friday the 4th is the first 4th that is a Monday (finding 3); a day
    number no month ever pairs with that weekday names no date."""
    try:
        from app.modules.chat import chat_agent
        texto = str(mensaje or "")
        leidas = chat_agent._read_dates(texto)
        if not leidas:
            plano = text_fold.strip_accents(texto).lower()
            if len(plano) != len(texto):
                plano = texto.lower()
            sueltos = [int(texto[i:f]) for i, f, hora, _d in chat_agent._read_numbers(texto)
                       if hora is None and texto[i:f].isdigit()
                       and _RE_DAY_ARTICLE.search(plano[:i])
                       and not chat_agent._RE_AFTER_UNIT.match(plano[f:])]
            leidas = [(n, None, None) for n in sueltos[:1] if 1 <= n <= 31]
    except Exception:  # noqa: BLE001 — no date read: the weekday rules stand
        return None
    hoy = _hoy_local()
    for numero, mes, semana in leidas:
        # a weekday pairs with a given day number at least once in 28 months
        for k in range(28 if semana is not None else 13):
            anio, m = divmod(hoy.month - 1 + k, 12)
            if mes and m + 1 != mes:
                continue
            try:
                fecha = date(hoy.year + anio, m + 1, numero)
            except ValueError:
                continue
            if fecha >= hoy and (semana is None or fecha.weekday() == semana):
                return fecha
    return None


# The article a lone day number follows («el 22», «del 22», «le 22», «the
# 22nd»), over the folded text; «o», «tipo», a verb or nothing before it
# make it no day (code review of round 38, finding 1).
_RE_DAY_ARTICLE = re.compile(r"(?:^|[^\w])(?:el|del|le|du|il|dal|the|den|dem)\s+$")


def _earliest_shown(sid, invocation):
    """`(dia, hora)` an «earlier» search is before (round 34, J3): the
    proposal waiting, else the first card of this service's last answer."""
    canal, clave = chat_slot_state.conversation(invocation)
    if canal and clave:
        try:
            propuesta = chat_store.chat_metadata_get(canal, clave, "booking_proposal") or {}
        except Exception:  # noqa: BLE001
            propuesta = {}
        args = propuesta.get("args") or {}
        if args.get("service_id") == sid and _proposal_date(propuesta) and _proposal_clock(propuesta):
            h, m = _proposal_clock(propuesta)
            return _proposal_date(propuesta).isoformat(), f"{h:02d}:{m:02d}"
    vistos = _shown_slots_of(sid, ToolInvocation(channel=canal, conversation_key=clave))
    return min(vistos) if vistos else None


def person_of_the_search(usuario, sid, paciente=None, mensaje=None, guardado=None, a_cargo=None,
                         titular_fila=None):
    """The DNI of the person a search or a code-made proposal of service `sid`
    is for — the signed-in holder or one person in their care — or None when
    it is not clear. ONE rule for the availability answer's limit
    (`_limit_of`) and the code's proposal (`chat_agent._person_of_the_service`),
    in this order (code review of round 34, findings 6 and 7):

    1. `paciente`, the model's `patient_dni`, when it is the holder or one of
       their dependents;
    2. the ONE dependent the message names, by first name or by its link
       («para mi hijo»), as a whole word;
    3. `guardado`, the person this conversation's search of `sid` was for;
    4. the service's age range, by the booking's own rule
       (`booking_create._out_of_range`: an UNKNOWN age fits, as the booking
       takes it): the holder when only the holder fits, the one dependent
       when only that one fits, None when more than one fits or none does.
       A service without an age range is the holder's.

    `a_cargo` / `titular_fila`: the account's dependents and the holder's
    account row when the caller already read them (`_age_of_the_search`
    asks once per service of a search; code review of round 37, finding 8)."""
    titular = _ids.dni((usuario or {}).get("dni"))
    if not titular:
        return None
    try:
        if a_cargo is None:
            a_cargo = chat_store.list_dependents(titular)
        a_cargo = [d for d in (a_cargo or []) if _ids.dni(d.get("dni"))]
    except Exception:  # noqa: BLE001 — unread, the holder as before
        return titular
    propios = {titular} | {_ids.dni(d.get("dni")) for d in a_cargo}
    pedido = _ids.dni(paciente)
    if pedido and pedido in propios:
        return pedido
    plano = chat_slot_state._fold(mensaje)
    if plano and a_cargo:
        nombrados = []
        for d in a_cargo:
            palabras = {chat_slot_state._fold(d.get("nombre")).split(" ")[0], chat_slot_state._fold(d.get("vinculo"))}
            if any(p and re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", plano) for p in palabras):
                nombrados.append(_ids.dni(d.get("dni")))
        if len(set(nombrados)) == 1:
            return nombrados[0]
    guardado = _ids.dni(guardado)
    if guardado and guardado in propios:
        return guardado
    try:
        from app.modules.turnos import booking_create
        from app.patient_web import site_catalog
        edad = (site_catalog._service_by_id(str(sid or "")) or {}).get("edad")
        if not isinstance(edad, dict) or (edad.get("min") is None and edad.get("max") is None):
            return titular

        def _entra(persona):
            return not booking_create._out_of_range(
                booking_create._patient_age_years((persona or {}).get("nacimiento")), edad)

        fila = titular_fila if titular_fila is not None else chat_store.get_user(titular)
        entran = ([titular] if _entra(fila) else []) + [
            _ids.dni(d.get("dni")) for d in a_cargo if _entra(d)]
    except Exception:  # noqa: BLE001 — unread, the holder as before
        return titular
    return entran[0] if len(entran) == 1 else None


def _age_of_the_search(usuario, args):
    """`edad_de(sid)` for `_info_servicio`: the age of the person a search is
    for — the model's `patient_age` when it said one, else the birth date of
    `person_of_the_search` (the holder or the one person in their care the
    message names) — or None. A walk-in sign that splits its hours by age
    reads a child's group alone (usability round 37, P2).

    The account is read once per search, not once per service: its
    dependents and the holder's own row, whose birth date the session row
    may not carry (code review of round 37, finding 8: the holder's age was
    looked up on the session row, so it was always unknown)."""
    dicha = (args or {}).get("patient_age")
    if isinstance(dicha, int) and not isinstance(dicha, bool) and 0 <= dicha < 130:
        return lambda _sid: dicha
    leido = {}

    def _cuenta(titular):
        if "a_cargo" not in leido:
            try:
                leido["a_cargo"] = list(chat_store.list_dependents(titular) or [])
            except Exception:  # noqa: BLE001 — unread: nobody in care
                leido["a_cargo"] = []
            try:
                fila = chat_store.get_user(titular) or {}
            except Exception:  # noqa: BLE001 — unread: the session row
                fila = {}
            # the account row's birth date, the session's as a fallback
            leido["titular"] = dict(usuario or {}, **{k: v for k, v in fila.items() if v not in (None, "")})
        return leido["a_cargo"], leido["titular"]

    def edad_de(sid):
        try:
            from app.modules.turnos import booking_create
            titular = _ids.dni((usuario or {}).get("dni"))
            if not titular:
                return None
            a_cargo, fila = _cuenta(titular)
            dni = person_of_the_search(usuario, sid, (args or {}).get("patient_dni"), chat_slot_state.message(),
                                       a_cargo=a_cargo, titular_fila=fila)
            if not dni:
                return None
            gente = [fila] + a_cargo
            persona = next((p for p in gente if _ids.dni((p or {}).get("dni")) == dni), None)
            return booking_create._patient_age_years((persona or {}).get("nacimiento"))
        except Exception:  # noqa: BLE001 — unknown age, the whole sign as before
            return None
    return edad_de


def _limit_of(usuario, sid, dni=None):
    """The refusal a booking of `sid` would get now for the person searched
    for (`dni`, `person_of_the_search`; the signed-in patient when not given)
    («Ya tenés tu turno de X: …», with «Cambiar día u hora» on THAT turno),
    or None: an availability answer says it first, from the same rule the
    booking applies (`booking_limits.check`), never «check back later»
    (usability round 34, J7). The holder's own turno is no limit for a
    search for their child (code review of round 34, finding 6). A turno of
    a person in the holder's care is named by that person's first name,
    never «tu turno», and the answer says when the next one can be asked
    (usability round 35, F7)."""
    titular = str((usuario or {}).get("dni") or "").strip()
    dni = str(dni or titular).strip()
    if not dni:
        return None
    try:
        from app.core import i18n
        from app.modules.turnos import booking_create, booking_limits
        ok, info = booking_limits.check(dni, sid)
        if ok:
            return None
        quien = None
        if titular and _ids.dni(dni) != _ids.dni(titular):
            for d in (chat_store.list_dependents(titular) or []):
                if _ids.dni(d.get("dni")) == _ids.dni(dni):
                    quien = given_name(d.get("nombre")) or None
        limite = booking_create._limit_reached_response(
            info.get("limite"), info.get("abiertas"), sid, info.get("servicio_nombre"), dni, quien)
        # «after that visit» only over the ONE turno the refusal names (the
        # held branch, `turno_dia`): over «Ya tenés 2 turnos…» there is no
        # «that visit», and one visit frees no slot of many (code review of
        # round 35, finding 3)
        if isinstance(limite, dict) and limite.get("detalle") and "turno_dia" in limite:
            # without it, for the answer that offers to move that turno
            # instead (usability round 38, J1)
            limite["detalle_cambio"] = limite["detalle"].rstrip()
            limite["detalle"] = limite["detalle"].rstrip() + " " + i18n.t_or(
                "assistant.limit_next_after", "El próximo se puede pedir después de esa consulta.", i18n.active())
        return limite
    except Exception:  # noqa: BLE001 — the booking itself still checks
        return None


def _en_periodo(slots, periodo, franja, hoy=None):
    """The slots inside the asked period and part of the day (`_PERIODO_ARG`,
    `_FRANJA_ARG`); every slot when neither was asked or understood."""
    from app.modules.chat import chat_facts
    periodo = periodo if periodo in _PERIODOS_ARG else None
    franja = franja if franja in _FRANJAS_ARG else None
    if not periodo and not franja:
        return list(slots)
    desde = hasta = None
    if periodo:
        desde, hasta = chat_facts._period_days(periodo, hoy or _hoy_local())
    salida = []
    for slot in slots:
        dia, hora = str(slot.get("dia") or "")[:10], str(slot.get("hora") or "")[:5]
        if desde and not (desde.isoformat() <= dia <= hasta.isoformat()):
            continue
        if franja == "morning" and not hora < _FRANJA_DESDE_LAS:
            continue
        if franja == "afternoon" and hora < _FRANJA_DESDE_LAS:
            continue
        salida.append(slot)
    return salida


def _slots_of_the_message(lista, lang=None, info=None, sid=None):
    """The slots of a search result for the period and part of the day the
    patient's message of the turn names (`slots_of_the_request`); every slot
    off a chat turn or when it names neither. When a period was read and
    `info` (the search row) is given, the row says so: `periodo_filtrado`
    (the period's key) and `periodo_filtrado_vacio` (that period had none,
    the slots are the nearest) — the one source `chat_facts.period_lead`
    reads «no hay horarios libres <period>» from, never the cards' dates
    (code review of round 35, finding 2).

    The search is the availability answer's own (`_slot_search` of service
    `sid`): the period, the part of the day and the weekdays ruled out come
    from the message AND the conversation's search of that service — the
    search's cards brought back the Tuesday «los martes no puedo» had ruled
    out (usability round 36, J6). Ruled-out days leaving nothing keep every
    day, as the availability answer does.

    `(slots, whole_period)`: the weekday asked and «el primero» read as the
    availability answer reads them, and the one rule of when the cards list
    every day of the period (`_lists_the_whole_period`) — the search's
    cards answered «¿hay turno el martes?» and «el primero de la semana que
    viene» with the whole week (code review of round 36, finding 4)."""
    mensaje = chat_slot_state.message()
    if not mensaje or not lista:
        return lista, False
    try:
        busqueda = _slot_search(sid, {}, None, lang)
    except Exception:  # noqa: BLE001 — nothing read, every slot
        return lista, False
    periodo, franja, excluidos = busqueda["periodo"], busqueda["franja"], busqueda["excluidos"]
    dia, primero = busqueda["dia"], busqueda["primero"]
    if excluidos:
        lista = [t for t in lista if _weekday_of(t["dia"]) not in excluidos] or lista
    salida, vacio = slots_of_the_request(lista, periodo, franja, dia)[:2]
    if primero:
        salida = salida[:1]
    if periodo and isinstance(info, dict):
        info["periodo_filtrado"] = periodo
        info["periodo_filtrado_vacio"] = bool(vacio)
    return salida, _lists_the_whole_period(periodo, vacio, dia, primero)


def _a_date_named(mensaje):
    """Whether the patient's message names a date of the month («¿y el 10
    de diciembre a la tarde?»): the weekday the model passed for it is then
    the patient's day, not one the model made up (code review of round 37,
    finding 7). Read by the same date reader as the chat's replies
    (`chat_agent._read_dates`)."""
    try:
        from app.modules.chat import chat_agent
        return bool(chat_agent._read_dates(mensaje))
    except Exception:  # noqa: BLE001 — no date read: the weekday rule stands
        return False


def _lists_the_whole_period(periodo, vacio, dia_semana, primero):
    """The cards list every day of the period named (round 36, J3) — never
    when it was empty, a weekday was asked or «el primero» was: then they are
    that day's, or the one slot (code review of round 36, finding 4). One
    rule for the availability answer and the search's cards."""
    return bool(periodo) and not vacio and dia_semana is None and not primero


def slots_of_the_request(lista, periodo, franja, dia_semana=None):
    """`(slots, period_empty, part_empty, outside_period)`: the ONE filter of
    a slot search by what was asked, shared by the availability answer and
    the search's own cards (usability round 35, F1/F2/F4). The ladder:

    - the weekday asked (round 33 J5, round 34 J5): its first day with free
      times inside the period and part of the day, else inside the period
      (`part_empty`: said first), else outside the period in that part of
      the day, else anywhere (`outside_period`: the period had no such day,
      said first); with none, the nearest ones (`period_empty`). A morning
      found outside the period is no empty morning: the part of the day is
      dropped only when no step that keeps it had the weekday (code review
      of round 35, finding 5: «no hay a la mañana» over a morning card);
    - else the period and part of the day; else the period alone
      (`part_empty`: «no hay horarios a la mañana», said first, never the
      afternoon in silence); else every slot (`period_empty`, said first,
      round 32 J6)."""
    if dia_semana is not None:
        escalera = list(dict.fromkeys(((periodo, franja), (periodo, None), (None, franja), (None, None))))
        for pasos in escalera:
            ese = [t for t in _en_periodo(lista, *pasos) if _weekday_of(t["dia"]) == dia_semana]
            if ese:
                return ([t for t in ese if t["dia"] == ese[0]["dia"]], False,
                        bool(franja) and pasos[1] is None,
                        bool(periodo) and pasos[0] is None)
        return (_en_periodo(lista, periodo, franja) or lista), True, False, False
    if not (periodo or franja):
        return list(lista), False, False, False
    en_periodo = _en_periodo(lista, periodo, franja)
    if en_periodo:
        return en_periodo, False, False, False
    if franja and periodo:
        solo_periodo = _en_periodo(lista, periodo, None)
        if solo_periodo:
            return solo_periodo, False, True, False
    if franja and not periodo:
        return list(lista), False, True, False
    return list(lista), True, False, False


TOOLS = [
    {
        "name": "search_doctors",
        "title": "Buscar médicos y profesionales",
        "description": ("Busca médicos y profesionales de la red de salud activa "
                        "por nombre, apellido, especialidad o centro. Si "
                        "no encuentra el nombre, devuelve el directorio completo: "
                        "no hay que inferir una especialidad ni sugerir centros."),
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string",
                                     "description": "Nombre, apellido o especialidad; ej. 'Martínez', 'cardiólogo'."}},
            "required": ["query"],
        },
    },
    {
        "name": "search_services",
        "title": "Buscar servicios",
        "description": ("Busca en el catálogo de servicios del hospital y los CAPS "
                        "(especialidades, estudios, talleres). Devuelve cómo se "
                        "atiende cada uno: con turno pedible por acá, con orden "
                        "médica desde la web, o sin turno por orden de llegada. "
                        "`preparacion` (en la primera fila, y en available_appointments) "
                        "es lo que la página del servicio dice para "
                        "prepararse (qué llevar, antes de venir, ayuno): respondé "
                        "con eso cuando pregunten qué llevar o cómo ir."),
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string",
                                     "description": "Qué buscás: 'cardiología', 'ecografía', 'pediatra'…"},
                           "horario": _HORARIO_ARG, "telefono": _TELEFONO_ARG,
                           "patient_age": _EDAD_ARG},
            "required": ["query"],
        },
    },
    {
        "name": "available_appointments",
        "title": "Turnos disponibles",
        "description": ("Los próximos horarios elegibles de un servicio (los mismos "
                        "que ofrece la web). El primero es el más próximo, no el único."),
        "inputSchema": {
            "type": "object",
            "properties": {"service_id": {"type": "string"}, "horario": _HORARIO_ARG,
                           "telefono": _TELEFONO_ARG, "periodo": _PERIODO_ARG,
                           "franja": _FRANJA_ARG, "otros": _OTROS_ARG, "antes": _ANTES_ARG,
                           "primero": _PRIMERO_ARG, "patient_age": _EDAD_ARG,
                           "patient_dni": {"type": "string", "description": "DNI del hijo/a a cargo si la búsqueda es para él/ella"}},
            "required": ["service_id"],
        },
    },
    {
        "name": "request_appointment",
        "title": "Solicitar un turno",
        "description": ("Pide un turno a nombre del dueño de esta cuenta (o de un "
                        "hijo/a ya vinculado, pasando patient_dni). Con date+time "
                        "reserva ese horario; sin ellos, el hospital asigna y "
                        "'preference' (texto libre, ej. 'mañana temprano') lo "
                        "orienta. Si el servicio requiere orden médica, primero hay "
                        "que leerla con analyze_order y pasar el orden_token que "
                        "devuelve. La primera llamada propone el horario exacto; "
                        "no crea la solicitud. La persona debe responder Confirmar "
                        "en el chat o confirmar en el enlace web. Las reglas del "
                        "servicio pueden confirmarla automáticamente; nunca "
                        "apruebes una solicitud pendiente por decisión propia."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "date": {"type": "string", "description": "YYYY-MM-DD, de available_appointments"},
                "time": {"type": "string", "description": "HH:MM, de available_appointments"},
                "preference": {"type": "string", "description": "preferencia horaria en texto libre, si no se eligió un horario concreto"},
                "patient_dni": {"type": "string", "description": "DNI del hijo/a a cargo si el turno no es para el titular"},
                "orden_token": {"type": "string", "description": "token que devolvió analyze_order, si el servicio requiere orden médica"},
            },
            "required": ["service_id"],
        },
    },
    {
        "name": "my_requests",
        "title": "Mis turnos",
        "description": ("Las solicitudes de turno del dueño de esta cuenta (y de "
                        "sus hijos/as a cargo): servicio, centro, profesional, "
                        "`cuando` (día y hora como los muestran las páginas) y "
                        "`estado_texto` (el estado para mostrar, ya en el idioma "
                        "de la conversación; nunca cites `estado` crudo). En el "
                        "chat del sitio llamala para responder CUALQUIER pregunta "
                        "sobre los turnos del paciente: la aplicación imprime "
                        "debajo de tu respuesta la lista — los vigentes primero — "
                        "y vos no la repetís. Si la persona pregunta por UNO de la "
                        "lista que ya vio («el segundo», «ese»), pasá `cual`; si "
                        "pide el teléfono del centro de un turno, `telefono`; si "
                        "pregunta cuáles canceló, `cancelados`: la aplicación "
                        "escribe ese dato y no la lista."),
        "inputSchema": {"type": "object", "properties": {
            "anteriores": {"type": "boolean",
                           "description": "true si la persona pregunta también por los cancelados, rechazados o pasados"},
            "cual": {"type": "integer",
                     "description": "posición (1 = el primero) del turno de la última lista que la persona vio, cuando habla de uno solo"},
            "telefono": _TELEFONO_ARG,
            "cancelados": {"type": "boolean",
                           "description": "true si la persona pregunta qué turnos canceló"}}},
    },
    {
        "name": "cancel_request",
        "title": "Cancelar una solicitud",
        "description": "Ofrece el enlace para que el paciente confirme la cancelación de una solicitud propia. Nunca cancela por una decisión del modelo.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "whoami",
        "title": "Quién sos",
        "description": "La identidad de la cuenta autenticada (nombre, DNI, si tiene contacto/email cargado, personas a cargo) — para saber a quién se le está hablando antes de pedir un turno.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "my_lab_results",
        "title": "Resultados de laboratorio",
        "description": ("Los informes de laboratorio digitalizados del dueño de esta "
                        "cuenta (o de un hijo/a a cargo, pasando patient_dni), más "
                        "nuevo primero: tipo de estudio, resumen cauteloso y valores. "
                        "Un informe marcado sensible sólo informa su fecha: el médico "
                        "lo comenta en la consulta. Requiere sesión iniciada."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "patient_dni": {"type": "string", "description": "DNI del hijo/a a cargo si los resultados no son del titular"},
            },
        },
    },
    {
        "name": "analyze_order",
        "title": "Leer una orden médica",
        "description": ("Lee una imagen adjunta o el PDF de una orden médica con IA y devuelve "
                        "un orden_token para pasarle a request_appointment en "
                        "servicios que requieren orden. Sujeto a un enfriamiento "
                        "por persona: al superar la ráfaga inicial hay que esperar "
                        "cada vez más entre lecturas."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": _openai_file_schema(),
                "data_b64": {
                    "type": "string",
                    "description": ("alternativa compatible con otros clientes MCP: "
                                    "el archivo en base64 (puede traer el prefijo "
                                    "data:...;base64,)"),
                },
                "filename": {"type": "string"},
                "mime": {"type": "string", "description": "ej. image/jpeg, application/pdf"},
                "service_id": {"type": "string", "description": "el servicio para el que es la orden, si se sabe"},
            },
            "anyOf": [
                {"required": ["file"]},
                {"required": ["data_b64"]},
            ],
        },
        "_meta": {"openai/fileParams": ["file"]},
    },
]


# How many matches a search answers in full; the rest are named in
# `mas_resultados` (usability round 27, J1).
_SEARCH_ROWS = 10
# How many of the rest are named; beyond them the answer says how many more.
_SEARCH_TAIL = 15


def _fila_nombrada(s, centros, nombres=None):
    """A service named and nothing else: what the assistant needs to know it
    exists and to search it by name. Read off the catalog row, no agenda and
    no notice looked up — the tail of a wide search is as long as the catalog."""
    sid = s.get("id")
    return {
        "servicio_id": sid,
        "nombre": (nombres or {}).get(sid) or s.get("nombre"),
        "centro": centros.get(s.get("centro")) or s.get("centro"),
        "href": f"/service/{sid}",
    }


def _fila_corta(s, centros, nombres=None):
    """A service of the same group and center as a result row: its name and
    what decides whether it is for this person — how it is attended, whether
    it needs an order, its age limits, the title of its notice."""
    from app.patient_web import site_availability
    fila = _fila_nombrada(s, centros, nombres)
    fila["como_se_atiende"] = _como_se_atiende(s)
    fila["requiere_orden"] = s.get("modo") in ("solicitud_con_orden", "walkin_con_orden")
    fila["se_pide_por_aca"] = site_availability._offers_appointments(s)
    edad = s.get("edad") or {}
    if edad.get("min") is not None or edad.get("max") is not None:
        fila["edad"] = edad
    aviso = _aviso_de(s)
    if aviso and aviso.get("titulo"):
        fila["aviso"] = {"titulo": aviso["titulo"]}
    return fila


def _variantes_del_centro(filas, servicios, todos, nombres=None):
    """Each result row of a service that belongs to a group (`grupo`) names the
    other services of that group given at the SAME center
    (`variantes_en_este_centro`). A search by the specialty's word returned
    «Medicina general» at a center and not «Medicina general - Salud de la
    mujer» there, whose own words are others, and the assistant told the
    patient the center did not give it (usability round 27, J1). Rows already
    in the answer are not repeated. Returns the ids it named, so the caller
    does not name them a second time in the tail."""
    mostrados = {s.get("id") for s in servicios}
    variantes = set()
    por_grupo = {}
    for s in todos:
        grupo = text_fold.ascii_words(s.get("grupo"))
        if grupo and s.get("centro"):
            por_grupo.setdefault((s.get("centro"), grupo), []).append(s)
    for fila, s in zip(filas, servicios):
        grupo = text_fold.ascii_words(s.get("grupo"))
        hermanos = [h for h in por_grupo.get((s.get("centro"), grupo), ())
                    if h.get("id") not in mostrados] if grupo else []
        if hermanos:
            fila["variantes_en_este_centro"] = [
                {k: v for k, v in _fila_corta(h, {}, nombres).items() if k != "centro"}
                for h in sorted(hermanos, key=lambda h: text_fold.ascii_words(h.get("nombre")))]
            mostrados.update(h.get("id") for h in hermanos)
            variantes.update(h.get("id") for h in hermanos)
    return variantes


@_en_el_idioma_de_la_conversacion
@_una_lectura_de_avisos
def _tool_search(usuario, args, _invocation):
    consulta = text_fold.ascii_words(args.get("query"))
    if not consulta:
        return {"error": "decime qué buscás (ej. 'cardiología')"}
    from app.patient_web import catalog
    lang = _idioma_activo()
    centros = _centros_nombre(lang)
    es_activo = _es_activo(lang)
    servicios_todos = catalog.services()
    # {} en español: cada lookup de abajo degrada a s.get("nombre"), o sea el
    # camino de siempre — nada se traduce ni se recalcula por gusto.
    nombres_i18n = _nombres_localizados(servicios_todos, lang)
    stemmer = _catalog_stem if es_activo else _catalog_stem_en
    palabras = consulta.split()
    query_stems = [stemmer(p) for p in palabras]
    matches = []
    for s in servicios_todos:
        # palabras_excluidas (reunión municipal 2026-07-17): el servicio no
        # aparece en ESA búsqueda — mismo criterio que search.mjs.
        exc = [text_fold.ascii_words(e) for e in (s.get("palabras_excluidas") or []) if text_fold.ascii_words(e)]
        if exc and search_exclusions.is_excluded(consulta, palabras, exc):
            continue
        nombre_localizado = nombres_i18n.get(s.get("id")) or s.get("nombre")
        campos_hay = [s.get(k) or "" for k in
                      ("nombre", "palabras", "categoria", "cluster", "sede")]
        if nombre_localizado != s.get("nombre"):
            campos_hay.append(nombre_localizado)
        hay = text_fold.ascii_words(" ".join(str(c) for c in campos_hay)
                    + " " + (centros.get(s.get("centro")) or ""))
        if es_activo:
            # Camino de siempre — el contains literal ya alcanza porque la
            # consulta y el catálogo comparten el mismo idioma; the other
            # gender of a word counts as that word, whole (round 35, F9).
            tokens_hay = set(hay.split())
            gate = all(p in hay or _other_gender(p) in tokens_hay for p in palabras)
        else:
            # Un idioma no canónico necesita el gate por stem, no el contains
            # literal: "gynecologist" nunca es substring de "Gynecology". El
            # contains literal queda como alternativa (ej. "blood" SÍ aparece
            # tal cual en "Blood test").
            hay_stems = [stemmer(tok) for tok in hay.split()]
            gate = all(p in hay for p in palabras) or _stems_compatibles(query_stems, hay_stems)
        if gate:
            # ranked by the conversation's name AND the pack's own: a query
            # in the pack's language («Dermatología» under an English chat)
            # still puts that service first
            rank = 2
            for nombre in {nombre_localizado, s.get("nombre") or ""}:
                nombre_norm = text_fold.ascii_words(nombre)
                name_stems = [stemmer(p) for p in nombre_norm.split()]
                stem_hit = _stems_compatibles(query_stems, name_stems)
                rank = min(rank, 0 if nombre_norm.startswith(consulta) else (
                    1 if consulta in nombre_norm or stem_hit else 2))
            matches.append((rank, s))
    # Among equals, the name holding more of the person's own words (or
    # their other gender) leads: «castrar a mi perra» puts «Castración de
    # perro» above the cat's (usability round 35, F9).
    dichas = _words_said(args.get("query")) if es_activo else set()
    matches.sort(key=lambda x: (x[0], -len(dichas & set(text_fold.ascii_words(x[1].get("nombre")).split())),
                                text_fold.ascii_words(x[1].get("nombre"))))
    # Medical orders often contain a more specific wording than the public
    # catalogue.  For example, the generic hospital Ecografía service covers
    # "ecografía abdominal completa", while the catalogue deliberately does
    # not turn every clinical variant into a separate service.  Keep the
    # strict search above as the normal behaviour, then make a small,
    # explainable relaxation only when it found nothing: ignore generic
    # qualifiers and normalise the common abdomen/abdominal wording.
    #
    # This relaxation is Spanish-only by construction: it exists for text
    # extracted from a scanned medical order (analyze_order -> _tool_search),
    # and an order issued in this jurisdiction is always written in Spanish
    # regardless of the visitor's site language — see orientar_orden_anonima.
    if not matches and len(palabras) > 1:
        genericos = {
            "completa", "completo", "simple", "bilateral", "unilateral",
            "con", "sin", "contraste", "total", "frente", "perfil", "y",
            "ap", "pa", "lateral", "oblicua", "oblicuo", "derecha",
            "izquierda",
        }
        equivalencias = {
            "abdominal": "abdomen", "abdomino": "abdomen",
            "eco": "ecografia",
        }
        nucleos = [equivalencias.get(p, p) for p in palabras if p not in genericos]
        if nucleos:
            for s in servicios_todos:
                exc = [text_fold.ascii_words(e) for e in (s.get("palabras_excluidas") or []) if text_fold.ascii_words(e)]
                if exc and search_exclusions.is_excluded(consulta, nucleos, exc):
                    continue
                hay = text_fold.ascii_words(" ".join(str(s.get(k) or "") for k in
                                     ("nombre", "palabras", "categoria", "cluster", "sede"))
                            + " " + (centros.get(s.get("centro")) or ""))
                # `palabras` is a JSON list, so its string representation has
                # quotes and commas.  Tokenise it instead of splitting on
                # spaces; otherwise "abdomen'," fails to match "abdomen".
                hay_tokens = {
                    equivalencias.get(p, p)
                    for p in re.findall(r"[a-z0-9]+", hay)
                }
                if all(p in hay_tokens for p in nucleos):
                    # A public service whose name itself starts with the core
                    # study is the clearest default before more specialised
                    # variants such as paediatric ecography.
                    nombre = text_fold.ascii_words(s.get("nombre"))
                    rank = 0 if nombre.startswith(nucleos[0]) else 1
                    matches.append((rank, s))
            matches.sort(key=lambda x: (x[0], text_fold.ascii_words(x[1].get("nombre"))))
    # A centre the person names («un clínico en el hospital») is part of the
    # search: when it has matches, only its matches are listed (usability
    # round 34, J1). The centre words of the query alone matched anywhere;
    # the message's never reached the search. The town's own name («en
    # Pinamar») is where every centre is, so it names none here.
    from app.core import site_identity
    ciudad = set(text_fold.ascii_words(site_identity.get("city")).split())
    pedido = text_fold.ascii_words(f"{chat_slot_state.message() or ''} {args.get('query') or ''}")
    nombrados = centros_nombrados(" ".join(p for p in pedido.split() if p not in ciudad), lang)
    en_los_nombrados = [m for m in matches if m[1].get("centro") in nombrados]
    if en_los_nombrados:
        matches = en_los_nombrados
    services = [s for _, s in matches[:_SEARCH_ROWS]]
    edad_de = _age_of_the_search(usuario, args)
    # the preparation guide on the first row only: the one the model answers
    # «qué llevar» about (code review of round 44, finding 6)
    out = [_info_servicio(s, centros, con_slots=True, nombres=nombres_i18n, lang=lang, edad_de=edad_de,
                          guia=i == 0)
           for i, s in enumerate(services)]
    # The pack's informational pages (telemedicina, zoonosis, donar sangre…)
    # are answers too: a service search that finds none of them is not "no
    # results" for someone asking for one.
    paginas = _paginas_de_la_busqueda(
        consulta, palabras, query_stems, stemmer, es_activo, lang)
    if not out:
        if paginas:
            return {"resultados": [], "paginas": paginas}
        return {"resultados": [], "nota": "sin resultados; probá con otra palabra (ej. la especialidad)"}
    result = {"resultados": out, "total": len(matches)}
    if args.get("horario") in (True, "true"):
        # the person asked when it attends: the code prints the page's week
        # under the answer (chat_facts.hours_block, usability round 30, J1)
        result["pide_horario"] = True
    if args.get("telefono") in (True, "true"):
        result["pide_telefono"] = True
    ya = _variantes_del_centro(out, services, servicios_todos, nombres_i18n)
    # Never a silent cut: a match that did not fit is still named, once (a
    # sibling a row above already names is not), up to `_SEARCH_TAIL`; beyond
    # that the answer says how many more there are.
    resto = [s for _, s in matches[_SEARCH_ROWS:] if s.get("id") not in ya]
    if resto:
        result["mas_resultados"] = [
            _fila_nombrada(s, centros, nombres_i18n) for s in resto[:_SEARCH_TAIL]]
        if len(resto) > _SEARCH_TAIL:
            result["mas_resultados_sin_nombrar"] = len(resto) - _SEARCH_TAIL
    if paginas:
        result["paginas"] = paginas
    if all(item.get("requiere_orden") for item in out):
        result["puerta_de_entrada"] = _general_medicine_entry_path(
            servicios_todos, centros, nombres=nombres_i18n, lang=lang)
    return result


def _doctor_stem(palabra):
    palabra = text_fold.ascii_words(palabra)
    if len(palabra) >= 6 and palabra.endswith("s"):
        palabra = palabra[:-1]
    if len(palabra) >= 6 and palabra.endswith("ia"):
        palabra = palabra[:-2]
    elif len(palabra) >= 6 and palabra.endswith(("o", "a")):
        palabra = palabra[:-1]
    return palabra


def _other_gender(palabra):
    """The other grammatical gender of a Spanish word («gata» → «gato»,
    «perro» → «perra»): a rule, never a list; the same one as `otroGenero`
    in search.mjs. Only ever compared as a whole word."""
    m = re.match(r"^([a-z]{3,})([ao])(s?)$", palabra or "")
    return m.group(1) + ("o" if m.group(2) == "a" else "a") + m.group(3) if m else ""


def _words_said(query):
    """The words of the turn's message and the query, with their other gender
    (from four letters on: «de», «en», «la» name nothing)."""
    dichas = {p for p in text_fold.ascii_words(
        f"{chat_slot_state.message() or ''} {query or ''}").split() if len(p) >= 4}
    return dichas | {g for g in map(_other_gender, dichas) if g}


def _catalog_stem(palabra):
    palabra = text_fold.ascii_words(palabra)
    if len(palabra) >= 7 and palabra.endswith("s"):
        palabra = palabra[:-1]
    for suffix in ("amiento", "imiento", "aciones", "acion", "atorios",
                   "atorio"):
        if len(palabra) > len(suffix) + 3 and palabra.endswith(suffix):
            return palabra[:-len(suffix)]
    return _doctor_stem(palabra)


# English counterparts, selected by active language (chat_tools never touches
# search.js — this mirrors the SAME vocabulary decisions unit 2 makes there,
# implemented independently in Python since this matcher is a real duplicate,
# not a shared engine).
def _doctor_stem_en(palabra):
    palabra = text_fold.ascii_words(palabra)
    # British/American folding first, so both spellings collapse to one stem
    # before the plural/suffix rules run.
    palabra = (palabra.replace("paediatr", "pediatr")
                       .replace("gynaecolog", "gynecolog")
                       .replace("orthopaedic", "orthopedic")
                       .replace("haematolog", "hematolog"))
    if len(palabra) > 5 and palabra.endswith("ies"):
        return palabra[:-3] + "y"
    if len(palabra) > 6 and palabra.endswith("es") and palabra[-3] in "sxzh":
        return palabra[:-2]
    if len(palabra) >= 5 and palabra.endswith("s") and not palabra.endswith("ss"):
        return palabra[:-1]
    return palabra


def _catalog_stem_en(palabra):
    palabra = _doctor_stem_en(palabra)
    if palabra.endswith("ologist"):
        return palabra[:-len("ologist")] + "ology"
    if palabra.endswith("iatrician"):
        return palabra[:-len("iatrician")] + "iatrics"
    return palabra


_STOPWORDS_MEDICO_ES = {"dr", "dra", "doctor", "doctora", "medico", "medica",
                         "profesional", "hay", "esta", "atiende"}
_STOPWORDS_MEDICO_EN = {"dr", "doctor", "physician", "medic", "medical",
                        "professional", "is", "there", "a", "an", "the",
                        "does", "see", "sees", "available", "any"}
_TODOS_TOKENS = {"todos", "all"}


@_en_el_idioma_de_la_conversacion
def _tool_search_doctors(usuario, args, _invocation):
    consulta = text_fold.ascii_words(args.get("query"))
    lang = _idioma_activo()
    es_activo = _es_activo(lang)
    stopwords = _STOPWORDS_MEDICO_ES if es_activo else _STOPWORDS_MEDICO_EN
    palabras = [p for p in consulta.split() if p not in stopwords]
    from app.patient_web import catalog
    centros = _centros_nombre(lang)
    if not palabras or set(palabras) <= _TODOS_TOKENS:
        return {
            "resultados": [],
            "directorio_href": "/doctors",
            "nota": "consultá el directorio completo de médicos y profesionales",
        }
    medicos_todos = catalog.hospital_doctors()  # never the animal centers' own (Zoonosis)
    especialidades_i18n = _especialidades_localizadas(medicos_todos, lang)
    # _catalog_stem_en, no _doctor_stem_en: an English query for a doctor
    # ("gynecologist", "pediatrician") needs the SAME -ologist/-iatrician
    # folding as the service search, since `especialidad` is the same
    # translated vocabulary either way (_doctor_stem_en alone only folds
    # plurals/British spelling, not the profession-noun suffix).
    stemmer = _doctor_stem if es_activo else _catalog_stem_en
    matches = []
    for m in medicos_todos:
        if m.get("rol"):
            continue
        centro_texto = " ".join(
            centros.get(str((item or {}).get("centro") or ""), "")
            for item in (m.get("centros") or [])
        )
        especialidad_localizada = (especialidades_i18n.get(str(m.get("id") or ""))
                                    or m.get("especialidad"))
        campos = (m.get("nombre"), m.get("nombre_pila"), m.get("apellido"),
                  especialidad_localizada)
        hay = text_fold.ascii_words(" ".join(str(c or "") for c in campos) + " " + centro_texto)
        tokens_hay = [stemmer(p) for p in hay.split()]
        stems = [stemmer(p) for p in palabras]
        if all(any(h == p or (len(p) >= 4 and (h.startswith(p) or p.startswith(h)))
                   for h in tokens_hay) for p in stems):
            nombre = text_fold.ascii_words(m.get("nombre"))
            consulta_limpia = " ".join(palabras)
            rank = 0 if nombre == consulta_limpia else (
                1 if nombre.startswith(consulta_limpia) else
                2 if consulta_limpia in nombre else 3)
            matches.append((rank, m))
    matches.sort(key=lambda x: (x[0], text_fold.ascii_words(x[1].get("nombre"))))
    return {
        "resultados": [_info_medico(m, centros, especialidades=especialidades_i18n)
                       for _, m in matches[:10]],
        "total": len(matches),
        "directorio_href": "/doctors",
        "nota": ("sin coincidencias; ofrecé el directorio completo, no infieras "
                 "la especialidad ni sugieras centros")
        if not matches else "el directorio completo también está disponible",
    }


@_en_el_idioma_de_la_conversacion
@_una_lectura_de_avisos
def _tool_slots(usuario, args, _invocation, fijo=False):
    """`fijo`: a code-made search of a service the code fixed (the confirmed
    time that is gone, a row of the order's reading), never redirected to
    the page's service (code review of round 39, finding 2)."""
    sid = str(args.get("service_id") or "").strip()
    # written on a service page: that service is the subject of the search
    # when it differs from the conversation's (usability round 39, D1)
    from app.modules.chat import chat_page
    pagina = chat_page.subject(sid, *chat_slot_state.conversation(_invocation), chat_slot_state.message(),
                               fijo=fijo)
    if pagina != sid:
        sid = pagina
        args = dict(args, service_id=sid)
    from app.patient_web import site_availability, site_catalog
    s = site_catalog._service_by_id(sid)
    if not s:
        return {"error": f"no existe el servicio '{sid}' — buscalo con search_services"}
    lang = _idioma_activo()
    centros = _centros_nombre(lang)
    info = _info_servicio(s, centros, lang=lang, edad_de=_age_of_the_search(usuario, args))
    if args.get("horario") in (True, "true"):
        info["pide_horario"] = True
    if args.get("telefono") in (True, "true"):
        info["pide_telefono"] = True
    if not site_availability._offers_appointments(s):
        info["nota"] = _nota_sin_reserva(s)
        return info
    if site_availability._opens_same_day(s):
        info["nota"] = ("se atiende por orden de llegada, pero el listado del día se "
                        "abre y se puede reservar SÓLO para hoy")
    slots = _slots_de(s)
    if s.get("modo") == "solicitud_con_orden":
        info["nota"] = ("requiere orden médica: leela con analyze_order y pasá el "
                        "orden_token a request_appointment (o subila en la web) — "
                        + _base_url() + f"/service/{sid}/book")
    if not slots:
        info["turnos"] = []
        # an agenda that opens later: the page says when, and so does the
        # chat — never a request it cannot file (usability round 44, E)
        from app.modules.chat import chat_opening
        paso = chat_opening.opens_reply(s, sid, lang)
        if paso:
            # the whole reply — service, centre, date, the page's next step
            # (usability round 45, J3); `habilita_paso` is the code's copy
            info["habilita"] = paso["texto"]
            info["habilita_paso"] = paso
            info["nota"] = ("todavía no hay turnos: decí exactamente `habilita`; no ofrezcas "
                            "pedir el turno ahora")
            if s.get("modo") == "solicitud_con_orden":
                # the order is still needed when they open (code review of
                # round 44, finding 2: this branch dropped it)
                info["nota"] += "; decí también que requiere orden médica"
            return info
        info["nota"] = info.get("nota") or ("sin agenda publicada: pedí el turno igual "
                                            "(request_appointment con 'preference') y el centro confirma la fecha")
        return info
    busqueda = _slot_search(sid, args, _invocation, lang)
    periodo, franja, dia_semana = busqueda["periodo"], busqueda["franja"], busqueda["dia"]
    # the weekdays the patient ruled out in this conversation stay out of
    # every answer of this service (usability round 34, J3); when they leave
    # nothing, the nearest ones stay and the answer says so — never «nothing
    # for now» over a service with free times (code review of round 34,
    # finding 4)
    excluidos = busqueda["excluidos"]
    if excluidos:
        sin_ellos = [t for t in slots if _weekday_of(t["dia"]) not in excluidos]
        if sin_ellos:
            slots = sin_ellos
        else:
            info["excluidos_vacio"] = True
    if args.get("antes") in (True, "true"):
        # «¿o más temprano?» (round 34, J3): before the proposal waiting, else
        # before the first card of this service's last answer
        tope = _earliest_shown(sid, _invocation)
        if tope:
            antes = [t for t in slots if (str(t["dia"])[:10], str(t["hora"])[:5]) < tope]
            if antes:
                slots = antes
                # «earlier» leaves the part of the day, and the period too
                # when nothing earlier is in it: «¿hay algo antes?» after «la
                # semana que viene» read the week again and said it was empty
                # (code review of round 34, finding 8)
                franja = None
                if periodo and not _en_periodo(antes, periodo, None):
                    periodo = None
            else:
                info["nada_antes"] = True
    if periodo or franja:
        info["periodo"], info["franja"] = periodo, franja
    # the person searched for (code review of round 34, finding 6): their
    # limit, never the holder's for a search for the child; nobody clear, no
    # limit said (the booking still checks it)
    paciente = person_of_the_search(usuario, sid, args.get("patient_dni"), busqueda["mensaje"],
                                    busqueda["paciente"])
    limite = _limit_of(usuario, sid, paciente) if paciente else None
    fecha = busqueda.get("fecha")
    if limite:
        info["limite_turnos"] = limite
        # the cards are where to MOVE the turno held: never its own day
        # (usability round 35, F7: the change offered the same Tuesday) —
        # unless the patient names that very date: then only the held slot
        # itself is out, never the rest of the day asked for (code review
        # of round 38, finding 8)
        if fecha is not None:
            propio = (limite.get("turno_dia"), str(limite.get("turno_hora") or "")[:5])
            otro_dia = [t for t in slots if (str(t.get("dia"))[:10], str(t.get("hora") or "")[:5]) != propio]
        else:
            otro_dia = [t for t in slots if str(t.get("dia"))[:10] != limite.get("turno_dia")]
        if otro_dia:
            slots = otro_dia
    if fecha is not None:
        # the date named (round 38, J2): its own slots; none, the nearest
        # ones after it on ANY weekday — the date's weekday no longer holds
        # them to the same weekday a week later (code review of round 38,
        # finding 2) — and the answer says first that the date has none
        del_dia = [t for t in slots if str(t.get("dia"))[:10] == fecha.isoformat()]
        if del_dia:
            slots = del_dia
        else:
            info["fecha_sin_turnos"] = fecha.isoformat()
            slots = [t for t in slots if str(t.get("dia"))[:10] > fecha.isoformat()] or slots
            dia_semana = None

    def _filtrados(lista):
        """(the slots of the weekday or period asked, whether that was empty)."""
        salida, vacio, sin_franja, fuera = slots_of_the_request(lista, periodo, franja, dia_semana)
        if sin_franja:
            info["franja_vacia"] = True
        if fuera:
            # the weekday's day came from after the period (code review of
            # round 35, finding 5): said first, never «no morning»
            info["dia_fuera_del_periodo"] = True
        return salida, vacio

    # how many free slots the question has, before «otros» leaves any out
    # (code review of round 33, finding 8: the total is the unfiltered one)
    total = len(_filtrados(slots)[0])
    info.pop("franja_vacia", None)
    info.pop("dia_fuera_del_periodo", None)
    primero = busqueda["primero"]
    if primero:
        # «el primero de la mañana», «¿el primero del jueves?» (round 35, F3):
        # the earliest free slot of what was asked, shown or not — asked by
        # the argument or by the message itself (round 36, J7)
        info["primero"] = True
    elif args.get("otros") in (True, "true"):
        # «¿qué otros horarios hay?» (usability round 33, J6): the slots of
        # this service's last fresh answer are out (`_shown_slots_of`); what
        # is left is filtered as usual, and an empty period is said first.
        # Nothing else at all: the shown ones again, and the answer says
        # there are no OTHER times (`mismos`), never an empty answer.
        vistos = _shown_slots_of(sid, _invocation)
        restantes = [t for t in slots
                     if (str(t.get("dia") or "")[:10], str(t.get("hora") or "")[:5]) not in vistos]
        info["otros"] = True
        if restantes:
            slots = restantes
        else:
            info["mismos"] = True
    slots, vacio = _filtrados(slots)
    if vacio:
        info["periodo_vacio"] = True
    cambia = None
    if limite and limite.get("detalle_cambio") and slots and all(busqueda["conversacion"]):
        # ONE turno holds the limit: the answer offers to move it to the
        # first slot of what was asked (`chat_agent._first_as_proposal` makes
        # it the change proposal a «sí» carries out) and every card moves it
        # too — never «the next one after that visit» over cards that book a
        # second turno the limit refuses (usability round 38, J1)
        cambia = (_held_to_move(usuario, sid, paciente)[1] or {}).get("id")
        if cambia:
            info["limite_turnos"] = dict(limite, detalle=limite["detalle_cambio"])
            info["cambio"] = True
            # which turno the cards move: the code's proposal over them moves
            # THAT one for its own person, or none (code review of round 38,
            # finding 5)
            info["cambia"] = cambia
    if primero:
        slots = slots[:1]
    if dia_semana is not None:
        # the weekday asked: found (its cards lead with it) or not (the
        # nearest ones, said first) — the code writes that line, never the
        # model (round 34, J2/J5)
        info["dia_semana_pedido"] = dia_semana
        if not vacio:
            info["dia_pedido"] = str(slots[0]["dia"])[:10]
    if excluidos:
        info["dias_excluidos"] = sorted(excluidos)
    chat_slot_state.save(*busqueda["conversacion"], sid, excluidos, periodo, franja, dia_semana,
                         paciente=paciente, pagina=chat_page.service())
    # a named period lists every day of it with free times (round 36, J3)
    todo_el_periodo = _lists_the_whole_period(periodo, vacio, dia_semana, primero)
    info["turnos"] = _con_agenda(info, s, _turnos_humanos(slots, todo_el_periodo),
                                 (_invocation or ToolInvocation()).language)
    for turno in info["turnos"]:
        turno["href"] = (
            _base_url().rstrip('/') + f'/service/{sid}/book?slot={turno.get("dia")}T{turno.get("hora")}')
        if cambia:
            turno["href"] = _base_url().rstrip('/') + f'/service/{sid}/book?' + urlencode(
                {'slots': 1, 'change': cambia, 'slot': f'{turno.get("dia")}T{turno.get("hora")}'})
    info["total_turnos_disponibles"] = total
    info["nota"] = info.get("nota") or (
        ("opciones variadas de cada día del período pedido" if todo_el_periodo
         else "opciones iniciales variadas de los primeros dos días") + ", evitando repetir "
        "las mismas horas cuando hay alternativas; copiá `etiqueta` tal como "
        "está. Hay más horarios "
        "si la persona necesita otro. Nada queda reservado hasta que la persona confirma la propuesta de request_appointment")
    return info


_CONFIRM_WORDS = ('confirmar', 'confirmo', 'si confirmo', 'confirm', 'yes confirm')


def _confirm_fold(text):
    """A reply folded for the confirmation match in any script: NFKC, case and
    accents gone, spaces collapsed, punctuation and quotes («», 「」, “”, «!»,
    «。») trimmed from both ends. Every letter stays, Cyrillic and CJK too
    (ascii_words deletes them, so «confirm» + a refusal in another script read
    as «confirm»), and so does an emoji: «Confirmar ❌» is not a confirmation."""
    folded = " ".join(text_fold.strip_accents(
        unicodedata.normalize("NFKC", str(text or "")).casefold()).split())
    return folded.strip("".join({c for c in folded if unicodedata.category(c)[0] in "PZ"}))


# Usability round 30, J7 → round 32, J1/J4: how a reply to a pending proposal
# is read. Round 30 and 31 booked only when EVERY word of the reply was on a
# list (yes words, courtesies, fillers, the proposal's own words), so every
# natural yes with one unlisted word («reservame», «me») was read as a no and
# the model went on to claim a booking that was never made (round 32, J1).
#
# The rule since round 32 decides by what the reply does NOT contain: a reply
# books when it holds a yes of the conversation's language (or ok/okay, or a
# button word) and none of these — a question mark, a symbol, another clock,
# day, weekday or month (`_names_another_slot`), another centre
# (`_names_another_place`), or a word that refuses or hedges (`_NOT_A_YES`).
#
# Code review of round 30, 6: only the yes-words of the CONVERSATION'S language
# count («ja ja» is a laugh in Spanish, a yes in German; «Yes, please» in a
# Spanish conversation is not read), plus ok/okay everywhere and the button
# words (`_CONFIRM_WORDS`, `ai.booking.confirm_word`). Russian and Ukrainian
# as escapes (no Cyrillic outside locales/).
_YES_ANY_LANGUAGE = ('ok', 'okay')
_YES_BY_LANGUAGE = {
    'es': ('si', 'dale', 'okey', 'oka', 'confirmar', 'confirmo', 'confirma',
           'confirmado', 'confirmada', 'claro', 'perfecto', 'listo', 'acuerdo', 'vale'),
    'en': ('yes', 'yeah', 'yep', 'sure', 'confirm', 'confirmed', 'fine', 'great'),
    'pt': ('sim', 'confirme', 'confirmo', 'perfeito', 'beleza', 'certo'),
    'fr': ('oui', 'confirmer', 'parfait', 'accord'),
    'it': ('si', 'confermo', 'confermare', 'conferma', 'confermato', 'certo', 'perfetto', 'bene',
           'accordo'),
    'de': ('ja', 'bestatigen', 'bestatige', 'bestatigt', 'genau', 'gerne', 'gern', 'klar', 'passt'),
    # ru: da, podtverzhdayu, podtverdit', khorosho, konechno, ok
    'ru': (
    '\u0434\u0430', '\u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0430\u044e',
    '\u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u044c',
    '\u0445\u043e\u0440\u043e\u0448\u043e', '\u043a\u043e\u043d\u0435\u0447\u043d\u043e', '\u043e\u043a',
    ),
    # uk: tak, pidtverdzhuyu, pidtverdyty, dobre, zvisno
    'uk': (
    '\u0442\u0430\u043a', '\u043f\u0456\u0434\u0442\u0432\u0435\u0440\u0434\u0436\u0443\u044e',
    '\u043f\u0456\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u0438',
    '\u0434\u043e\u0431\u0440\u0435', '\u0437\u0432\u0456\u0441\u043d\u043e',
    ),
    'ja': ('はい', 'ええ', '確定', '確定する', '確定します', '了解', '了解です', 'お願いします'),
    'zh': ('是', '是的', '好', '好的', '确认', '確認', '可以', '行', '对'),
}
# every yes-word of every language, flat (kept for its readers)
_YES_WORDS = _YES_ANY_LANGUAGE + tuple(
    w for palabras in _YES_BY_LANGUAGE.values() for w in palabras)
# the button words count as a yes in any language, never their «si»/«yes»
_CONFIRM_TOKENS = ('confirmar', 'confirmo', 'confirm')
_QUESTION_MARKS = ('?', '¿', '？')
# The one word list the reading cannot avoid: a negation, a hedge («pero»,
# «capaz», «later»), «another», «also», «wait» or «cancel» changes what a yes
# means and has no structural mark — a question has «?», another slot has its
# numbers, another centre its name, a refusal only its words. Kept here in ONE
# place for the ten languages and read across all of them (a patient may
# refuse in another language than the conversation's: «confirm» + a Russian
# «no»). Latin and Cyrillic match as whole words; Japanese and Chinese, which
# have no spaces, as substrings (`_NOT_A_YES_CJK`).
_NOT_A_YES = {
    'es': ('no', 'ni', 'nunca', 'pero', 'mejor', 'otro', 'otra', 'otros', 'otras', 'tambien',
           'ademas', 'despues', 'luego', 'quizas', 'quiza', 'capaz', 'tal', 'espera', 'espere',
           'cambiar', 'cambio', 'cambia', 'aunque', 'sino', 'todavia', 'pienso', 'pensar',
           'pensarlo', 'cancelar', 'cancela', 'prefiero', 'tarde'),
    'en': ('no', 'not', 'nope', 'never', 'don', 'dont', 'didn', 't', 'but', 'maybe', 'perhaps',
           'later', 'another', 'other', 'else', 'instead', 'wait', 'rather', 'change',
           'cancel', 'prefer', 'earlier', 'think', 'yet', 'though', 'although'),
    'pt': ('nao', 'nem', 'mas', 'melhor', 'outro', 'outra', 'tambem', 'depois', 'talvez',
           'espera', 'mudar', 'cancelar', 'prefiro', 'ainda'),
    'fr': ('non', 'pas', 'ne', 'mais', 'plutot', 'autre', 'aussi', 'apres', 'peut',
           'attendez', 'attends', 'changer', 'annuler', 'prefere'),
    'it': ('no', 'non', 'ma', 'meglio', 'altro', 'altra', 'anche', 'dopo', 'forse', 'aspetta',
           'cambiare', 'annullare', 'preferisco', 'ancora'),
    'de': ('nein', 'nicht', 'kein', 'keine', 'aber', 'lieber', 'besser', 'andere', 'anderer',
           'anderen', 'auch', 'spater', 'vielleicht', 'warte', 'moment', 'absagen', 'stornieren',
           'doch'),
    # ru: net, ne, no, luchshe, drugoy, pozzhe, mozhet, podozhdi, tozhe, otmena
    'ru': ('\u043d\u0435\u0442', '\u043d\u0435', '\u043d\u043e', '\u043b\u0443\u0447\u0448\u0435',
           '\u0434\u0440\u0443\u0433\u043e\u0439', '\u043f\u043e\u0437\u0436\u0435',
           '\u043c\u043e\u0436\u0435\u0442', '\u043f\u043e\u0434\u043e\u0436\u0434\u0438',
           '\u0442\u043e\u0436\u0435', '\u043e\u0442\u043c\u0435\u043d\u0430'),
    # uk: ni, ne, ale, krashche, inshyy, piznishe, mozhlyvo, zachekay, tezh
    'uk': ('\u043d\u0456', '\u043d\u0435', '\u0430\u043b\u0435', '\u043a\u0440\u0430\u0449\u0435',
           '\u0456\u043d\u0448\u0438\u0439', '\u043f\u0456\u0437\u043d\u0456\u0448\u0435',
           '\u043c\u043e\u0436\u043b\u0438\u0432\u043e', '\u0437\u0430\u0447\u0435\u043a\u0430\u0439',
           '\u0442\u0435\u0436'),
}
_NOT_A_YES_CJK = ('いいえ', 'でも', 'ちょっと', '別', '後で', 'やめ', 'キャンセル', '違', 'まだ', 'ません',
                  '不', '别', '但是', '可是', '换', '改', '以后', '再说', '取消', '等等', '还没')
# «today» and «tomorrow» name a day as surely as a date does: one table, the
# day offset → its word in each language (ru/uk «zavtra», «sohodni»/«segodnya»).
_RELATIVE_DAYS = {
    0: ('hoy', 'today', 'hoje', 'aujourd', 'oggi', 'heute',
        '\u0441\u0435\u0433\u043e\u0434\u043d\u044f', '\u0441\u044c\u043e\u0433\u043e\u0434\u043d\u0456',
        '今日', '今天'),
    1: ('manana', 'tomorrow', 'amanha', 'demain', 'domani', 'morgen',
        '\u0437\u0430\u0432\u0442\u0440\u0430', '明日', '明天'),
}


def _not_a_yes_words():
    return {_confirm_fold(w) for palabras in _NOT_A_YES.values() for w in palabras}


def refuses(text):
    """True when a reply holds a negation or a hedge in any shipped language
    (`_NOT_A_YES`): «no, ese no», «sí, pero más tarde», «nein», «不要». Every
    symbol and emoji is read as a space first: «No, gracias 😊» refuses (code
    review of round 32, finding 3)."""
    reply = _confirm_fold(text)
    if any(w in reply for w in _NOT_A_YES_CJK):
        return True
    reply = "".join(" " if unicodedata.category(c)[0] in "SC" else c for c in reply)
    palabras = _confirm_tokens(reply) or ()
    return bool(set(palabras) & _not_a_yes_words())


def _proposal_date(propuesta):
    args = (propuesta or {}).get('args') or {}
    try:
        return date.fromisoformat(str(args.get('date') or args.get('dia') or '')[:10])
    except (TypeError, ValueError):
        return None


def _proposal_clock(propuesta):
    """`(hour, minutes)` of the proposal as ints, or None."""
    args = (propuesta or {}).get('args') or {}
    m = re.match(r'\s*(\d{1,2})\D?(\d{2})', str(args.get('time') or args.get('hora') or ''))
    return (int(m.group(1)), int(m.group(2))) if m else None


_RE_REPLY_CLOCK = re.compile(r'(?<!\d)(\d{1,2})\s*[:.h]\s*(\d{2})(?!\d)')
_RE_REPLY_DAY_MONTH = re.compile(r'(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?!\d)')
# a number said as an hour: «a las 12», «at 12», «um 12», «12 hs», «12 pm»
_RE_REPLY_HOUR = re.compile(
    r'(?:\b(?:a la|a las|las|at|um|alle|as|a)\s+(\d{1,2})(?!\d))'
    r'|(?:(?<!\d)(\d{1,2})\s*(?:hs|hrs|horas|h|uhr|am|pm)\b)')


def _names_another_day(plano, fecha):
    """True when a folded reply names a weekday, «today» or «tomorrow» that is
    not the day of `fecha` (round 32: «sí, el lunes» over a Wednesday)."""
    palabras = set(re.findall(r'\w+', plano))
    try:
        from app.modules.chat import chat_agent
        for palabra, pos in chat_agent._day_words().items():
            if pos != fecha.weekday() and palabra in palabras:
                return True
    except Exception:  # noqa: BLE001 — the numbers alone still read
        pass
    hoy = _hoy_local()
    for desfase, nombres in _RELATIVE_DAYS.items():
        if (fecha - hoy).days == desfase:
            continue
        for nombre in nombres:
            n = _confirm_fold(nombre)
            if n in palabras or (not n.isascii() and n in plano):
                return True
    return False


def _weekday_of(dia):
    """0 (Monday)..6 of an ISO day, or None."""
    try:
        return date.fromisoformat(str(dia or "")[:10]).weekday()
    except ValueError:
        return None


def day_named_instead(text, propuesta):
    """The weekday (0 = Monday) a reply names that is not the waiting
    proposal's, the first one written, or None (usability round 33, J5).

    Only the closed class of weekday names of the shipped languages
    (`chat_agent._day_words`, read from the `date.day.*` catalogs): «mañana»
    is «tomorrow» and «morning» at once, so the relative days stay with the
    model's `periodo` argument."""
    fecha = _proposal_date(propuesta)
    if fecha is None:
        return None
    # a day the reply turns down is no day asked (code review of round 33,
    # finding 5): «El jueves no puedo, ¿hay algo el viernes?» asks Friday; a
    # question asks its day, denial or not (review of round 34, finding 1) —
    # the one reading of `chat_slot_state.weekdays_of`
    pedidos, _fuera = chat_slot_state.weekdays_of(text)
    return next((pos for pos in pedidos if pos != fecha.weekday()), None)


# where a reply's clauses part, on folded text: a stop or an adversative
_RE_DAY_CLAUSE = re.compile(r'[,;.!?¿¡]|\b(?:pero|but|aber|mais|ma|mas|sondern)\b')


def asks_something_else_that_day(text):
    """True when a reply that names a weekday asks about that day's hours,
    phone or price («¿el viernes hasta qué hora atienden?», «is there a phone
    for Friday?»): a question for the model, never a new slot search (code
    review of round 33, finding 5)."""
    from app.modules.chat import chat_facts
    plano = _RE_SLOT_NOUNS.sub(' ', _confirm_fold(text))
    return bool(chat_facts._RE_HOURS_ASK.search(plano) or _RE_CONTACT_OR_PRICE.search(plano))


# the first-person possessives of the ten shipped languages, a closed
# grammatical class: «mi turno del lunes», «my Monday appointment», «mein
# Termin am Montag» speak of a turno the patient holds (ru moy, moya, moi,
# moe; uk miy, moya, moyi, moye; ja watashi no; zh wo de)
_POSSESSIVES_1P = (
    # (fr «mes» left out: it is «month» in Spanish)
    'mi', 'mis', 'my', 'meu', 'minha', 'meus', 'minhas', 'mon', 'ma', 'mio', 'mia', 'miei', 'mie',
    'mein', 'meine', 'meinen', 'meinem', 'meiner',
    '\u043c\u043e\u0439', '\u043c\u043e\u044f', '\u043c\u043e\u0438', '\u043c\u043e\u0435',
    '\u043c\u0456\u0439', '\u043c\u043e\u0457', '\u043c\u043e\u0454',
    '私の', '我的')
_POSSESSIVES_RE = []


def _re_possessive():
    if not _POSSESSIVES_RE:
        from app.modules.chat import chat_slot_state
        partes = []
        for palabra in sorted({chat_slot_state._fold(p) for p in _POSSESSIVES_1P}, key=len, reverse=True):
            if any(ord(c) >= 0x3000 for c in palabra):
                partes.append(re.escape(palabra))
            else:
                partes.append(r'(?<!\w)' + re.escape(palabra) + r'(?!\w)')
        _POSSESSIVES_RE.append(re.compile('|'.join(partes)))
    return _POSSESSIVES_RE[0]


def _day_of_the_turno(fila):
    """The date of a held turno's time in the installation's timezone, or
    None."""
    from app.core import tz
    valor = fila.get('turno_dt') or fila.get('turno_pedido')
    try:
        if isinstance(valor, datetime):
            cuando = valor
        elif isinstance(valor, date):
            return valor
        else:
            cuando = datetime.fromisoformat(str(valor or '').strip())
    except ValueError:
        return None
    if cuando.tzinfo is None:
        cuando = cuando.replace(tzinfo=tz.tzinfo())
    return cuando.astimezone(tz.tzinfo()).date()


def about_a_held_turno(usuario, text, sid=None):
    """True when a message naming a weekday speaks of a turno the patient
    already holds — «Cancelá mi turno del lunes», «Mi turno es el lunes, ¿qué
    tengo que llevar?» — and not of the slots of the search: a question for
    the model, never a new slot search (code review of round 34, finding 3).

    Two signs, neither a vocabulary: a first-person possessive in the clause
    that names the day (`_POSSESSIVES_1P`, a closed grammatical class), or a
    weekday named that is the day of one of the patient's open turnos of
    another service than the search's (`sid`; `chat_facts.is_open_request`).
    A date counts as a weekday does — «Quiero cancelar mi turno del 9 de
    diciembre», «¿Qué tengo que llevar el 9 de diciembre?» (`date_asked`, code
    review of round 40, 2)."""
    from app.modules.chat import chat_agent, chat_facts, chat_slot_state
    partes = re.split('(' + _RE_DAY_CLAUSE.pattern + ')', chat_slot_state._fold(text))
    nombrados, fechas = set(), set()
    try:
        for i, clausula in enumerate(partes):
            if i % 2:
                continue
            dias = chat_agent.weekdays_in_order(clausula)
            fecha = date_asked(clausula)
            if not dias and not fecha:
                continue
            if _re_possessive().search(clausula):
                return True
            nombrados.update(dias)
            fechas.update([fecha] if fecha else [])
    except Exception:  # noqa: BLE001 — no day read, nothing held named
        return False
    dni = _ids.dni((usuario or {}).get('dni'))
    if not (nombrados or fechas) or not dni:
        return False
    try:
        filas = chat_store.list_by_dni(dni) or []
    except Exception:  # noqa: BLE001 — an unknown account holds nothing known
        return False
    for fila in filas:
        if sid and fila.get('servicio_id') == sid:
            continue
        if not chat_facts.is_open_request(fila):
            continue
        dia = _day_of_the_turno(fila)
        if dia and (dia.weekday() in nombrados or dia in fechas):
            return True
    return False


# the slot nouns the hours reading would take for an hours question («¿hay
# horarios el viernes?» asks for slots)
_RE_SLOT_NOUNS = re.compile(r'\b(?:horarios?|times?|termine?|turnos?|slots?)\b')
_RE_CONTACT_OR_PRICE = re.compile(
    r'\b(?:telefono|whatsapp|numero|llamar|llamo|precio|cuesta|costo|cobran|'
    r'phone|number|call|price|cost|costs|'
    r'telefon|nummer|anrufen|preis|kostet|kosten|'
    r'prix|coute|appeler|prezzo|costa|chiamare|telefone|preco|ligar)\b')


def other_day_answer(usuario, propuesta, dia_semana, lang=None):
    """What the patient reads when a reply names another weekday, or rules
    one out, over a slot search of this conversation: `(text,
    available_appointments result | None)` — a new availability question for
    the same service and centre, answered by the code as `slot_gone_remedy`
    is (usability round 33, J5). `dia_semana` None: no day asked, the days
    ruled out leave (round 34, J3). The search keeps the period, the part of
    the day and the days ruled out before (`_slot_search`); the cards come
    from the result and the sentence from the same result (`slot_answer_line`)."""
    from app.core import i18n
    sid = str(((propuesta or {}).get("args") or {}).get("service_id") or "")
    lang, token = i18n.bind_lang(lang or i18n.active())
    try:
        args = {"service_id": sid}
        if dia_semana is not None:
            args["dia_semana"] = dia_semana
        try:
            with lo_propio_libre(usuario):
                libres = _tool_slots(usuario, args, ToolInvocation(language=lang))
        except Exception:  # noqa: BLE001
            libres = {}
        libres = libres if isinstance(libres, dict) else {}
        if not libres.get("nombre"):
            libres["nombre"] = sid
        if dia_semana is not None:
            # the day asked is the caller's, whatever the result echoes
            libres.setdefault("dia_semana_pedido", dia_semana)
        texto = slot_answer_line(libres, lang)
        limite = (libres.get("limite_turnos") or {}).get("detalle")
        if limite:
            # the turno that holds the limit, first, from the booking's own rule
            texto = "\n\n".join((str(limite), texto))
        return texto, (libres if libres.get("turnos") else None)
    finally:
        i18n.unbind(token)


def slot_answer_line(libres, lang=None):
    """`_slot_answer_line`, led by «El martes 22 de diciembre no hay horarios
    libres.» when the date the patient named had none and the cards are the
    nearest after it (usability round 38, J2)."""
    from app.core import i18n
    from app.patient_web import site_schedule
    linea = _slot_answer_line(libres, lang)
    vacia = libres.get("fecha_sin_turnos")
    if not vacia or not libres.get("turnos"):
        return linea
    lang = lang or i18n.active()
    cuando = site_schedule.long_date(vacia)
    antes = i18n.t_or("ai.booking.date_none", "El {when} no hay horarios libres.", lang,
                      when=_in_sentence(cuando, lang))
    return antes + " " + linea


def _slot_answer_line(libres, lang=None):
    """The code's sentence over the cards of an availability result that
    asked a weekday or left days out (usability rounds 33-34, J5/J2/J3), in
    the bound language, from the result itself — never the model's:

    - no card at all: the service has nothing free for now;
    - a weekday asked and found: «Jueves 10 de diciembre: los horarios libres
      de X, en Y:»; asked and not found: «Miércoles: X no tiene horarios
      libres. Los más cercanos:»;
    - no weekday, days ruled out: «Sin el viernes: los horarios libres de X,
      en Y:», or the period's emptiness first when nothing is left in it;
      when the days ruled out leave nothing at all, «Sin lunes, X no tiene
      horarios libres. Los más cercanos:» over the nearest ones (review of
      round 34, finding 4)."""
    from app.core import i18n
    from app.modules.chat import chat_facts
    from app.patient_web import site_schedule
    lang = lang or i18n.active()
    servicio = str(libres.get("nombre") or "")
    centro = str(libres.get("centro") or "")
    turnos = libres.get("turnos") or []
    dia = libres.get("dia_semana_pedido")
    if not turnos:
        return i18n.t_or("ai.booking.other_day_nothing",
                         "{service} no tiene horarios libres por ahora. En su página "
                         "aparecen cuando se liberan.", lang, service=servicio)
    if dia is not None and libres.get("periodo_vacio"):
        # the one weekday formatter, in the language bound
        texto = i18n.t_or("ai.booking.other_day_none",
                          "{day}: {service} no tiene horarios libres. Los más cercanos:",
                          lang, day=site_schedule._day_name(dia), service=servicio)
        return texto[:1].upper() + texto[1:]
    if dia is None and libres.get("periodo_vacio") and (libres.get("periodo") or libres.get("franja")):
        # a period the window does not reach yet: when it opens (round 38, J6)
        from app.modules.chat import chat_opening
        if abre := chat_opening.period_lead(libres.get("servicio_id"), libres.get("periodo"), lang):
            return abre
        periodo = chat_facts._period_phrase(libres.get("periodo"), libres.get("franja"), lang)
        return i18n.t_or("assistant.period_empty",
                         "No hay horarios libres {period}. Estos son los más cercanos:", lang,
                         period=periodo)
    if dia is None and libres.get("franja_vacia") and libres.get("franja"):
        # the part of the day asked has nothing in the period: said first,
        # with the hours the service keeps, over the period's other times
        # (usability round 35, F4)
        periodo = chat_facts._period_phrase(libres.get("periodo"), libres.get("franja"), lang)
        horas = " ".join(str(libres.get("horario") or "").split())
        if horas and "\n" not in str(libres.get("horario")) and len(horas) <= 80:
            return i18n.t_or("assistant.part_empty",
                             "No hay horarios libres {period}. {service} atiende {hours}. "
                             "Estos son los horarios libres:", lang,
                             period=periodo, service=servicio, hours=horas.rstrip("."))
        return i18n.t_or("assistant.part_empty_no_hours",
                         "No hay horarios libres {period}. Estos son los horarios libres:", lang,
                         period=periodo)
    if dia is None:
        fuera = [d for d in libres.get("dias_excluidos") or () if isinstance(d, int)]
        if not fuera:
            return i18n.t_or("assistant.slots_lead", "Estos son los horarios libres:", lang)
        dias = ", ".join(site_schedule._day_name(d) for d in fuera)
        if site_schedule.lowers_weekdays(lang):
            dias = dias.lower()
        if libres.get("excluidos_vacio"):
            # the days ruled out leave nothing: said, over the nearest ones
            # (code review of round 34, finding 4)
            return i18n.t_or("ai.booking.without_days_none",
                             "Sin {days}, {service} no tiene horarios libres. Los más cercanos:",
                             lang, days=dias, service=servicio)
        if centro:
            return i18n.t_or("ai.booking.without_days",
                             "Sin {days}: los horarios libres de {service}, en {center}:",
                             lang, days=dias, service=servicio, center=centro)
        return i18n.t_or("ai.booking.without_days_no_center",
                         "Sin {days}: los horarios libres de {service}:",
                         lang, days=dias, service=servicio)
    try:
        when = site_schedule._friendly_date(turnos[0].get("dia"))
    except Exception:  # noqa: BLE001
        when = ""
    primera = first_slot_line(libres, lang)
    if primera:
        return primera
    if libres.get("dia_fuera_del_periodo") and libres.get("periodo"):
        # the weekday asked has no day in the period: that first, then the
        # day found after it (code review of round 35, finding 5: «no hay a
        # la mañana» over a morning card of a later week). The part of the
        # day joins the period only when it was dropped too
        franja = libres.get("franja") if libres.get("franja_vacia") else None
        nombre_dia = site_schedule._day_name(dia)
        texto = i18n.t_or("ai.booking.other_day_outside_period",
                          "{day}: no hay horarios libres {period}. {when}: los horarios libres de {service}:",
                          lang, day=nombre_dia[:1].upper() + nombre_dia[1:],
                          period=chat_facts._period_phrase(libres.get("periodo"), franja, lang),
                          when=when or nombre_dia, service=servicio)
        return texto[:1].upper() + texto[1:]
    if libres.get("franja_vacia") and libres.get("franja"):
        # the weekday has free times, none in the part of the day asked:
        # said, over that day's others (usability round 35, F4)
        texto = i18n.t_or("ai.booking.other_day_no_part",
                          "{when}: {service} no tiene horarios libres {part}. Estos son los de ese día:",
                          lang, when=when, service=servicio,
                          part=chat_facts._period_phrase(None, libres.get("franja"), lang))
        return _sin_fecha_al_frente(texto, when)
    if centro:
        texto = i18n.t_or("ai.booking.other_day",
                          "{when}: los horarios libres de {service}, en {center}:",
                          lang, when=when, service=servicio, center=centro)
    else:
        texto = i18n.t_or("ai.booking.other_day_no_center",
                          "{when}: los horarios libres de {service}:",
                          lang, when=when, service=servicio)
    return _sin_fecha_al_frente(texto, when)


_FIRST_OF_DAY = {
    None: ("ai.booking.first_of_day", "El primero del {when}: {time}."),
    "morning": ("ai.booking.first_of_day_morning", "El primero de la mañana del {when}: {time}."),
    "afternoon": ("ai.booking.first_of_day_afternoon", "El primero de la tarde del {when}: {time}."),
}


def first_slot_line(libres, lang=None):
    """«El primero de la tarde del sábado 12 de diciembre: 14:00.»: the ONE
    phrase over the one slot of a search for the first one (`primero`) on a
    weekday found in it, or "" — one catalog phrase per part of the day with
    `{when}` and `{time}`, never «Sábado 12 de diciembre: los horarios libres
    de X, en Y:» over a single time (usability round 37, J6). The date is the
    absolute one (`site_schedule.long_date`), so «del» never meets «mañana»."""
    from app.core import i18n
    from app.patient_web import site_schedule
    turnos = libres.get("turnos") or []
    if not (libres.get("primero") and len(turnos) == 1 and libres.get("dia_semana_pedido") is not None):
        return ""
    if libres.get("dia_fuera_del_periodo") or libres.get("periodo_vacio") or libres.get("franja_vacia"):
        return ""
    lang = lang or i18n.active()
    when = site_schedule.long_date(turnos[0].get("dia"))
    hora = str(turnos[0].get("hora") or "")[:5]
    if not when or not hora:
        return ""
    if site_schedule.lowers_weekdays(lang):
        when = when[:1].lower() + when[1:]
    franja = libres.get("franja") if libres.get("franja") in _FRANJAS_ARG else None
    clave, defecto = _FIRST_OF_DAY[franja]
    return i18n.t_or(clave, defecto, lang, when=when, time=hora)


def _hoy_local():
    try:
        return core_clock.today()
    except Exception:  # noqa: BLE001
        return date.today()


def _names_another_slot(text, propuesta):
    """True when a reply names a clock, an hour, a day, a weekday or a month
    that is not the proposal's: «sí, a las 12», «sí, el 20» (its minutes read
    as a day), «sí, el 5 de enero» over a proposal of December 5 at 10:20, «sí,
    el lunes» over a Wednesday, «sí, mañana» over another day, are no yes to it
    (code review of round 31, finding 2; round 32). A bare hour counts only
    for a proposal on the hour; a bare number is its day of the month. Without
    a proposal any number names a slot the reply does not have."""
    fecha, reloj = _proposal_date(propuesta), _proposal_clock(propuesta)
    plano = _confirm_fold(text)
    if not fecha or not reloj:
        return bool(re.search(r'\d', plano))
    for h, m in _RE_REPLY_CLOCK.findall(plano):
        if (int(h), int(m)) != reloj:
            return True
    plano = _RE_REPLY_CLOCK.sub(' ', plano)
    for d, m in _RE_REPLY_DAY_MONTH.findall(plano):
        if (int(d), int(m)) != (fecha.day, fecha.month):
            return True
    plano = _RE_REPLY_DAY_MONTH.sub(' ', plano)
    en_punto = {reloj[0]} if reloj[1] == 0 else set()
    for a, b in _RE_REPLY_HOUR.findall(plano):
        if int(a or b) not in en_punto:
            return True
    plano = _RE_REPLY_HOUR.sub(' ', plano)
    for n in re.findall(r'\d+', plano):
        if int(n) != fecha.day and int(n) not in en_punto:
            return True
    if _names_another_day(plano, fecha):
        return True
    from app.modules.chat import chat_facts
    palabras = set(re.findall(r'\w+', plano))
    otros = set().union(*(chat_facts.month_names(n) for n in range(1, 13) if n != fecha.month))
    return bool(palabras & (otros - chat_facts.month_names(fecha.month)))


def _names_another_place(text, propuesta):
    """True when a reply names a centre of the catalog that is not the
    proposal's («sí, pero en el CAPS Norte»): the same reading as the links
    (`_centro_nombrado`), in Spanish and in the conversation's language."""
    args = (propuesta or {}).get('args') or {}
    try:
        from app.patient_web import site_catalog
        s = site_catalog._service_by_id(str(args.get('service_id') or args.get('servicio_id') or ''))
    except Exception:  # noqa: BLE001
        return False
    propio = (s or {}).get('centro') or ''
    plano = text_fold.ascii_words(text)
    if not propio or not plano:
        return False
    nombres = {}
    for lang in ('es', (propuesta or {}).get('lang')):
        for slug, nombre in _centros_nombre(lang).items():
            if slug and nombre:
                nombres.setdefault(slug, set()).add(nombre)
    propios = nombres.get(propio, set())
    for slug, varios in nombres.items():
        if slug == propio:
            continue
        for nombre in varios:
            # a word the proposal's own centre shares («CAPS») tells nothing apart
            if _centro_nombrado(nombre, plano) and not any(
                    _centro_nombrado(nombre, text_fold.ascii_words(p)) for p in propios):
                return True
    return False


def _confirm_tokens(reply):
    """The words of a folded reply, split at every punctuation or space; None
    when it holds a symbol (an emoji, «❌», «👎»), which is never a yes."""
    if any(unicodedata.category(c)[0] in "SC" for c in reply):
        return None
    palabras, actual = [], []
    for c in reply:
        if unicodedata.category(c)[0] in "PZ":
            if actual:
                palabras.append("".join(actual))
            actual = []
        else:
            actual.append(c)
    if actual:
        palabras.append("".join(actual))
    return palabras


def _is_confirm_reply(text, lang, propuesta=None):
    """The patient's «yes» to the pending proposal (`_confirm_reading` is
    "yes"). The code reads it, never the model."""
    return _confirm_reading(text, lang, propuesta) == "yes"


# Code review of round 32, finding 4: a yes-word anywhere booked — «si puedo
# te aviso», «ok y cuanto sale la consulta». A yes accepts THIS proposal only
# when the reply starts with it (after a courtesy or a vocative) and what
# follows opens no new clause that asks, conditions or asks for something else.
# The courtesies and vocatives a yes may follow (folded).
_COURTESY = {
    'es': ('gracias', 'muchas', 'mil', 'bueno', 'buena', 'buenas', 'buen', 'hola', 'ah', 'ahh', 'oh',
           'eh', 'mm', 'mmm', 'che', 'mira', 'doctor', 'doctora', 'dr', 'dra', 'senor', 'senora',
           'senorita', 'genial', 'joya'),
    'en': ('thanks', 'thank', 'you', 'thx', 'please', 'oh', 'ah', 'well', 'hi', 'hello', 'hey',
           'alright', 'doctor', 'dr'),
    'pt': ('obrigado', 'obrigada', 'bom', 'boa', 'ola', 'ah', 'oh', 'doutor', 'doutora'),
    'fr': ('merci', 'bon', 'bonjour', 'ah', 'oh', 'eh', 'docteur'),
    'it': ('grazie', 'allora', 'bene', 'ciao', 'ah', 'oh', 'dottore', 'dottoressa'),
    'de': ('danke', 'bitte', 'hallo', 'na', 'gut', 'sehr', 'schon', 'ach', 'oh', 'herr', 'frau',
           'doktor'),
    # ru: spasibo, privet; uk: dyakuyu, pryvit
    'ru': ('\u0441\u043f\u0430\u0441\u0438\u0431\u043e', '\u043f\u0440\u0438\u0432\u0435\u0442'),
    'uk': ('\u0434\u044f\u043a\u0443\u044e', '\u043f\u0440\u0438\u0432\u0456\u0442'),
}
# The words that make a reply a question even without «?» (folded; Spanish
# «que»/«quien» only with their accent, read off the unfolded reply, so «el
# turno que me ofreciste» stays a yes). ru/uk as escapes; ja/zh as substrings.
_INTERROGATIVES = {
    'es': ('cuanto', 'cuanta', 'cuantos', 'cuantas', 'donde', 'adonde', 'como', 'cuando', 'cual',
           'cuales'),
    'en': ('how', 'what', 'when', 'where', 'which', 'who', 'whom', 'whose', 'why'),
    'pt': ('quanto', 'quanta', 'quantos', 'quantas', 'onde', 'como', 'quando', 'qual', 'quais'),
    'fr': ('combien', 'comment', 'quand', 'quel', 'quelle', 'quels', 'quelles', 'pourquoi'),
    'it': ('quanto', 'quanta', 'quanti', 'quante', 'dove', 'come', 'quando', 'quale', 'quali',
           'perche', 'cosa'),
    'de': ('wie', 'was', 'wann', 'wo', 'wohin', 'woher', 'welche', 'welcher', 'welches', 'welchen',
           'welchem', 'wer', 'wen', 'wem', 'warum', 'wieso', 'weshalb', 'wieviel'),
    # ru: kak, gde, kogda, skolko, chto, pochemu, kuda, kakoy
    'ru': ('\u043a\u0430\u043a', '\u0433\u0434\u0435', '\u043a\u043e\u0433\u0434\u0430',
           '\u0441\u043a\u043e\u043b\u044c\u043a\u043e', '\u0447\u0442\u043e',
           '\u043f\u043e\u0447\u0435\u043c\u0443', '\u043a\u0443\u0434\u0430',
           '\u043a\u0430\u043a\u043e\u0439'),
    # uk: yak, de, koly, skilky, shcho, chomu, kudy, yakyy
    'uk': ('\u044f\u043a', '\u0434\u0435', '\u043a\u043e\u043b\u0438',
           '\u0441\u043a\u0456\u043b\u044c\u043a\u0438', '\u0449\u043e',
           '\u0447\u043e\u043c\u0443', '\u043a\u0443\u0434\u0438', '\u044f\u043a\u0438\u0439'),
}
_INTERROGATIVES_CJK = ('いつ', 'どこ', 'いくら', '何', 'どの', 'どれ', 'なぜ',
                       '什么', '哪', '多少', '几', '怎么', '为什么')
# The words that open another clause: what follows one must restate the
# proposal (its day or hour) or be a courtesy (ru «i»/«a», uk «i»/«y»/«ta»).
_CONJUNCTIONS = {
    'es': ('y', 'e', 'o', 'u'), 'en': ('and', 'or', 'plus', 'also'), 'pt': ('e', 'ou'),
    'fr': ('et', 'ou'), 'it': ('e', 'ed', 'o'), 'de': ('und', 'oder', 'sowie'),
    'ru': ('\u0438', '\u0430'), 'uk': ('\u0456', '\u0439', '\u0442\u0430'),
}
# The words a Spanish yes «si» may have after it in the same clause; any other
# word makes it the conditional «si puedo…», «si me acuerdo…».
_SI_FOLLOWERS = ('por', 'favor', 'porfa', 'ese', 'esa', 'eso', 'este', 'esta', 'el', 'la', 'los',
                 'las', 'a', 'al', 'de', 'del', 'ahi', 'senor', 'senora')


def _confirm_reading(text, lang, propuesta=None):
    """How a reply to the pending proposal reads: "yes", "doubt" or "no".

    "no" when it holds no yes, or a question mark, a symbol, another clock,
    day, weekday or month (`_names_another_slot`), another centre
    (`_names_another_place`), a refusal or a hedge (`_NOT_A_YES`). A yes is a
    yes of the conversation's language, ok/okay, or a button word
    (`_CONFIRM_WORDS`, `ai.booking.confirm_word`).

    "yes" when that yes accepts THIS proposal (`_plain_acceptance`): «sí, dale,
    reservame ese», «Yes please, book that one for me», «bueno, sí, ese».
    "doubt" when it holds a yes but is not a plain acceptance: «si puedo te
    aviso», «ok y cuanto sale la consulta», «I'll let you know, ok» — the
    proposal waits and is restated, never booked (code review of round 32,
    finding 4)."""
    from app.core import i18n
    if any(m in str(text or "") for m in _QUESTION_MARKS):
        return "no"
    if _names_another_slot(text, propuesta):
        return "no"
    reply = _confirm_fold(text)
    if not reply:
        return "no"
    words = {_confirm_fold(w) for w in _CONFIRM_WORDS}
    propia = _confirm_fold(i18n.t_or('ai.booking.confirm_word', 'Confirmar', lang)) if lang else ""
    if propia:
        words.add(propia)
    if reply in words:
        return "yes"
    palabras = _confirm_tokens(reply)
    if not palabras or refuses(text):
        return "no"
    if propuesta and _names_another_place(text, propuesta):
        return "no"
    idioma = i18n.primary_language(lang) if lang else ""
    if idioma not in _YES_BY_LANGUAGE:
        idioma = 'es'
    si = {_confirm_fold(w) for w in _YES_ANY_LANGUAGE + _YES_BY_LANGUAGE[idioma] + _CONFIRM_TOKENS}
    if propia:
        si.update(_confirm_tokens(propia) or ())
    if not any(p in si for p in palabras):
        return "no"
    return "yes" if _plain_acceptance(text, palabras, si, idioma) else "doubt"


def _plain_acceptance(text, palabras, si, idioma):
    """True when the folded words `palabras` start with a yes (`si`) after any
    courtesy, hold no interrogative, no conditional «si + verb» (Spanish), and
    no conjunction opening anything but a restatement of the proposal."""
    cortesia = {_confirm_fold(w) for w in _COURTESY.get(idioma, ())}
    resto = list(palabras)
    while resto and resto[0] in cortesia and resto[0] not in si:
        resto.pop(0)
    if not resto or resto[0] not in si:
        return False
    plano = _confirm_fold(text)
    if any(w in plano for w in _INTERROGATIVES_CJK):
        return False
    preguntas = {_confirm_fold(w) for w in _INTERROGATIVES.get(idioma, ())}
    if preguntas & set(palabras):
        return False
    crudo = unicodedata.normalize("NFKC", str(text or "")).casefold()
    if idioma == 'es' and re.search(r'(?<!\w)(?:qué|quién|quiénes)(?!\w)', crudo):
        return False
    if idioma == 'es' and _conditional_si(crudo, si, cortesia):
        return False
    conjunciones = {_confirm_fold(w) for w in _CONJUNCTIONS.get(idioma, ())}
    for i, p in enumerate(palabras):
        resto = palabras[i + 1:]
        if p in conjunciones and not _restatement(resto, si, cortesia) \
                and not _same_act(resto, idioma, p):
            return False
    return True


# Usability round 33, J4: the clause after a conjunction was read as another
# request unless it restated the slot, so «Yes, that's perfect, please go
# ahead AND book it for me» was a doubt while «sí, perfecto, reservámelo»
# booked. English (and German, Spanish alike: «dale y reservámelo», «und
# buchen Sie ihn») joins the acceptance's own verbs with «and». What a
# conjunction opens that asks for something ELSE is a thing — «and the phone
# number of the hospital», «y el teléfono», «und die Telefonnummer»: a noun
# phrase, which these languages open with a determiner. The determiners are a
# closed grammatical class, not a vocabulary of yeses; ru/uk have no article,
# their possessives open it.
_DETERMINERS = {
    'es': ('el', 'la', 'los', 'las', 'un', 'una', 'unos', 'unas', 'del', 'al', 'mi', 'mis', 'su', 'sus',
           'tu', 'tus', 'nuestro', 'nuestra'),
    'en': ('the', 'a', 'an', 'my', 'your', 'his', 'her', 'their', 'our', 'some', 'any'),
    'pt': ('o', 'a', 'os', 'as', 'um', 'uma', 'do', 'da', 'no', 'na', 'meu', 'minha', 'seu', 'sua'),
    'fr': ('le', 'la', 'les', 'l', 'un', 'une', 'des', 'du', 'au', 'mon', 'ma', 'mes', 'son', 'sa',
           'ses', 'votre', 'vos'),
    'it': ('il', 'lo', 'la', 'i', 'gli', 'le', 'l', 'un', 'uno', 'una', 'del', 'della', 'mio', 'mia',
           'suo', 'sua'),
    'de': ('der', 'die', 'das', 'den', 'dem', 'des', 'ein', 'eine', 'einen', 'einem', 'einer', 'vom',
           'zum', 'zur', 'mein', 'meine', 'meinen', 'ihr', 'ihre', 'sein', 'seine'),
    # ru: moy, moya, moi, ego, ee; uk: miy, moya, moyi, yoho, yiyi
    'ru': ('\u043c\u043e\u0439', '\u043c\u043e\u044f', '\u043c\u043e\u0438', '\u0435\u0433\u043e',
           '\u0435\u0435'),
    'uk': ('\u043c\u0456\u0439', '\u043c\u043e\u044f', '\u043c\u043e\u0457', '\u0439\u043e\u0433\u043e',
           '\u0457\u0457'),
}


def _same_act(resto, idioma, conjuncion=""):
    """True when the clause after a conjunction is the acceptance's own act
    («and book it for me»): a short verb clause after an additive
    conjunction, no noun phrase of its own, and nothing that asks for
    another slot or another thing (code review of round 33, finding 4): a
    disjunction («sí o más temprano») offers an alternative; a time, a
    period, a day, a service or a centre, or a need/want verb («and I need
    pediatrics too», «und lieber später») is another request."""
    if not resto or len(resto) > 6:
        return False
    if _confirm_fold(conjuncion) in _DISJUNCTIONS:
        return False
    determinantes = {_confirm_fold(w) for w in _DETERMINERS.get(idioma, ())}
    if set(resto) & determinantes:
        return False
    if any(any(c.isdigit() for c in p) for p in resto):
        return False
    if set(resto) & (_PERIOD_WORDS | _NEED_WORDS):
        return False
    try:
        from app.modules.chat import chat_agent
        if set(resto) & set(chat_agent._day_words()):
            return False
    except Exception:  # noqa: BLE001 — the closed lists above still read
        pass
    return not _names_a_service_or_centre(resto, idioma)


# Code review of round 33, finding 4: what a conjunction may never open as
# «the same act». Folded; ru/uk as escapes.
_DISJUNCTIONS = {'o', 'u', 'or', 'ou', 'oder', 'od',
                 '\u0438\u043b\u0438', '\u0430\u0431\u043e'}  # ru ili, uk abo
_PERIOD_WORDS = {
    # es
    'temprano', 'tarde', 'manana', 'noche', 'semana', 'mes', 'proxima', 'proximo', 'siguiente',
    'otro', 'otra', 'antes', 'despues', 'luego', 'hoy', 'finde',
    # en
    'earlier', 'later', 'early', 'late', 'morning', 'afternoon', 'evening', 'night', 'week',
    'weekend', 'month', 'next', 'another', 'other', 'before', 'after', 'today', 'tomorrow',
    'instead',
    # de
    'fruher', 'spater', 'morgen', 'vormittag', 'nachmittag', 'abend', 'woche', 'wochenende',
    'monat', 'nachste', 'nachsten', 'nachster', 'andere', 'anderen', 'anderer', 'anderes',
    'vorher', 'nachher', 'heute', 'stattdessen',
    # pt / fr / it
    'cedo', 'amanha', 'semana', 'outro', 'outra', 'depois', 'hoje',
    'tot', 'plus', 'demain', 'matin', 'soir', 'semaine', 'autre', 'apres', 'avant', 'aujourd',
    'presto', 'dopo', 'domani', 'mattina', 'pomeriggio', 'sera', 'settimana', 'altro', 'altra',
    'prima', 'oggi',
}
_NEED_WORDS = {
    # es
    'necesito', 'necesitamos', 'quiero', 'queremos', 'quisiera', 'queria', 'preciso', 'prefiero',
    'gustaria', 'busco', 'pido', 'mejor',
    # en
    'need', 'needs', 'want', 'wants', 'would', 'like', 'prefer', 'rather', 'wish', 'better',
    # de
    'brauche', 'brauchen', 'mochte', 'mochten', 'will', 'wollen', 'wurde', 'lieber', 'benotige',
    # pt / fr / it
    'preciso', 'quero', 'prefiro', 'besoin', 'veux', 'voudrais', 'prefere', 'voglio', 'vorrei',
    'preferisco', 'bisogno',
}
# Stems of catalog words that name no particular service or centre.
_GENERIC_STEMS = {'turno', 'consul', 'contro', 'atenci', 'genera', 'servic', 'centro', 'hospit'}


def _names_a_service_or_centre(resto, idioma):
    """True when the words name a centre (`_centro_nombrado`) or a service
    of the catalog (the first six letters of one of its words of five or
    more letters, Spanish and the conversation's language)."""
    plano = " ".join(resto)
    for lang in ('es', idioma):
        for nombre in _centros_nombre(lang).values():
            if nombre and _centro_nombrado(nombre, plano):
                return True
    raices = _service_stems()
    return any(len(p) >= 5 and p[:6] in raices for p in resto)


def names_the_catalog(text, lang=None):
    """True when a message names a centre or a service of the catalog
    (`_names_a_service_or_centre`): the chat's topic gate reads its scope
    from the catalog, never only from a list of words (usability round 36,
    J1: «la salita de ostende … la receta de la presion» was refused).

    A service is named by one of its words, never by a stem another word
    shares: a message word names a catalog word when it is that word, its
    plural, or its short form (five letters or more the word starts with,
    «kinesio»). «programar un bot» shares the stem of «Programa de salud
    sexual» and is no service (code review of round 36, finding 7)."""
    try:
        palabras = re.findall(r'\w+', _confirm_fold(text))
        if not palabras:
            return False
        idioma = lang or _idioma_activo()
        plano = " ".join(palabras)
        for lang_ in ('es', idioma):
            for nombre in _centros_nombre(lang_).values():
                if nombre and _centro_nombrado(nombre, plano):
                    return True
        palabras_catalogo = _service_words()
        return any(_names_the_word(p, palabras_catalogo) for p in palabras if len(p) >= 5)
    except Exception:  # noqa: BLE001 — no catalog read, nothing named
        return False


def _names_the_word(palabra, palabras_catalogo):
    """A message word names a catalog word: the word itself, its plural
    («programas», «presiones»), or its short form («kinesio»)."""
    for sufijo in ('', 's', 'es'):
        if sufijo and not palabra.endswith(sufijo):
            continue
        base = palabra[:len(palabra) - len(sufijo)] if sufijo else palabra
        if base in palabras_catalogo:
            return True
    return any(w.startswith(palabra) for w in palabras_catalogo)


def _service_words():
    """Every catalog service word of five or more letters, folded (Spanish
    and the active language), generic words left out."""
    try:
        from app.patient_web import site_catalog
        filas = list(site_catalog._services(localize=False)) + list(site_catalog._services())
    except Exception:  # noqa: BLE001 — no catalog, no service named
        return set()
    return {w for s in filas for w in re.findall(r'\w+', _confirm_fold(str(s.get('nombre') or '')))
            if len(w) >= 5 and w[:6] not in _GENERIC_STEMS}


def _service_stems(menos=None):
    """The first six letters of every catalog service word of five or more
    letters (Spanish and the active language), generic words left out; with
    `menos`, the stems of that service id's own name are left out too."""
    try:
        from app.patient_web import site_catalog
        filas = list(site_catalog._services(localize=False)) + list(site_catalog._services())
    except Exception:  # noqa: BLE001 — no catalog, no service named
        return set()

    def raices_de(filas_):
        out = set()
        for s in filas_:
            for w in re.findall(r'\w+', _confirm_fold(str(s.get('nombre') or ''))):
                if len(w) >= 5 and w[:6] not in _GENERIC_STEMS:
                    out.add(w[:6])
        return out

    todas = raices_de(filas)
    if menos:
        todas -= raices_de([s for s in filas if s.get('id') == menos])
    return todas


def names_another_service(text, propuesta):
    """True when a reply names a catalog service other than the waiting
    proposal's («¿tienen pediatría el viernes?»)."""
    sid = str(((propuesta or {}).get('args') or {}).get('service_id') or '')
    raices = _service_stems(menos=sid)
    return any(len(p) >= 5 and p[:6] in raices for p in re.findall(r'\w+', _confirm_fold(text)))


def _conditional_si(crudo, si, cortesia):
    """True when an unaccented «si» is followed, in its own clause, by a word
    that is no yes, courtesy, article or number: «si puedo te aviso» is the
    conditional; «sí puedo», «si, dale» and «si por favor» are not."""
    permitidas = si | cortesia | {_confirm_fold(w) for w in _SI_FOLLOWERS}
    for m in re.finditer(r'(?<!\w)si\s+(\w+)', crudo):
        siguiente = _confirm_fold(m.group(1))
        if siguiente not in permitidas and not siguiente.isdigit():
            return True
    return False


def _restatement(resto, si, cortesia):
    """True when the words after a conjunction add nothing to the proposal:
    none, courtesies and yes-words only, or a short restatement of its day or
    hour (the slot itself was already checked, `_names_another_slot`)."""
    if all(p in si or p in cortesia for p in resto):
        return True
    if len(resto) > 5:
        return False
    try:
        from app.modules.chat import chat_agent
        dias = chat_agent._day_words()
    except Exception:  # noqa: BLE001 — the numbers alone still read
        dias = {}
    return any(p.isdigit() or p in dias for p in resto)


def confirm_booking_reply(usuario, text, channel, key, lang=None):
    """Transport-only confirmation, before another model turn can run.

    A model argument cannot authorize a booking. A short explicit user reply
    consumes the exact stored proposal, bound to account + channel + key. The
    reply is read in the proposal's language; `lang` (the conversation's) and
    then the request's stand in for a proposal stored without one.
    """
    try:
        proposal = chat_store.chat_metadata_get(channel, key, 'booking_proposal')
        if not proposal:
            return None
        from app.core import i18n
        if any(m in str(text or "") for m in _QUESTION_MARKS):
            # A question about the proposal («¿es con el mismo médico?») is
            # no answer to it: the proposal waits for the next reply (round 31, J7).
            return None
        lectura = _confirm_reading(text, proposal.get('lang') or lang or i18n.active(), proposal)
        if lectura == "doubt":
            # A yes that is no plain acceptance («si puedo te aviso», «ok y
            # cuanto sale») books nothing and keeps the proposal: the answer
            # restates it under the model's reply (`chat_agent._booking_truth`;
            # code review of round 32, finding 4).
            return None
        yes = lectura == "yes"
        # Any other intervening message retires the proposal rather than applying a
        # later ambiguous yes to a slot the patient is no longer discussing.
        proposal = chat_store.chat_take_booking_proposal(channel, key)
        if not yes or not proposal:
            return None
        dni = _ids.dni((usuario or {}).get('dni'))
        if proposal.get('patient_dni') != dni or clock_time() - proposal.get('created', 0) > PROPOSAL_TTL_S:
            return {'error': i18n.t_or('ai.booking.proposal_expired',
                                       'La propuesta venció. Elegí el horario de nuevo.',
                                       proposal.get('lang') or lang or i18n.active())}
        intent = proposal['args']
        # The receipt is a line the code writes: in the language the proposal was made in.
        with lo_propio_libre(usuario):
            if proposal.get('cambia'):
                # a change proposal at the limit moves the held turno (round 37, J2)
                return _move_held_turno(usuario, proposal, lang, channel, key)
            return _tool_request(usuario, intent, ToolInvocation(
                channel=channel, conversation_key=key, confirmed_booking=intent,
                language=proposal.get('lang') or lang))
    except Exception:  # noqa: BLE001 — storage failure cannot authorize a booking
        return None


@contextlib.contextmanager
def lo_propio_libre(usuario):
    """Within the block the patient's own loose hold counts as free, as on the
    service page (`site_availability.own_holds_of`): the time the chat offered
    and the same person then opened in the wizard is still theirs to confirm
    here (usability round 28b, J2).

    One reading per turn: `chat_agent._run_turn` opens the block around the
    whole turn and every tool call inside it finds it open — the holds are
    read by the first tool that looks at the grid and kept for the next ones
    (`site_availability._busy_default`), not read again by each call (code
    review of round 28). A tool that writes drops the reading
    (`lo_propio_releer`)."""
    try:
        from app.patient_web import site_availability
        if site_availability._OWN.get() is not None:
            propio = contextlib.nullcontext()   # already open for this turn
        else:
            propio = site_availability.own_holds_of(usuario)
    except Exception:  # noqa: BLE001 — the chat answers without it
        propio = contextlib.nullcontext()
    with propio:
        yield


# The tools that change what is taken: the reading of the turn is dropped
# before them (the booking checks the grid as it is now) and after them (the
# next tool of the same turn sees the time just booked or freed).
_TOOLS_QUE_ESCRIBEN = ("request_appointment", "cancel_request")


def lo_propio_releer(nombre=None):
    """Drops the turn's reading of what is taken, so the next look at the grid
    reads it again — for every tool, or only when `nombre` is one that writes."""
    if nombre is not None and nombre not in _TOOLS_QUE_ESCRIBEN:
        return
    try:
        from app.patient_web import site_availability
        propio = site_availability._OWN.get()
        if propio is not None:
            propio["busy"] = None
    except Exception:  # noqa: BLE001
        pass


def _horario_ido(sid, dia, hora):
    """The mark of a refusal that is about the TIME (taken, passed, no longer
    offered): `chat_agent._confirmed_turn` writes the remedy from it."""
    return {"service_id": sid, "dia": dia, "hora": hora}


def _sin_fecha_al_frente(texto, when):
    """The remedy's sentence when its date could not be written: it starts at
    its first word, never at the colon the date left behind."""
    if when:
        return texto
    texto = texto.lstrip(":： 　")
    return texto[:1].upper() + texto[1:]


def slot_gone_remedy(usuario, gone, lang=None):
    """What the patient reads when the time they confirmed is no longer there:
    `(text, available_appointments result | None)`. The friendly date, that it
    is gone, and the next free times of the same service and centre — the
    cards come from the result, the sentence is written here, in the
    conversation's language. Never the tool's refusal (usability round 28b, J2)."""
    from app.core import i18n
    from app.patient_web import site_schedule
    sid = str((gone or {}).get("service_id") or "")
    lang, token = i18n.bind_lang(lang or i18n.active())
    try:
        try:
            when = site_schedule._friendly_date(gone.get("dia"), gone.get("hora"))
        except Exception:  # noqa: BLE001 — the sentence still stands without the date
            when = ""
        try:
            with lo_propio_libre(usuario):
                # the confirmed time's own service, whatever page the chat is on
                libres = _tool_slots(usuario, {"service_id": sid}, ToolInvocation(language=lang), fijo=True)
        except Exception:  # noqa: BLE001
            libres = {}
        libres = libres if isinstance(libres, dict) else {}
        servicio = str(libres.get("nombre") or sid)
        centro = str(libres.get("centro") or "")
        if libres.get("turnos"):
            if centro:
                texto = i18n.t_or("ai.booking.slot_gone",
                                  "{when}: ese horario ya no está. Los próximos de {service}, en {center}:",
                                  lang, when=when, service=servicio, center=centro)
            else:
                texto = i18n.t_or("ai.booking.slot_gone_no_center",
                                  "{when}: ese horario ya no está. Los próximos de {service}:",
                                  lang, when=when, service=servicio)
            return _sin_fecha_al_frente(texto, when), libres
        texto = i18n.t_or("ai.booking.slot_gone_none",
                          "{when}: ese horario ya no está y {service} no tiene otros libres por ahora. "
                          "En su página aparecen cuando se liberan.",
                          lang, when=when, service=servicio)
        return _sin_fecha_al_frente(texto, when), None
    finally:
        i18n.unbind(token)


def _booking_order_error(modo, orden_token, sid):
    if modo == "solicitud_con_orden" and not orden_token:
        return {"error": "este servicio requiere ORDEN MÉDICA: leela primero con analyze_order y volvé a llamar con el orden_token, o subila desde la web",
                "como_seguir": _base_url().rstrip('/') + f"/service/{sid}/book"}
    if orden_token:
        from app.modules.turnos import booking_referrals
        if not booking_referrals._load_pending(orden_token):
            return {"error": "ese orden_token no existe o venció (los tokens duran 48h) — volvé a leer la orden con analyze_order"}
    return None


def _receipt_row(titular_dni, solicitud_id):
    """What the receipt says of the request just made — its centre, who
    attends or was asked for, the room (`booking_requests.receipt_fields`, the
    account card's own wording) — read as ONE row by its id. Only a request of
    this conversation's person: its patient or the one who asked for it. {}
    when it cannot be read or is someone else's."""
    try:
        from app.modules.turnos import booking_requests
        fila = chat_store.get_booking_request(solicitud_id)
        if not fila or not titular_dni or titular_dni not in (
                _ids.dni(fila.get("dni")), _ids.dni(fila.get("solicitante_dni"))):
            return {}
        return booking_requests.receipt_fields(fila)
    except Exception:  # noqa: BLE001 — the booking is made; its receipt degrades to service + hour
        return {}


def _receipt_place(s, row, lang=None):
    """«CAPS Ostende, Cádiz 1250, Consultorio 4»: the parts the receipt has, the
    centre under the name the conversation's language gives it."""
    slug = row.get("centro_slug") or s.get("centro") or ""
    try:
        from app.patient_web import site_centers
        centro = site_centers._centers_by_slug().get(slug) or {}
    except Exception:  # noqa: BLE001
        centro = {}
    nombre = (_centros_nombre(lang) or {}).get(slug) or centro.get("name")
    partes = [nombre, str(centro.get("address") or "").strip().rstrip("."),
              row.get("consultorio")]
    return ", ".join(str(p).strip() for p in partes if p and str(p).strip())


def _receipt_or_short(titular_dni, solicitud_id, s, estado, dia, hora, con_orden, lang):
    """The receipt of a request that is ALREADY made. Whatever fails while it
    is composed — a catalogue read, a date, a phrase — leaves the short
    confirmation: the caller's blanket `except` answers None, and the person
    who confirmed would get no word that the turno exists."""
    try:
        return _booking_receipt(titular_dni, solicitud_id, s, estado, dia, hora, con_orden, lang)
    except Exception:  # noqa: BLE001 — the booking persisted; the receipt is the extra
        from app.core import i18n
        try:
            lang = lang or i18n.active()
            if estado == "aprobada":
                nota = i18n.t_or("service.success.confirmed_title", "Listo, el turno ya está confirmado.", lang)
            else:
                nota = i18n.t_or("service.success.pending_title_turno", "Falta que te confirmemos el turno.", lang)
        except Exception:  # noqa: BLE001
            nota = "Listo, el turno ya está confirmado." if estado == "aprobada" else "Solicitud enviada."
        out = {"nota": nota}
        if solicitud_id is not None:
            out["href"] = f"/request/{solicitud_id}"
        return out


def _booking_receipt(titular_dni, solicitud_id, s, estado, dia, hora, con_orden, lang):
    """What a booking made in the chat ends with (usability round 25, J3): the
    facts of the wizard's receipt — state, service and hour, who attends, the
    centre with its address and room — and the page of that turno. Written by
    the code, in the conversation's language."""
    from app.core import i18n
    from app.patient_web import site_schedule
    lang, token = i18n.bind_lang(lang or i18n.active())
    try:
        row = _receipt_row(titular_dni, solicitud_id)
        if estado == "aprobada":
            frases = [i18n.t_or("service.success.confirmed_title", "Listo, el turno ya está confirmado.", lang)]
        elif con_orden:
            frases = [i18n.t_or("service.success.pending_title_orden", "Ahora revisamos tu orden.", lang)]
        else:
            frases = [i18n.t_or("service.success.pending_title_turno", "Falta que te confirmemos el turno.", lang)]
        servicio = nombre_servicio(s, lang)
        if dia and hora:
            frases.append(i18n.t_or("page.offer.done_line", "{servicio}, {cuando}.", lang,
                                    servicio=servicio, cuando=site_schedule._friendly_date(dia, hora)))
        else:
            frases.append(f"{servicio}.")
        if row.get("medico_asignado"):
            frases.append(i18n.t_or("ai.booking.receipt_doctor", "Te atiende {doctor}.", lang,
                                    doctor=row["medico_asignado"]))
        elif row.get("medico_pedido"):
            frases.append(i18n.t_or("ai.booking.receipt_doctor_asked", "Lo pediste con {doctor}.", lang,
                                    doctor=row["medico_pedido"]))
        lugar = _receipt_place(s, row, lang)
        if lugar:
            frases.append(i18n.t_or("ai.booking.receipt_place", "Es en {place}.", lang, place=lugar))
    finally:
        i18n.unbind(token)
    out = {"nota": " ".join(frases)}
    if solicitud_id is not None:
        out["href"] = f"/request/{solicitud_id}"
    return out


def _slot_holder(s, dia, hora):
    """The name of who holds that time of the service, as the booking itself
    would name them (`booking_requests._resolve_slot_doctor`, then the pool
    check of `booking_create._auto_confirm_doctor`); "" when the time is the
    service's own, nobody holds it, or it cannot be read."""
    try:
        from app.core import format as fmt
        from app.modules.turnos import booking_create, booking_requests
        medico_id = booking_requests._resolve_slot_doctor(s.get("id"), dia, hora, servicio=s)
        nombre, _id = booking_create._auto_confirm_doctor(s.get("id"), medico_id, servicio=s)
        return fmt.person_name(nombre or "")
    except Exception:  # noqa: BLE001 — the proposal still names the service and the hour
        return ""


def _proposal_line(s, sid, patient, dia, hora, when, lang):
    """«¿Confirmás la solicitud para Ana, Clínica con Laura Uno, en CAPS Norte?
    Jueves 10 de diciembre, 08:40. Respondé «Confirmar».» — the question names
    what the receipt will: the centre (the one reading, `pack_l10n.center_name`)
    and who holds that time (usability round 28, J5). A service whose name
    already says its centre does not say it twice; whole phrases, one per
    combination."""
    from app.core import i18n
    servicio = nombre_servicio(s, lang) or sid
    try:
        from app.core import pack_l10n
        centro = pack_l10n.center_name(s.get("centro"), lang) or ""
    except Exception:  # noqa: BLE001
        centro = ""
    if centro and _norm_i18n(centro) in _norm_i18n(servicio):
        centro = ""
    doctor = _slot_holder(s, dia, hora)
    datos = {"patient": patient, "service": servicio, "when": when, "center": centro, "doctor": doctor,
             "word": i18n.t_or('ai.booking.confirm_word', 'Confirmar', lang)}
    if doctor and centro:
        return i18n.t_or('ai.booking.proposal_full',
                         '¿Confirmás la solicitud para {patient}, {service} con {doctor}, en {center}? {when}. Respondé «{word}».',
                         lang, **datos)
    if centro:
        return i18n.t_or('ai.booking.proposal_place',
                         '¿Confirmás la solicitud para {patient}, {service}, en {center}? {when}. Respondé «{word}».',
                         lang, **datos)
    if doctor:
        return i18n.t_or('ai.booking.proposal_doctor',
                         '¿Confirmás la solicitud para {patient}, {service} con {doctor}? {when}. Respondé «{word}».',
                         lang, **datos)
    return i18n.t_or('ai.booking.proposal', '¿Confirmás la solicitud para {patient}, {service}? {when}. Respondé «{word}».',
                     lang, **datos)


def _slot_doctor(sid, dia, hora):
    """`(id, name)` of the public doctor who holds this minute
    (`_resolve_slot_doctor`), `(None, "")` when no doctor's agenda does."""
    from app.core import format as fmt
    from app.modules.turnos import booking_requests as bkr
    from app.patient_web import catalog
    try:
        medico_id = bkr._resolve_slot_doctor(sid, dia, hora)
        if medico_id:
            doc = next((m for m in catalog.doctors() if m.get("id") == medico_id), None) or {}
            nombre = fmt.person_name(doc.get("nombre") or "") if doc else ""
            return (medico_id, nombre) if nombre else (None, "")
    except Exception:  # noqa: BLE001 — the booking goes on without the name
        pass
    return None, ""


def _when_with_doctor(cuando, sid, dia, hora, held, lang):
    """«viernes 4 de diciembre, 14:00, con Bruno Tarde»: the new day and time
    of a change, with the doctor when the slot is another doctor's than the
    held turno's — a change that moved the turno to someone else said
    nothing of it (usability round 38, J7). Doctors are compared by id; the
    name only when the held turno has no doctor id (code review of round 38,
    finding 10: «MAÑANA ANA» typed by the desk is Ana Mañana)."""
    from app.core import i18n
    nuevo_id, nuevo = _slot_doctor(sid, dia, hora)
    antes_id = str((held or {}).get("medico_id") or "")
    antes = str((held or {}).get("medico") or "")
    if not nuevo:
        return cuando
    if antes_id:
        if str(nuevo_id) == antes_id:
            return cuando
    elif nuevo.casefold() == antes.casefold():
        return cuando
    return i18n.t_or('ai.booking.when_with_doctor', '{when}, con {doctor}', lang, when=cuando, doctor=nuevo)


def _lo_que_manda_el_wizard(sid, dia, hora, lang=None):
    """`(slot_medico_id, preferencia)` of a concrete time, as the wizard's
    Confirmá sends them (service.mjs `submit`): the public doctor who holds
    the minute (`_resolve_slot_doctor`, the same owner the limit check reads)
    and «<doctor> · <day, hour>» with the day ALWAYS absolute
    (`site_schedule.long_date`, twin of dates.mjs larga) in the
    conversation's language. A chat booking sent neither: its card in «Mis
    turnos» had no day, no hour and «el profesional lo asigna el centro»
    beside a chat that had named the doctor (usability round 32, J5)."""
    from app.core import i18n
    from app.patient_web import site_schedule
    medico_id, nombre = _slot_doctor(sid, dia, hora)
    token = None
    try:
        if lang:
            _, token = i18n.bind_lang(lang)
        cuando = site_schedule.long_date(dia, hora)
    finally:
        if token is not None:
            i18n.unbind(token)
    escrito = f"{nombre} · {cuando}" if nombre and cuando else cuando
    return medico_id, escrito


def given_name(nombre):
    """How a sentence of the chat calls a person in the account's care: the
    first word of their given name, written as the site writes names
    (`format.person_name`: a shouted «MATEO JOSÉ» is «Mateo»); "" without
    one. The one writer of the limit's, the change question's and the cancel
    answer's «de {name}» (code review of round 39, finding 8)."""
    from app.core import format as fmt
    return (fmt.person_name(nombre or "").split() or [""])[0]


def _person_of_the_account(titular_dni, dni):
    """The row of `dni` when it is the signed-in holder (their account row,
    `{}` when unread) or one person in their care; None for any other DNI —
    a DNI the model passed is never looked up on its own (code review of
    round 37, finding 1)."""
    dni = _ids.dni(dni)
    if not dni:
        return {}   # signed out, no DNI: nobody's turno is looked up
    if dni == _ids.dni(titular_dni):
        try:
            return chat_store.get_user(dni) or {}
        except Exception:  # noqa: BLE001 — the holder is still the holder
            return {}
    if not _ids.dni(titular_dni):
        return None
    try:
        return chat_store.get_dependent(titular_dni, dni) or None
    except Exception:  # noqa: BLE001 — unread: not shown as theirs
        return None


def _held_to_move(usuario, sid, paciente_dni):
    """`(limite, held)`: the refusal a booking of `sid` for this person would
    get now (`_limit_of`, the booking's own rule) and the ONE turno holding
    it (`booking_create._held_turno`, the same the refusal names), or
    `(None, None)` below the limit. `held` is None when the refusal names no
    single turno («Ya tenés 2 turnos…»)."""
    limite = _limit_of(usuario, sid, paciente_dni)
    if not limite:
        return None, None
    held = None
    if "turno_dia" in limite:
        try:
            from app.modules.turnos import booking_create
            held = booking_create._held_turno(paciente_dni, sid)
        except Exception:  # noqa: BLE001 — no turno to name: no question
            held = None
    return limite, (held if held and held.get("id") else None)


def person_holding(usuario, sid, cambia):
    """The DNI of the account's person (the holder or one in their care)
    whose ONE turno holding the limit of `sid` is request `cambia`
    (`_held_to_move`, the rule the proposal itself applies), or None: the
    change proposed over `cambio` cards is that person's, never whoever the
    conversation's last search was for (code review of round 38, finding 5)."""
    titular = _ids.dni((usuario or {}).get("dni"))
    if not titular or not cambia:
        return None
    personas = [titular] + [_ids.dni(d.get("dni")) for d in (chat_store.list_dependents(titular) or [])
                            if _ids.dni(d.get("dni"))]
    for dni in personas:
        held = _held_to_move(usuario, sid, dni)[1]
        if held and str(held.get("id")) == str(cambia):
            return dni
    return None


def _in_sentence(texto, lang):
    """A date phrase placed after a preposition: its weekday lower case where
    the language writes it so (`site_schedule.lowers_weekdays`)."""
    from app.patient_web import site_schedule
    texto = str(texto or "")
    return texto[:1].lower() + texto[1:] if site_schedule.lowers_weekdays(lang) else texto


def turno_words(s, sid, held, lang):
    """`{service, held}`: how a sentence about a turno the account holds names
    it — the service's name and its day and time after «del» («viernes 4 de
    diciembre, 08:00»), formatted in `lang` from the turno's local `dia` and
    `hora` (`booking_create._held_turno`'s shape), its `cuando` otherwise.
    The one builder of the change question and of the cancel answer
    (usability round 39, D6)."""
    from app.patient_web import site_schedule
    antes = site_schedule.long_date(held["dia"], held["hora"]) if held.get("dia") and held.get("hora") \
        else held.get("cuando")
    return {"service": nombre_servicio(s, lang) or sid, "held": _in_sentence(antes, lang)}


def _change_proposal(s, sid, held, quien, intent, titular_dni, dia, hora, invocation):
    """«¿Cambio tu turno de Medicina general del viernes 4 de diciembre, 08:00,
    al sábado 12 de diciembre, 14:00? Respondé «Confirmar».»: the proposal at
    the booking limit, which a «sí» turns into the move of the held turno
    (`confirm_booking_reply` → `_move_held_turno`) — the same move «Cambiar
    día u hora» in «Mis turnos» makes (usability round 37, J2: «¿Confirmás la
    solicitud…?» was answered «Se puede tener uno por vez»). Both dates are
    the absolute ones, so «del» never meets «mañana»."""
    from app.core import i18n
    from app.patient_web import site_schedule
    lang, token = i18n.bind_lang(invocation.language or i18n.active())
    try:
        # the held turno's day and time formatted here, in the proposal's
        # language, by the same formatter as the new one — `cuando` was
        # worded in whatever language was active (code review of round 37, finding 6)
        datos = dict(turno_words(s, sid, held, lang), name=quien or "",
                     when=_when_with_doctor(_in_sentence(site_schedule.long_date(dia, hora), lang),
                                            sid, dia, hora, held, lang),
                     word=i18n.t_or('ai.booking.confirm_word', 'Confirmar', lang))
        if quien:
            note = i18n.t_or('ai.booking.change_proposal_other',
                             '¿Cambio el turno de {name} de {service} del {held}, al {when}? Respondé «{word}».',
                             lang, **datos)
        else:
            note = i18n.t_or('ai.booking.change_proposal',
                             '¿Cambio tu turno de {service} del {held}, al {when}? Respondé «{word}».',
                             lang, **datos)
        # under the limit's own sentence, which already named the turno and
        # whose it is (usability round 38, J1)
        pregunta = i18n.t_or('ai.booking.change_offer', '¿Lo cambio al {when}? Respondé «{word}».',
                             lang, **datos)
    finally:
        i18n.unbind(token)
    # whose turno and which day and time it held: the «sí» names that person
    # and moves the turno only while it is still that one (code review of
    # round 37, finding 4)
    paciente = _ids.dni((intent or {}).get('patient_dni')) or titular_dni
    chat_store.chat_save_message(invocation.channel, invocation.conversation_key,
        {'role': 'booking_proposal', 'args': intent, 'patient_dni': titular_dni, 'created': clock_time(),
         'lang': lang, 'cambia': held["id"], 'cambia_dni': paciente, 'cambia_quien': quien or '',
         'cambia_dia': held.get("dia") or '', 'cambia_hora': held.get("hora") or ''})
    href = f'/service/{sid}/book?' + urlencode({'slots': 1, 'change': held["id"], 'slot': f'{dia}T{hora}'})
    return {'confirmation_required': True, 'href': href, 'cambia': held["id"],
            'confirmation_label': nombre_servicio(s, lang) or sid, 'nota': note, 'pregunta': pregunta}


def _still_the_held_turno(proposal, sid):
    """The turno the change proposal named, read again at the «sí»: still
    open, still the one this person holds in this service, still on the day
    and time the question named. None when it was cancelled, moved or
    decided meanwhile (code review of round 37, finding 4)."""
    from app.modules.turnos import booking_create
    held = booking_create._held_turno(_ids.dni(proposal.get('cambia_dni') or proposal.get('patient_dni')), sid)
    if not held or str(held.get("id")) != str(proposal.get('cambia')):
        return None
    if proposal.get('cambia_dia') and held.get("dia") != proposal.get('cambia_dia'):
        return None
    if proposal.get('cambia_hora') and held.get("hora") != proposal.get('cambia_hora'):
        return None
    return held


def _held_gone_reply(usuario, proposal, args, idioma, channel, key, servicio):
    """The held turno is no longer the one the question named: nothing is
    moved, the patient hears why and gets a fresh question for the same day
    and time — a plain booking now, or a change of whatever they hold now —
    which waits for its own «sí» (code review of round 37, finding 4)."""
    from app.core import i18n
    quien = proposal.get('cambia_quien') or ''
    lang_b, token = i18n.bind_lang(idioma)
    try:
        if quien:
            linea = i18n.t_or('ai.booking.change_held_gone_other',
                              'El turno de {name} de {service} que iba a cambiar ya no está como antes: no cambié nada.',
                              lang_b, name=quien, service=servicio)
        else:
            linea = i18n.t_or('ai.booking.change_held_gone',
                              'Tu turno de {service} que iba a cambiar ya no está como antes: no cambié nada.',
                              lang_b, service=servicio)
    finally:
        i18n.unbind(token)
    out = _tool_request(usuario, dict(args), ToolInvocation(
        channel=channel, conversation_key=key, language=idioma)) if channel and key else {}
    out = dict(out or {})
    if out.get('nota'):
        out['nota'] = linea + ' ' + out['nota']
    elif isinstance(out.get('error'), str):
        out['error'] = linea + ' ' + out['error']
    else:
        out['nota'] = linea
    return out


def _move_held_turno(usuario, proposal, lang=None, channel=None, key=None):
    """The «sí» to a change proposal (`_change_proposal`): the held turno
    moves to the proposal's day and time through the patient's own move
    (`booking_patient._reschedule_core`, «Cambiar día u hora»), with the
    doctor and the preference the wizard would send. The receipt is a line
    the code writes and names whose turno it is; a time taken meanwhile gets
    the same remedy a booking's does (`horario_no_disponible`).

    The held turno is read again first: cancelled, moved or decided since
    the question, nothing is moved and a fresh question takes its place; a
    proposal for the time it already holds says so instead of failing
    (code review of round 37, finding 4)."""
    from app.core import i18n
    from app.modules.turnos import booking_patient
    from app.patient_web import site_catalog, site_schedule
    args = proposal.get('args') or {}
    sid = str(args.get('service_id') or '')
    dia, hora = str(args.get('date') or '')[:10], str(args.get('time') or '')[:5]
    idioma = proposal.get('lang') or lang or i18n.active()
    quien = proposal.get('cambia_quien') or ''
    s = site_catalog._service_by_id(sid) or {}
    servicio = nombre_servicio(s, idioma) or sid
    held = _still_the_held_turno(proposal, sid)
    if held is None:
        return _held_gone_reply(usuario, proposal, args, idioma, channel, key, servicio)

    def _when(lang_b, medico=False):
        cuando = _in_sentence(site_schedule.long_date(dia, hora), lang_b)
        return _when_with_doctor(cuando, sid, dia, hora, held, lang_b) if medico else cuando

    if held.get("dia") == dia and held.get("hora") == hora:
        lang_b, token = i18n.bind_lang(idioma)
        try:
            datos = {"service": servicio, "name": quien, "when": _when(lang_b)}
            nota = i18n.t_or('ai.booking.change_same_other',
                             'El turno de {name} de {service} ya es el {when}: queda como está.', lang_b, **datos) \
                if quien else i18n.t_or('ai.booking.change_same',
                                        'Tu turno de {service} ya es el {when}: queda como está.', lang_b, **datos)
        finally:
            i18n.unbind(token)
        return {'ok': True, 'reprogramada': False, 'solicitud_id': proposal['cambia'],
                'turno_elegido': {'dia': dia, 'hora': hora}, 'nota': nota}

    medico_id, preferencia = _lo_que_manda_el_wizard(sid, dia, hora, idioma)
    cuerpo = {"dia": dia, "hora": hora, "preferencia": preferencia}
    if medico_id:
        cuerpo["slot_medico_id"] = medico_id
    dni = _ids.dni((usuario or {}).get('dni'))
    status, payload = booking_patient._reschedule_core(None, dni, proposal['cambia'], lambda: cuerpo, usuario)
    lo_propio_releer()
    error = (payload or {}).get('error') if status != 200 else None
    if error in ('no_encontrado', 'no_reprogramable', 'turno_pasado'):
        # cancelled, decided or past between the reading and the move
        return _held_gone_reply(usuario, proposal, args, idioma, channel, key, servicio)
    lang_b, token = i18n.bind_lang(idioma)
    try:
        datos = {"service": servicio, "name": quien, "when": _when(lang_b, medico=status == 200)}
        if status == 200:
            estado = str(((payload or {}).get('solicitud') or {}).get('estado') or '')
            if estado == 'aprobada':
                nota = i18n.t_or('ai.booking.changed_other', 'Listo: el turno de {name} de {service} pasó al {when}.',
                                 lang_b, **datos) if quien else \
                    i18n.t_or('ai.booking.changed', 'Listo: tu turno de {service} pasó al {when}.', lang_b, **datos)
            else:
                nota = i18n.t_or('ai.booking.changed_asked_other',
                                 'Listo: el pedido de turno de {name} de {service} pasó al {when}. El centro lo confirma.',
                                 lang_b, **datos) if quien else \
                    i18n.t_or('ai.booking.changed_asked',
                              'Listo: tu pedido de turno de {service} pasó al {when}. El centro lo confirma.',
                              lang_b, **datos)
            return {'ok': True, 'reprogramada': True, 'solicitud_id': proposal['cambia'], 'estado': estado,
                    'turno_elegido': {'dia': dia, 'hora': hora}, 'nota': nota}
        if error == 'mismo_horario':
            nota = i18n.t_or('ai.booking.change_same_other',
                             'El turno de {name} de {service} ya es el {when}: queda como está.', lang_b, **datos) \
                if quien else i18n.t_or('ai.booking.change_same',
                                        'Tu turno de {service} ya es el {when}: queda como está.', lang_b, **datos)
            return {'ok': True, 'reprogramada': False, 'solicitud_id': proposal['cambia'],
                    'turno_elegido': {'dia': dia, 'hora': hora}, 'nota': nota}
        if status == 409:
            # taken meanwhile, the doctor busy, out of the horizon or the agenda
            return {'error': 'turno_tomado', 'horario_no_disponible': _horario_ido(sid, dia, hora)}
        if quien:
            return {'error': i18n.t_or('ai.booking.change_failed_other',
                                       'No pude cambiar el turno de {name}. Desde Mis turnos lo cambiás con «Cambiar día u hora».',
                                       lang_b, **datos)}
        return {'error': i18n.t_or('ai.booking.change_failed',
                                   'No pude cambiar tu turno. Desde Mis turnos lo cambiás con «Cambiar día u hora».',
                                   lang_b)}
    finally:
        i18n.unbind(token)


def _abre_mas_adelante(s, sid, lang=None):
    """A request with no time for a service with no free slot whose agenda
    opens on a known date: the answer the page gives — the calendar's «Los
    turnos del … se habilitan ….» (`habilita`, the code's line,
    `chat_agent._tool_ending`) and the page's own way to write the case
    («Contanos tu caso», `accion`) — or None. The chat offered to file such
    a request, then answered «Elegí y confirmá el turno en la página del
    servicio» over a page that said «No hay turnos disponibles» (usability
    round 44, E)."""
    if _slots_de(s):
        return None
    from app.modules.chat import chat_opening
    paso = chat_opening.opens_reply(s, sid, lang)
    if not paso:
        return None
    # the whole reply, service and centre included (usability round 45, J3)
    return {"error": paso["texto"], "habilita": paso["texto"], "habilita_paso": paso, "remedio": True,
            "accion": paso["accion"]}


@_una_lectura_de_avisos
def _tool_request(usuario, args, _invocation):
    sid =str(args.get("service_id") or "").strip()
    from app.patient_web import site_availability, site_catalog, site_schedule
    s = site_catalog._service_by_id(sid)
    if not s:
        return {"error": f"no existe el servicio '{sid}' — buscalo con search_services"}
    modo = s.get("modo")
    from app.core import i18n as _i18n
    from app.patient_web import catalog as _catalog
    if _catalog.center_animals(s.get("centro")):
        return {"error": _i18n.t_or("chat.animal_book_on_web",
                                    "este turno se pide en la web, eligiendo el animal: usá el botón Pedir turno de la página del servicio",
                                    _i18n.active())}
    if not site_availability._offers_appointments(s):
        if _con_turno_de_admision(s) or _cierre_de(s):
            return {"error": _nota_sin_reserva(s)}
        out = {"error": "este servicio no reserva turnos: se atiende por orden de llegada",
               "horario": _horario_publicado(s)[0] or "consultar en el centro",
               # read by chat_facts.final_check: a walk-in never gets «no free times»
               "por_orden_de_llegada": True}
        aviso = _aviso_de(s)
        if aviso:
            out["aviso"] = aviso
        return out
    if modo in ("walkin", "walkin_con_orden"):
        # abre el mismo día: para el resto del flujo es un turno común, con o
        # sin orden según el walk-in del que viene
        modo = "solicitud_con_orden" if modo == "walkin_con_orden" else "solicitud"

    dia = str(args.get("date") or "").strip()
    hora = str(args.get("time") or "").strip()
    preferencia = str(args.get("preference") or "").strip()
    pd = _ids.dni(args.get("patient_dni"))
    titular_dni = _ids.dni((usuario or {}).get("dni"))
    paciente_dni = pd or titular_dni
    invocation = _invocation or ToolInvocation()
    intent = {key: args.get(key) for key in ('service_id','date','time','preference','patient_dni','orden_token') if args.get(key)}
    confirmed = invocation.confirmed_booking == intent
    orden_token = str(args.get("orden_token") or "").strip() or None
    if dia or hora:
        try:
            datetime.strptime(dia + 'T' + hora, '%Y-%m-%dT%H:%M')
        except ValueError:
            return {'error':'Elegí un día y horario válidos.'}
    if not (dia or hora) and not orden_token:
        abre = _abre_mas_adelante(s, sid, invocation.language)
        if abre:
            return abre
    if not confirmed:
        order_error = _booking_order_error(modo, orden_token, sid)
        if order_error:
            return order_error
        # a site path: see _tool_cancel
        href = f'/service/{sid}/book'
        if dia and hora:
            href += '?' + urlencode({'slot': f'{dia}T{hora}'})
        from app.core import i18n
        note = i18n.t_or('ai.booking.confirm', 'Elegí y confirmá el turno en la página del servicio.', i18n.active())
        if invocation.channel and invocation.conversation_key and dia and hora:
            # Store a proposal only. Arguments such as confirmed/approve are ignored.
            # The person is the holder or one in their care, never the
            # model's bare DNI: an unknown one gets the «not in your care»
            # remedy and never reaches the held-turno lookup below, which
            # prints that turno's day and time (code review of round 37, finding 1)
            person = _person_of_the_account(titular_dni, paciente_dni)
            if person is None:
                from app.modules.turnos import booking_create
                _, token_u = i18n.bind_lang(invocation.language or i18n.active())
                try:
                    return booking_create._unlinked_dependent_response()
                finally:
                    i18n.unbind(token_u)
            name =' '.join(str((person or {}).get(k) or '') for k in ('nombre','apellido')).strip() or paciente_dni
            # At the booking limit a proposal never asks for a booking the
            # limit then refuses: with ONE turno holding it, the question
            # moves THAT turno; with none to name, no question at all
            # (usability round 37, J2)
            limite, held = _held_to_move(usuario, sid, paciente_dni)
            if limite and not held:
                return {'error': limite.get('detalle') or 'limite_turnos_activos', 'limite_turnos': limite}
            if held:
                quien = None if paciente_dni == titular_dni else (given_name((person or {}).get('nombre')) or None)
                return _change_proposal(s, sid, held, quien, intent, titular_dni, dia, hora, invocation)
            # {when} is the shared «day, hour» phrase («Hoy, 14:40» / «Mañana, sábado 11, 09:00» /
            # «Martes 14 de julio, 09:00»), its own sentence: no article, no «a las» around it.
            # The proposal is a line the code writes to the patient: in the
            # conversation's language, the date included, not the page's.
            lang, token = i18n.bind_lang(invocation.language or i18n.active())
            try:
                when = site_schedule._friendly_date(dia, hora)
                # {word} is the very word _is_confirm_reply accepts in this language.
                note = _proposal_line(s, sid, name, dia, hora, when, lang)
                # an hour outside the usual ones says the hours of THAT day
                # first — all of them, digits only so every language reads
                # them: the question came after «los martes desde las 13»
                horas = _horas_del_dia(s, dia)
                if any(a <= hora < b for a, b in horas["extra"]):
                    note = i18n.t_or('ai.booking.proposal_extra_day',
                                     'Horario de ese día: {hours}. Es una fecha fuera del horario habitual.',
                                     lang, hours=', '.join(f'{a}–{b}' for a, b in horas["tramos"])) + ' ' + note
            finally:
                i18n.unbind(token)
            chat_store.chat_save_message(invocation.channel, invocation.conversation_key,
                {'role':'booking_proposal','args':intent,'patient_dni':titular_dni,'created':clock_time(),
                 'lang':lang})
        # No service link here: the question's own link already opens the
        # service (`confirmation_label`); `_enlaces_de_cuenta` adds the booked
        # service's link only to a booking that went through.
        return {'confirmation_required':True, 'href':href, 'confirmation_label':nombre_servicio(s, invocation.language or i18n.active()) or sid, 'nota':note}
    puede_recuperar = bool(paciente_dni)
    if pd and pd != titular_dni:
        # Do not use an arbitrary DNI as a recovery lookup key. The normal
        # create path below owns the patient_no_vinculado response.
        try:
            puede_recuperar = bool(chat_store.get_dependent(titular_dni, pd))
        except Exception:  # noqa: BLE001
            puede_recuperar = False

    if dia or hora:
        if not (dia and hora):
            return {"error": "para elegir un horario concreto mandá dia Y hora (los dos)"}
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", dia) or not re.match(r"^\d{2}:\d{2}$", hora):
            return {"error": "el día o la hora no tienen el formato esperado"}

        # If the durable create completed but the browser lost the response,
        # recover the same request before checking availability.  The existing
        # hold intentionally makes the slot disappear from _slots_de().
        existente = None
        if puede_recuperar:
            try:
                existente = chat_store.active_booking_request_by_slot(
                    paciente_dni, sid, dia, hora)
            except Exception:  # noqa: BLE001 — recovery must never block booking
                existente = None
        if existente:
            estado = existente.get("estado") or "pendiente"
            out = {
                "ok": True,
                "solicitud_id": existente.get("id"),
                "estado": estado,
                "turno_elegido": {"dia": dia, "hora": hora},
                "recuperada": True,
                **_servicio_reservado(s, sid, invocation.language),
            }
            out.update(_receipt_or_short(titular_dni, existente.get("id"), s, estado, dia, hora,
                                         bool(orden_token), invocation.language))
            return out

    order_error = _booking_order_error(modo, orden_token, sid)
    if order_error:
        return order_error

    body = {"servicio_id": sid, "centro_slug": s.get("centro") or ""}
    if orden_token:
        body["orden_token"] = orden_token

    if dia or hora:
        slots = _slots_de(s)
        if slots and not any(t["dia"] == dia and t["hora"] == hora for t in slots):
            return {"error": f"el horario {dia} {hora} no está entre los elegibles",
                    "horario_no_disponible": _horario_ido(sid, dia, hora),
                    "turnos_disponibles": slots[:20]}
        body["slot_dia"], body["slot_hora"] = dia, hora
        # what the wizard sends with a picked time: the doctor who holds it
        # and «<doctor> · <absolute day, hour>» — the card of «Mis turnos»
        # says the day, the hour and who attends from these two (round 32, J5)
        medico_id, escrito = _lo_que_manda_el_wizard(sid, dia, hora, invocation.language)
        if medico_id:
            body["slot_medico_id"] = medico_id
        if escrito:
            preferencia = escrito
    if preferencia:
        body["preferencia"] = preferencia

    if pd:
        body["paciente_dni"] = pd

    from app.core import i18n
    from app.modules.turnos import booking_create
    # Trusted transport metadata, never a model-provided argument. This also
    # protects a service whose auto-confirm policy changes after our read.
    # the refusal's own remedy (`detalle`, `accion`) is written in the
    # language bound here: the conversation's, not the request's cookie
    _, token = i18n.bind_lang(invocation.language or i18n.active())
    try:
        st, j = booking_create.create_request(usuario, body, allow_auto_confirmation=True)
    finally:
        i18n.unbind(token)
    if st == 200 and j.get("ok"):
        state = j.get('estado') or ('aprobada' if j.get('auto_confirmada') else 'pendiente')
        out = {"ok": True, "solicitud_id": j.get("id"), "estado": state,
               **_servicio_reservado(s, sid, invocation.language)}
        out.update(_receipt_or_short(titular_dni, j.get("id"), s, state, dia, hora,
                                     bool(orden_token), invocation.language))
        if dia and hora:
            out["turno_elegido"] = {"dia": dia, "hora": hora}
        return out
    # ONE mapping for every refusal of the endpoint (usability round 33, J1)
    from app.modules.chat import chat_refusal

    def _ido():
        return {"error": "ese horario ya no está libre — elegí otro",
                "horario_no_disponible": _horario_ido(sid, dia, hora),
                "turnos_disponibles": _slots_de(s)[:20]}
    return chat_refusal.booking_refusal(
        j, sid, nombre_servicio(s, invocation.language), _ido, invocation.language)


# Las mismas etiquetas que pinta "Mis solicitudes" en la cuenta
# (account-requests.mjs, locales/*/account.mine.json): el chat las reusa para
# que un estado no se lea «pendiente» en crudo dentro de una conversación en
# ruso o inglés — el valor crudo queda en `estado`, el texto hablado es
# `estado_texto`.
_ESTADO_KEYS = {
    "pendiente": ("account.mine.requests.status_pending",
                  "La estamos revisando"),
    "aprobada": ("account.mine.requests.status_approved", "Aprobada"),
    "rechazada": ("account.mine.requests.status_rejected", "Rechazada"),
}


def _estado_texto(estado, cancelada_por=None, confirmado=False, lang=None):
    # A cancellation reads by who cancelled — one text with the account page and the email.
    # An approved turno with its day and time ahead reads «Confirmado», the word its card
    # in the account prints (appointment-card.mjs, usability round 29, J11).
    # `lang`: the conversation's language, the one the model repeats it in.
    if confirmado and str(estado or "").strip().lower() == "aprobada":
        try:
            from app.core import i18n
            return i18n.t_or("account.mine.requests.confirmed", "Confirmado", lang or i18n.active())
        except Exception:  # noqa: BLE001 — degrada al español del pack
            return "Confirmado"
    if str(estado or "").strip().lower() == "cancelada":
        from app.modules.turnos import booking_requests
        par = booking_requests.CANCELLED_LABELS.get(cancelada_por) or booking_requests.CANCELLED_LABELS[None]
    else:
        par = _ESTADO_KEYS.get(str(estado or "").strip().lower())
    if not par:
        return estado
    clave, default = par
    try:
        from app.core import i18n
        return i18n.t_or(clave, default, lang or i18n.active())
    except Exception:  # noqa: BLE001 — degrada al español del pack
        return default


def _tool_mine(usuario, args, invocation):
    from app.modules.turnos import booking_requests
    # The conversation's language (`chat_full` resolves it per turn), not the
    # page's: an English conversation on the Spanish site read «martes 15 de
    # diciembre» and «Confirmado» and was told to repeat them word for word
    # (code review of round 29).
    lang = getattr(invocation, "language", None) or None
    dni = _ids.dni(usuario.get("dni"))
    rows = [] if claim_gate.hidden(dni) else chat_store.list_by_dni(dni)
    nombres, centro_de = {}, {}
    try:
        from app.patient_web import catalog
        servicios = catalog.services()
        nombres = {s.get("id"): s.get("nombre") for s in servicios}
        centro_de = {s.get("id"): s.get("centro") for s in servicios}
        nombres.update({k: v for k, v in _nombres_localizados(servicios, lang).items() if v})
    except Exception:  # noqa: BLE001
        pass
    try:
        centros = _centros_nombre(lang) or {}
    except Exception:  # noqa: BLE001 — the row keeps its service and day
        centros = {}
    args = args or {}
    cancelados = args.get("cancelados") in (True, "true")
    if cancelados:
        # «¿cuál cancelé?»: only this person's own cancelled requests, the
        # latest cancelled first, five at most (usability round 31, J8)
        propias = sorted((r for r in rows if r.get("estado") == "cancelada"
                          and _ids.dni(r.get("dni")) == dni),
                         key=lambda r: str(r.get("cancelada_en") or r.get("created") or ""),
                         reverse=True)
        mas, rows = max(0, len(propias) - 5), propias[:5]
    out = []
    max_rows = 100
    for r in rows[:max_rows]:
        # «Qué llevar» from the reader's side (code review of round 48, R3)
        row = booking_requests._public_row(r, viewer_dni=dni)
        row["servicio"] = (nombres.get(row.get("servicio_id"))
                           or booking_requests._service_name(row.get("servicio_id")))
        # The centre by name, the way the account card names it: the chat
        # said a turno's centre wrong reading only the slug (usability round 30, J3).
        # A row stored without its slug takes its service's centre.
        slug = row.get("centro_slug") or centro_de.get(row.get("servicio_id"))
        if centros.get(slug):
            row["centro"] = centros[slug]
        row.pop("preparacion", None)
        cuando = _cuando_del_turno(row.get("turno_dt") or row.get("turno_pedido"), lang)
        if cuando:
            row["cuando"] = cuando
        row["estado_texto"] = _estado_del_turno(row, bool(cuando), lang)
        if slug:
            # the centre's address and numbers as its page prints them: the
            # item a follow-up asks about (round 31, J3/J5)
            row["centro_slug"] = slug
            row["centro_direccion"] = _direccion_del_centro(slug)
            row.update(_telefonos_del_centro(slug))
        out.append(row)
    result = {"solicitudes": out, "truncated": len(rows) > max_rows}
    # The person asked for cancelled/past ones too: the printed list adds them
    # (`chat_facts.own_turnos_block`, usability round 30, J2).
    if args.get("anteriores") in (True, "true"):
        result["anteriores"] = True
    if cancelados:
        result["cancelados"] = True
        result["cancelados_mas"] = mas
    if args.get("telefono") in (True, "true"):
        result["pide_telefono"] = True
    cual = _posicion(args.get("cual"))
    if cual:
        # «the second one»: the item of the list the person last saw, in the
        # order it was printed (`chat_agent._save_shown`, round 31, J3)
        result["cual"] = cual
        orden = _orden_mostrado(invocation)
        if orden and cual <= len(orden):
            result["elegido"] = orden[cual - 1]
    return result


def _posicion(valor):
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return 0
    return n if 0 < n < 100 else 0


def _orden_mostrado(invocation):
    """The request ids of the last own-turnos list the conversation printed,
    in its order, or []."""
    canal = getattr(invocation, "channel", None)
    clave = getattr(invocation, "conversation_key", None)
    if not canal or not clave:
        return []
    try:
        visto = chat_store.chat_last_shown(canal, clave, "turnos") or {}
    except Exception:  # noqa: BLE001 — without it the code orders the rows itself
        return []
    return [i for i in visto.get("turnos") or [] if isinstance(i, int)]


def _direccion_del_centro(slug):
    try:
        from app.patient_web import site_centers
        return str((site_centers._centers_by_slug().get(slug) or {}).get("address") or "").strip()
    except Exception:  # noqa: BLE001 — the item keeps its centre's name
        return ""


def _estado_del_turno(row, con_dia, lang):
    """The state the account's card prints: «Confirmado» for an approved one
    ahead; nothing for a visit that took place (the card prints no label,
    never «Aprobada»); «No llegó a confirmarse» for a pending one whose day
    passed (round 31, J8)."""
    estado = str(row.get("estado") or "").strip().lower()
    pasado = _turno_pasado(row.get("turno_dt") or row.get("turno_pedido"))
    if pasado and estado == "aprobada":
        return ""
    if pasado and estado == "pendiente":
        from app.core import i18n
        return i18n.t_or("account.mine.requests.past_unconfirmed", "No llegó a confirmarse",
                         lang or i18n.active())
    return _estado_texto(row.get("estado"), row.get("cancelada_por"),
                         confirmado=con_dia and not pasado, lang=lang)


def _cuando_del_turno(turno_dt, lang=None):
    """«martes 15 de diciembre, 12:20» / «mañana, martes 15, 12:20»: an
    appointment's day and time as the public site prints them
    (`remedies.when_in_phrase`, the friendly date of the pages), read off the
    stored wall-clock string; "" without a time. The chat wrote «15/12» and
    «12.30» where the pages said «Martes 15 de diciembre» and «12:30»
    (usability round 29, J11).

    `lang`: the conversation's language (`ToolInvocation.language`), not the
    page's — the model repeats this phrase word for word. A day of another
    year carries its year, in the pages' own form (`date.long_year`); a day of
    the current one does not, as the cards write it (round 31, J8 — the year
    on every past row of this year was the code review of round 29's rule;
    the weekday and the «Past» heading of the prompt keep «12 de marzo» from
    reading as the coming March)."""
    texto = str(turno_dt or "")
    if len(texto) < 16 or texto[10] not in "T ":
        return ""
    try:
        from app.core import i18n
        from app.modules.turnos import remedies
        from app.patient_web import site_base
        hoy = site_base._today_art()
        # the year only outside the current one, as the cards write it (round 31, J8)
        return remedies.when_in_phrase(texto[:10], texto[11:16], lang or i18n.active(), hoy,
                                       year=texto[:4] != str(hoy.year))
    except Exception:  # noqa: BLE001 — the raw time stays in turno_dt
        return ""


def turno_ya_paso(turno_dt, ahora=None):
    """True when an appointment's time has passed — THE comparison with now of
    the chat: the `my_requests` tool's «Confirmado», the prompt's
    upcoming/past split and the code-built own-turnos block
    (`chat_facts.is_open_request`) all ask it. The
    stored wall-clock time is read in the installation's timezone (`tz.py`);
    a day without a time has passed once that day is over; an unreadable value
    has not (code review of round 29: a 09:00 turno of today still read
    «Confirmado» at 17:00)."""
    from app.core import tz
    ahora = ahora or core_clock.now()
    texto = str(turno_dt or "").strip()
    try:
        if len(texto) <= 10:
            return date.fromisoformat(texto[:10]) < ahora.astimezone(tz.tzinfo()).date()
        cuando = datetime.fromisoformat(texto)
    except ValueError:
        return False
    if cuando.tzinfo is None:
        cuando = cuando.replace(tzinfo=tz.tzinfo())
    return cuando < ahora


def _turno_pasado(turno_dt):
    """True when the stored appointment time has passed (`turno_ya_paso`)."""
    try:
        return turno_ya_paso(turno_dt)
    except Exception:  # noqa: BLE001
        return False


def _tool_cancel(usuario, args, _invocation):
    from app.core import i18n
    try:
        sid = int(args.get("id"))
    except (TypeError, ValueError):
        return {"error": "id inválido"}
    # A site path, like every link of an answer: the site's links admit nothing
    # else (`_acumulador_de_enlaces`), and WhatsApp puts the origin in front
    # itself (`chat_agent.chat`). An absolute address reached neither as a link
    # (usability round 28, J4).
    lang = i18n.active()
    return {"confirmation_required": True, "href": f"/request/{sid}",
            "confirmation_label": i18n.t_or("ai.cancel.link", "el turno", lang),
            "nota": _cancel_note(usuario, sid, lang)
            or i18n.t_or("ai.cancel.confirm", "Para cancelar, abrí el turno y confirmá la cancelación.", lang)}


def _cancel_note(usuario, rid, lang):
    """«Para cancelar el turno de Ana de Cardiología del viernes 4 de diciembre,
    09:40, abrí el turno y confirmá la cancelación.»: the cancel answer names
    the turno — whose, which service, day and hour — with the change
    question's own words (`turno_words`, usability round 39, D6: it named
    nothing). Only an open turno of the account's holder or of one in their
    care; None otherwise (the generic sentence, nothing about another
    person's request is read out)."""
    from app.core import i18n, tz
    from app.patient_web import site_catalog
    titular = _ids.dni((usuario or {}).get("dni"))
    if not titular:
        return None
    try:
        fila = chat_store.get_booking_request(rid) or {}
    except Exception:  # noqa: BLE001 — unread: the generic sentence
        return None
    dni = _ids.dni(fila.get("dni"))
    if not dni or fila.get("estado") not in ("pendiente", "aprobada"):
        return None
    persona = _person_of_the_account(titular, dni)
    if persona is None:
        return None
    dt = fila.get("turno_dt") if fila.get("estado") == "aprobada" else None
    if dt is not None and _turno_pasado(dt):
        # an approved turno already past is no turno to cancel: the generic
        # sentence, as `booking_create._held_turno` holds only one still
        # ahead (code review of round 39, finding 5)
        return None
    dt = dt or fila.get("requested_at")
    local = dt.astimezone(tz.tzinfo()) if hasattr(dt, "astimezone") else None
    if local is None:
        return None
    s = site_catalog._service_by_id(fila.get("servicio_id")) or {}
    datos = turno_words(s, fila.get("servicio_id") or "",
                        {"dia": local.date().isoformat(), "hora": local.strftime("%H:%M")}, lang)
    # whose turno it is, by name, the holder's own too (usability round 40, J4:
    # «tu turno de Nutrición» said the service and the day, never the person);
    # «tu turno» only when no name is known
    nombre = given_name(persona.get("nombre") or fila.get("nombre")
                        or ((usuario or {}).get("nombre") if dni == titular else None))
    if not nombre:
        return i18n.t_or("ai.cancel.confirm_turno",
                         "Para cancelar tu turno de {service} del {held}, abrí el turno y confirmá la cancelación.",
                         lang, **datos)
    return i18n.t_or("ai.cancel.confirm_turno_other",
                     "Para cancelar el turno de {name} de {service} del {held}, abrí el turno y confirmá la "
                     "cancelación.", lang, name=nombre, **datos)


def _tool_whoami(usuario, args, _invocation):
    u = usuario or {}
    dni = _ids.dni(u.get("dni"))
    out = {
        "dni": dni or None,
        "nombre": u.get("nombre"),
        "apellido": u.get("apellido"),
        "nacimiento": _iso(u.get("nacimiento")),
        "sexo": u.get("sexo"),
        "tiene_contacto": bool(u.get("contacto")),
        "tiene_email": bool(u.get("email")),
    }
    out["dependientes"] = []
    if dni:
        try:
            for d in (chat_store.list_dependents(dni) or []):
                out["dependientes"].append({
                    "dni": d.get("dni"), "nombre": d.get("nombre"),
                    "apellido": d.get("apellido"), "nacimiento": _iso(d.get("nacimiento")),
                    "sexo": d.get("sexo"),
                    "vinculo": d.get("vinculo"),
                })
        except Exception:  # noqa: BLE001
            pass
    return out


def _tool_lab_results(usuario, args, _invocation):
    """Los informes de laboratorio del titular autenticado (ai.lab_results.
    informes_de — la MISMA fuente que la pestaña Laboratorio de la cuenta).
    Un informe sensible ya sale redactado del lado del servidor: {"fecha",
    "sensible": true} y NADA más cruza el cable."""
    from app.ai import lab_results
    titular = _ids.dni((usuario or {}).get("dni"))
    if not titular:
        return {"error": "hay que iniciar sesión para ver los resultados de "
                         "laboratorio"}
    if claim_gate.hidden(titular):
        return {"informes": [], "total": 0, "analisis_pendiente": 0,
                "nota": "la cuenta todavía no fue verificada por el mostrador"}
    paciente_dni = _ids.dni(args.get("patient_dni"))
    if paciente_dni and paciente_dni != titular:
        try:
            vinculados = {
                str(d.get("dni") or "")
                for d in (chat_store.list_dependents(titular) or [])
            }
        except Exception:  # noqa: BLE001 — sin poder verificar, no se pasa
            vinculados = set()
        if paciente_dni not in vinculados:
            return {"error": "ese DNI no está vinculado como persona a cargo "
                             "de esta cuenta — se agrega desde Mi cuenta en la web"}
    informes, _fuentes, _series, pendiente = lab_results.informes_de(
        paciente_dni or titular)
    return {
        "informes": informes[:10],
        "total": len(informes),
        "analisis_pendiente": pendiente,
        "nota": ("un informe `sensible` sólo informa su fecha: el médico lo "
                 "comenta en la consulta"),
    }


def _identidad_ia(usuario, client_ip=None):
    """Identidad para el enfriamiento por imagen: el DNI de la cuenta si hay
    una autenticada; si no (no debería pasar — analyze_order queda excluido
    de las superficies anónimas), cae a una IP resuelta por el transporte."""
    dni = _ids.dni((usuario or {}).get("dni"))
    if dni:
        from app.ai import abuse_guard
        return abuse_guard.patient_key(dni)   # the web's key: one person, one cooldown
    return f"ip:{client_ip}" if client_ip else None


def analizar_orden_para(identity, orden_bytes, orden_mime, orden_filename,
                        servicio_id="", especialidad="", before_ai=None, dni=None):
    """Gate de ai_cooldown + booking_referrals.analyze_referral_bytes, en un solo lugar
    — lo usan la tool analyze_order (MCP y chat) y whatsapp_chat.py para las
    fotos de orden que llegan como adjunto. `dni` es el paciente conocido, que
    queda en el gasto (ai_costs `user_dni`); nunca se deduce de `identity`.
    Nunca levanta estructuralmente: siempre devuelve un dict con "ok" o "error".
    La misma regla que la subida web (booking_referrals): cuenta para el
    enfriamiento sólo la orden que llega a la IA ahora — con la lectura apagada
    (TURNOS_AI_REFERRAL_READING=0) o la IA caída la orden queda para revisión y
    no gasta el intento."""
    from app.ai import ai_health
    ok, espera = ai_cooldown.attempt(identity) if ai_health.referral_reading_available() else (True, 0)
    if not ok:
        return {"error": "enfriamiento", "retry_after_seconds": espera,
                "mensaje": ai_cooldown.message(espera)}
    if before_ai is not None:
        blocked = before_ai()
        if blocked:
            return blocked
    from app.modules.turnos import booking_referrals
    token, ai_json, ia_disponible = booking_referrals.analyze_referral_bytes(
        orden_bytes, orden_mime, orden_filename, servicio_id, especialidad, dni=_ids.dni(dni) or None)
    out = {
        "ok": True, "orden_token": token,
        "veredicto": ai_json.get("verdict"), "resumen": ai_json.get("resumen"),
        "campos": ai_json.get("campos"),
        # documento.jurisdiccion_valida no viaja en el verdict (a diferencia
        # de es_orden_medica, que sí fuerza verdict='documento_equivocado'):
        # una orden de otra jurisdicción sigue siendo una orden real, así que
        # necesita su propia señal para que narrar_adjunto/orientar_orden_anonima
        # la puedan usar más abajo.
        "documento": ai_json.get("documento"),
        # The wizard's «Cómo preparar» reads it when the order travels on (round 4 J59).
        "preparacion": ai_json.get("preparacion"),
    }
    if not ia_disponible:
        out["ia_disponible"] = False
    return out


def narrar_adjunto(texto, resultado):
    """Teje el resultado de analizar_orden_para en el texto que ve el motor —
    compartido por whatsapp_chat.py y chat_api.py (adjunto en el chat del
    sitio, 2026-07-23): ninguno de los dos canales tiene un "tool call"
    nativo para adjuntos, así que el adjunto se resuelve ANTES de invocar al
    motor y su resultado se narra en el texto del usuario para que el modelo
    pueda actuar (pasar el orden_token a request_appointment, por ejemplo)."""
    texto = str(texto or "").strip()
    if resultado.get("ok"):
        campos = resultado.get("campos") or {}
        utiles = {}
        for key in ("especialidad", "especialidad_solicitada", "practicas"):
            value = campos.get(key)
            if isinstance(value, dict):
                value = value.get("valor")
            if value:
                utiles[key] = value
        campos_texto = json.dumps(utiles, ensure_ascii=False, separators=(",", ":"))
        documento = resultado.get("documento") or {}
        aviso_jurisdiccion = ""
        if documento.get("jurisdiccion_valida") is False:
            detectada = documento.get("jurisdiccion_detectada")
            aviso_jurisdiccion = (
                " ADVERTENCIA: la orden parece emitida en otra jurisdicción"
                + (f" ({detectada})" if detectada else "")
                + ", no en la de este hospital — decíselo al paciente, no la uses "
                  "para reservar el turno, y ofrecele un turno con Medicina "
                  "general (no necesita orden) para conseguir una orden válida.")
        return (texto + "\n\n[Adjuntó la foto/PDF de una orden médica; "
                f"ya se leyó: orden_token={resultado.get('orden_token')}, "
                f"veredicto={resultado.get('veredicto')}, "
                f"campos={campos_texto}.{aviso_jurisdiccion} "
                "No hace falta volver a analizarla.]").strip()
    return (texto + "\n\n[Adjuntó una orden pero no se pudo leer: "
            f"{resultado.get('error')}]").strip()


def _campo_orden(campos, *keys):
    for key in keys:
        value = (campos or {}).get(key)
        if isinstance(value, dict):
            value = value.get("valor")
        if value:
            return value
    return None


def _descartar_pending(token):
    """Remove an informational-only upload once no booking can consume it."""
    try:
        from app.core import referral_storage
        from app.modules.turnos import booking_referrals
        meta = booking_referrals._load_pending(token) or {}
        key = meta.get("orden_key")
        # Only a pending key: the metadata never points anywhere else.
        if key and str(key).startswith(referral_storage.PENDING):
            try:
                referral_storage.remove(key)
            except (OSError, ValueError):
                pass
        booking_referrals._discard_pending_meta(token)
    except Exception:  # noqa: BLE001 — privacy cleanup is best-effort
        pass


def _resultados_para_orden(rows, query):
    """Keep an uploaded order on the safest specific catalogue route.

    Search intentionally returns related services for browsing.  That is useful
    on a directory page but unsafe in the first answer to an order: an
    "ecografía infantil" must not be diluted with Medicina general merely
    because that service mentions paediatrics in its keywords, and an
    obstetric study must not default to the IVE-ILE service.  This only narrows
    a result when the order itself supplies that distinction; otherwise it
    leaves the catalogue result untouched.
    """
    rows = list(rows or [])
    query_norm = text_fold.ascii_words(query)

    def nombre(row):
        # `row["nombre"]` may already be localized (this narrows the SAME
        # "resultados" a chat visitor sees, per _tool_search's language-aware
        # nombre) — the classifiers below are hardcoded Spanish substrings, so
        # they need the CANONICAL (raw, un-localized) name via servicio_id,
        # never the display one. `catalog.services()` — not
        # site_catalog._service_by_id, which defaults to the LOCALIZED row.
        sid = str((row or {}).get("servicio_id") or "").strip()
        if sid:
            try:
                from app.patient_web import catalog
                canon = next((c for c in catalog.services() if c.get("id") == sid), None)
            except Exception:  # noqa: BLE001
                canon = None
            if canon is not None:
                return text_fold.ascii_words(canon.get("nombre"))
        return text_fold.ascii_words((row or {}).get("nombre"))

    is_ive = any(term in query_norm for term in ("ive", "ile", "interrupcion"))
    is_embarazo = any(term in query_norm for term in
                      ("obstetr", "embaraz", "gestacion", "prenatal", "morfologic"))
    is_infantil = any(term in query_norm for term in
                      ("infantil", "pediatr", "nino", "nina", "bebe", "cadera"))
    if is_ive:
        elegidos = [row for row in rows if "ive" in nombre(row) or "ile" in nombre(row)]
    elif is_embarazo:
        elegidos = [row for row in rows if "obstetrica" in nombre(row)]
    elif is_infantil:
        elegidos = [row for row in rows if "infantil" in nombre(row)]
    else:
        # A broad adult order such as "ecografía abdominal completa" maps to
        # the generic Ecografía service.  Do not distract an adult with the
        # separate paediatric option simply because both share keywords.
        elegidos = [row for row in rows if nombre(row) == "ecografia"]
    return elegidos or rows


def orientar_orden_anonima(resultado):
    """Deterministic first answer for an anonymous uploaded order.

    It never books and never asks for login. It uses the catalogue directly,
    so the first response cannot hallucinate a centre, schedule or preparation.
    """
    if not resultado.get("ok"):
        return {
            "texto": "No pude leer esa orden. Probá con una foto más clara o un PDF.",
            "tools": [], "login": False,
        }
    if resultado.get("veredicto") == "documento_equivocado":
        return {
            "texto": ("Ese archivo no parece una orden médica. Adjuntá la orden "
                      "correcta y la vuelvo a leer."),
            "tools": [], "login": False, "subir_otra_orden": True,
        }
    documento = resultado.get("documento") or {}
    if documento.get("jurisdiccion_valida") is False:
        # A diferencia de "documento_equivocado", NO pedimos subir otra
        # orden: la orden está bien, sólo que no la puede usar este centro —
        # volver a subir la misma foto no cambia nada.
        detectada = documento.get("jurisdiccion_detectada")
        return {
            "texto": ("Esa orden fue emitida en otra jurisdicción"
                      + (f" ({detectada})" if detectada else "")
                      + " y no corresponde a este hospital. Para atenderte acá "
                        "necesitás una orden de esta red — podés sacar un turno "
                        "con Medicina general, no hace falta orden para esa "
                        "consulta."),
            "tools": [], "login": False,
        }

    campos = resultado.get("campos") or {}
    practicas = _campo_orden(campos, "practicas") or []
    if isinstance(practicas, str):
        practicas = [practicas]
    especialidad = _campo_orden(
        campos, "especialidad", "especialidad_solicitada")
    query = next((str(x).strip() for x in practicas if str(x).strip()),
                 str(especialidad or "").strip())
    if not query:
        return {
            "texto": ("Pude leer el archivo, pero no identificar qué estudio o "
                      "especialidad pide. Adjuntá una foto más clara o consultá "
                      "el nombre escrito en la orden."),
            "tools": [], "login": False,
        }

    search = _tool_search(None, {"query": query}, None)
    tools = [("search_services", search)]
    rows = search.get("resultados") or []
    rows = _resultados_para_orden(rows, query)
    if not rows:
        from app.core import site_identity
        network = str(site_identity.get("network_long") or
                      "la red de salud configurada")
        return {
            "texto": (f"La orden pide **{query}**, pero no encuentro ese estudio "
                      f"en el catálogo de {network}. "
                      "Consultá el lugar de derivación con el centro que emitió "
                      "la orden."),
            "tools": tools, "login": False,
        }

    lines = [f"La orden pide **{query}**.", "", "Podés atenderte así:"]
    reservable = False
    for row in rows[:5]:
        nombre = row.get("nombre") or query
        centro = row.get("centro") or "centro a confirmar"
        if row.get("se_pide_por_aca"):
            modo = ("con turno programado y orden médica"
                    if row.get("requiere_orden") else "con turno programado")
        else:
            modo = row.get("como_se_atiende") or ""
        horario = linea_de_horario(row, con_ahora=False)
        detail =". ".join(x for x in (modo, horario) if x)
        lines.append(f"* **{nombre} — {centro}:** {detail}".rstrip())
        if row.get("se_pide_por_aca"):
            reservable = True
            slots = _tool_slots(None, {"service_id": row.get("servicio_id")}, None, fijo=True)
            tools.append(("available_appointments", slots))
            turnos = slots.get("turnos") or []
            if turnos:
                from app.patient_web import site_schedule
                opciones = [
                    site_schedule._friendly_date(t.get("dia"), t.get("hora"))
                    for t in turnos[:3]
                ]
                opciones = [x for x in opciones if x]
                if opciones:
                    lines.append("  Próximos: " + "; ".join(opciones) + ".")

    if reservable:
        lines += [
            "",
            ("Elegí un horario. Recién después te voy a pedir que ingreses para "
             "confirmar el turno; no hace falta iniciar sesión para ver opciones."),
        ]
    else:
        lines += [
            "",
            ("Estos servicios son por orden de llegada: acercate con la orden en "
             "el horario publicado. No necesitás iniciar sesión ni guardar el archivo."),
        ]
        _descartar_pending(resultado.get("orden_token"))
    return {"texto": "\n".join(lines), "tools": tools, "login": False}


def _url_archivo_openai(url):
    """Only accept ChatGPT's HTTPS file CDN, never an arbitrary fetch target."""
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except (TypeError, ValueError):
        return False
    return (
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and port in (None, 443)
        and (host == _OPENAI_FILE_HOST_SUFFIX.lstrip(".")
             or host.endswith(_OPENAI_FILE_HOST_SUFFIX))
    )


class _OpenAIFileRedirect(urllib.request.HTTPRedirectHandler):
    """Keep redirects inside the same trusted file-CDN boundary."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _url_archivo_openai(newurl):
            raise urllib.error.HTTPError(
                newurl, 403, "redirección de archivo no permitida", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_openai_file(file_ref, max_bytes):
    """Resolve a ChatGPT file-param reference into the existing byte pipeline."""
    if not isinstance(file_ref, dict):
        raise ValueError("la imagen adjunta no tiene un formato válido")
    url = str(file_ref.get("download_url") or "").strip()
    if not _url_archivo_openai(url):
        raise ValueError("la URL de la imagen adjunta no es válida")

    req = urllib.request.Request(
        url, headers={"User-Agent": "Sana-Turnos-MCP/1.0", "Accept": "*/*"})
    opener = urllib.request.build_opener(_OpenAIFileRedirect())
    try:
        with opener.open(req, timeout=_FILE_DOWNLOAD_TIMEOUT) as resp:
            final_url = resp.geturl()
            if not _url_archivo_openai(final_url):
                raise ValueError("la URL final de la imagen adjunta no es válida")
            declared_len = resp.headers.get("Content-Length")
            if declared_len:
                try:
                    declared_len = int(declared_len)
                except (TypeError, ValueError):
                    declared_len = None
                if declared_len is not None and declared_len > max_bytes:
                    raise ValueError("el archivo es muy pesado")
            data = resp.read(max_bytes + 1)
            response_mime = str(resp.headers.get("Content-Type") or "").split(";", 1)[0].strip()
    except ValueError:
        raise
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        raise ValueError("no se pudo descargar la imagen adjunta")

    if len(data) > max_bytes:
        raise ValueError("el archivo es muy pesado")
    if not data:
        raise ValueError("la imagen adjunta está vacía")
    filename = str(file_ref.get("file_name") or "").strip() or None
    mime = str(file_ref.get("mime_type") or "").strip() or response_mime or None
    return data, mime, filename


def _tool_analyze_order(usuario, args, invocation):
    file_ref = args.get("file")
    data_b64 = args.get("data_b64") or ""
    filename = str(args.get("filename") or "").strip() or None
    mime = str(args.get("mime") or "").strip() or None
    from app.modules.turnos import booking_referrals
    from app.modules.turnos import booking_requests
    if file_ref:
        try:
            orden_bytes, orden_mime, orden_filename = _download_openai_file(
                file_ref, booking_requests.MAX_REFERRAL_BYTES)
        except ValueError as e:
            return {"error": str(e)}
    elif data_b64:
        try:
            orden_bytes, orden_mime, orden_filename = booking_referrals._decode_referral(
                {"filename": filename, "mime": mime, "data_b64": data_b64})
        except ValueError as e:
            return {"error": str(e)}
    else:
        return {"error": "falta la imagen o el PDF de la orden (file o data_b64)"}
    if len(orden_bytes) > booking_requests.MAX_REFERRAL_BYTES:
        return {"error": "el archivo es muy pesado"}
    servicio_id = str(args.get("service_id") or "").strip()
    invocation = invocation or ToolInvocation()
    identity = _identidad_ia(usuario, invocation.client_ip)

    def _reserve_mcp():
        if not invocation.mcp_ai_guarded:
            return None
        # Sin modelo disponible (o modo fake) no hay tokens pagos que reservar.
        from app.ai import ai_referral
        from app.ai import ai_health
        if ai_referral._env("TURNOS_FAKE_AI") == "1" or not ai_health.referral_reading_available():
            return None
        from app.auth import mcp_guard
        try:
            ok, used, limit = mcp_guard.reserve_ai_daily()
        except Exception:  # DB caída: el presupuesto duro falla cerrado
            return {"error": "no se pudo verificar el presupuesto diario de IA; probá en un rato"}
        if not ok:
            return {"error": "se alcanzó el presupuesto diario de análisis por MCP",
                    "usos_hoy": used, "limite_diario": limit}
        return None

    return analizar_orden_para(identity, orden_bytes, orden_mime, orden_filename,
                               servicio_id, before_ai=_reserve_mcp,
                               dni=(usuario or {}).get("dni"))


TOOL_FNS = {
    "search_doctors": _tool_search_doctors,
    "search_services": _tool_search,
    "available_appointments": _tool_slots,
    "request_appointment": _tool_request,
    "my_requests": _tool_mine,
    "cancel_request": _tool_cancel,
    "whoami": _tool_whoami,
    "my_lab_results": _tool_lab_results,
    "analyze_order": _tool_analyze_order,
}
