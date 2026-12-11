"""site_slot_lines.py — the lines under the wizard's calendar.

What a grid block says under its calendar: the first day past the patient window and when it opens, and,
for a grid opened for one person, how far the other people's windows reach. The data comes from
`site_availability` (the next opening and its brief memo); this module only words it.
"""
import time

from app.core import format, i18n, pack_l10n
from app.modules.turnos import booking_horizon, doctor_windows, schedule_policy, site_holidays
from app.patient_web import site_availability, site_base, site_catalog, site_schedule


def _next_day_line(sv, block, now=None):
    """The line under one grid block's calendar: the first day past the
    patient window that the agenda works, and when it opens — «Los turnos del
    jueves 10 de diciembre se habilitan el martes 1 de diciembre, 08:00».
    The calendar greyed those days without a word and a patient who wanted
    Thursday the 10th gave up (usability round 14, J2). None when nothing is
    told by the schedules, or when that day is already inside the grid (the
    union of several windows)."""
    ref = (block or {}).get("medico_id") or None
    if now is None:
        # the grid asks once per block and again on every refresh: the same
        # brief memo as `_habilita` (the scan covers up to 400 days)
        key = ("dia", sv.get("id"), ref or "", site_base._now_art().date().isoformat())
        hit = site_availability._OPENING_MEMO.get(key)
        mono = time.monotonic()
        if hit and hit[0] > mono:
            ap = hit[1]
        else:
            ap = site_availability._next_opening(sv, ref, None, with_day=True)
            if len(site_availability._OPENING_MEMO) > 2000:
                site_availability._OPENING_MEMO.clear()
            site_availability._OPENING_MEMO[key] = (mono + site_availability._OPENING_TTL, ap)
    else:
        ap = site_availability._next_opening(sv, ref, now, with_day=True)
    if not ap or ap.get("estado") != "fecha" or not ap.get("para"):
        return None
    dias = [t.get("dia") for t in (block or {}).get("turnos") or [] if isinstance(t, dict) and t.get("dia")]
    if dias and ap["para"] <= max(dias):
        return None
    import datetime
    lang = i18n.active()
    texto = _opens_text(ap["para"], ap["dia"], ap.get("hora") or None)
    if dias:
        # the line read as news about the day the patient had just tapped;
        # first the window it is about (usability round 18, J3)
        ultimo = datetime.date.fromisoformat(str(max(dias))[:10])
        hasta = i18n.t_or(
            "service.slots.window_until", "Podés elegir hasta el {last}.", lang,
            last=site_schedule._friendly_date_in_phrase(ultimo.isoformat(), hoy=_far_ref(ultimo)))
        return {"para": ap["para"], "texto": f"{hasta} {texto}", "abre": texto}
    return {"para": ap["para"], "texto": texto, "abre": texto}


def _far_ref(d):
    """A reference «today» two days away from `d` when `d` is today or
    tomorrow, so the day is named the long way («Los turnos del {day}» takes a
    date, never «mañana, viernes 11» — review of round 14); None otherwise."""
    import datetime
    hoy = site_base._today_art()
    if d not in (hoy, hoy + datetime.timedelta(days=1)):
        return None
    r = d - datetime.timedelta(days=2)
    return r if r.year == d.year else d + datetime.timedelta(days=2)


def _opens_text(para, dia, hora=None):
    """«Los turnos del {para} se habilitan {when}.» — the one wording of a
    day of care that is not open yet, said under the calendar
    (`_next_day_line`) and by the greyed day itself (`_calendar_days`)."""
    import datetime
    lang = i18n.active()
    hoy = site_base._today_art()
    when = site_schedule._friendly_date_with_article(dia, hora)
    abre = datetime.date.fromisoformat(str(dia)[:10])
    if _far_ref(abre):
        # «se habilitan mañana, lunes 30 de noviembre»: today or tomorrow
        # keeps its word and gains the month, as the day of care has it
        # (usability round 15, J5: «mañana, lunes 30» left the month out)
        largo = site_schedule._friendly_date_in_phrase(dia, hora, hoy=_far_ref(abre))
        word = (i18n.t_or("date.today_lower", "hoy", lang) if abre == hoy
                else i18n.t_or("date.tomorrow_lower", "mañana", lang))
        when = f"{word}, {largo}"
    d_para = datetime.date.fromisoformat(str(para)[:10])
    return i18n.t_or(
        "service.slots.next_day_opens", "Los turnos del {day} se habilitan {when}.", lang,
        day=site_schedule._friendly_date_in_phrase(str(para)[:10], hoy=_far_ref(d_para)),
        when=when)


