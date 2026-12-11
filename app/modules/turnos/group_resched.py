"""group_resched.py — the desk moves, in one step, the turnos that sit inside a closed agenda.

Hospital meeting 2026-11-25 («reprogramación en grupos»): when an agenda is closed (cierre total or
parcial, a block, a day off of the doctor) and approved turnos already sit on it, the desk gets a
PROPOSAL for every one of them, checks it and confirms once; each move then runs the very same code as
the single «Reprogramar» of the turno card (`booking_decisions._desk_reschedule_core`: audit event,
slot hold, HSI journal, approval email/WhatsApp with the new time and place, waitlist re-offer).

What is «affected» is decided by the agenda itself, not by a stored flag: an approved, future turno with
a named doctor, no attendance, not an overbooking, whose minute the doctor's schedule now answers with
`turno_medico_horario_cerrado` / `turno_medico_horario_bloqueado` (`booking_capacity`) — or, since
2026-11-27, `fuera_de_agenda` at a minute that sat inside hours which have since ENDED (the schedule was
changed from a date, `schedule_policy.merge_bands`; `causa: "horario"`). A turno that never was inside
any hours (`fuera_de_agenda` with no ended band over it, `sin_agenda`) is nobody's business here. The closing
wizard asks for the turnos of ONE doctor or ONE service (`medico_id` / `servicio_id`); the «Pendientes»
strip asks for all of them.

The proposal for each one, first match wins (product owner, 2026-11-26: «los distribuimos en las más
cercanas aunque todavía no estén abiertas»):
  1. the SAME doctor in the SAME service and center, on the free minute nearest the closed one (after
     it wins a tie with before it) inside the desk's window (`booking_horizon.staff`, dates not yet
     open to patients included) — usability 2026-11-26: «4 días antes con otro médico, y el suyo
     tenía lugar al día siguiente»,
  2. another doctor of the same service in the same center, nearest again (the same doctor wins a tie),
  3. the nearest free minute of the same service (same name) in ANOTHER center the desk may use,
  4. the same three, past the desk's window, up to twice the agenda's own booking window
     (`_reach_days`, at most `booking_horizon.MAX_DAYS`) (`lejos`),
  5. nothing: «sin lugar» — only when no agenda is defined at all.
A turno already pushed to HSI keeps its agenda in HSI (the journal carries only a time): its proposal is
the same doctor or nothing. Two patients are never proposed the same minute.

Each turno also carries `opciones` (the proposal and the next nearest alternatives: other days, other
doctors, another center) and `conflicto` (`sin_lugar`, `otro_centro`, or None), so the desk settles a
conflict in its row.

`apply` takes only what the desk confirmed, one action per turno: `mover` (the default; re-validated
against the live agenda), `cancelar` (the desk's own cancel, the patient is told) or `dejar` (the turno
stays at its minute as an overbooking; nobody is told, nothing changed for the patient). A turno that
already moved (a second click, a colleague) is reported `ya_movido` and nobody is notified twice; two
moves of one request never land on the same minute.
"""

import logging
import threading
from datetime import datetime, timedelta

from app.admin_panel import admin_appointments
from app.auth import admin_auth
from app.core import clock, format, i18n, tz
from app.core import db_booking as store
from app.modules.turnos import booking_capacity
from app.modules.turnos import booking_decisions
from app.modules.turnos import booking_horizon
from app.modules.turnos import booking_requests as bkr
from app.patient_web import catalog

_CLOSED = ("turno_medico_horario_cerrado", "turno_medico_horario_bloqueado")
_HORIZON_DAYS = 400
_OPTIONS = 5
_APPLY_LOCK = threading.Lock()


def _norm(text):
    return " ".join(str(text or "").lower().split())


def _staff_ok(identity):
    return identity.get("rol") in ("admin", "admisionista")


def _in_scope(row, medico_id, servicio_id):
    """Whether the turno belongs to the closure the wizard just saved (no scope: every closure)."""
    if servicio_id and str(row.get("servicio_id") or "") != str(servicio_id):
        return False
    if medico_id:
        if row.get("medico_asignado_id"):
            return str(row["medico_asignado_id"]) == str(medico_id)
        doctor = catalog.doctor_by_id(medico_id)
        return bool(doctor) and _norm(doctor.get("nombre")) == _norm(row.get("medico_asignado"))
    return True


