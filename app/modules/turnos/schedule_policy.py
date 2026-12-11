"""Exclusive catalog schedule ownership; no new persisted mode flag."""
import json
from copy import deepcopy
from datetime import date, timedelta

from app.core import text_fold

# In the themed clusters (cardiologia, salud-mental…) sharing a cluster IS
# sharing a specialty; in the catch-all buckets different specialties coexist
# (in `otras` a pulmonologist does NOT see dermatology patients; in
# `diagnostico` each doctor covers a different study), so there the doctor's
# specialty must additionally match the service name. This is the rule the
# automatic doctor assignment already used; ownership has to use the SAME one,
# otherwise a service in `otras` claims (and, on a confirmed save, wipes the
# schedules of) every doctor of the hospital in that bucket.
CATCHALL_CLUSTERS = frozenset({"otras", "diagnostico", "grupos"})


def norm_specialty(text):
    return text_fold.strip_nonspacing(str(text or "").lower()).strip()


def specialty_matches_service(especialidad, nombre_servicio):
    a, b = norm_specialty(especialidad), norm_specialty(nombre_servicio)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    # common root ("ecografia"/"ecografista"): 6+ characters of shared prefix
    shared = 0
    for x, y in zip(a, b):
        if x != y:
            break
        shared += 1
    return shared >= 6


def has_schedule(doc):
    agenda = (doc or {}).get("agenda") or {}
    if agenda.get("dias"):
        return True
    # Hours that already ended (`vigente_hasta` in the past) are history, not a schedule.
    return bool(live(agenda.get("franjas")))


# ---------------------------------------------------------------- hours with a start date
# A band may say WHEN it holds: `vigente_desde` / `vigente_hasta` ("YYYY-MM-DD", both inclusive).
# A band without them holds always — every schedule stored before 2026-11-27 reads as before.
# «From 1 Dec: Tuesdays 8–12» is the stored bands ending 30 Nov plus the new ones starting 1 Dec, in
# the same list; nothing else is stored. Every reader that asks «which hours on day D» goes through
# `bands_for_day`; every reader that shows «the weekly schedule» goes through `current`.
VALID_FROM, VALID_TO = "vigente_desde", "vigente_hasta"
_HISTORY_DAYS = 120  # an ended band is kept this long: it is what names the turnos it left outside


def _today():
    from app.core import clock
    return clock.today().isoformat()


def _shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def slot_starts(start, end, step):
    """Start minutes of the slots a window offers: ONE rule for every place
    that cuts a window, a slot lies entirely inside it (start + step <= end).
    A range that is not a multiple of the step drops its short tail (8:00-9:25
    every 10 min ends with 9:10, never a 9:20 that runs past 9:25).
    `len(slot_starts(...))` is the count the grids and the counters share."""
    if step <= 0 or end - start < step:
        return range(0)
    return range(start, end - step + 1, step)


def slot_fits(start, end, step, minute):
    """Whether `minute` is one of the window's slot starts (check_slot)."""
    return start <= minute <= end - step and (minute - start) % step == 0


def band_on(band, day):
    """Whether `band` holds on `day` (a date or "YYYY-MM-DD")."""
    day = day.isoformat() if isinstance(day, date) else str(day)[:10]
    start, end = str(band.get(VALID_FROM) or ""), str(band.get(VALID_TO) or "")
    return (not start or start <= day) and (not end or day <= end)


def bands_for_day(bands, day):
    """The bands that open on the calendar day `day` (a date): its weekday AND their dates."""
    weekday = day.isoweekday() % 7
    return [b for b in bands or [] if isinstance(b, dict) and weekday in (b.get("dias") or [])
            and band_on(b, day)]


def plain(band):
    return {k: v for k, v in band.items() if k not in (VALID_FROM, VALID_TO)}


def current(bands, day=None):
    """The weekly schedule as it holds on `day` (today): the bands without their dates."""
    day = day or _today()
    return [plain(b) for b in bands or [] if isinstance(b, dict) and band_on(b, day)]