def period_opening(sv, desde, hasta, now=None):
    """«Los turnos del lunes 14 de diciembre se habilitan el martes 8 de
    diciembre, 08:00.» for the first day of `desde`..`hasta` (dates) that an
    agenda of `sv` works and the patient window does not reach yet, in the
    calendar's own words (`_opens_text`); None when every worked day of the
    period is already inside the window, or nothing is computed from local
    schedules. The chat said «No hay horarios libres» of a week that was not
    open yet (usability round 38, J6).

    A day is «not open yet» only when NO schedule of the service that works
    it already reaches it: one doctor's 14-day window is not the service's
    when another doctor's 31 days already take that week (code review of
    round 38, finding 7)."""
    import datetime
    bh = booking_horizon
    if not site_availability._offers_appointments(sv) or site_availability._opens_same_day(sv):
        return None
    now = now or site_base._now_art()
    agendas = []
    for agenda, owner in site_availability._schedules_of(sv, None):
        franjas = (agenda or {}).get("franjas") or ([agenda] if (agenda or {}).get("dias") else [])
        if franjas:
            agendas.append((agenda, owner, franjas))
    best = None
    d = max(desde, now.date())
    while agendas and d <= hasta:
        abierto, cerrados = False, []
        for agenda, owner, franjas in agendas:
            if not site_availability._agenda_day_hours(franjas, agenda.get("excepciones") or [], d, now):
                continue
            if bh.allows(d.isoformat(), sv, owner, now, cap=False):
                abierto = True
                break
            cerrados.append(bh.opening(d.isoformat(), sv, owner))
        if not abierto and cerrados:
            abre, hora = min(cerrados, key=lambda c: (c[0], c[1] or ""))
            best = (max(abre, now.date()), d, hora)
            break
        d += datetime.timedelta(days=1)
    if best is None:
        return None
    abre, para, hora = best
    return _opens_text(para.isoformat(), abre.isoformat(), None if hora == "00:00" else hora)


# How many days past a block's booking window its calendar still shows, each
# saying when it opens: the next week's days of care (usability round 33, J3).
_PAST_WINDOW_DAYS = 7

# What a greyed day that does not open later says when touched: full (the
# one with the waitlist), a holiday, or no time to ask for at all — a
# closure or hours kept off the web, never called full (usability round 35, F6).
_DAY_TEXT = {
    "lleno": ("service.slots.day_full", "El {day} ya no tiene turnos libres."),
    "feriado": ("service.slots.day_holiday", "El {day} es feriado."),
    "cerrado": ("service.slots.day_closed", "El {day} no hay turnos para pedir."),
}
# a weekday no schedule of the block works: one whole phrase per weekday
_DOW_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_NOT_WORKED = {
    "mon": "{who} no atiende los lunes.", "tue": "{who} no atiende los martes.",
    "wed": "{who} no atiende los miércoles.", "thu": "{who} no atiende los jueves.",
    "fri": "{who} no atiende los viernes.", "sat": "{who} no atiende los sábados.",
    "sun": "{who} no atiende los domingos.",
}