def affected(identity, medico_id=None, servicio_id=None):
    """The rows of the approved, future turnos whose doctor's agenda is closed at their minute and that
    `identity` may see, ordered by time. Each is `(row, servicio)`."""
    ahora = clock.utcnow()
    out = []
    for row in store.list_approved_future(ahora, ahora + timedelta(days=_HORIZON_DAYS)):
        if row.get("sobreturno") or row.get("asistencia") or not row.get("medico_asignado"):
            continue
        if not _in_scope(row, medico_id, servicio_id):
            continue
        if not bkr.staff_can_see(identity, row):
            continue
        servicio = admin_appointments._service(row.get("servicio_id"))
        if not servicio or admin_appointments._external_calendar(servicio):
            continue
        _, motivo = booking_capacity._doctor_appointment_in_schedule(
            row["medico_asignado"], row["turno_dt"], admin_appointments._schedule_row(servicio),
            row.get("medico_asignado_id"))
        if motivo in _CLOSED:
            out.append((row, servicio))
        elif motivo == "turno_medico_fuera_de_agenda" and booking_capacity.left_by_schedule_change(
                row["medico_asignado"], row["turno_dt"], admin_appointments._schedule_row(servicio),
                row.get("medico_asignado_id")):
            # The hours were changed from a date and this turno was inside the old ones.
            out.append((dict(row, _causa="horario"), servicio))
    out.sort(key=lambda p: p[0]["turno_dt"])
    return out


def _free_minutes(identity, servicio, cache, lejos=False):
    """`[{dia, hora, medico}]` free in `servicio` for the desk, earliest first (cached per service).
    `lejos` reads the agenda past the desk's window, as far as it is defined (`MAX_DAYS`)."""
    sid = str(servicio["id"])
    key = (sid, bool(lejos))
    if key not in cache:
        try:
            if lejos:
                with booking_horizon.staff(days=booking_horizon.MAX_DAYS):
                    data = admin_appointments.slots_data(
                        identity, {"servicio_id": [sid], "calendario": ["1"]})
            else:
                data = admin_appointments.slots_data(
                    identity, {"servicio_id": [sid], "calendario": ["1"]})
        except Exception as exc:  # noqa: BLE001 — a service that cannot answer simply offers nothing
            logging.getLogger(__name__).warning(
                "group reschedule: no availability for %s (%s)", sid, type(exc).__name__)
            data = {}
        cache[key] = _within_reach(servicio, _by_doctor(servicio, data))
    return cache[key]


def _reach_days(servicio, nombre):
    """How far ahead a move may look for this doctor's minutes: TWICE the booking window of that agenda
    (doctor at the center → agenda/doctor → service → site, `days_for`), at most `MAX_DAYS` (product
    owner, 2026-11-28: 30 days open → the next 30 too; 90 → up to 180). The desk's own floor of
    `STAFF_DAYS` for a manual booking does not apply to a move."""
    doctor = None
    if nombre:
        doctor = next((d for d in catalog.doctors(incluir_incompletos=True)
                       if _norm(d.get("nombre")) == _norm(nombre)), None)
    return min(2 * booking_horizon.days_for(servicio, doctor), booking_horizon.MAX_DAYS)


def _within_reach(servicio, minutos):
    """`minutos` inside the reach of their own doctor's window (`_reach_days`); day 0 is today."""
    hoy = clock.now().astimezone(tz.tzinfo()).date()
    alcance, out = {}, []
    for t in minutos:
        nombre = t.get("medico") or ""
        if nombre not in alcance:
            alcance[nombre] = _reach_days(servicio, nombre)
        try:
            dias = (datetime.strptime(t["dia"], "%Y-%m-%d").date() - hoy).days
        except (KeyError, ValueError):
            continue
        if dias < alcance[nombre]:
            out.append(t)
    return out