def _void(band):
    """A band that never holds: its end is before its start. What is left of hours that were
    scheduled for a later day and then cancelled or replaced before they began — kept only so
    `left_outside` can name the turnos already booked into them."""
    return bool(band.get(VALID_FROM) and band.get(VALID_TO) and str(band[VALID_TO]) < str(band[VALID_FROM]))


def live(bands, day=None):
    """The bands that hold today or will: everything but history."""
    day = day or _today()
    return [b for b in bands or [] if isinstance(b, dict) and not _void(b)
            and not (b.get(VALID_TO) and str(b[VALID_TO]) < day)]


def _forward(bands, day=None):
    """`live` with a start that has already arrived dropped: what two saves are compared by. Hours
    that began on the 1st and the same hours with no date are the same schedule from today on."""
    day = day or _today()
    return [{k: v for k, v in b.items() if k != VALID_FROM} if str(b.get(VALID_FROM) or "9") <= day else b
            for b in live(bands, day)]


def _cuts(bands, after):
    """The days after `after` on which the stored schedule changes, in order."""
    days = set()
    for b in bands or []:
        if not isinstance(b, dict) or _void(b):
            continue
        if b.get(VALID_FROM):
            days.add(str(b[VALID_FROM]))
        if b.get(VALID_TO):
            days.add(_shift(str(b[VALID_TO]), 1))
    return sorted(d for d in days if d > after)


def _same(band):
    return json.dumps(sorted(_entries(plain(band))), ensure_ascii=False)


def _coalesce(bands):
    """Bands that say the same hours over touching or overlapping dates become one."""
    out = []
    for band in bands:
        if _void(band):
            if band not in out:
                out.append(dict(band))
            continue
        key, start, end = _same(band), str(band.get(VALID_FROM) or ""), str(band.get(VALID_TO) or "")
        for kept in out:
            k_start, k_end = str(kept.get(VALID_FROM) or ""), str(kept.get(VALID_TO) or "")
            if _void(kept) or _same(kept) != key:
                continue
            # [k_start, k_end] and [start, end] touch: neither starts after the day that follows the other's end.
            if (k_end and start and start > _shift(k_end, 1)) or (end and k_start and k_start > _shift(end, 1)):
                continue
            new_start = "" if not (k_start and start) else min(k_start, start)
            new_end = "" if not (k_end and end) else max(k_end, end)
            kept.pop(VALID_FROM, None)
            kept.pop(VALID_TO, None)
            if new_start:
                kept[VALID_FROM] = new_start
            if new_end:
                kept[VALID_TO] = new_end
            break
        else:
            out.append(dict(band))
    return out


def merge_bands(stored, new, since=None, today=None):
    """The band list to store when the desk says «these are the hours from `since`».

    `new` is the weekly schedule as the editor shows it (only what holds today is read from it, so a
    stored list sent back whole changes nothing). Until `since` the stored hours stay; from `since`
    `new` holds, up to the next change already scheduled after it, which stays as it was. A `since`
    of today or earlier is today. The hours that end are kept (with their end date) — they are what
    tells which turnos were left outside. Saving the same hours stores the same list."""
    today = today or _today()
    since = max(str(since or today)[:10], today)
    drop_before = _shift(today, -_HISTORY_DAYS)
    kept = [b for b in stored or [] if isinstance(b, dict)
            and not (b.get(VALID_TO) and str(b[VALID_TO]) < drop_before)]
    return _merge_from(kept, current(new, today), since, today)


def scheduled_changes(bands, today=None):
    """`[{"desde": day, "franjas": [...]}]`: each future day the stored schedule changes on, with the
    weekly schedule that starts that day (empty = no hours from then)."""
    today = today or _today()
    return [{"desde": day, "franjas": current(bands, day)} for day in _cuts(bands, today)]


def cancel_change(stored, day, today=None):
    """The band list without the change scheduled for `day`: the hours of the day before go on."""
    today = today or _today()
    day = str(day)[:10]
    if day <= today or day not in _cuts(stored, today):
        return [dict(b) for b in stored or [] if isinstance(b, dict)]
    before = _shift(day, -1)
    kept = [b for b in stored or [] if isinstance(b, dict) and band_on(b, before)]
    # `merge_bands` reads «what holds today» from its second argument: hand it the hours of the day
    # before, undated, and they replace the change from `day` to the next one.
    return _merge_from(stored, [plain(b) for b in kept], day, today)


