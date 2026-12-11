"""patient_web/site_availability.py — The availability of appointments on the public site.

The next appointment of a service, group or doctor, connector slots, the agenda, hours per service and the appointments offered.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import contextlib
import contextvars
import re
import time
import urllib.parse
import datetime as _datetime

from app import connectors
from app.connectors.msd import msd_data
from app.modules.turnos import site_holidays
from app.core import format
from app.core import i18n
from app.modules.turnos import booking_horizon, daily_cap, doctor_windows, schedule_policy

from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_doctors
from app.patient_web import site_listing_render
from app.patient_web import site_schedule


# ---------------------------------------------------------------- fragments
_STATUS_BY_MODE = {
    # same visual language as the home page (index.html:statusOf); no live
    # status here — the schedule is already in the row's sub-line.
    "walkin": ("green", "Sin turno", "vení directamente"),
    "walkin_con_orden": ("amber", "Con orden", "por llegada"),
    "solicitud": ("accent", "A solicitud", "pedís tu turno online"),
    "solicitud_con_orden": ("accent", "A solicitud", "subís tu orden"),
}


# ---------------------------------------------------------------- listing.js
# Single table component (listing.js). The server builds {cols, rows, options}
# and the client draws the columns. One datum per cell; first column = next
# appointment, honest and sortable.

def _next_from(modo, best):
    """Honest 'Next appointment' cell: real online slot > walk-in today > by
    order of arrival > the center confirms it. `best`=(dia,hora) or None.
    Returns {v, kind, sort}; sort orders real(0)→walk-in(1)→to-confirm(2).
    With a real slot, `v` comes in friendly format ('Today, 14:40' / 'Tuesday
    July 14, 15:00') and adds the raw dia/hora so the client (listing.js) can
    color-code proximity (calibrated to a public hospital, product owner 2026-07-11):
    ≤7 days green, 8-30 amber, >30 gray; walk-in is always muted."""
    if best:
        return {"v": site_schedule._friendly_date(best[0], best[1], week=True) or site_schedule._fmt_appointment(best[0], best[1]),
                "kind": "turno", "dia": best[0], "hora": best[1],
                "sort": "0" + str(best[0]) + str(best[1])}
    if modo == "walkin":
        return {"v": i18n.t("listing.next.walkin_today", i18n.active()), "kind": "walkin", "sort": "1a",
                "nota": i18n.t("listing.next.walkin_note", i18n.active())}
    if modo == "walkin_con_orden":
        return {"v": i18n.t("listing.next.walkin_order", i18n.active()), "kind": "walkin", "sort": "1b",
                "nota": i18n.t("listing.next.walkin_order_note", i18n.active())}
    return {"v": i18n.t("listing.next.confirmed_by_center", i18n.active()), "kind": "solicitud", "sort": "2"}


def _with_schedule(px, s):
    """Adds the sign's schedule to the walk-in cell: the client (listing.js
    + hours.mjs) shows 'Open now' or 'Opens Thursday, 8:00' — never a
    scheduled slot (the product owner, 2026-07-10: 'say when does it open, or open now')."""
    if s and s.get("horario"):
        px["horario"] = s["horario"]
        # Monthly recurrence ("The first business day of each month"): 'Come
        # in today' lies — without JS the honest fallback is the sign itself;
        # with JS, hours.mjs turns it into the concrete date of the next occurrence.
        if re.search(r"\b(?:de cada|del) mes\b", s["horario"], re.I):
            px["v"] = s["horario"]
    return px


def _opens_same_day(s):
    """A by-order-of-arrival service that ALSO opens its same-day listing
    (2026-07-24 hospital meeting). The only crack in the "walk-in never offers
    appointments" invariant, and narrow: only TODAY, never tomorrow."""
    return bool(isinstance(s, dict) and s.get("apertura_mismo_dia")
                and s.get("modo") in site_catalog._NO_APPOINTMENT_MODES)


def confirms_itself(s):
    """Whether a turno of this service confirms itself on sending: the
    service says so (`auto_confirmar`), or it is a same-day opening, where
    nobody is left to review it. The ONE rule the booking
    (`booking_create._confirms_itself`), the wizard's first step and the
    page's sign (`site_page_service._confirmation_of_the_mode`) ask (code
    review of usability round 36, finding 5)."""
    return isinstance(s, dict) and (bool(s.get("auto_confirmar")) or _opens_same_day(s))


def _offers_appointments(s):
    """Whether this service can offer a concrete appointment. A walk-in
    can't, unless it opens the same day. BOTH ends consult it — the one that
    promises (`_next_appointment_best`, the band, the listing cell) and the
    one that offers (`_appointments_for_service`, the wizard's grid) — so
    they can never diverge."""
    return _books_by_mode(s) and not site_catalog.service_closure(s)


def _books_by_mode(s):
    """What the way of attending allows, whatever a notice says: the test of the
    desk, HSI, the doctor's windows and «Restaurar» (a closing notice is only
    for what the PATIENT is offered, `_offers_appointments`)."""
    if not isinstance(s, dict):
        return False
    return _opens_same_day(s) if s.get("modo") in site_catalog._NO_APPOINTMENT_MODES else True


_OPENING_MEMO = {}  # (service id, doctor ref, today) -> (expires, apertura | None)
_OPENING_TTL = 30  # seconds: `_next_opening` scans up to 400 days per agenda


def _habilita(s, medico_ref=None):
    """When a bookable service with NO free slot starts taking turnos
    (`_next_opening`: ``{"estado": "fecha", "dia", "hora"}`, or
    ``{"estado": "sin_fechas"}``), None when there is no schedule to compute
    from. Memoized briefly — the listings ask once per row."""
    key = (s.get("id"), medico_ref or "", site_base._now_art().date().isoformat())
    hit = _OPENING_MEMO.get(key)
    now = time.monotonic()
    if hit and hit[0] > now:
        return hit[1]
    ap = (_no_slots_info(s, medico_ref) or {}).get("apertura")
    if len(_OPENING_MEMO) > 2000:
        _OPENING_MEMO.clear()
    _OPENING_MEMO[key] = (now + _OPENING_TTL, ap)
    return ap


def _request_with_order(s):
    """A service whose request stands on the referral alone: the wizard takes
    the order even with no free slot and the center confirms the date."""
    return isinstance(s, dict) and s.get("modo") == "solicitud_con_orden"


def _dead_end(s, ap):
    """«No hay turnos disponibles» (an opening with no date) on a service that
    takes the request with its referral: not true for the patient, whose door
    is the order (Kinesiología, 2026-11-16). A known opening date still shows."""
    return _request_with_order(s) and (ap or {}).get("estado") == "sin_fechas"


def _with_opening(px, s, medico_ref=None):
    """A request-mode cell with no appointment says WHEN turnos get enabled
    instead of offering a «Sacar turno» that ends in a dead end (the reference-deployment counterpart,
    19/10): adds ``habilita`` to the cell. Cells with a slot, walk-in cells
    and services with no schedule to compute from stay as they were.

    A service that takes a request WITH a referral (`solicitud_con_orden`)
    never gets the date-less one (`_dead_end`): its wizard takes the order and
    the center sets the date, so «No hay turnos disponibles» there was a dead
    end the patient did not have (Kinesiología, 2026-11-16) — the cell keeps
    «Sacar turno · La fecha la confirma el centro»."""
    if px.get("kind") == "solicitud" and _offers_appointments(s):
        ap = _habilita(s, medico_ref)
        if ap and not _dead_end(s, ap):
            px["habilita"] = ap
    return px


