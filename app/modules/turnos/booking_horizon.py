"""Patient-only booking window, resolved doctor-at-center → agenda/doctor → service → site.

Days include today, preserving the original range(31) contract. Opening time
holds back the last day until the site's local clock reaches HH:MM.
"""
import contextlib
import contextvars
import re
from datetime import date, datetime, time, timedelta
from app.core import clock, config, i18n, tz

DEFAULT_DAYS = 31
MAX_DAYS = 365
# The desk's floor: a doctor back from holidays in December must be bookable
# by staff in October (the reference-deployment counterpart, 2026-10-23 — cardiology closed until 26/11–15/12).
STAFF_DAYS = 92
_TIME = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _clamp(value):
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return min(n, MAX_DAYS) if n >= 1 else None


def site_default():
    return _clamp(config.get("BOOKING_HORIZON_DAYS", DEFAULT_DAYS)) or DEFAULT_DAYS


def center_days(service=None, doctor=None):
    """The doctor's own window AT the service's center (`centros[].dias_anticipacion`):
    the same doctor can open further ahead at the hospital than at a CAPS."""
    where = (service or {}).get("centro") if isinstance(service, dict) else None
    if not (where and isinstance(doctor, dict)):
        return None
    for entry in doctor.get("centros") or []:
        if isinstance(entry, dict) and entry.get("centro") == where:
            return _clamp(entry.get("dias_anticipacion"))
    return None


def own_days(doc):
    """The window a doctor or service sets for itself, or None when it inherits."""
    if not isinstance(doc, dict):
        return None
    for source in (doc.get("agenda") or {}, doc):
        value = _clamp(source.get("dias_anticipacion"))
        if value is not None:
            return value
    return None


def days_for(service=None, doctor=None):
    value = center_days(service, doctor)
    if value is not None:
        return value
    for doc in (doctor, service):
        value = own_days(doc)
        if value is not None:
            return value
    return site_default()


def opens_for(service=None, doctor=None):
    for doc in (doctor, service):
        if isinstance(doc, dict):
            for source in (doc.get("agenda") or {}, doc):
                value = source.get("apertura_turnos")
                if isinstance(value, str) and _TIME.fullmatch(value):
                    return value
    value = config.get("BOOKING_OPENS_AT", "")
    return value if isinstance(value, str) and _TIME.fullmatch(value) else "00:00"


def _local_now(now):
    now = now or clock.now()
    return now.astimezone(tz.tzinfo()).replace(tzinfo=None) if now.tzinfo else now


# The window is the PATIENT's (module docstring). The desk books on the
# doctor's real agenda however far the public window reaches: a doctor with a
# one-week window and a closure until Friday showed the desk «no tiene horarios
# con lugar en el próximo mes» (contraparte técnica, 2026-10-19). Desk code runs inside
# `staff()`, which widens the window to at least the site default and
# STAFF_DAYS.
_STAFF = contextvars.ContextVar("booking_horizon_staff", default=0)


@contextlib.contextmanager
def staff(days=None):
    """The desk's window. `days` reaches further than STAFF_DAYS (capped at MAX_DAYS): the group move of
    a closed agenda looks for the nearest defined agenda when the usual window has no room. A nested
    `staff()` never narrows the window an outer one opened."""
    wanted = min(max(int(days or 0), STAFF_DAYS), MAX_DAYS)
    token = _STAFF.set(max(_STAFF.get(), wanted))
    try:
        yield
    finally:
        _STAFF.reset(token)


def is_staff():
    """True inside `staff()`: the desk is reading the agenda, not the patient."""
    return bool(_STAFF.get())


def available_days(service=None, doctor=None, now=None):
    now = _local_now(now)
    n = days_for(service, doctor)
    if _STAFF.get():
        return max(n, site_default(), _STAFF.get())
    return max(0, n - (now.strftime("%H:%M") < opens_for(service, doctor)))


def allows(day, service=None, doctor=None, now=None, cap=True):
    """The day is inside the patient window and, unless `cap=False`, has not met
    its «Turnos por día» (daily_cap.py; never for the desk)."""
    now = _local_now(now)
    try:
        offset = (date.fromisoformat(str(day)) - now.date()).days
    except (ValueError, TypeError):
        return False
    if not 0 <= offset < available_days(service, doctor, now):
        return False
    if cap:
        from app.modules.turnos import daily_cap
        return not daily_cap.full(day, service, doctor)
    return True