def _merge_from(stored, plain_new, since, today):
    stored = [dict(b) for b in stored or [] if isinstance(b, dict)]
    until = next(iter(_cuts(stored, since)), None)
    out = []
    staying = {_same(band) for band in plain_new}
    for band in stored:
        start, end = str(band.get(VALID_FROM) or ""), str(band.get(VALID_TO) or "")
        if _void(band) or (end and end < since) or (start and start > since):
            out.append(band)
            continue
        if start < since:
            out.append(dict(band, **{VALID_TO: _shift(since, -1)}))
        elif since > today and _same(band) not in staying:
            # Hours scheduled for `since` that never began and are now replaced: patients may
            # already hold turnos in them, so what they were stays as a void band (`_void`).
            out.append(dict(band, **{VALID_TO: _shift(since, -1)}))
        if until and (not end or end >= until):
            out.append(dict(band, **{VALID_FROM: until}))
    for band in plain_new:
        fresh = dict(band)
        if since > today:
            fresh[VALID_FROM] = since
        if until:
            fresh[VALID_TO] = _shift(until, -1)
        out.append(fresh)
    return _coalesce(out)


def left_outside(bands, day, hour):
    """Whether the minute `day` `hour` sat in hours that have since ended: a band of that weekday that
    covers `hour` and whose last day is before `day`. What makes a turno «outside the new hours»
    rather than one that was never inside any."""
    weekday = day.isoweekday() % 7
    iso = day.isoformat()
    return any(isinstance(b, dict) and b.get(VALID_TO) and str(b[VALID_TO]) < iso
               and weekday in (b.get("dias") or [])
               and str(b.get("desde") or "") <= hour < str(b.get("hasta") or "")
               for b in bands or [])


def _bands_of(agenda):
    agenda = agenda if isinstance(agenda, dict) else {}
    # The legacy flat shape is one band: its hours, without the closures and policies next to them.
    flat = {k: v for k, v in agenda.items() if k not in _NOT_SCHEDULE}
    return agenda.get("franjas") or ([flat] if agenda.get("dias") else [])


def _stored_centers(stored):
    """`{slug: bands}` of a stored doctor, the legacy flat shape included."""
    stored = stored or {}
    found = {c.get("centro"): c.get("franjas") or [] for c in stored.get("centros") or [] if isinstance(c, dict)}
    if not found and stored.get("centro"):
        found = {stored["centro"]: _bands_of(stored.get("agenda"))}
    return found


def apply_dates(tipo, doc, stored, since=None, cancel=None, cancel_center=None):
    """Turn the validated `doc` the editor sent into the document to store: its hours hold from
    `since` (today when absent) and the stored ones stay until then (`merge_bands`). With `cancel`
    (a day) the hours sent are ignored and the change scheduled for that day is dropped instead
    (`cancel_change`; of one center of a doctor with `cancel_center`). Mutates and returns `doc`.

    A service saved WITHOUT a schedule is left alone: «horario único» switched off takes the hours
    away at once, as before."""
    def merged(stored_bands, new_bands, center=None):
        if cancel:
            if cancel_center and center != cancel_center:
                return [dict(b) for b in stored_bands or [] if isinstance(b, dict)]
            return cancel_change(stored_bands, cancel)
        return merge_bands(stored_bands, new_bands, since)

    def dated(bands):
        # No date anywhere = nothing to remember: the document stays exactly as the editor sent it.
        return any(b.get(VALID_FROM) or b.get(VALID_TO) for b in bands)

    if tipo == "servicios":
        agenda = doc.get("agenda")
        if not isinstance(agenda, dict):
            return doc
        before = _bands_of((stored or {}).get("agenda"))
        if not current(before):
            # A service with no hours today takes its single schedule at once: «horario único» is
            # on or off, never «on from a later day» (the form could not show that state).
            since = None
        bands = merged(before, _bands_of(agenda))
        if dated(bands) or cancel:
            keep =agenda if "franjas" in agenda else {k: agenda[k] for k in _NOT_SCHEDULE if k in agenda}
            doc["agenda"] = dict(keep, franjas=bands)
        return doc
    if tipo != "medicos" or not doc.get("centros"):
        return doc
    before = _stored_centers(stored)

    def untouched(center):
        # The hours sent are the hours that center has today: the desk did not edit them.
        return (sorted(_same(b) for b in current(center.get("franjas") or []))
                == sorted(_same(b) for b in current(before.get(center.get("centro")))))

    # One start day travels for the whole doctor, and the desk edits one center at a time: a center
    # sent back as it is today keeps what it has scheduled, instead of having today's hours start
    # again on that day over its own change. When no center was edited the day is the whole point
    # («back to these hours from the 15th»), so every center takes it, as before.
    future = bool(since) and not cancel and str(since)[:10] > _today()
    spare = future and not all(untouched(c) for c in doc["centros"])
    changed = False
    for center in doc["centros"]:
        if spare and center.get("centro") in before and untouched(center):
            bands = [dict(b) for b in before[center["centro"]] if isinstance(b, dict)]
        else:
            bands = merged(before.get(center.get("centro")), center.get("franjas") or [], center.get("centro"))
        if dated(bands) or cancel:
            center["franjas"] = bands
            changed = True
    if changed:
        # The flat `centro`/`agenda` mirror the first center (catalog._validate_doctor).
        first = doc["centros"][0]
        if first.get("franjas") or first.get("excepciones"):
            doc["agenda"] = {"franjas": first["franjas"], "excepciones": first.get("excepciones") or []}
        else:
            doc.pop("agenda", None)
    return doc