def _with_remedies(rows, by="medico"):
    """A row that says «No hay turnos disponibles» gets the next step next to
    it instead of a dead end (demo review 2026-11-15, P8; the remedies rule):
    ``proximo.remedio = {"texto", "href"}`` (+ ``"corto"``, the phone's form
    without the date, for another doctor / center).

    - another row of the same list with a real turno — for a doctor, one that
      shares a specialty (`especialidad_todas`); for a center row (`by`
      ``"centro"``), any — the soonest one: «Hay turno con <nombre> el mié 18
      nov, 08:00» / «Hay turno en <centro> …», linking to that turno;
    - none: «Contanos tu caso», the row's own booking wizard (it takes the
      case when there are no slots).

    Rows with a turno, walk-in rows and rows with nowhere to send the patient
    are left as they are. The cell is replaced, never mutated in place: a
    center row may share its doctor's `proximo`."""
    lang = i18n.active()

    def real(r):
        return str((r.get("proximo") or {}).get("sort") or "").startswith("0")

    for r in rows:
        px = r.get("proximo") or {}
        if not px.get("habilita") or px.get("remedio"):
            continue
        if by == "medico":
            mine = set(r.get("especialidad_todas") or [])
            cands = [o for o in rows if o is not r and real(o) and mine & set(o.get("especialidad_todas") or [])]
        else:
            cands = [o for o in rows if o is not r and real(o)]
        if cands:
            o = min(cands, key=lambda x: str(x["proximo"]["sort"]))
            href = o.get("slot_href") or o.get("turno_href") or o.get("href")
            # the column's one short date (review 2026-11-15, P21), inside a
            # whole-phrase catalog entry: «Hay turno con Ana el mié 18 nov, 08:00»
            when = (site_schedule._short_date_in_phrase(o["proximo"].get("dia"), o["proximo"].get("hora"))
                    or o["proximo"].get("v") or "")
            # `corto`: the same way on without the date, for a phone, where
            # a long name with the date would take the cell to a third line
            # (product owner, 2026-11-19: two lines at most); the wizard it
            # opens says the date
            if by == "medico":
                texto = i18n.t_or("service.noslots.sooner_with", "Hay turno con {nombre} {when}", lang,
                                  nombre=o.get("nombre") or "", when=when)
                corto = o.get("nombre") and i18n.t_or(
                    "service.noslots.sooner_with_short", "Hay turno con {nombre}", lang, nombre=o["nombre"])
            else:
                texto = i18n.t_or("service.noslots.sooner_at", "Hay turno en {centro} {when}", lang,
                                  centro=o.get("centro") or "", when=when)
                corto = o.get("centro") and i18n.t_or(
                    "service.noslots.sooner_at_short", "Hay turno en {centro}", lang, centro=o["centro"])
        elif r.get("turno_href"):
            # ?slots=1: the case first, the referral optional after it (round 14, J5)
            href = r["turno_href"] + ("&" if "?" in r["turno_href"] else "?") + "slots=1"
            texto = i18n.t_or("service.noslots.case_label", "Contanos tu caso", lang)
            corto = ""
        else:
            continue
        if href:
            rm = {"texto": texto, "href": href}
            if corto and corto != texto:
                rm["corto"] = corto
            r["proximo"] = dict(px, remedio=rm)
    return rows


def _walkin_sources(m, s):
    """The doctor's live windows the staff tagged with THIS walk-in service,
    across their centers (or the older flat agenda): `[{"franjas": [...]}]`.
    An untagged window counts only when the service is the doctor's own
    (`site_doctors._doctor_service`, as `doctor_windows.service_schedule`
    reads it); for any other service it says nothing."""
    sid = str((s or {}).get("id") or "").strip()
    if not sid or not isinstance(m, dict):
        return []
    grupos = [((c or {}).get("franjas"), (c or {}).get("excepciones") or [])
              for c in (m.get("centros") or []) if isinstance(c, dict)]
    if not any(f for f, _ in grupos):
        flat = m.get("agenda") or {}
        grupos = [(doctor_windows._bands(flat), flat.get("excepciones") or [])]
    suyo = ("", sid) if (site_doctors._doctor_service(m) or {}).get("id") == sid else (sid,)
    out = []
    for franjas, excepciones in grupos:
        propias = [fr for fr in schedule_policy.live(franjas)
                   if str((fr or {}).get("servicio") or "").strip() in suyo]
        if propias:
            # the closures of that center ride with its windows: the days it is shut
            out.append({"franjas": propias, "excepciones": excepciones})
    return out


def _walkin_off_days(s, fuentes, span=60):
    """The days (ISO, from today) a walk-in cell is shut, read the way the booked
    slots read a day (`doctor_windows.windows_of_day` → `_day_exceptions`, one
    rule): the service's own closures close it for everyone; the doctors' leave
    closes a day when something was to open that weekday and every source of the
    cell is closed. Site holidays are not listed — the sign already keeps
    Sunday's hours on them (`site_holidays`). `fuentes` = the windows the text
    was built from: none (a posted text) closes only on the service's closures."""
    propios = [e for e in (list(s.get("excepciones") or [])
                           + list((s.get("agenda") or {}).get("excepciones") or [])) if isinstance(e, dict)]
    hoy = site_base._now_art().date()
    feriados = site_holidays.by_date()
    fuentes = [dict(f, excepciones=list(f.get("excepciones") or []) + propios) for f in fuentes]
    out = []
    for i in range(span):
        d = hoy + _datetime.timedelta(days=i)
        iso = d.isoformat()
        if iso in feriados:
            continue
        if fuentes:
            tiene = any(schedule_policy.bands_for_day(f.get("franjas"), d) for f in fuentes)
            if tiene and not doctor_windows.windows_of_day(fuentes, d):
                out.append(iso)
        elif any(e.get("tipo") == "cerrado" for e in _day_exceptions(propios, iso)):
            out.append(iso)
    return out


def _walkin_hours(s, medico=None):
    """The weekly hours a walk-in cell reads (hospital report, 2026-12-01).

    For a doctor: the doctor's OWN windows tagged with the service, with
    their closing time — the service's posted text names every colleague's
    opening, so a doctor read under it «opens today at 16», an hour that was
    somebody else's. A doctor with no window tagged on it reads the posted
    text, as before.

    For the service: the windows of everyone tagged on it (role rows too),
    only when the posted text is days and openings with NO closing time
    (`site_schedule.solo_horario` and no «de 8 a 12») or there is none. A text
    with a note a person wrote stays as written, and so does one that already
    says when it closes: the windows tagged so far may be a part of it. With
    no tagged window, the posted text."""
    return _walkin_read(s, medico)[0]


def _walkin_read(s, medico=None):
    """`(the hours text, the windows it was built from)`: no windows when the posted text
    stands; a cell's closed days come from the same windows. With none of its own, its
    centre's opening hours (round 56, J1), never for a desk-handed one (`admission_center`, R2)."""
    texto, fuentes = _walkin_read_own(s, medico)
    if texto or not s or site_catalog.admission_center(s):
        return texto, fuentes
    return site_centers.opening_hours(site_centers._centers_by_slug().get(s.get("centro"))), []


def walkin_ask(s):
    """`(line, href)` a walk-in with no hours anywhere says instead of a time
    (`site_centers.ask_hours`, round 56, J1); ('', '') with hours or a desk (R2)."""
    if not s or s.get("modo") not in site_catalog._NO_APPOINTMENT_MODES or site_catalog.admission_center(s) or _walkin_read(s)[0]:
        return "", ""
    return site_centers.ask_hours(site_centers._centers_by_slug().get(s.get("centro")))


def _walkin_read_own(s, medico=None):
    """`_walkin_read` before the centre's hours: the service's and its doctors'."""
    posted = (s or {}).get("horario") or ""
    hoy = site_base._now_art().date()
    if medico is not None:
        fuentes = _walkin_sources(medico, s)
        return site_schedule.weekly_hours_text(fuentes, hoy) or posted, fuentes
    if not site_schedule.solo_horario(posted) or _CON_CIERRE_RE.search(posted):
        return posted, []
    fuentes = [src for m in site_catalog._doctors() for src in _walkin_sources(m, s)]
    texto = site_schedule.weekly_hours_text(fuentes, hoy)
    return (texto, fuentes) if texto else (posted, [])


# «de 8 a 12», «8 a 12 h», «8:30 - 12»: an opening with its closing time
_CON_CIERRE_RE = re.compile(r"\d\s*(?:hs?|horas)?\s*(?:a|-|–)\s*(?:las\s+)?\d", re.I)