def _by_doctor(servicio, data):
    """The free minutes with the ones that name nobody (a service that sets its own hours) spread over
    the doctors of its pool who can take them — not busy elsewhere, not inside a closure of their own
    (`suelto`: still ONE minute of the service, whoever takes it). A service with no pool to choose
    from (a lab) keeps its anonymous minutes."""
    libres = data.get("libres") or []
    nombres = [n for n in data.get("medicos") or [] if n]
    if not nombres:
        return libres
    no_puede = {n: set(v) for n, v in admin_appointments._pool_busy(nombres, libres, servicio).items()}
    out = []
    for t in libres:
        if t.get("medico"):
            out.append(t)
            continue
        cuando = t["dia"] + " " + t["hora"]
        out += [{"dia": t["dia"], "hora": t["hora"], "medico": n, "suelto": True}
                for n in nombres if cuando not in no_puede.get(n, ())]
    return out


def _for_row(row, servicio, destino, minutos):
    """`minutos` as this turno may take them: a turno with no doctor keeps none inside its own service,
    so the pool's spread minutes fold back into the service's minute."""
    if row.get("medico_asignado") or str(destino["id"]) != str(servicio["id"]):
        return minutos
    out, seen = [], set()
    for t in minutos:
        if not t.get("suelto"):
            out.append(t)
        elif (t["dia"], t["hora"]) not in seen:
            seen.add((t["dia"], t["hora"]))
            out.append({"dia": t["dia"], "hora": t["hora"], "medico": ""})
    return out


def _marks(servicio_id, minuto, medico=None):
    """`_keys` of a free minute taken by `medico` (default: the one it names); a spread minute also
    spends the service's own minute, so no second patient gets it under another doctor."""
    out = _keys(servicio_id, minuto["dia"], minuto["hora"],
                minuto.get("medico") or "" if medico is None else medico)
    if minuto.get("suelto"):
        out.append((str(servicio_id), minuto["dia"], minuto["hora"], ""))
    return out


def _other_centers(identity, servicio):
    """The services of the same name in the centers the desk may use, other than the closed one's."""
    centros_ok = admin_auth.centros_permitidos(identity)
    wanted = _norm(servicio.get("nombre"))
    out = []
    for s in catalog.services():
        if str(s.get("id")) == str(servicio.get("id")) or (s.get("centro") or "") == (servicio.get("centro") or ""):
            continue
        if _norm(s.get("nombre")) != wanted:
            continue
        if centros_ok is not None and (s.get("centro") or "") not in centros_ok:
            continue
        out.append(s)
    return out


def _keys(servicio_id, minuto_dia, minuto_hora, medico):
    """The two marks one occupied minute leaves: the service's minute, and the doctor's (any service)."""
    out = [(str(servicio_id), minuto_dia, minuto_hora, _norm(medico))]
    if medico:
        out.append(("m", _norm(medico), minuto_dia, minuto_hora))
    return out


def _is_taken(taken, servicio, minuto):
    return any(k in taken for k in _marks(servicio["id"], minuto))


def _distance(minuto, near):
    """How far a free minute is from the turno's own (closed) minute: the nearer wins, after it before
    before it at the same distance. Without `near`, the earliest wins."""
    if near is None:
        return (0, 0, minuto["dia"], minuto["hora"])
    try:
        cuando = datetime.strptime(f"{minuto['dia']} {minuto['hora']}", "%Y-%m-%d %H:%M").replace(
            tzinfo=tz.tzinfo())
    except (KeyError, ValueError):
        return (float("inf"), 1, minuto.get("dia") or "", minuto.get("hora") or "")
    delta = (cuando - near).total_seconds()
    return (abs(delta), 0 if delta >= 0 else 1, minuto["dia"], minuto["hora"])


def _pick(candidates, taken, prefer_doctor=None, only_doctor=None, need_doctor=False, near=None,
          own_doctor=None):
    """The nearest `(servicio, minuto)` not taken yet (to `near`, the turno's own minute; else the
    earliest); `prefer_doctor` wins a tie, `only_doctor` restricts (a minute naming nobody counts as
    `own_doctor`'s, it keeps the turno's doctor), `need_doctor` skips a minute that names no doctor (in
    another center the turno has no doctor to keep)."""
    best = None
    for servicio, minuto in candidates:
        medico = minuto.get("medico") or own_doctor or ""
        if need_doctor and not minuto.get("medico"):
            continue
        if only_doctor and _norm(medico) != _norm(only_doctor):
            continue
        if _is_taken(taken, servicio, minuto):
            continue
        rank = (_distance(minuto, near), 0 if prefer_doctor and _norm(medico) == _norm(prefer_doctor) else 1)
        if best is None or rank < best[0]:
            best = (rank, servicio, minuto)
    return best