def opening(day, service=None, doctor=None):
    """When the patient window first reaches `day`: (date, "HH:MM"), or None
    for a day that is not a date. The inverse of `available_days` + `allows`."""
    try:
        d = date.fromisoformat(str(day))
    except (ValueError, TypeError):
        return None
    return d - timedelta(days=days_for(service, doctor) - 1), opens_for(service, doctor)


def owner(day, service, doctors, now=None, prefer=None):
    """Of the doctors whose agendas hold the same minute of `day`, the one the
    PATIENT window gives it to: the first, in catalog order, whose window
    already reaches the day, else the one whose window opens first. The grid
    offers the union of every doctor's window (site_availability), so the
    submit, the hold and the queue label must give an offered minute to a
    doctor who has it open — two ultrasound doctors on the same Thursday band,
    one opening 31 days ahead and one 14, refused every minute the 31-day one
    offered (salud, 2026-11-18). Read in the patient window inside `staff()`
    too: the minute is the one the patient picked. None without doctors.
    `prefer` (a doctor id the patient pinned) wins when that doctor is among
    the holders: the grid of his own page offered his window, not the union."""
    pinned = [d for d in doctors if prefer and str(d.get("id")) == str(prefer)]
    if pinned:
        return pinned[0]
    now = _local_now(now)

    def key(doctor):
        opens = opening(day, service, doctor)
        at = datetime.combine(opens[0], time.fromisoformat(opens[1])) if opens else datetime.max
        return (at > now, at if at > now else datetime.min)
    return min(doctors, key=key) if doctors else None


def _general_rejection_text(lang):
    return i18n.t_or(
        "booking.error.horizon_detail",
        "Ese día todavía no está habilitado. Elegí un horario disponible en la agenda del servicio.",
        lang)


def _offer_next(out, short, slot, when):
    """The next free slot a refusal names, apart from its sentence: the
    wizard's grid already shows that hour right under the message most of the
    time, and then the message stops at `detalle_corto` (ui review,
    2026-11-16); otherwise the wizard links `proximo.cuando` inside `detalle`
    to `accion.url`. The chat and the other readers keep `detalle`."""
    out["detalle_corto"] = short
    out["proximo"] = {"dia": slot["dia"], "hora": slot["hora"], "cuando": when}


def rejection(service, day=None, doctor=None, now=None, offer_next=True):
    """The answer to a day the patient window does not reach yet: WHEN that
    day opens and the next free slot of the same service with its link (the
    remedy, like `past_rejection`). Without a day, or when the opening cannot
    be told, «not open yet» and the same next free slot. Never «acercate a la
    admisión»: the desk answers «solo por la web» (salud, 2026-11-18); with
    nothing free, the link to the service's grid."""
    from app.modules.turnos import remedies
    sid = str((service or {}).get("id") or "")
    lang = i18n.active()
    out = {"error": "turno_fuera_de_anticipacion", "href": "/service/" + sid,
           "accion": {"texto": i18n.t_or("booking.error.horizon_action", "Elegir otro horario", lang),
                      "url": "/service/" + sid + "/book?slots=1"}}
    # The desk's window is wider than the patient's (`staff()`): the opening
    # date of the patient window would name the wrong day there, and the
    # patient grid's next slot is not the desk's.
    desk = _STAFF.get()
    opens = opening(day, service, doctor) if day and not desk else None
    if not opens or datetime.combine(opens[0], time.fromisoformat(opens[1])) <= _local_now(now):
        short = i18n.t_or("booking.error.horizon_detail_short", "Ese día todavía no está habilitado.", lang)
        alone = _general_rejection_text(lang)
    else:
        # on screen, next to «El próximo libre»: the same month rule (week form)
        on, at = remedies.day_text(opens[0].isoformat(), lang, hoy=_local_now(now).date()), opens[1]
        if at == "00:00":
            short = i18n.t_or("booking.error.horizon_opens",
                              "Ese día todavía no se puede pedir: la agenda abre el {day}.", lang, day=on)
        else:
            short = i18n.t_or("booking.error.horizon_opens_at",
                              "Ese día todavía no se puede pedir: la agenda abre el {day} a las {time}.",
                              lang, day=on, time=at)
        alone = short
    nearest = remedies.slots_for(service, 1, lang) if offer_next and not desk else None
    if not nearest:
        out["detalle"] = alone
        return out
    slot = nearest[0]
    when = remedies.when_in_phrase(slot["dia"], slot["hora"], lang, _local_now(now).date())
    _offer_next(out, short, slot, when)
    out["detalle"] = short + " " + i18n.t_or("booking.error.horizon_next", "El próximo libre: {when}.",
                                             lang, when=when)
    out["accion"] = {"texto": i18n.t_or("booking.error.past_action_next", "Elegir ese horario", lang),
                     "url": remedies.appointment_link("", sid, slot["dia"], slot["hora"])}
    return out