def _walkin_cell(s, medico=None):
    """The cell of a service without web booking. Where the appointment is
    handed out at an admission desk (`site_catalog.admission_center`) the
    cell says so and carries NO `horario`: the service's hours are when it
    sees people who already hold that appointment, so «Atiende ahora» would
    send someone in for nothing. `admision` keeps the listing from folding
    such rows under «Se atienden sin turno, por llegada»; `horario_ref` is
    the weekly grid for the doctor's page. `medico`: the cell is that
    doctor's, so its hours are theirs (`_walkin_hours`)."""
    horario, fuentes = _walkin_read(s, medico)
    cerrado = _walkin_off_days(s, fuentes)
    if horario != (s.get("horario") or ""):
        s = dict(s, horario=horario)
    label, centro, href = site_catalog.admission_desk(s)
    if label:
        # `admision_centro`/`admision_href`: the listing turns the center's
        # name inside `v` into a link to that center (its address), 2026-11-16
        return {"v": label, "kind": "walkin", "sort": "1c", "admision": True,
                "admision_centro": centro, "admision_href": href,
                "horario_ref": s.get("horario") or ""}
    px = _with_schedule(_next_from(s.get("modo"), None), s)
    if not px.get("horario"):  # no hours anywhere: whom to ask (round 56, J1)
        pregunta, href = site_centers.ask_hours(site_centers._centers_by_slug().get(s.get("centro")))
        if pregunta:
            px["pregunta"], px["pregunta_href"] = pregunta, href
    if cerrado and px.get("horario"):
        # the days this sign is shut (a doctor's leave, the service's closure):
        # the listing, the client and the doctor's page read them like a Sunday
        px["cerrado"] = cerrado
    return px


def walkin_reading(s, medico=None, edad=None):
    """What a walk-in sign says now (`site_listing_render.walkin_state`), read
    from the listing's own cell (`_walkin_cell`): the same hours, the same
    days shut (the service's closures, the doctors' leave) and no reading for
    a desk-handed appointment, so the service page names the window the
    search row and the centre's list name (code review of usability round
    36, finding 2: the page said «Mañana» over a closed day). None when the
    cell carries no schedule. `edad`: the person's age, a child's reads the
    children's group (the chat's reading too, usability round 38, J4)."""
    px = _walkin_cell(s, medico)
    if not px.get("horario"):
        return None
    w = site_listing_render.walkin_state(px["horario"], off=px.get("cerrado") or (), edad=edad)
    dia = site_listing_render.walkin_rest_of_day(px["horario"], w)
    return dict(w, texto=dia) if dia else w


def notice_of(s):
    """The title of the notice a service WITHOUT web booking opens its page
    with (`site_catalog.service_notice`), '' without one and for a service
    that books: its slot or «Sacar turno» is what its page offers under the
    notice."""
    if (s or {}).get("modo") not in site_catalog._NO_APPOINTMENT_MODES:
        return ""
    aviso = site_catalog.service_notice(s)
    return aviso["titulo"] if aviso else ""


def with_notice(px, s):
    """The ONE place that decides whether a row's cell says its service's
    notice: `px` with `aviso` (the notice's title) added, hours untouched.
    An informational notice never takes the hours away, it is printed WITH
    them by both table engines (`lst-notice`) and the walk-in page; a closing
    one (`cerrado`) is the whole cell. A cell that offers a real appointment
    (`dia`: same-day booking with a free slot) stays as it is (round 26, J2)."""
    if not px or px.get("dia") or px.get("kind") == "cerrado":
        return px
    titulo = notice_of(s)
    return dict(px, aviso=titulo) if titulo else px


def _service_next(s):
    if closed := site_catalog.closed_cell(s):
        return closed
    modo = s.get("modo")
    if modo in site_catalog._NO_APPOINTMENT_MODES:
        if _opens_same_day(s):
            best = _next_appointment_best(s)
            if best:
                # There's room today and it can be booked: the cell talks
                # like any appointment (verb + time button). With no room, it
                # goes back to being what it is — a by-order-of-arrival office.
                return _next_from(modo, best)
        return with_notice(_walkin_cell(s), s)
    return _with_opening(_next_from(modo, _next_appointment_best(s)), s)


def _group_best(group):
    best = None
    for s in group:
        if s.get("modo") in ("walkin", "walkin_con_orden"):
            continue  # walk-in shows its opening, not a schedule
        b = _next_appointment_best(s)
        if b and (best is None or b < best):
            best = b
    return best


@site_catalog.notices_once
def _group_next(group):
    # a closed door is no door: the row is the notice only when EVERY one is
    group_open = [s for s in group if not site_catalog.service_closure(s)]
    if group and not group_open:
        return site_catalog.closed_cell(group[0])
    group = group_open
    px = _group_cell(group)
    # The row of a study says a notice only when EVERY door of it is under
    # one (the first door's); the notices file is read once for the group.
    titulos = [notice_of(s) for s in group]
    if titulos and all(titulos) and not px.get("dia"):
        px = dict(px, aviso=titulos[0])
    return px


def _group_cell(group):
    best = _group_best(group)
    if best:
        return _next_from(None, best)
    walkins = [s for s in group if s.get("modo") in site_catalog._NO_APPOINTMENT_MODES]
    llegada = [s for s in walkins if not site_catalog.admission_center(s)]
    if walkins and not llegada:
        # Every door of the study hands its appointment out at a desk. With
        # several desks the row names the first; each service's own page
        # names its own.
        return _walkin_cell(walkins[0])
    # The mode comes from the members a patient can walk into: one whose
    # appointment is given at a desk must not lend its mode to the cell.
    modos = {s.get("modo") for s in (llegada or group)}
    modo = ("walkin" if "walkin" in modos
            else "walkin_con_orden" if "walkin_con_orden" in modos
            else "solicitud_con_orden")
    src = next((s for s in llegada if s.get("modo") == modo and s.get("horario")), None)
    if src:
        src = dict(src, horario=_walkin_hours(src))
    return _group_opening(group, _with_schedule(_next_from(modo, None), src))


def _group_opening(group, px):
    """`_with_opening` for a group of services (one study, several centers):
    the earliest date any of them enables turnos — but only when EVERY
    bookable member has a schedule to compute from; one without it can still
    take a request, so the cell keeps its «Sacar turno»."""
    if px.get("kind") != "solicitud":
        return px
    aps = []
    for s in group:
        if not _offers_appointments(s):
            continue
        ap = _habilita(s)
        if not ap or _dead_end(s, ap):
            return px  # this one still takes a request: «Sacar turno» stays
        aps.append(ap)
    fechas = [a for a in aps if a.get("estado") == "fecha"]
    if fechas:
        px["habilita"] = min(fechas, key=lambda a: (a["dia"], a.get("hora") or ""))
    elif aps:
        px["habilita"] = aps[0]
    return px


def _web_slots_enabled(ventana):
    """A reserved slot or an overbooking never gets published as a web slot.

    A legacy schedule has no ``cupos``: it keeps a single public slot.
    ``web: 0`` lets a window's online offer be closed without deleting its
    working hours. Larger values don't create duplicates: the public
    booking model still represents a single appointment per time.
    """
    cupos = ventana.get("cupos") if isinstance(ventana, dict) else None
    return not isinstance(cupos, dict) or cupos.get("web") != 0


def _day_exceptions(excepciones, dia):
    """Exceptions that apply to ``dia``; range closures are inclusive.

    THE single place site holidays enter slot generation (site_holidays.py,
    The reference-deployment counterpart 2026-10-15): on a holiday every agenda's day also carries a
    full-day ``cerrado``. The wizard grid, service and doctor pages, «Dar
    este turno», the chat tools, `_next_opening`, booking validation and the
    capacity counts all read a day through here, so none of them can offer
    a slot the site closed."""
    own = [e for e in (excepciones or []) if (
        e.get("fecha") == dia
        or (e.get("desde_fecha") and e.get("hasta_fecha")
            and e["desde_fecha"] <= dia <= e["hasta_fecha"])
    )]
    return own + site_holidays.closures_for(dia)


def _time_blocked(hora, excepciones):
    """Partial ranges use an exclusive end, same as a time window."""
    return any(e.get("tipo") == "bloqueado"
               and (e.get("desde") or "") <= hora < (e.get("hasta") or "")
               for e in (excepciones or []))


def _next_in_window(d, desde, hasta, cada_min, now, bloqueos=None, cupos=True):
    """First strictly-future slot of ONE window {desde,hasta,cada_min} on day
    `d`, or None if none is left (window already fully past)."""
    try:
        desde_h, desde_m = (int(x) for x in (desde or "09:00").split(":"))
        hasta_h, hasta_m = (int(x) for x in (hasta or "12:00").split(":"))
    except ValueError:
        return None
    cada = int(cada_min or 20)
    start_min, end_min = desde_h * 60 + desde_m, hasta_h * 60 + hasta_m
    if not cupos:
        return None
    gone = booking_horizon.elapsed_minutes(d, now)
    for t in schedule_policy.slot_starts(start_min, end_min, cada):
        hora = f"{t // 60:02d}:{t % 60:02d}"
        if t >= gone and not _time_blocked(hora, bloqueos):
            return t
    return None