def _candidates(identity, row, servicio, cache, lejos):
    """`(own, others)`: the free minutes this turno may take in its own service and in the same-name
    services of other centers (none for a turno in HSI), near or far."""
    own = [(servicio, m) for m in _for_row(row, servicio, servicio, _free_minutes(identity, servicio, cache, lejos))]
    if row.get("hsi_appointment_id"):
        return own, []
    return own, [(s, m) for s in _other_centers(identity, servicio)
                 for m in _free_minutes(identity, s, cache, lejos)]


def _move(row, servicio, destino, minuto, lejos):
    """The wire form of one destination of `row`."""
    medico = row.get("medico_asignado")
    mismo_servicio = str(destino["id"]) == str(servicio["id"])
    # A free minute that names no doctor keeps the turno's own doctor (never blanks the assignment).
    nuevo_medico = minuto.get("medico") or (medico if mismo_servicio else None)
    nivel = "otro_centro" if not mismo_servicio else (
        "mismo_medico" if _norm(nuevo_medico) == _norm(medico) else "mismo_centro")
    return {"servicio_id": str(destino["id"]), "servicio": destino.get("nombre") or "",
            "centro_slug": destino.get("centro") or "", "centro": catalog.center_name(destino.get("centro")) or "",
            "medico": nuevo_medico, "dia": minuto["dia"], "hora": minuto["hora"], "nivel": nivel,
            "lejos": bool(lejos)}


def _proposal_of(identity, row, servicio, cache, taken):
    in_hsi = bool(row.get("hsi_appointment_id"))
    medico = row.get("medico_asignado")
    near = row["turno_dt"].astimezone(tz.tzinfo()) if row.get("turno_dt") else None
    for lejos in (False, True):
        own, others = _candidates(identity, row, servicio, cache, lejos)
        # The same doctor first, on the free minute nearest the closed one (pinamar-turnos, usability
        # 2026-11-26: «4 días antes con otro médico, y el suyo tenía lugar al día siguiente»).
        hit = _pick(own, taken, only_doctor=medico, near=near, own_doctor=medico) if medico else None
        if hit is None and (not in_hsi or not medico):
            # Another doctor of the same service in the same center, nearest again.
            hit = _pick(own, taken, prefer_doctor=medico, near=near)
        if hit is None and others:
            # Another center: only a minute that names the doctor who holds it there — a turno never
            # leaves a move without a doctor (it would drop out of every agenda).
            hit = _pick(others, taken, need_doctor=True, near=near)
        if hit is not None:
            # The minute as it was offered is spent too: one that names no doctor keeps the turno's
            # own, and the next patient of the same doctor must not be given it again.
            taken.update(_marks(hit[1]["id"], hit[2]))
            return _move(row, servicio, hit[1], hit[2], lejos)
    return None


def _options_of(identity, row, servicio, cache, taken, nuevo):
    """The proposal first, then the nearest alternatives the desk may choose in the row: one per doctor
    and day (other days, other doctors, another center), none of them a minute proposed to someone else.
    The far agenda is read only when the desk's window gives fewer than `_OPTIONS`."""
    in_hsi = bool(row.get("hsi_appointment_id"))
    medico = row.get("medico_asignado")
    out, seen = [], set()
    if nuevo:
        out.append(nuevo)
        seen.add((nuevo["servicio_id"], _norm(nuevo["medico"]), nuevo["dia"]))
    for lejos in (False, True):
        if len(out) >= _OPTIONS:
            break
        own, others = _candidates(identity, row, servicio, cache, lejos)
        pool = [(s, m) for s, m in own if not in_hsi or _norm(m.get("medico") or medico) == _norm(medico)]
        pool += [(s, m) for s, m in others if m.get("medico")]
        pool.sort(key=lambda p: (p[1]["dia"], p[1]["hora"]))
        for destino, minuto in pool:
            if len(out) >= _OPTIONS:
                break
            if _is_taken(taken, destino, minuto):
                continue
            move = _move(row, servicio, destino, minuto, lejos)
            mark = (move["servicio_id"], _norm(move["medico"]), move["dia"])
            if mark in seen:
                continue
            seen.add(mark)
            out.append(move)
    return out