def _person_week(sv, medico_ref, hoy, ultimo):
    """What the block's named person works outside THIS service, from every
    schedule they keep (`doctor_windows.sources`: the agendas their own page
    «Cuándo atiende» reads, weekly bands and extra dates of every service):

    - ``semana``: the weekdays (0 = Sunday) some live band of theirs works;
    - ``otro``: ``{iso: (service name, centre name)}`` the dates from `hoy`
      up to `ultimo` they are open for another service
      (`doctor_windows.windows_of_day`, the slot generator's own day);
    - ``extra_dow``: the weekdays of the extra dates in that range;
    - ``trabaja``: the dates in that range some window of theirs is open that
      `otro` cannot word — an extra date of an agenda serving several
      services, a service or centre with no name, the block's own service:
      worked, so never «no atiende» (code review of round 39, finding 4).

    Empty for a block that names nobody (usability round 39, J2)."""
    import datetime
    vacio = {"semana": set(), "otro": {}, "extra_dow": set(), "trabaja": set()}
    persona = site_availability._doctor_for_ref(sv, medico_ref) if medico_ref else None
    if not persona:
        return vacio
    fuentes = doctor_windows.sources(persona)[0]
    semana = {int(x) for src in fuentes for f in schedule_policy.live(src.get("franjas") or [], hoy.isoformat())
              for x in f.get("dias") or [] if str(x).lstrip("-").isdigit()}
    otro, extra_dow, trabaja, propio = {}, set(), set(), sv.get("id")
    # the catalog read once per person, not per window (code review of round 39, finding 6)
    servicios = None
    d = hoy
    while d.isoformat() < ultimo:
        diso = d.isoformat()
        if any(e.get("tipo") == "extra" for src in fuentes
               for e in site_availability._day_exceptions(src.get("excepciones") or [], diso)):
            extra_dow.add(d.isoweekday() % 7)
        for src in fuentes:
            # an untagged window (an extra date) is the one service its agenda's bands are tagged with
            tags = {str(f.get("servicio")) for f in src.get("franjas") or [] if f.get("servicio")}
            for v in doctor_windows.windows_of_day([src], d):
                sid = v.get("servicio") or (next(iter(tags)) if len(tags) == 1 else None)
                if not sid or sid == propio:
                    trabaja.add(diso)
                    continue
                if servicios is None:
                    servicios = {x.get("id"): x for x in site_catalog._services()}
                s = servicios.get(sid) or {}
                centro = pack_l10n.center_name(v.get("centro") or s.get("centro"))
                if s.get("nombre") and centro:
                    otro.setdefault(diso, (s["nombre"], centro))
                else:
                    trabaja.add(diso)
        d += datetime.timedelta(days=1)
    return {"semana": semana, "otro": otro, "extra_dow": extra_dow, "trabaja": trabaja - set(otro)}