def _next_multi(franjas, excepciones=None, now=None):
    """(dia, hora) of the next slot across SEVERAL weekly windows (each one
    can cover different days with different hours — the product owner, 2026-07-11:
    "they could have different hours on different days") plus one-off
    exceptions: `cerrado` (vacation/leave — that day offers nothing even if
    it matches a window) or `extra` (a one-off shift with its own window,
    even if that day isn't in any window). days in JS `Date.getDay()`
    convention (0=Sunday..6=Saturday). Always future, looks up to 7 days
    ahead (covers any weekly pattern)."""
    import datetime
    excepciones = excepciones or []
    now = now or site_base._now_art()
    for offset in range(8):  # today..+7 days: covers any day at least once
        d = now.date() + datetime.timedelta(days=offset)
        diso = d.isoformat()
        excs = _day_exceptions(excepciones, diso)
        if any(e.get("tipo") == "cerrado" for e in excs):
            continue
        # isoweekday(): Monday=1..Sunday=7 -> %7 turns it into getDay():
        # Sunday=0, Monday=1..Saturday=6 (the `dias` convention, see the
        # module docstring).
        ventanas = schedule_policy.bands_for_day(franjas, d)
        ventanas += [e for e in excs if e.get("tipo") == "extra"]
        best_t = None
        for v in ventanas:
            t = _next_in_window(
                d, v.get("desde"), v.get("hasta"), v.get("cada_min"), now,
                bloqueos=excs, cupos=_web_slots_enabled(v))
            if t is not None and (best_t is None or t < best_t):
                best_t = t
        if best_t is not None:
            return (diso, f"{best_t // 60:02d}:{best_t % 60:02d}")
    return None


def _demo_next(agenda, now=None):
    """(dia, hora) of the next slot of a doctor's `agenda` (demo OR real,
    loaded by the admin) — accepts the old flat form
    {dias,desde,hasta,cada_min} (a single window, no exceptions) OR the new
    form {franjas:[...], excepciones:[...]} (2026-07-11, multi-window +
    vacations/shifts) — see `_next_multi`. `now` is injectable (tests with a
    fixed "today"); defaults to datetime.now()."""
    if not isinstance(agenda, dict):
        return None
    if "franjas" in agenda:
        return _next_multi(agenda.get("franjas") or [], agenda.get("excepciones"), now=now)
    if not agenda.get("dias"):
        return None
    return _next_multi([agenda], None, now=now)


def _doctor_next(m, servicio=None):
    """`_doctor_next_raw` plus, for a doctor whose bookable service has no
    free slot, when turnos get enabled (`_with_opening`). `servicio` asks
    for the doctor's next time in THAT service (a doctor tagged with
    several); by default the doctor's own service."""
    if closed := site_catalog.closed_cell(servicio or site_doctors._doctor_service(m)):
        return closed
    px = _doctor_next_raw(m, servicio)
    sw = (servicio or site_doctors._doctor_service(m)) if px.get("kind") == "solicitud" else None
    return _with_opening(px, sw, str(m.get("id") or "")) if sw else px


def _doctor_next_raw(m, servicio=None):
    """Doctor's next appointment: their own real schedule (loaded by the
    admin in `agenda`) if they have one, otherwise their own slot (match by
    full name across the ENTIRE MSD dump — the online schedule can sit under
    a different specialty, e.g. pediatrician Zubiri sees patients under
    'Medicina general'), then match by last name across their cluster's
    services, then the service's own, otherwise the honest label. `demo`
    doctors (no real schedule — cluster with no availability) use their made
    up `agenda_demo` instead. Preference: real schedule > agenda_demo > MSD."""
    # If the doctor sees patients in a walk-in service (by order of arrival),
    # NEVER show a scheduled appointment — it contradicts the "You don't need
    # an appointment" sign (the product owner, 2026-07-10). The opening shows instead:
    # open now / when it opens.
    sw = servicio or site_doctors._doctor_service(m)
    if sw and sw.get("modo") in ("walkin", "walkin_con_orden"):
        return _walkin_cell(sw, m)
    owns_service = bool(sw and schedule_policy.belongs(m, sw))
    if owns_service and _offers_appointments(sw):
        busy = _busy_default()
        slots = [slot for filtered in doctor_windows.for_service(m, sw)
                 for slot in _agenda_slots(filtered, service=sw,
                     doctor=None if schedule_policy.has_schedule(sw) else m,
                     taken=_taken_in(sw.get("id"), busy, m))]
        if slots:
            first = min(slots, key=lambda t: (t["dia"], t["hora"]))
            return _next_from(None, (first["dia"], first["hora"]))
        # A schedule hidden by the public horizon must not reappear via a fallback.
        if schedule_policy.has_schedule(sw) or schedule_policy.doctor_has_schedule(m):
            return _next_from(None, None)
    if m.get("agenda"):
        slots = _agenda_slots(m["agenda"], service=sw if owns_service else None, doctor=m)
        if slots:
            first = min(slots, key=lambda t: (t["dia"], t["hora"]))
            return _next_from(None, (first["dia"], first["hora"]))
        return _next_from(None, None)
    if m.get("demo") and m.get("agenda_demo"):
        best = _demo_next(m["agenda_demo"])
        if best:
            return _next_from(None, best)
    own = msd_data.proximo_own_anywhere(
        m.get("nombre"), m.get("centro"), accept=lambda day, hour: _is_future_slot(day, hour)
        and booking_horizon.allows(day, sw, m, site_base._now_art()))
    if own:
        return _next_from(None, own)
    clusters, centro = site_catalog._doctor_clusters(m), m.get("centro")
    cands = sorted((s for s in site_catalog._services() if s.get("cluster") in clusters),
                   key=lambda s: (clusters.index(s.get("cluster")), s.get("centro") != centro))
    for s in cands:
        px = msd_data.proximo_for_medico(
            s, m.get("nombre"), strict=True, accept=lambda day, hour: _is_future_slot(day, hour)
            and booking_horizon.allows(day, s, m, site_base._now_art()))
        if px:
            return _next_from(s.get("modo"), px)
    s = sw
    if s:
        return _next_from(s.get("modo"), _next_appointment_best(s))
    return _next_from("solicitud_con_orden", None)


_BANNER_ICON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l18-5v13L3 14v-3z"></path><path d="M11.6 16.8a3 3 0 0 1-5.8-1"></path></svg>'


def _is_clinical(x):
    """General-medicine service — the one that issues the referral."""
    blob = (str(x.get("id", "")) + " " + str(x.get("nombre", ""))).lower()
    return "medicina general" in blob or "clinic" in blob or "clínic" in blob


_CLOCK_ICON = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3.5 2"></path></svg>'


# The patient a page is being rendered for, set only by a render that already
# read the session (never resolved here: in portal mode reading the session
# claims and binds accounts). Their own loose hold is still theirs to take:
# the band must not hide it while the wizard's grid offers it — one first time
# for the same account at the same moment (hr-patient r2 #1).
_OWN = contextvars.ContextVar("site_availability_own_holds", default=None)


@contextlib.contextmanager
def own_holds_of(user):
    """Within the block, the busy set treats `user`'s account holds as free."""
    try:
        from app.modules.turnos import slot_holds
        tokens = slot_holds.own_tokens(None, user)
    except Exception:  # noqa: BLE001
        tokens = ()
    mark = _OWN.set({"tokens": tokens, "busy": None} if tokens else None)
    try:
        yield
    finally:
        _OWN.reset(mark)


def _busy_default():
    """`slot_holds.taken()` (active holds + future approved requests) minus
    the own holds bound by `own_holds_of`, or set() if the module/database
    aren't available — must never take down a listing page. Lazy import:
    slot_holds.py imports db/catalog/abuse_guard, none of them import
    patient_web/site_*.py, but we keep the import inside the function just in
    case and because it's only needed here."""
    own = _OWN.get()
    if own is not None and own["busy"] is not None:
        return own["busy"]
    try:
        from app.modules.turnos import slot_holds
        busy = slot_holds.taken(own["tokens"]) if own else slot_holds.taken()
    except Exception:  # noqa: BLE001
        busy = set()
    if own is not None:
        own["busy"] = busy   # the own-token read is uncached in slot_holds: once per render
    return busy