def _view(row, servicio, nuevo):
    cuando = row["turno_dt"].astimezone(tz.tzinfo())
    return {"id": row["id"],
            # First name, then last name — the order of the calendar and the day's list (`person_age`).
            "paciente": format.person_age(row.get("nombre"), row.get("apellido"), None),
            "servicio": servicio.get("nombre") or "", "medico": row.get("medico_asignado"),
            "medico_id": row.get("medico_asignado_id"), "centro": catalog.center_name(servicio.get("centro")) or "",
            "dia": cuando.strftime("%Y-%m-%d"), "hora": cuando.strftime("%H:%M"),
            "en_hsi": bool(row.get("hsi_appointment_id")), "nuevo": nuevo,
            # Why it waits for a move: a closure ("cierre") or new hours that left it outside ("horario").
            "causa": row.get("_causa") or "cierre"}


def _conflict(nuevo):
    if not nuevo:
        return "sin_lugar"
    return "otro_centro" if nuevo["nivel"] == "otro_centro" else None


def proposal(identity, con_propuesta=True, medico_id=None, servicio_id=None):
    """`{"turnos": [...]}`: every affected turno with its proposed move or `nuevo: None` (sin lugar),
    its `opciones` and its `conflicto`. `con_propuesta=False` lists them without computing any proposal
    (the strip's list: no availability query). Nothing is changed. The list shows patient names, so each
    one is a row of the access log."""
    if not _staff_ok(identity):
        return {"turnos": [], "total": 0, "sin_lugar": 0, "conflictos": 0}
    cache, taken, turnos, pairs = {}, set(), [], affected(identity, medico_id, servicio_id)
    for row, servicio in pairs:
        nuevo = None
        if con_propuesta:
            nuevo = _proposal_of(identity, row, servicio, cache, taken)
            if nuevo:
                taken.update(_keys(nuevo["servicio_id"], nuevo["dia"], nuevo["hora"], nuevo["medico"]))
        turnos.append(_view(row, servicio, nuevo))
    if con_propuesta:
        # The alternatives come after every proposal is settled: none of them is a minute already
        # proposed to another patient of this list.
        for (row, servicio), turno in zip(pairs, turnos):
            propio = set(_keys(turno["nuevo"]["servicio_id"], turno["nuevo"]["dia"], turno["nuevo"]["hora"],
                               turno["nuevo"]["medico"])) if turno["nuevo"] else set()
            turno["opciones"] = _options_of(identity, row, servicio, cache, taken - propio, turno["nuevo"])
            turno["conflicto"] = _conflict(turno["nuevo"])
            turno["avisos"] = _channels(row)
        _call_numbers(pairs, turnos)
    from app.core import access_log
    access_log.record_many(identity, "solicitudes", [(r.get("dni"), r.get("id")) for r, _ in pairs])
    out = {"turnos": turnos, "total": len(turnos),
           "sin_lugar": sum(1 for t in turnos if not t["nuevo"]) if con_propuesta else 0,
           "conflictos": sum(1 for t in turnos if t.get("conflicto")) if con_propuesta else 0}
    if con_propuesta:
        out["muestras"] = _samples(pairs, turnos)
    return out


def _channels(row):
    """Where the move's notice reaches this patient (`send.move_channels`): the desk reads it before it
    confirms (usability, 2026-11-26: «no dice qué mensaje y a dónde va»). [] = nobody, the desk calls."""
    try:
        from app.notifications import send
        return send.move_channels(row)
    except Exception:  # noqa: BLE001 — a notice the desk cannot predict is shown as none
        return []


