"""daily_cap.py — «Turnos por día»: how many appointments one day may hold.

The head of imaging, 2026-12-01: mammography at 5 appointments a day without
reshaping the hours. The hours stay as they are; the day closes to the web once
it holds N.

Same shape as booking_limits (a NUMBER, resolved most-specific-first):

    doctor override → service override → site default (none)

The default is NO cap: an empty field means «sin tope», and the whole rule is
invisible until someone writes a number.

WHAT COUNTS. Pending (with a time) and approved appointments of that day — the
ones holding a place, as in booking_limits. The scope follows where the number
came from: a doctor's own cap counts THAT doctor's appointments (every service
he attends that day); a service's (or the site's) counts the service's, whoever
attends them.

WHO IT BINDS. The patient's surfaces: the public grid, the first-free-slot
bands, the chat and the hold / submit checks all read the day as closed. The
desk (inside `booking_horizon.staff()`: «Crear turno», Solicitudes) still books
over it, like a sobreturno, and its day list says `tope` so the screen can say
«tope alcanzado». A band must never promise a slot the wizard cannot offer, so
the band, the grid and the submit all ask `full()`.

Best effort, like the limits: a database that cannot be read never closes a day.
"""
import time

from app.core import config

MAX_CAP = 500
_TTL = 3.0   # seconds — the same order as slot_holds' taken() cache
_CACHE = {"ts": 0.0, "counts": {}}


def _clamp(value):
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return min(n, MAX_CAP) if n >= 1 else None


def site_default():
    """The whole-site cap, or None (no cap) unless the hospital set one."""
    return _clamp(config.get("MAX_APPOINTMENTS_PER_DAY", ""))


def own_cap(doc):
    """The number a doctor or service sets for itself, or None when it inherits."""
    if not isinstance(doc, dict):
        return None
    return _clamp(doc.get("turnos_por_dia"))


def cap_for(service=None, doctor=None):
    """(cap, scope): the effective cap and what it counts — "doctor" when the
    doctor's own number won, "service" otherwise; (None, None) without a cap."""
    n = own_cap(doctor)
    if n is not None and isinstance(doctor, dict) and doctor.get("id"):
        return n, "doctor"
    n = own_cap(service)
    if n is not None:
        return n, "service"
    n = site_default()
    return (n, "service") if n is not None else (None, None)


def counts():
    """{(servicio_id, medico_id, dia): n}, cached a few seconds. {} when the database cannot be read."""
    now = time.time()
    if now - _CACHE["ts"] < _TTL:
        return _CACHE["counts"]
    try:
        from app.core import db_slots
        out = db_slots.day_counts()
    except Exception:  # noqa: BLE001 — see module docstring
        _CACHE["ts"], _CACHE["counts"] = now, {}   # a short negative cache: no query storm while it is down
        return {}
    _CACHE["ts"], _CACHE["counts"] = now, out
    return out


def invalidate():
    _CACHE["ts"], _CACHE["counts"] = 0.0, {}


def used(day, service=None, doctor=None):
    """How many appointments the cap's scope already holds on `day` (AAAA-MM-DD)."""
    cap, scope = cap_for(service, doctor)
    if cap is None:
        return 0
    day = str(day)
    sid = str((service or {}).get("id") or "")
    did = str((doctor or {}).get("id") or "")
    return sum(n for (s, d, dia), n in counts().items()
               if dia == day and ((d is not None and str(d) == did) if scope == "doctor" else str(s) == sid))


def full(day, service=None, doctor=None):
    """True when `day` already holds its cap for the patient. False for the desk."""
    from app.modules.turnos import booking_horizon
    if booking_horizon.is_staff():
        return False
    cap, _scope = cap_for(service, doctor)
    return cap is not None and used(day, service, doctor) >= cap


def reached(day, service=None, doctor=None):
    """The same question for the desk's own screens: the cap is met (the desk may still book)."""
    cap, _scope = cap_for(service, doctor)
    return cap is not None and used(day, service, doctor) >= cap


def rejection(service, now=None, offer_next=True):
    """The answer to a day that holds its cap: the next free slot of the same
    service with its link (the remedy), or the service's grid."""
    from app.core import i18n
    from app.modules.turnos import booking_horizon, remedies
    sid = str((service or {}).get("id") or "")
    lang = i18n.active()
    out = {"error": "turno_dia_completo", "href": "/service/" + sid,
           "accion": {"texto": i18n.t_or("booking.error.horizon_action", "Elegir otro horario", lang),
                      "url": "/service/" + sid + "/book?slots=1"}}
    short = i18n.t_or("booking.error.daily_cap_detail", "Ese día ya no tiene turnos disponibles.", lang)
    nearest = remedies.slots_for(service, 1, lang) if offer_next else None
    if not nearest:
        out["detalle"] = short
        return out
    slot = nearest[0]
    when = remedies.when_in_phrase(slot["dia"], slot["hora"], lang, booking_horizon._local_now(now).date())
    booking_horizon._offer_next(out, short, slot, when)
    out["detalle"] = short + " " + i18n.t_or("booking.error.horizon_next", "El próximo libre: {when}.", lang, when=when)
    out["accion"] = {"texto": i18n.t_or("booking.error.past_action_next", "Elegir ese horario", lang),
                     "url": remedies.appointment_link("", sid, slot["dia"], slot["hora"])}
    return out