def _slot_source_info(s):
    """Live third-party availability for service `s` through the active
    slot_source connector (`connectors.adapter_for`; msd is the flagged
    installation default — registry rewire 2026-08-20). `{}` when nothing is
    routed (off / invalid / no default) or the connector raises
    ProviderUnavailable (webturno's adapter does; msd's never does — its
    missing-dump degrade is already `{}`): exactly the degrade the wizard and
    the listing cell always had, so both fall back to the real schedule."""
    info, blocks = _connector_blocks(s)
    kept = []
    for block, doctor in blocks:
        slots = [t for t in block.get("turnos") or []
                 if booking_horizon.allows(t.get("dia"), s, doctor, site_base._now_art())]
        if slots:
            kept.append(dict(block, turnos=slots, proximo=min(slots, key=lambda t: (t["dia"], t["hora"]))))
    return dict(info, medicos=kept) if kept else {}


def _connector_blocks(s):
    """(info, [(block, catalog doctor or None)]) of the still-bookable blocks
    the slot-source connector offers for `s` — the one read the grid and the
    submit resolver share. `({}, [])` when nothing is routed, the connector
    is down (ProviderUnavailable), or the service has its own schedule
    (catalog service ownership is authoritative over imported doctor windows)."""
    adapter = connectors.adapter_for(connectors.SLOT_SOURCE)
    if adapter is None or schedule_policy.has_schedule(s):
        return {}, []
    try:
        info = _future_connector_slots(adapter.slots_for_service(s))
    except connectors.ProviderUnavailable:
        return {}, []
    return info, [(block, site_doctors._doctor_catalog_by_name(block.get("medico"), s))
                  for block in info.get("medicos") or []]


def connector_doctors_at(s, dia, hora):
    """Catalog doctors whose slot-source block holds (dia, hora) of service
    `s`, before any patient window: the grid above offers a connector minute
    through its block's doctor window, so the submit check resolves the same
    doctor (`booking_requests._resolve_slot_doctor`). A live read: [] when
    nothing is routed, the connector is down, or the service has its own
    schedule."""
    found = []
    for block, doctor in _connector_blocks(s)[1]:
        if doctor and doctor not in found and any(
                t.get("dia") == dia and t.get("hora") == hora for t in block.get("turnos") or []):
            found.append(doctor)
    return found


def _is_future_slot(dia, hora, now=None):
    """Whether a connector's calendar value is still offerable in ART.

    Connector dumps are snapshots.  A successful read is not evidence that a
    timestamp in it is still usable, so the public boundary rejects malformed,
    past-date, and already-passed same-day entries before either the listing or
    the wizard can see them.  This is deliberately a timestamp check, not a
    dump-age policy: a stale dump can still contain a valid future slot.
    A site holiday (site_holidays.py) is never offerable either: the
    connector's calendar does not know the installation closed that day.
    """
    at = booking_horizon.slot_at(dia, hora)
    return (at is not None
            and at.hour * 60 + at.minute >= booking_horizon.elapsed_minutes(at.date(), now or site_base._now_art())
            and not site_holidays.name_for(str(dia)))


def _future_connector_slots(info, now=None):
    """Copy a slot-source response with only still-bookable slots left.

    ``slot_source`` is a generic connector capability, so this lives at its
    consumer boundary rather than encoding an MSD-specific dump TTL.  An empty
    result takes the existing local-agenda fallback; future slots from an old
    snapshot remain valid and retain their connector-provided metadata.
    """
    if not isinstance(info, dict):
        return {}
    now = now or site_base._now_art()
    medicos = []
    for medico in info.get("medicos") or []:
        if not isinstance(medico, dict):
            continue
        turnos = [dict(turno) for turno in (medico.get("turnos") or [])
                  if isinstance(turno, dict)
                  and _is_future_slot(turno.get("dia"), turno.get("hora"), now)]
        # Older slot-source payloads can carry only ``proximo``.  Keep that
        # compatibility path, subject to the same future-only invariant.
        if not turnos:
            proximo = medico.get("proximo")
            if isinstance(proximo, dict) and _is_future_slot(
                    proximo.get("dia"), proximo.get("hora"), now):
                turnos = [dict(proximo)]
        if turnos:
            clean = dict(medico)
            clean["turnos"] = turnos
            # Legacy consumers of the single-slot field must see the same
            # future-only timeline as the grid, never a rejected source value.
            clean["proximo"] = dict(min(
                turnos, key=lambda turno: (turno.get("dia") or "", turno.get("hora") or "")))
            medicos.append(clean)
    if not medicos:
        return {}
    clean_info = dict(info)
    clean_info["medicos"] = medicos
    return clean_info


def _next_appointment_best(s, ocupados=None):
    """(dia, hora) of the closest online slot that's STILL free, or None.
    Preference: Mi Salud Digital > the service's own real schedule > its
    doctors' real schedules (same cluster and center — the hospital's import
    loads windows per doctor).

    `ocupados` (soft-lock, 2026-07-16 — decision with the maintainer): set of
    (servicio_id, dia, hora) taken by ANOTHER person (an active hold or an
    already-approved request) — dropped here so the listings' band/pills
    NEVER promise a slot the wizard can no longer offer (same invariant as
    `_appointments_for_service`, see its docstring). With no explicit
    `ocupados` (most callers), it resolves on its own via
    `slot_holds.taken()` — so no existing caller needs to change to stay
    protected."""
    if ocupados is None:
        ocupados = _busy_default()
    if not _offers_appointments(s):
        return None
    solo_hoy = _opens_same_day(s)
    sid = s.get("id")
    info = {} if schedule_policy.has_schedule(s) else _slot_source_info(s)
    best = None
    hoy = site_base._today_art().isoformat() if solo_hoy else None
    for m in info.get("medicos", []):
        candidatos = m.get("turnos") or ([m["proximo"]] if (m.get("proximo") or {}).get("dia") else [])
        for t in candidatos:
            dia, hora = t.get("dia"), t.get("hora")
            owner = site_doctors._doctor_catalog_by_name(m.get("medico"), s)
            if not dia or _taken_in(sid, ocupados, owner)(dia, hora) or not booking_horizon.allows(
                    dia, s, owner, site_base._now_art()):
                continue
            if hoy and dia != hoy:
                continue
            cand = (dia, hora)
            if best is None or cand < best:
                best = cand
    if best:
        return best
    if s.get("agenda"):
        libres = sorted(
            (t["dia"], t["hora"]) for t in _agenda_slots(
                s["agenda"], solo_hoy=solo_hoy, service=s, taken=_taken_in(sid, ocupados)))
        if libres:
            best = libres[0]
    for m in ([] if schedule_policy.has_schedule(s) else schedule_policy.pool(s, site_catalog._doctors(), keep=schedule_policy.offering)):
        for agenda in doctor_windows.for_service(m, s):
            libres = sorted((t["dia"], t["hora"]) for t in _agenda_slots(
                agenda, solo_hoy=solo_hoy, service=s, doctor=m, taken=_taken_in(sid, ocupados, m)))
            if libres and (best is None or libres[0] < best):
                best = libres[0]
    return best


# The windows of a doctor that book a service: one owner, the slot generator
# and the doctor's page / day queue / printed sheet read the same function.
_service_schedule = doctor_windows.service_schedule

_SLOTS_DAYS = 6      # days with offered appointments
# No cap on hours per day: a day is offered whole, to its last hour (a 12-chip
# cut hid 17:00-19:40 of an afternoon agenda, salud 13.11). The grid wraps.
# Public advance notice resolves through booking_horizon, including opening time.


def _doctor_busy():
    """`slot_holds.taken_by_doctor()`, or {} when it can't be read: never takes a page down."""
    try:
        from app.modules.turnos import slot_holds
        return slot_holds.taken_by_doctor()
    except Exception:  # noqa: BLE001
        return {}


def _taken_in(sid, ocupados, doctor=None):
    """`taken(dia, hora)` for `_agenda_slots` over a `slot_holds.taken()` set. With the `doctor`
    whose agenda is being read, a minute that doctor is busy at is taken too — and only his:
    another doctor of the service keeps it free (salud 30.11, ecografistas)."""
    did = str((doctor or {}).get("id") or "") if isinstance(doctor, dict) else str(doctor or "")
    if not did:
        return lambda dia, hora: (sid, dia, hora) in ocupados
    busy = _doctor_busy()
    return lambda dia, hora: ((sid, dia, hora) in ocupados
                              or did in busy.get((str(sid), dia, hora), ()))


_WHOLE = contextvars.ContextVar("site_availability_whole_window", default=False)