def _call_numbers(pairs, turnos):
    """`telefono` on the turnos no notice reaches: the number the desk calls after the move, by the one
    rule of the patient's contact (`patient_contact.contacto`: the request's, else the account's).
    Only those rows carry it — a patient the message reaches needs no call. None = no phone on file."""
    sin_aviso = [(row, turno) for (row, _servicio), turno in zip(pairs, turnos) if not turno["avisos"]]
    if not sin_aviso:
        return
    from app.core import patient_contact
    from app.modules.turnos import doctor_appointments
    cuentas = doctor_appointments._cuentas_de_contacto([row for row, _ in sin_aviso])
    for row, turno in sin_aviso:
        c = patient_contact.contacto(row.get("dni"), row.get("solicitante_dni"), row.get("contacto"), cuentas)
        # The record the desk opens to add a contact — the account the contact is read from: whoever
        # asked for the turno, else the patient. A desk-made turno may have no person.
        turno["dni"] = row.get("solicitante_dni") or row.get("dni") or None
        # A phone is a contact with digits to dial: an email or a loose word in the request's contact
        # never hides the account's number behind it.
        turno["telefono"] = next(
            (v for v in (c.get("contacto"), c.get("contacto_cuenta"))
             if v and "@" not in v and sum(ch.isdigit() for ch in v) >= 6), None)


def _moved_row(row, nuevo):
    """`row` as the move would leave it: the new minute (installation time), service, center, doctor."""
    from app.modules.turnos import doctor_appointments
    dia = datetime.strptime(f"{nuevo['dia']} {nuevo['hora']}", "%Y-%m-%d %H:%M")
    nombre, medico_id = doctor_appointments.resolve_pair(nuevo.get("medico"), None)
    return {**row, "turno_dt": dia.replace(tzinfo=tz.tzinfo()), "servicio_id": nuevo["servicio_id"],
            "centro_slug": nuevo.get("centro_slug") or row.get("centro_slug"),
            "medico_asignado": nombre, "medico_asignado_id": medico_id}


_SAMPLED = 3


def _samples(pairs, turnos):
    """The messages the desk's choice would send, built by the code that sends them
    (`send.rescheduled_sample`, `send.cancelled_sample`). Moves: the first `_SAMPLED` turnos that have a
    place to go, one entry per option of the row (`accion: "mover"` with the option's
    `servicio_id, medico, dia, hora`). Cancellations: the first `_SAMPLED` conflicts — the only rows
    the wizard lets the desk cancel (`accion: "cancelar"`). In both, the turnos a notice reaches come
    first. The wizard shows what matches the desk's choice (usability round 5, 2026-11-27: with
    «Cancelar» chosen it showed the confirmation of the move). A sample that cannot be built is left
    out."""
    from app.notifications import send
    todos = list(zip(pairs, turnos))
    orden = [x for x in todos if x[1]["avisos"]] + [x for x in todos if not x[1]["avisos"]]
    con_lugar = [x for x in orden if x[1]["nuevo"] or x[1].get("opciones")][:_SAMPLED]
    conflictos = [x for x in orden if x[1].get("conflicto")][:_SAMPLED]
    out = []

    def base(row, turno, lang):
        return {"id": turno["id"], "paciente": turno["paciente"],
                "antes": send._friendly_appointment_time(row.get("turno_dt"), lang)}

    for (row, _servicio), turno in con_lugar:
        try:
            lang = send._destination_lang(row)
            vistos = set()
            for nuevo in [turno["nuevo"], *(turno.get("opciones") or [])]:
                clave = nuevo and (nuevo["servicio_id"], nuevo.get("medico"), nuevo["dia"], nuevo["hora"])
                if not nuevo or clave in vistos:
                    continue
                vistos.add(clave)
                moved = _moved_row(row, nuevo)
                out.append({**base(row, turno, lang), "accion": "mover", "servicio_id": nuevo["servicio_id"],
                            "medico": nuevo.get("medico"), "dia": nuevo["dia"], "hora": nuevo["hora"],
                            "despues": send._friendly_appointment_time(moved["turno_dt"], lang),
                            **send.rescheduled_sample(moved)})
        except Exception as exc:  # noqa: BLE001 — no sample is better than a wrong one
            logging.getLogger(__name__).warning("group_resched: no message sample (%s)", type(exc).__name__)
    for (row, _servicio), turno in conflictos:
        try:
            out.append({**base(row, turno, send._destination_lang(row)), "accion": "cancelar",
                        **send.cancelled_sample(row)})
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("group_resched: no message sample (%s)", type(exc).__name__)
    return out