def _calendar_days(sv, block, now=None):
    """The greyed days of one grid block's calendar, each with what the day
    itself says when it is touched (usability round 33, J3: «Otras fechas»
    greyed every day but one with no reason, while the service page promised
    Friday the 11th, and the line under the calendar was a scroll away):

    - ``{"dia", "estado": "lleno", "texto"}`` — a day inside the window the
      schedule works, every time already taken: «El lunes 7 de diciembre ya
      no tiene turnos libres.»;
    - ``{"dia", "estado": "abre", "texto"}`` — a day the schedule works past
      the window (up to `_PAST_WINDOW_DAYS` more), with when it opens, in the
      words of the line under the calendar (`_opens_text`);
    - ``{"dia", "estado": "feriado"|"cerrado", "texto"}`` — a day the schedule
      works that offers no time at all: a site holiday («El martes 8 de
      diciembre es feriado.»), or a closure or hours kept off the web («…no
      hay turnos para pedir.»). Never «lleno» — no waitlist can fire there
      (usability round 35, F6: both were plain disabled buttons).

    The same schedules as the block's grid (`site_availability._block_schedules`:
    a named person's own windows and closures) and the same
    reading of a day (`_agenda_day_hours`) as the grid and `_next_opening`, so
    a day never says «se habilita» while the grid offers it. A day the block
    offers is never here. [] for walk-in or a same-day opening."""
    import datetime
    if not isinstance(sv, dict) or not site_availability._offers_appointments(sv) \
            or site_availability._opens_same_day(sv):
        return []
    block = block or {}
    now = now or site_base._now_art()
    hoy = now.date()
    libres = {t.get("dia") for t in block.get("turnos") or [] if isinstance(t, dict)}
    estados = {}
    # the weekdays some schedule of the block works, today or later (round
    # 37, J7). Read from every agenda's live bands, not from the days each
    # agenda's own window walks: a Monday past one person's short window is
    # still a day another person's Monday — or a schedule starting later —
    # works, and is never «no atiende los lunes» (code review of round 37,
    # finding 2)
    dias_trabajados = set()
    # the extra dates of the block's own schedules: a weekday worked only on
    # them is never «no atiende los <día>» either (usability round 44, B: the
    # «Cualquiera» calendar said «Endocrinología no atiende los lunes» next to
    # the green extra Monday 21 — round 39 read extra dates for a named
    # person only, `_person_week`)
    extras_propios = set()
    for agenda, owner in site_availability._block_schedules(sv, block.get("medico_id") or None):
        if not isinstance(agenda, dict):
            continue
        franjas = agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])
        if not franjas:
            continue
        for franja in schedule_policy.live(franjas, hoy.isoformat()):
            for x in franja.get("dias") or []:
                try:
                    dias_trabajados.add(int(x))
                except (TypeError, ValueError):
                    continue
        excepciones = agenda.get("excepciones") or []
        horizonte = booking_horizon.available_days(sv, owner, now)
        for offset in range(horizonte + _PAST_WINDOW_DAYS):
            d = hoy + datetime.timedelta(days=offset)
            diso = d.isoformat()
            if any(e.get("tipo") == "extra" for e in site_availability._day_exceptions(excepciones, diso)):
                extras_propios.add(diso)
            if diso in libres:
                continue
            if not site_availability._agenda_day_hours(franjas, excepciones, d, now):
                # a day the schedule works that offers no time at all: a
                # holiday, a closure, hours kept off the web (round 35, F6);
                # today past its hours says nothing, and any time another
                # schedule of the block has wins
                feriado = site_holidays.name_for(diso)
                if diso not in estados and schedule_policy.bands_for_day(franjas, d) \
                        and (feriado or d != hoy):
                    estados[diso] = ("feriado" if feriado else "cerrado", None, None)
                continue
            if offset < horizonte:
                estados[diso] = ("lleno", None, None)
                continue
            if estados.get(diso, ("",))[0] == "lleno":
                continue
            abre, apertura = booking_horizon.opening(d, sv, owner)
            abre = max(abre, hoy)
            previo = estados.get(diso)
            if previo is None or previo[0] != "abre" or abre < previo[1]:
                estados[diso] = ("abre", abre, apertura)
    lang = i18n.active()
    # A day no schedule of the block works, up to the last day the calendar
    # explains, says so when touched (usability round 37, J7: a plain
    # disabled Monday answered nothing and left the last sentence on screen).
    ultimo = max(set(estados) | {x for x in libres if x}, default="")
    # the person as the rest of the page writes them: «Juan Pérez», never
    # the shouted «PEREZ JUAN» of the agenda (code review of round 37, finding 3)
    quien = format.person_name(block["medico"]) if str(block.get("medico") or "").strip() \
        else sv.get("nombre") or ""
    # «no atiende» is said of the PERSON, so it reads every schedule that
    # person keeps — weekly bands and extra dates, of every service — the
    # source of their own page's «Cuándo atiende» (usability round 39, J2:
    # Monday 21 December, an extra date of the agenda he keeps for another
    # service, read «no atiende los lunes»)
    persona = _person_week(sv, block.get("medico_id"), hoy, ultimo)
    extra_dow = persona["extra_dow"] | {datetime.date.fromisoformat(x).isoweekday() % 7
                                        for x in extras_propios if x <= ultimo}
    d = hoy
    while quien and d.isoformat() < ultimo:
        diso = d.isoformat()
        dow = d.isoweekday() % 7
        if diso in estados or diso in libres or dow in dias_trabajados:
            pass
        elif persona["otro"].get(diso):
            estados[diso] = ("otro_servicio", persona["otro"][diso], None)
        elif diso in persona["trabaja"]:
            # worked, for a service no sentence can name: nothing said
            pass
        elif dow in persona["semana"]:
            # a weekday the person works elsewhere, closed this date: a site
            # holiday says so, as the own agenda's days do (code review of round 39, finding 7)
            estados[diso] = ("feriado" if site_holidays.name_for(diso) else "cerrado", None, None)
        elif dow in extra_dow:
            # another date of this weekday is worked: never the weekday-wide sentence
            estados[diso] = ("no_atiende_fecha", None, None)
        else:
            estados[diso] = ("no_atiende", None, None)
        d += datetime.timedelta(days=1)
    out = []
    for diso in sorted(estados):
        estado, abre, apertura = estados[diso]
        dia_frase = site_schedule._friendly_date_in_phrase(
            diso, hoy=_far_ref(datetime.date.fromisoformat(diso)))
        if estado == "no_atiende":
            dow = _DOW_KEYS[datetime.date.fromisoformat(diso).weekday()]
            texto = i18n.t_or("service.slots.day_not_worked." + dow, _NOT_WORKED[dow], lang, who=quien)
        elif estado == "no_atiende_fecha":
            estado = "no_atiende"
            texto = i18n.t_or("service.slots.day_not_worked_date", "El {day} {who} no atiende.",
                              lang, day=dia_frase, who=quien)
        elif estado == "otro_servicio":
            servicio, centro = abre
            texto = i18n.t_or("service.slots.day_other_service", "El {day} {who} atiende {service} en {center}.",
                              lang, day=dia_frase, who=quien, service=servicio, center=centro)
        elif estado in _DAY_TEXT:
            key, fallback = _DAY_TEXT[estado]
            texto = i18n.t_or(key, fallback, lang, day=dia_frase)
        else:
            texto = _opens_text(diso, abre.isoformat(), None if apertura == "00:00" else apertura)
        out.append({"dia": diso, "estado": estado, "texto": texto})
    return out