@contextlib.contextmanager
def whole_window():
    """Within the block, the patient's grid gets every free day of its booking
    window, not the first `_SLOTS_DAYS`: the wizard's «Otras fechas» calendar
    is drawn from that list, and with the cut it greyed Dec 14-28 of a service
    that had free hours on all of them under «Verde: hay turnos disponibles»
    (usability round 17, J1). The wizard's first screen still shows its first
    days only (service.mjs DIAS_VISIBLES); bands and remedies keep the cut. The
    chat's slot search reads the whole window too (usability round 34, J5: «the
    Thursday of next week» was past the cut), and shows a few cards of it."""
    mark = _WHOLE.set(True)
    try:
        yield
    finally:
        _WHOLE.reset(mark)


def _desk_or_six(days):
    """The grid's day cut: the first `_SLOTS_DAYS` days for the patient, every
    day of its window for the desk (inside `booking_horizon.staff()`), whose
    «Crear turno» month calendar is drawn from this same list, and for the
    wizard's calendar (`whole_window()`)."""
    if booking_horizon.is_staff() or _WHOLE.get():
        return list(days)
    return list(days)[:_SLOTS_DAYS]


def _agenda_slots(agenda, now=None, solo_hoy=False, service=None, doctor=None, taken=None,
                  all_days=False):
    """ALL future appointments of an `agenda` (same shape `_demo_next`
    consumes), not just the first: [{dia, hora}] chronological; every hour of
    each day. The patient gets the first `_SLOTS_DAYS` days with a free hour;
    `all_days` or the desk (`booking_horizon.staff()`) get the whole window.

    `taken(dia, hora)` says a minute is already somebody's: it is left out,
    and a day with no free hour does not count towards the cut — counted
    before, six full days hid every later free day of the window (salud,
    2026-11-16). The desk (inside `booking_horizon.staff()`) gets no cut.

    Exists because the service page used to offer a concrete appointment
    ("Today, 07:30") that the wizard later didn't know how to offer — it only
    asked for a window. That's the root of what the usability study found
    (people read that appointment as the ONLY one): the others were never
    shown to them. `_next_appointment_best` picks the first of these same
    sources, so whatever the band promises is ALWAYS in this list."""
    import datetime
    if not isinstance(agenda, dict):
        return []
    franjas = agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])
    if not franjas:
        return []
    excepciones = agenda.get("excepciones") or []
    now = now or site_base._now_art()
    out, dias_con_turnos = [], 0
    # `solo_hoy`: same-day opening — the listing exists but opens TODAY and
    # closes today (see `_opens_same_day`). A single day of horizon.
    horizonte = booking_horizon.available_days(service, doctor, now)
    if solo_hoy:
        horizonte = min(1, horizonte)
    sin_tope = all_days or booking_horizon.is_staff() or _WHOLE.get()
    # A service that sets its own hours offers minutes that name nobody: a minute at which every
    # doctor of its pool is off (their own closures) has nobody to take it, so it is not offered.
    nadie = schedule_policy.nobody_at(service, site_catalog._doctors()) if service and doctor is None else None
    for offset in range(horizonte):  # cap: one month of advance notice
        if not sin_tope and dias_con_turnos >= _SLOTS_DAYS:
            break
        d = now.date() + datetime.timedelta(days=offset)
        diso = d.isoformat()
        del_dia = _agenda_day_hours(franjas, excepciones, d, now)
        # «Turnos por día»: a day that met its cap offers nothing to the patient (the desk books over it)
        if del_dia and daily_cap.full(diso, service, doctor):
            continue
        if taken is not None:
            del_dia = {h for h in del_dia if not taken(diso, h)}
        if nadie is not None:
            del_dia = {h for h in del_dia if not nadie(diso, h)}
        if del_dia:
            dias_con_turnos += 1
            out += [{"dia": diso, "hora": h} for h in sorted(del_dia)]
    return out


def _agenda_day_hours(franjas, excepciones, d, now):
    """The web-bookable times {"HH:MM"} of ONE calendar day `d` of a
    schedule, ignoring the booking horizon: closures, extra windows, blocked
    times and web quotas at 0 applied exactly as the grid applies them.
    EXCEPTION: inside `booking_horizon.staff()` (the desk's «Crear turno»
    grid) the web:0 windows are returned too; a patient-facing caller must
    never run under `staff()`.
    `_agenda_slots` (what can be booked now) and `_next_opening` (when the
    next hidden slot becomes bookable) both read a day through here, so they
    can never disagree on what a day holds."""
    diso = d.isoformat()
    excs = _day_exceptions(excepciones, diso)
    if any(e.get("tipo") == "cerrado" for e in excs):
        return set()
    ventanas = schedule_policy.bands_for_day(franjas, d)
    ventanas += [e for e in excs if e.get("tipo") == "extra"]
    del_dia = set()
    # The desk (inside `booking_horizon.staff()`) also sees the hours hidden
    # from the web (`cupos.web: 0`): they are the ones it keeps for phone
    # bookings, as «Pacientes de hoy» already shows them. The patient never does.
    for_desk = booking_horizon.is_staff()
    gone = booking_horizon.elapsed_minutes(d, now)
    for v in ventanas:
        if not for_desk and not _web_slots_enabled(v):
            continue
        try:
            dh, dm = (int(x) for x in (v.get("desde") or "09:00").split(":"))
            hh, hm = (int(x) for x in (v.get("hasta") or "12:00").split(":"))
        except ValueError:
            continue
        cada = int(v.get("cada_min") or 20)
        if cada <= 0:
            continue
        for t in schedule_policy.slot_starts(dh * 60 + dm, hh * 60 + hm, cada):
            hora = f"{t // 60:02d}:{t % 60:02d}"
            if t >= gone and not _time_blocked(hora, excs):
                del_dia.add(hora)
    return del_dia


# How far ahead `_next_opening` looks for a schedule's next hidden slot. A
# horizon is capped at booking_horizon.MAX_DAYS, so a year past it is enough to
# tell "opens on <date>" from "nothing is loaded".
_OPENING_SCAN_DAYS = 400


def _schedules_of(s, medico_ref=None):
    """[(agenda, owner)]: the schedules a grid of `s` is drawn from — the
    service's own, or each offering person's windows there (one person with
    `medico_ref`). `_next_opening` and the wizard calendar's greyed days
    (`site_slot_lines._calendar_days`) read the same list."""
    if schedule_policy.has_schedule(s):
        return [(s["agenda"], None)]
    doctor = _doctor_for_ref(s, medico_ref) if medico_ref else None
    pool = [doctor] if doctor else schedule_policy.pool(s, site_catalog._doctors(), keep=schedule_policy.offering)
    return [(a, m) for m in pool for a in doctor_windows.for_service(m, s)]


def _block_schedules(s, medico_ref=None):
    """[(agenda, owner)] of ONE grid block: a named person's own windows for
    `s` (`doctor_windows.for_service` — on a service with its own agenda,
    that agenda with the person's closures on top), else `_schedules_of`.
    The calendar's greyed days read it (code review of round 33, finding 6:
    a week the doctor is away was greyed «full» from the service's agenda)."""
    if medico_ref and schedule_policy.has_schedule(s):
        doctor = _doctor_for_ref(s, medico_ref)
        if doctor:
            return [(a, None) for a in doctor_windows.for_service(doctor, s)]
    return _schedules_of(s, medico_ref)