def count(identity, medico_id=None, servicio_id=None):
    """How many turnos wait for a move (the «Pendientes» counter): a number, no patient is shown."""
    return len(affected(identity, medico_id, servicio_id)) if _staff_ok(identity) else 0


def counts(identity, medico_id=None, servicio_id=None):
    """`count`, and how many of them are there because the hours changed (`fuera_de_horario`): the
    record's line names the cause it is talking about."""
    pairs = affected(identity, medico_id, servicio_id) if _staff_ok(identity) else []
    return {"total": len(pairs),
            "fuera_de_horario": sum(1 for row, _ in pairs if row.get("_causa") == "horario")}


def _taken_error():
    return booking_decisions._desk_move_error({"error": "turno_medico_tomado"})["error"]


def apply(identity, moves, handler=None):
    """Runs what the desk confirmed (`[{id, accion, servicio_id, medico, dia, hora}]`) one by one:
    `mover` through the single-turno reschedule, `cancelar` through the desk's cancel, `dejar` keeps the
    turno at its minute as an overbooking. Anything is refused (never silently changed) when the turno
    is no longer affected by a closure: that makes a second click harmless. Returns the counters and
    one result per item."""
    if not _staff_ok(identity):
        return 403, {"error": "forbidden"}
    if not isinstance(moves, list) or not moves:
        return 400, {"error": "datos inválidos"}
    resultados, cache, usados = [], {}, set()
    cuenta = {"movido": 0, "cancelado": 0, "sobreturno": 0}
    # One group move at a time in this process: a second click or a colleague's request waits, then
    # re-derives the affected set from the live agenda and finds the turnos already moved.
    from app.core import admin_jobs
    with _APPLY_LOCK:
        vivos = {row["id"]: (row, servicio) for row, servicio in affected(identity)}
        for hecho, mv in enumerate(moves):
            admin_jobs.progress(hecho, len(moves))  # inside the staff job: how far it got
            sid = mv.get("id") if isinstance(mv, dict) else None
            if isinstance(sid, str) and sid.isdigit():
                sid = int(sid)
            if isinstance(sid, bool) or not isinstance(sid, int):
                resultados.append({"id": None, "estado": "error", "error": "datos inválidos"})
                continue
            accion = mv.get("accion") or "mover"
            if accion not in ("mover", "cancelar", "dejar"):
                resultados.append({"id": sid, "estado": "error", "error": "datos inválidos"})
                continue
            pair = vivos.pop(sid, None)  # popped: the same id twice in one request is acted on once
            if pair is None:
                # Already moved/cancelled by someone else, or never affected: nothing happens.
                resultados.append({"id": sid, "estado": "ya_movido"})
                continue
            row, servicio = pair
            if accion == "mover":
                estado, error = _apply_move(identity, row, servicio, mv, cache, usados, handler)
            elif accion == "cancelar":
                estado, error = _apply_cancel(identity, row, handler)
            else:
                estado, error = _apply_keep(identity, row)
            if estado in cuenta:
                cuenta[estado] += 1
            resultados.append({"id": sid, "estado": estado, **({"error": error} if error else {})})
    return 200, {"ok": True, "movidos": cuenta["movido"], "cancelados": cuenta["cancelado"],
                 "dejados": cuenta["sobreturno"], "resultados": resultados}


def apply_request(identity, moves, handler=None):
    """POST /api/admin/requests/group-reschedule: (status, body) — what `apply` answers, or, where the
    heavy-queue worker runs, «trabajando» and the staff job's id (core/admin_jobs.py): each turno is a
    reschedule with its notices and its EMR intent, so a closure of a hundred held the request for minutes.
    The job tells its progress (`hecho` of `total`)."""
    from app.core import admin_jobs
    args = {"identity": admin_jobs.staff_identity(identity), "moves": moves}
    return admin_jobs.run("resched.apply", "group", args, identity, lambda: apply(identity, moves, handler))


def _apply_job(identity, moves):
    return apply(identity, moves)