CHANGES = "_cambios_horario"


def panel_view(doc):
    """`doc` as the panel edits it: every band list is the weekly schedule of TODAY (no dates), and
    what is scheduled to change travels apart, as `_cambios_horario` (`scheduled_changes`) next to
    the list it changes — on the document for its own `agenda`, on each of a doctor's `centros`."""
    out = dict(doc or {})
    agenda = out.get("agenda")
    if isinstance(agenda, dict) and agenda.get("franjas"):
        out["agenda"] = dict(agenda, franjas=current(agenda["franjas"]))
        changes = scheduled_changes(agenda["franjas"])
        if changes and not out.get("centros"):
            out[CHANGES] = changes
    if out.get("centros"):
        centers = []
        for center in out["centros"]:
            if isinstance(center, dict):
                changes = scheduled_changes(center.get("franjas"))
                center = dict(center, franjas=current(center.get("franjas")))
                if changes:
                    center[CHANGES] = changes
            centers.append(center)
        out["centros"] = centers
    return out


def without_history(doc):
    """`doc`'s schedule fields without the hours that already ended: what two saves are compared by
    (history aging out of the list is not a schedule change)."""
    doc = doc or {}
    agenda = doc.get("agenda")
    if isinstance(agenda, dict) and "franjas" in agenda:
        agenda = dict(agenda, franjas=_forward(agenda.get("franjas")))
    centers = [dict({k: v for k, v in c.items() if k != "dias_anticipacion"}, franjas=_forward(c.get("franjas")))
               for c in doc.get("centros") or [] if isinstance(c, dict)]
    return agenda, centers


# ---------------------------------------------------------------- same schedule?
# The editors re-send a stored schedule with their own defaults filled in
# (`cupos: {web: 1, reservado: 0, sobreturnos: 0}`), a single window as
# `franjas`, lists in another order. None of that is a schedule change, and a
# save that does not change the schedule must never ask about — or touch — the
# doctors it supersedes. Compare MEANING, with the defaults the booking engine
# itself applies (`desde` 09:00, `hasta` 12:00, `cada_min` 20, `cupos.web` 1).

_NOT_SCHEDULE = ("excepciones", "dias_anticipacion", "apertura_turnos")
# What an absent quota means to the engine. The editor writes `overbooking_percent: 0`
# back for a window that never had it (seen live on prod, 2026-10-14).
_DEFAULT_QUOTAS = {"web": 1, "reservado": 0, "sobreturnos": 0, "overbooking_percent": 0}


def _blank(value):
    return value is None or value == "" or value == [] or value == {}