def _next_opening(s, medico_ref=None, now=None, with_day=False):
    """When the wizard's empty grid gets new slots, from real data only.

    La contraparte técnica (hospital, 2026-10-17): «Ahora no hay turnos» must say what day
    turnos appear again. A slot becomes bookable `days_for(service, doctor)`
    days before its own date (booking_horizon, resolved doctor → service →
    site, plus the opening time that holds back the last day). So the next
    opening is the earliest web slot BEYOND today's horizon, minus that
    horizon. Returns one of:

    - ``{"estado": "fecha", "dia": ISO, "hora": "HH:MM" | ""}`` — the moment
      that slot enters the window (``hora`` empty when the window opens at
      midnight);
    - ``{"estado": "sin_fechas"}`` — the service HAS schedules, but none of
      them holds a single future web slot (closures, quotas at 0): said
      honestly, no date invented;
    - ``None`` — nothing to compute from (no local schedule: the dates come
      from an external source or the desk), or walk-in: the line is omitted.
    """
    import datetime
    if not _offers_appointments(s) or _opens_same_day(s):
        return None
    now = now or site_base._now_art()
    agendas = _schedules_of(s, medico_ref)
    best = None
    for agenda, owner in agendas:
        if not isinstance(agenda, dict):
            continue
        franjas = agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])
        if not franjas:
            continue
        horizonte = booking_horizon.available_days(s, owner, now)
        dias = booking_horizon.days_for(s, owner)
        for offset in range(horizonte, horizonte + _OPENING_SCAN_DAYS):
            d = now.date() + datetime.timedelta(days=offset)
            if best is not None and d - datetime.timedelta(days=dias - 1) >= best[0]:
                break
            if _agenda_day_hours(franjas, agenda.get("excepciones") or [], d, now):
                # the same opening the window refusal names (booking_horizon.opening)
                abre, apertura = booking_horizon.opening(d, s, owner)
                abre = max(abre, now.date())
                if best is None or abre < best[0]:
                    best = (abre, apertura, d)
                break
    if best is None:
        return {"estado": "sin_fechas"} if agendas else None
    dia, apertura, para = best
    out = {"estado": "fecha", "dia": dia.isoformat(),
           "hora": "" if apertura == "00:00" else apertura}
    # `with_day`: also the day of care that opens then (`para`) — the line
    # under a grid's calendar names it (usability round 14, J2)
    return dict(out, para=para.isoformat()) if with_day else out


def _no_slots_info(s, medico_ref=None, now=None):
    """What the wizard offers when a service has no free slot (the reference-deployment counterpart,
    2026-10-17): when turnos appear again (`_next_opening`), omitted rather
    than invented. The center's phone was the third option until the reference-deployment counterpart asked
    to drop it (2026-10-18): a patient who can't wait writes «Contanos tu
    caso» and the hospital calls back."""
    if not isinstance(s, dict) or not _offers_appointments(s):
        return None
    out = {}
    apertura = _next_opening(s, medico_ref, now)
    if apertura:
        out["apertura"] = apertura
    return out


def _grid_refresh_in(slots, now=None):
    """Seconds this grid of doctors stays true: the wizard re-reads it when its
    earliest hour passes, so a gone hour never stays on screen. None without
    an hour."""
    return booking_horizon.expires_in(
        [t for m in (slots or {}).get("medicos") or [] if isinstance(m, dict)
         for t in (m.get("turnos") or [])], now)


def _place_of(s):
    """Where that service is seen, to put in each of the wizard's schedule
    blocks (the product owner, 2026-07-27: "you should show the medical centers here
    too"). Choosing a time without knowing which center to go to is choosing
    half the picture — and in Pinamar the centers are ten minutes apart, so
    the fact changes the decision.

    When the service has a `sede` (a room or a different building inside the
    same center, e.g. "Desarrollo Infantil" at CAPS Ostende) BOTH get said:
    the venue alone doesn't tell anyone which center to go to, and the
    center alone leaves them standing at the wrong door. In the listings one
    is enough because the Center column is separate; here there's a single line."""
    if not isinstance(s, dict):
        return {}
    centro = site_centers._centers_by_slug().get(s.get("centro")) or {}
    nombre = centro.get("name") or ""
    sede = (s.get("sede") or "").strip()
    return {
        "centro": s.get("centro") or "",
        "centro_nombre": nombre,
        "centro_href": f'/center/{centro["slug"]}' if centro.get("slug") else "",
        "sede": sede,
        # The hospital first, its annex after it, no «·» between them
        # (the product owner's meeting 2026-11-24: a branch sits under its own hospital).
        "lugar": (f"{nombre}, {sede}" if sede and nombre else (sede or nombre)),
    }


def _doctor_meta(m):
    """What the person seeing patients is, for the wizard's schedule block
    (the product owner, 2026-07-28: "add not only the hospital but the specialization
    too"). The name alone isn't enough to choose: the specialty is what says
    whether that person is the right one. Comes with its link to
    `/d/<cluster>` (same specialty across every center), just like in the
    listings — replaces the 2026-07-27 decision to leave the place as loose
    text.

    With no catalog entry (a name that only comes from Mi Salud Digital) it
    returns empty: no specialty is made up.

    `avatar` (only when the doctor has a portrait): the wizard's turn card
    shows the person the patient books with (product owner, 2026-11-19);
    without one nothing is drawn, never an initials circle."""
    if not isinstance(m, dict):
        return {"especialidad": "", "esp_href": ""}
    out = {
        "especialidad": ", ".join(site_doctors._doctor_specialty_labels(m)),
        "esp_href": f'/d/{m["cluster"]}' if m.get("cluster") else "",
    }
    foto = site_doctors._doctor_avatar_fields(m).get("avatar")
    if foto:
        out["avatar"] = foto
    return out


def own_hold_tokens(hold_token, request):
    """The tokens whose holds count as the caller's own: the browser's token
    plus its account's — the same patient on the phone and the desktop is one
    owner (2026-11-15). Lazy import, like `slot_holds.taken()` above."""
    from app.modules.turnos import slot_holds
    return slot_holds.own_tokens(hold_token, slot_holds._session_user(request))


def account_hold_tokens(user):
    """The account's own hold tokens when only the signed-in patient is known
    (a server-painted page has no browser token)."""
    from app.modules.turnos import slot_holds
    return slot_holds.own_tokens(None, user)


def _appointments_for_service(s, exclude_token=None):
    """What the wizard offers to choose from: Mi Salud Digital if it has
    appointments, otherwise the real schedule's (the service's own + its
    same cluster-and-center doctors', merged and deduplicated) — the SAME
    preference and the SAME sources as `_next_appointment_best`.

    Schedule appointments go WITHOUT a doctor's name: in clusters like
    `diagnostico` different studies coexist, so naming the cluster's
    professionals would list the ones from another study (the same reason
    the info page doesn't show "Who sees you" there). The hospital assigns
    the professional on approval. Nothing gets booked here: the choice
    travels as `preferencia` and the hospital confirms it.

    Soft-lock (2026-07-16): a slot taken by ANOTHER person (an active hold
    or an already-approved request) gets filtered out of the grid —
    `exclude_token` (the current request's own hold, if any) still lets its
    OWN chosen appointment show, so reopening the grid doesn't hide it outright."""
    if not _offers_appointments(s):
        # Walk-in with no same-day opening: there's nothing to choose. The
        # grid and the band share this same gatekeeper, so they can never diverge.
        return {}
    solo_hoy = _opens_same_day(s)
    sid = s.get("id")
    ocupados = _taken_for(exclude_token)

    hoy = site_base._today_art().isoformat() if solo_hoy else None
    msd = {} if schedule_policy.has_schedule(s) else _slot_source_info(s)
    if msd.get("medicos"):
        libres = []
        for m in msd["medicos"]:
            busy_for = _taken_in(sid, ocupados, site_doctors._doctor_catalog_by_name(m.get("medico"), s))
            turnos = [t for t in (m.get("turnos") or [])
                      if not busy_for(t.get("dia"), t.get("hora"))
                      and (not hoy or t.get("dia") == hoy)
                      and booking_horizon.allows(t.get("dia"), s,
                          site_doctors._doctor_catalog_by_name(m.get("medico"), s), site_base._now_art())]
            if turnos:
                source_name = m.get("medico", "")
                catalogo = site_doctors._doctor_catalog_by_name(source_name, s)
                libres.append(dict({
                    # a name only Mi Salud Digital knows comes shouted
                    # («PEREZ JUAN»); it titles the wizard («Turno con …»)
                    "medico": format.person_name(
                        (catalogo.get("nombre") if catalogo else source_name) or ""),
                    "medico_id": catalogo.get("id") if catalogo else "",
                    "medico_href": (f'/doctor/{catalogo["id"]}'
                                    if catalogo and catalogo.get("id") else ""),
                    "turnos": turnos,
                }, **_place_of(s), **_doctor_meta(catalogo)))
        if libres:
            out = dict(msd)
            out["medicos"] = libres
            return out
        # This service's MSD appointments are all taken: falls back to the
        # real schedule same as if MSD had nothing (same preference as
        # _next_appointment_best).

    agendas = [(s["agenda"], None)] if schedule_policy.has_schedule(s) else []
    if not agendas:
        for m in schedule_policy.pool(s, site_catalog._doctors(), keep=schedule_policy.offering):
            agendas += [(a, m) for a in doctor_windows.for_service(m, s)]
    vistos, turnos = set(), []
    for a, owner in agendas:
        for t in _agenda_slots(a, solo_hoy=solo_hoy, service=s, doctor=owner,
                               taken=_taken_in(sid, ocupados, owner)):
            k = (t["dia"], t["hora"])
            if k not in vistos:
                vistos.add(k)
                turnos.append(t)
    if not turnos:
        return {}
    turnos.sort(key=lambda t: (t["dia"], t["hora"]))
    # The day cap applies AFTER merging the sources; a day is never cut by hour.
    dias = set(_desk_or_six(sorted({t["dia"] for t in turnos})))
    salida = [t for t in turnos if t["dia"] in dias]
    return {"medicos": [dict({"medico": "", "medico_id": "", "medico_href": "",
                              "turnos": salida}, **_place_of(s))], "fuente": "agenda"}