def _register_jobs():
    from app.core import admin_jobs
    admin_jobs.body("resched.apply")(_apply_job)


_register_jobs()


def _apply_move(identity, row, servicio, mv, cache, usados, handler):
    sid = row["id"]
    found = _valid_destination(identity, row, servicio, mv, cache)
    if found is None:
        # Only a minute the server itself would offer for this turno is accepted.
        return "error", _taken_error()
    destino_servicio, minuto = found
    mismo_servicio = str(destino_servicio["id"]) == str(servicio["id"])
    nuevo_medico = minuto.get("medico") or (row.get("medico_asignado") if mismo_servicio else None)
    marcas = _marks(destino_servicio["id"], minuto, nuevo_medico or "")
    if any(k in usados for k in marcas):
        # The same minute confirmed for two patients in one request: the second one stays where it is.
        return "error", _taken_error()
    mismo = mismo_servicio and _norm(nuevo_medico) == _norm(row.get("medico_asignado"))
    destino = None if mismo else {"servicio_id": str(destino_servicio["id"]), "medico": nuevo_medico}
    if _moved_elsewhere(sid, row):
        return "ya_movido", None
    status, payload = booking_decisions._desk_reschedule_core(
        identity, row, sid, {"dia": minuto["dia"], "hora": minuto["hora"]}, handler,
        destino=destino, liberar_lista=False, esperado=True)
    if status == 200:
        usados.update(marcas)
        return "movido", None
    if _moved_elsewhere(sid, row):
        # Another process moved it between our read and the row lock (the store's compare-and-set
        # refused ours): nothing was written and nobody was told by this call.
        return "ya_movido", None
    return "error", (payload or {}).get("error")


def _apply_cancel(identity, row, handler):
    sid = row["id"]
    if _moved_elsewhere(sid, row):
        return "ya_movido", None
    status, payload = booking_decisions._desk_cancel_core(identity, row, sid, handler)
    if status == 200:
        return "cancelado", None
    if _moved_elsewhere(sid, row):
        return "ya_movido", None
    return "error", (payload or {}).get("error")


def _apply_keep(identity, row):
    try:
        updated = store.keep_as_overbooking(row["id"], row["turno_dt"], actor=identity.get("usuario"))
    except store.NotMovable as nm:
        if nm.reason in ("ya_movido", "inactivo"):
            return "ya_movido", None
        return "error", booking_decisions._desk_not_movable(nm.reason)
    if updated is None:
        return "ya_movido", None
    return "sobreturno", None


def _moved_elsewhere(sid, row):
    """Whether the turno no longer sits at the minute `row` was read at (moved or cancelled by another
    process). The authoritative check is the store's compare-and-set under the row lock."""
    live = store.get_booking_request(sid)
    return (not live or live.get("estado") != "aprobada"
            or live.get("turno_dt") != row.get("turno_dt"))


def _valid_destination(identity, row, servicio, mv, cache):
    """`(servicio destino, minuto libre)` when the confirmed move names a minute the server would offer
    for this turno (its own service, or the same-name service of another center unless it is in HSI; the
    doctor kept when it is in HSI; the desk's window first, then the far agenda), else None."""
    in_hsi = bool(row.get("hsi_appointment_id"))
    wanted = str(mv.get("servicio_id") or servicio["id"])
    if wanted == str(servicio["id"]):
        destino = servicio
    elif in_hsi:
        return None
    else:
        destino = next((s for s in _other_centers(identity, servicio) if str(s["id"]) == wanted), None)
        if destino is None:
            return None
    for lejos in (False, True):
        for m in _for_row(row, servicio, destino, _free_minutes(identity, destino, cache, lejos)):
            if m.get("dia") != mv.get("dia") or m.get("hora") != mv.get("hora"):
                continue
            if mv.get("medico") and m.get("medico") and _norm(m.get("medico")) != _norm(mv.get("medico")):
                continue
            if in_hsi and m.get("medico") and _norm(m.get("medico")) != _norm(row.get("medico_asignado")):
                continue
            if str(destino.get("id")) != str(servicio.get("id")) and not m.get("medico"):
                continue  # another center without a named doctor: the turno would lose its doctor
            return destino, m
    return None