def _clean(value):
    """Absent, null, "" , [] and {} are the same thing."""
    if isinstance(value, dict):
        cleaned = {k: _clean(v) for k, v in value.items()}
        return {k: v for k, v in cleaned.items() if not _blank(v)}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _entries(band):
    """One canonical entry per DAY of the window: two windows with the same
    hours (Tue, Thu) and one window with both days are the same schedule."""
    quotas = dict(_DEFAULT_QUOTAS)
    for key, value in _clean(band.get("cupos") or {}).items():
        quotas[key] = _int(value, value) if key in _DEFAULT_QUOTAS else value
    rest = _clean({k: v for k, v in band.items() if k not in _NOT_SCHEDULE and k not in ("dias", "cupos")})
    base = dict(rest, desde=rest.get("desde") or "09:00", hasta=rest.get("hasta") or "12:00",
                cada_min=_int(rest.get("cada_min"), 20) or 20, cupos=quotas)
    days = sorted({d for d in (_int(x, None) for x in band.get("dias") or []) if d is not None}) or [None]
    return [json.dumps(dict(base, dia=day), sort_keys=True, ensure_ascii=False, default=str) for day in days]


def canonical_agenda(agenda):
    agenda = agenda if isinstance(agenda, dict) else {}
    # Ended hours are history: dropping them (or keeping them) is not a schedule change.
    bands = _forward(agenda.get("franjas")) or ([agenda] if agenda.get("dias") else [])
    exceptions = agenda.get("excepciones") or []
    return {
        "franjas": sorted({entry for b in bands if isinstance(b, dict) for entry in _entries(b)}),
        "excepciones": sorted(json.dumps(_clean(e), sort_keys=True, ensure_ascii=False, default=str)
                              for e in exceptions if isinstance(e, dict)),
    }


def agenda_unchanged(new, stored):
    """True when `new` describes the same weekly schedule and closures as `stored`."""
    return canonical_agenda(new) == canonical_agenda(stored)


def _centers(doctor):
    centers = {c.get("centro") for c in doctor.get("centros") or []}
    centers.add(doctor.get("centro"))
    return centers


def _tagged(doctor, service):
    """A window of the doctor's own schedule names this service (a stated fact)."""
    agenda = doctor.get("agenda") or {}
    # Hours that ended state nothing any more; hours that start later already do.
    bands = live(agenda.get("franjas")) or ([agenda] if agenda.get("dias") else [])
    if doctor.get("centro") == service.get("centro") and any(f.get("servicio") == service.get("id") for f in bands):
        return True
    return any(c.get("centro") == service.get("centro")
               and any(f.get("servicio") == service.get("id") for f in live(c.get("franjas")))
               for c in doctor.get("centros") or [])


def _specialties(doctor):
    """The doctor's specialty names: the first, then the optional second one
    (`especialidad_2`, hospital TASK-35)."""
    return [e for e in (doctor.get("especialidad"), doctor.get("especialidad_2")) if e]


def _cluster_member(doctor, service):
    cluster = service.get("cluster")
    if not (cluster and service.get("centro") in _centers(doctor)):
        return False
    # Each of the doctor's specialties brings its own cluster; in a catch-all
    # cluster the SPECIALTY of that very cluster has to match the service name.
    for cl, esp in ((doctor.get("cluster"), doctor.get("especialidad")),
                    (doctor.get("cluster_2"), doctor.get("especialidad_2"))):
        if cl != cluster:
            continue
        if cluster not in CATCHALL_CLUSTERS or specialty_matches_service(esp, service.get("nombre")):
            return True
    return False


def _stated_elsewhere(doctor, service):
    """Every window the doctor keeps at the service's center names ANOTHER
    service: the doctor has said what they do there, and it is not this.
    Only `franjas` count: a single flat window (`agenda.dias`) is offered to
    every service whatever it says (site_availability._service_schedule), so
    reading its tag here would take minutes away."""
    where = service.get("centro")
    bands = [f for c in doctor.get("centros") or [] if c.get("centro") == where for f in live(c.get("franjas"))]
    if not bands and doctor.get("centro") == where:
        bands = live((doctor.get("agenda") or {}).get("franjas"))
    return bool(bands) and all(f.get("servicio") and f.get("servicio") != service.get("id") for f in bands)