def _others_until_line(line, block, otros_hasta):
    """A grid opened for one person whose window ends before another
    person's: the line says whose window it is and how far the others reach —
    «Con Ana Ruiz podés elegir hasta el jueves 10 de diciembre. Con otro
    profesional, hasta el lunes 28 de diciembre.» (usability round 19, J2:
    the doctor's last day read as the service's). `otros` tells the wizard
    to put «Cualquiera» right there. The line unchanged otherwise."""
    import datetime
    dias = [t.get("dia") for t in (block or {}).get("turnos") or [] if isinstance(t, dict) and t.get("dia")]
    medico = format.person_name(str((block or {}).get("medico") or "").strip())
    if not otros_hasta or not dias or not medico or str(otros_hasta)[:10] <= str(max(dias))[:10]:
        return line
    lang = i18n.active()
    hoy = site_base._today_art()

    def _largo(iso):
        d = datetime.date.fromisoformat(str(iso)[:10])
        # «mañana, viernes 11» is not a date for «hasta el …»: the long way
        ref = None
        if d in (hoy, hoy + datetime.timedelta(days=1)):
            ref = d - datetime.timedelta(days=2) if (d - datetime.timedelta(days=2)).year == d.year else d + datetime.timedelta(days=2)
        return site_schedule._friendly_date_in_phrase(d.isoformat(), hoy=ref)
    suyo = i18n.t_or("service.slots.window_until_doctor", "Con {doctor} podés elegir hasta el {last}.", lang,
                     doctor=medico, last=_largo(max(dias)))
    otros = i18n.t_or("service.slots.window_until_others", "Con otro profesional, hasta el {last}.", lang,
                      last=_largo(otros_hasta))
    abre = (line or {}).get("abre")
    out = dict(line or {}, texto=" ".join(p for p in (suyo, otros) if p), otros=True)
    if abre:
        out["despues"] = abre
    return out