def slot_at(day, hour):
    """The slot's own minute on the installation's wall clock, or None for a
    value that is not a day and an HH:MM."""
    try:
        h, m = str(hour).split(":")
        return datetime.combine(date.fromisoformat(str(day)), time(int(h), int(m)))
    except (ValueError, TypeError):
        return None


def elapsed_minutes(day, now=None):
    """How many minutes of `day` (a date) have come on the installation's
    clock: the slot at minute-of-day `m` is gone when `m < elapsed_minutes`.
    0 for a day still ahead, the whole day for one behind. A grid loop asks
    once per day and compares minutes; `elapsed` asks the same for one slot."""
    now = _local_now(now)
    if isinstance(day, datetime):
        day = day.date()
    if day > now.date():
        return 0
    if day < now.date():
        return 24 * 60
    return now.hour * 60 + now.minute + 1


def elapsed(day, hour, now=None):
    """True once the slot's own minute has come on the installation's clock.
    The window counts days; a day inside it still has hours that are gone.
    THE one test of «already passed»: the grid sources (site_availability),
    the chat's slot list and the patient's request paths (check_slot) all ask
    here or through `elapsed_minutes`."""
    at = slot_at(day, hour)
    return at is not None and at.hour * 60 + at.minute < elapsed_minutes(at.date(), now)


# A grid is re-read at least this often while it stays on the screen.
GRID_MAX_AGE = 3600


def expires_in(slots, now=None):
    """Seconds until the earliest of `slots` ({dia, hora}) passes — how long a
    grid the patient is looking at stays true. Capped at GRID_MAX_AGE; None
    when there is no slot."""
    now = _local_now(now)
    ats = [a for a in (slot_at(t.get("dia"), t.get("hora")) for t in slots or [] if isinstance(t, dict)) if a]
    if not ats:
        return None
    return max(1, min(GRID_MAX_AGE, int((min(ats) - now).total_seconds()) + 1))


def past_rejection(service, offer_next=True, now=None):
    """The answer to a slot whose time already passed: the next free one of the
    same service with its link, or the service's grid when nothing is free.
    `offer_next=False` for a reschedule: that link starts a NEW request."""
    from app.modules.turnos import remedies
    sid = str((service or {}).get("id") or "")
    lang = i18n.active()
    out = {"error": "turno_ya_paso", "href": "/service/" + sid}
    nearest = remedies.slots_for(service, 1, lang) if offer_next else None
    if nearest:
        slot = nearest[0]
        when = remedies.when_in_phrase(slot["dia"], slot["hora"], lang, _local_now(now).date())
        _offer_next(out, i18n.t_or("booking.error.past_detail", "Ese horario ya pasó.", lang), slot, when)
        out["detalle"] = i18n.t_or(
            "booking.error.past_detail_next", "Ese horario ya pasó. El próximo libre: {when}.",
            lang, when=when)
        out["accion"] = {
            "texto": i18n.t_or("booking.error.past_action_next", "Elegir ese horario", lang),
            "url": remedies.appointment_link("", sid, slot["dia"], slot["hora"])}
    else:
        out["detalle"] = i18n.t_or("booking.error.past_detail", "Ese horario ya pasó.", lang)
        out["accion"] = {
            "texto": i18n.t_or("booking.error.horizon_action", "Elegir otro horario", lang),
            "url": "/service/" + sid + "/book?slots=1"}
    return out


def check_slot(service_id, day, hour, now=None, doctor_id=None, offer_next=True, cap=True):
    from app.modules.turnos import booking_limits, booking_requests, schedule_policy
    from app.patient_web import catalog
    service = dict(booking_limits._service_doc(service_id) or {}, id=service_id)
    # The desk records what already happened; the patient asks for what is still to come.
    if not _STAFF.get() and elapsed(day, hour, now):
        return past_rejection(service, offer_next, now)
    if not doctor_id:
        doctor_id = booking_requests._resolve_slot_doctor(service_id, day, hour, now=now)
    doctor = None if schedule_policy.has_schedule(service) else catalog.doctor_doc(doctor_id)
    if not allows(day, service, doctor, now, cap=False):
        return rejection(service, day, doctor, now, offer_next)
    from app.modules.turnos import daily_cap
    if not cap or not daily_cap.full(day, service, doctor):
        return None
    return daily_cap.rejection(service, now, offer_next)