_PEERS_MEMO = {"state": None, "peers": None, "kept": {}}


def _catalog_peers():
    """The live doctors, memoized on the catalog overlay snapshot (the same
    invalidation site_catalog._services uses) — `belongs` runs per doctor and
    per service, the merge must not. The same list the desk's assignable pool
    reads (booking_queue._doctor_pool_by_service), whose 409 is the
    guarantee an emptied pool would break."""
    from app.patient_web import catalog
    # The day is part of the key: who stays in a pool reads hours that start and end on dates.
    state = tuple(catalog.overlay_state("medicos")) + (_today(),)
    memo = _PEERS_MEMO["state"]
    if memo is None or memo[0] != state[0] or memo[1] is not state[1] or memo[2:] != state[2:]:
        _PEERS_MEMO.update(peers=catalog.doctors() or [], state=state, kept={})
    return _PEERS_MEMO["peers"], _PEERS_MEMO["kept"]


def person(doctor):
    """A catalog row that is a PERSON: not a demo row and not a role-row
    («Enfermería», «Técnico/a»: flagged `rol`, they feed hours but are nobody's
    doctor). What the directory-style lists and the automatic suggestion take."""
    return isinstance(doctor, dict) and not doctor.get("rol") and not doctor.get("demo")


def assignable(doctor):
    """A person the desk can name as a service's doctor: `person` with an id
    that is not a disabled row. The cut before `belongs` for the desk's pool
    (the combo «Médico», «Derivar a»)."""
    return person(doctor) and bool(doctor.get("id")) and not doctor.get("_borrado")


def offering(doctor):
    """A catalog row whose windows may feed what the patient is OFFERED: every
    row but the demo ones. Role-rows stay — their time windows still feed the
    offers and the desk's grid (site_catalog._professionals) — which is why
    this cut is wider than `person`; both are on purpose."""
    return not doctor.get("demo")


def pool(service, doctors, keep=assignable):
    """The service's doctors out of `doctors` (catalog rows), in their order:
    `belongs` over the rows `keep` lets through — `assignable` (the desk's
    pool, the default), `person` (the automatic suggestion, which never
    needed an id) or `offering` (what the patient is offered, the desk's grid).
    One owner for «who are this service's doctors»; call sites no longer
    re-write the cut before `belongs`."""
    return [m for m in doctors if keep(m) and belongs(m, service)]


def _someone_stays(service, peers):
    # the same cut as the desk's assignable pool (`pool`)
    return any(assignable(m)
               and (_tagged(m, service) or (_cluster_member(m, service) and not _stated_elsewhere(m, service)))
               for m in peers)


def _keeps_someone(service, peers):
    """Some person stays in the pool once the stated-elsewhere doctors leave."""
    if peers is not None:
        return _someone_stays(service, peers)
    try:
        peers, kept = _catalog_peers()
    except Exception:  # noqa: BLE001 — no catalog: keep the broad pool
        return False
    key = tuple(str(service.get(k) or "") for k in ("id", "centro", "cluster", "nombre"))
    if key not in kept:
        kept[key] = _someone_stays(service, peers)
    return kept[key]


def belongs(doctor, service, peers=None):
    """The service's pool of doctors for OFFERS and automatic assignment:
    tagged, or sharing its cluster at its center (in the catch-all clusters the
    specialty must match too). Broad on purpose — a pool, not a claim.

    A cluster mate whose windows at that center all name OTHER services
    leaves the pool, but only while someone else stays in it (the reference-deployment counterpart
    2026-10-23: Berisso does only Ergometría and was named under Cardiología;
    an emptied pool would leave the desk unable to assign anyone, so those
    services keep the broad pool until the hospital says who sees them).
    Only for a service WITHOUT hours of its own: there the doctor's minutes
    come from their own windows, so one tagged elsewhere offers nothing here
    and leaving changes no offer, calendar or capacity. A service that runs
    its own schedule keeps its whole pool (its takeover leaves its doctors
    exactly the windows tagged for other services — decisions 2026-10-14).
    `peers` is the doctor list to judge that by; None reads the catalog."""
    if _tagged(doctor, service):
        return True
    if not _cluster_member(doctor, service):
        return False
    if (not has_schedule(service) and _stated_elsewhere(doctor, service)
            and _keeps_someone(service, peers)):
        return False
    return True