def _doctor_for_ref(s, medico_ref):
    """The catalog professional a wizard link or an approved request points
    at: by id, then by normalized name, then by the name the service's own
    sources carry. None when nobody matches."""
    doctor = site_doctors._doctor_by_id(str(medico_ref))
    if not doctor:
        wanted = site_base._norm_name(medico_ref)
        doctor = next((m for m in site_catalog._doctors()
                       if site_base._norm_name(m.get("nombre")) == wanted), None)
    if not doctor:
        doctor = site_doctors._doctor_catalog_by_name(medico_ref, s)
    return doctor or None


def _doctor_service_agendas(s, doctor):
    """The doctor's own windows that belong to THIS service, closures kept."""
    return doctor_windows.for_service(doctor, s)


_TAKEN_ONCE = contextvars.ContextVar("site_availability_taken_once", default=None)


@contextlib.contextmanager
def one_taken_read():
    """Within the block, what is taken is read once per caller's tokens and
    shared by every grid built in it: one slots request builds the service's
    grid and one per person offered beside it, and each of them read the
    holds again (code review of usability round 28)."""
    if _TAKEN_ONCE.get() is not None:
        yield
        return
    mark = _TAKEN_ONCE.set({})
    try:
        yield
    finally:
        _TAKEN_ONCE.reset(mark)


def _taken_for(exclude_token):
    """`slot_holds.taken(exclude_token)`, read once inside `one_taken_read()`;
    set() when the module or the database are not there. The account holds
    bound by `own_holds_of` are the caller's too: the chat reads the wizard's
    grid with them free, as the band does (usability round 29, J1)."""
    memo = _TAKEN_ONCE.get()
    if isinstance(exclude_token, (list, tuple, set, frozenset)):
        tokens = {str(t) for t in exclude_token if t}
    else:
        tokens = {str(exclude_token)} if exclude_token else set()
    tokens |= {str(t) for t in (_OWN.get() or {}).get("tokens") or () if t}
    clave = tuple(sorted(tokens))
    exclude_token = clave or None
    if memo is not None and clave in memo:
        return memo[clave]
    try:
        from app.modules.turnos import slot_holds
        ocupados = slot_holds.taken(exclude_token)
    except Exception:  # noqa: BLE001
        ocupados = set()
    if memo is not None:
        memo[clave] = ocupados
    return ocupados


def _appointments_for_doctor(s, medico_ref, exclude_token=None):
    """Public slots for the doctor already assigned to an approved request.

    Reprogramming must preserve that clinical assignment.  Offering the
    service's generic agenda let patients choose minutes outside the doctor's
    own recurring hours, closures, and partial blocks.
    """
    if not medico_ref or not _offers_appointments(s):
        return {}
    doctor = _doctor_for_ref(s, medico_ref)
    if not doctor:
        return {}
    agendas = _doctor_service_agendas(s, doctor)
    if not agendas:
        return {}
    ocupados = _taken_for(exclude_token)
    vistos, turnos = set(), []
    for agenda in agendas:
        for turno in _agenda_slots(agenda, solo_hoy=_opens_same_day(s), service=s,
                                    doctor=None if schedule_policy.has_schedule(s) else doctor,
                                    taken=_taken_in(s.get("id"), ocupados, doctor)):
            key = (turno["dia"], turno["hora"])
            if key not in vistos:
                vistos.add(key)
                turnos.append(turno)
    turnos.sort(key=lambda t: (t["dia"], t["hora"]))
    dias = set(_desk_or_six(sorted({t["dia"] for t in turnos})))
    salida = [t for t in turnos if t["dia"] in dias]
    return ({"medicos": [dict({
                 "medico": doctor.get("nombre") or str(medico_ref),
                 "medico_id": doctor.get("id") or "",
                 "medico_href": f'/doctor/{doctor["id"]}' if doctor.get("id") else "",
                 "turnos": salida,
             }, **_place_of(s), **_doctor_meta(doctor))],
             "fuente": "agenda-medico"} if salida else {})


def _appointments_for_service_preferred(s, medico_ref, exclude_token=None):
    """All service slots, with the doctor chosen upstream first.

    Doctor pages can expose a real local agenda even when Mi Salud Digital has
    slots for other professionals. Keep the selected doctor's schedule in the
    response, then leave the other professionals underneath. A doctor whose
    own windows here offer nothing right now gets NO fallback to the others
    (the wizard then asks for a franja, as the listing promised).
    """
    generic = _appointments_for_service(s, exclude_token=exclude_token)
    if not medico_ref:
        return generic
    preferred = _appointments_for_doctor(s, medico_ref, exclude_token=exclude_token)
    preferred_blocks = preferred.get("medicos") or []
    if not preferred_blocks:
        # The person HAS windows at this service but none is offered now (a
        # closure, the booking horizon, web quotas at 0, every minute taken).
        # The listing already says "la fecha la confirma el centro" for them,
        # so the pool of the service's OTHER professionals must not stand in
        # under no name as if it were theirs (hospital administrator's video,
        # 2026-10-14: closure set, Monday–Thursday mornings still offered).
        # Same rule as `_doctor_next`: a hidden schedule never reappears via
        # a fallback. With no windows of their own here, the pool is the only
        # thing this service can offer.
        doctor = _doctor_for_ref(s, medico_ref)
        if doctor and _doctor_service_agendas(s, doctor):
            return {}
        return generic

    first = dict(preferred_blocks[0])
    preferred_id = first.get("medico_id") or ""
    rest = []
    for block in generic.get("medicos") or []:
        if preferred_id and block.get("medico_id") == preferred_id:
            seen = {(t.get("dia"), t.get("hora")) for t in first.get("turnos") or []}
            first["turnos"] = (first.get("turnos") or []) + [
                t for t in block.get("turnos") or []
                if (t.get("dia"), t.get("hora")) not in seen
            ]
            first["turnos"].sort(key=lambda t: (t.get("dia") or "", t.get("hora") or ""))
        else:
            rest.append(block)

    # The UNnamed block is the service's schedule, and that schedule is
    # built from these same doctors' windows: repeating below, under the
    # "Horarios" label, the minutes that already show above with a full
    # name made the same appointment look shown twice — and worse, made
    # them look like two different appointments (the product owner, screenshot
    # 2026-07-27). The already-named ones are stripped out, and if nothing
    # is left the block doesn't go.
    con_nombre = {(t.get("dia"), t.get("hora"))
                  for b in [first] + rest if b.get("medico")
                  for t in b.get("turnos") or []}
    depurado = []
    for block in rest:
        if block.get("medico"):
            depurado.append(block)
            continue
        propios = [t for t in block.get("turnos") or []
                   if (t.get("dia"), t.get("hora")) not in con_nombre]
        if propios:
            depurado.append(dict(block, turnos=propios))

    out = dict(generic)
    out["medicos"] = [first] + depurado
    out["preferido"] = preferred_id
    return out


def _week_hours(s):
    """Weekly hours a SERVICE is seen: its own schedule if it has one;
    otherwise the sum of the windows of the doctors who see patients in the
    same cluster+center (webdata/medicos.json, `centros[].franjas`) —
    popularity signal for the search ranking (the product owner, 2026-07-12). 0.0 if
    there's no signal at all."""
    h = site_schedule._schedule_hours(s.get("agenda") or {})
    if h:
        return h
    total = 0.0
    for m in site_catalog._doctors():
        if s.get("cluster") not in site_catalog._doctor_clusters(m):
            continue
        for c in (m.get("centros") or []):
            if c.get("centro") == s.get("centro"):
                total += sum(site_schedule._window_hours(fr) for fr in schedule_policy.current(c.get("franjas")))
    return total