def serves(doctor, service):
    """The strict relation «this doctor IS this service»: a window tagged with
    it, or the doctor's specialty is the service's name at one of the doctor's
    centers. It decides what is DESTRUCTIVE — who the «reiniciará los horarios»
    dialog lists and whose own windows a confirmed service save removes.
    Colleagues of a neighbouring specialty in the same cluster (psychomotricity /
    psychopedagogy, diabetology / nutrition) share the pool with the service
    but are not its doctors, and their own windows are never wiped."""
    if _tagged(doctor, service):
        return True
    return bool(service.get("centro") in _centers(doctor)
                and any(specialty_matches_service(esp, service.get("nombre")) for esp in _specialties(doctor)))


def managed_services(doctor, services):
    """Services whose schedule applies to this doctor at runtime (calendar,
    capacity, read-only form): the POOL relation, the same one the booking
    engine uses — locking and offering must agree."""
    return [s for s in services if not s.get("_borrado") and has_schedule(s) and belongs(doctor, s)]


def doctor_has_schedule(doctor):
    return has_schedule(doctor) or any(live(c.get("franjas")) for c in doctor.get("centros") or [])


def reset_doctor(doctor, service=None):
    """The doctor's catalog document with the schedule the service takes over
    removed. With a `service`, only what that service covers goes: the windows
    of ITS center that are untagged or tagged with it (a window tagged with
    another service of the same center, and every other center, stay). Without
    one — the legacy call — the whole schedule goes."""
    doc = deepcopy({k: v for k, v in doctor.items() if not k.startswith("_")})
    if not service:
        doc.pop("agenda", None)
        for center in doc.get("centros") or []:
            center["franjas"] = []
            center["excepciones"] = []
        return doc
    where, sid = service.get("centro"), service.get("id")

    def foreign(band):
        return str((band or {}).get("servicio") or "") not in ("", str(sid))

    flat = doc.get("agenda") or {}
    if doc.get("centro") == where and flat:
        bands = flat.get("franjas") or ([flat] if flat.get("dias") else [])
        kept_flat = [b for b in bands if foreign(b)]
        days_off = [e for e in flat.get("excepciones") or [] if isinstance(e, dict) and e.get("tipo") in CLOSURES]
        if kept_flat:
            doc["agenda"] = {"franjas": kept_flat, "excepciones": flat.get("excepciones") or []}
        elif days_off:
            # The flat shape keeps the doctor's days off too (no hours: `has_schedule` stays False).
            doc["agenda"] = {"excepciones": days_off}
        else:
            doc.pop("agenda", None)
    for center in doc.get("centros") or []:
        if center.get("centro") != where:
            continue
        kept = [f for f in center.get("franjas") or [] if foreign(f)]
        center["franjas"] = kept
        if not kept:
            # The doctor's own days off stay: they now close the doctor inside the service's hours.
            center["excepciones"] = [e for e in center.get("excepciones") or []
                                     if isinstance(e, dict) and e.get("tipo") in CLOSURES]
    return doc


def reset_changes(doctor, service):
    """Whether resetting for `service` would actually remove something."""
    clean = {k: v for k, v in doctor.items() if not k.startswith("_")}
    return reset_doctor(doctor, service) != clean


def doctor_own_agendas(doctor, service):
    """The doctor's OWN windows at the service's center, ignoring schedule
    ownership and service closures: the doctor half of `doctor_agendas`. Needed
    on its own where a service-owned schedule and the doctor's historic bands
    coexist (the staff-only extra capacity at approval)."""
    agendas = [{"franjas": c.get("franjas") or [], "excepciones": c.get("excepciones") or []}
               for c in doctor.get("centros") or [] if c.get("centro") == service.get("centro")]
    if not agendas and doctor.get("centro") == service.get("centro") and doctor.get("agenda"):
        agendas = [doctor["agenda"]]
    return agendas


def has_hours(agenda):
    """Whether an agenda (`{"franjas": …}` or the legacy flat shape) has hours today or later: ended
    bands are history and never make «the doctor has hours of their own» true."""
    agenda = agenda if isinstance(agenda, dict) else {}
    return bool(live(agenda.get("franjas")) or agenda.get("dias"))


CLOSURES = ("cerrado", "bloqueado")


def doctor_closures(doctor, service):
    """The doctor's OWN closures (whole days and blocked hours, never an extra window) at the
    service's center: the days this one doctor does not see patients, whoever sets the hours."""
    where = (service or {}).get("centro")
    found = [e for c in (doctor or {}).get("centros") or [] if c.get("centro") == where
             for e in c.get("excepciones") or []]
    if not found and (doctor or {}).get("centro") == where:
        found = list(((doctor or {}).get("agenda") or {}).get("excepciones") or [])
    return [e for e in found if isinstance(e, dict) and e.get("tipo") in CLOSURES]


def closed_at(closures, day, hour):
    """Whether `closures` (as `doctor_closures` returns them) cover the minute `day` `hour`."""
    for e in closures or []:
        if not (e.get("fecha") == day or (e.get("desde_fecha") and e.get("hasta_fecha")
                                          and e["desde_fecha"] <= day <= e["hasta_fecha"])):
            continue
        if e.get("tipo") == "cerrado" or (e.get("desde") or "") <= hour < (e.get("hasta") or ""):
            return True
    return False


def nobody_at(service, doctors):
    """`closed(day, hour)` for a service that sets its own hours: True when EVERY doctor of its pool
    is off at that minute, so nobody could take the turno. None when the question never arises (no
    hours of its own, no doctors, or one of them has no closure at all)."""
    if not has_schedule(service):
        return None
    # Who could take the turno: persons of the pool, a disabled row never keeps a minute open.
    each = [doctor_closures(m, service) for m in pool(service, doctors or [],
                                                       keep=lambda m: person(m) and not m.get("_borrado"))]
    if not each or not all(each):
        return None
    return lambda day, hour: all(closed_at(own, day, hour) for own in each)


def with_closures(doctor, by_center):
    """The doctor's `centros` with the closures of each center in `by_center` (`{slug: [closure]}`)
    replaced, everything else kept: the one write a service-managed doctor's record accepts on its
    schedule. A center the doctor has no entry for gets one without hours."""
    centers = deepcopy(doctor.get("centros") or [])
    if not centers and doctor.get("centro"):
        flat = doctor.get("agenda") or {}
        centers = [{"centro": doctor["centro"],
                    "franjas": flat.get("franjas") or ([flat] if flat.get("dias") else []),
                    "excepciones": list(flat.get("excepciones") or [])}]
    for slug, closures in (by_center or {}).items():
        entry = next((c for c in centers if c.get("centro") == slug), None)
        if entry is None:
            entry = {"centro": slug, "franjas": [], "excepciones": []}
            centers.append(entry)
        entry["excepciones"] = ([e for e in entry.get("excepciones") or []
                                 if not (isinstance(e, dict) and e.get("tipo") in CLOSURES)]
                                + [e for e in closures or [] if isinstance(e, dict) and e.get("tipo") in CLOSURES])
    return centers


def doctor_agendas(doctor, service):
    """Exactly one owner, including historic conflicting catalog documents.

    A service without hours of its own can still be CLOSED from the panel
    (Ergometría del Hospital, 15/10–14/11: «ya dieron esos turnos», la contraparte técnica
    2026-10-23); its closures apply on top of every doctor agenda feeding it."""
    if has_schedule(service):
        if not belongs(doctor, service):
            return []
        # One doctor of the pool can be off (ill, on leave) while the service keeps its hours: the
        # doctor's own closures at the service's center go on top of the service's agenda.
        own = doctor_closures(doctor, service)
        if not own:
            return [service["agenda"]]
        return [dict(service["agenda"], excepciones=list(service["agenda"].get("excepciones") or []) + own)]
    agendas = doctor_own_agendas(doctor, service)
    closed = ((service.get("agenda") or {}).get("excepciones")) or []
    if closed:
        agendas = [dict(a, excepciones=list(a.get("excepciones") or []) + list(closed)) for a in agendas]
    return agendas
