"""Stand-in «doctors» that only carried a service's hours → the service's own agenda.

Before 2026-11-26 a service with no person to see patients (a nurse's control, a technician's
study) was fed by a catalog row that was a FUNCTION, not a person: the role rows of the pack
(`rol`: Enfermería, Técnico/a, Administrativo.) or one the staff typed in the panel («Técnica»).
The booking engine now offers a service's own agenda without any doctor (`schedule_policy.has_schedule`),
so those rows are redundant: their windows move to the service and the row is hidden (never deleted:
its past appointments name it). Idempotent, no marker: once nobody matches, a run changes nothing.
A row that still has upcoming appointments keeps its hours and stays; the next boot retries.
"""
import re
from copy import deepcopy

from app.core import text_fold
from app.modules.turnos import schedule_policy

# The WHOLE name is the function («Técnico/a», «Técnica», «Enfermería», «Administrativo.»): a person
# called «Enfermera Ana López» is a person and stays.
_FUNCTION = re.compile(r"(tecnic[oa]|enfermeri[ao]|enfermer[oa]|administrativ[oa]|secretari[oa]|recepcion(ista)?)s?( ?/ ?[oa])?")


def is_functional(doctor):
    """A catalog row that names a function, not a person."""
    if not isinstance(doctor, dict) or doctor.get("demo"):
        return False
    if doctor.get("rol") and not (doctor.get("apellido") or doctor.get("nombre_pila")):
        return True
    name = text_fold.strip_nonspacing(str(doctor.get("nombre") or "").lower()).strip(" .")
    return bool(_FUNCTION.fullmatch(name)) and not (doctor.get("apellido") or doctor.get("nombre_pila"))


def _raw_bands(doctor, where):
    """(bands, exceptions) the doctor holds at one center."""
    raw, exc = [], []
    flat = doctor.get("agenda") or {}
    if doctor.get("centro") == where and flat:
        raw += flat.get("franjas") or ([flat] if flat.get("dias") else [])
        exc += flat.get("excepciones") or []
    for c in doctor.get("centros") or []:
        if c.get("centro") == where:
            raw += c.get("franjas") or []
            exc += c.get("excepciones") or []
    return [b for b in raw if isinstance(b, dict) and b.get("dias")], exc


def _all_band_count(doctor):
    centers = {doctor.get("centro")} | {c.get("centro") for c in doctor.get("centros") or []}
    return sum(len(_raw_bands(doctor, w)[0]) for w in centers if w)


def plan(doctors, services):
    """[(doctor, {service_id: agenda}, complete)] for every functional row.
    `complete` is true when every window of the row found a service: only then is the row hidden.
    A window tagged with a service goes to that service; an untagged one goes only when exactly one
    service without hours could be its home (several would each get the whole window and double-book
    one person). Pure: reads the merged catalog documents, writes nothing."""
    out = []
    for doctor in doctors:
        if doctor.get("_borrado") or not is_functional(doctor):
            continue
        homes = [s for s in services if not s.get("_borrado") and not schedule_policy.has_schedule(s)
                 and schedule_policy.belongs(doctor, s, peers=doctors)]
        moves, moved = {}, 0
        by_center = {}
        for s in homes:
            by_center.setdefault(s.get("centro"), []).append(s)
        for where, group in by_center.items():
            bands, exc = _raw_bands(doctor, where)
            for s in group:
                sid = str(s["id"])
                mine = [b for b in bands if str(b.get("servicio") or "") == sid]
                if len(group) == 1:
                    mine += [b for b in bands if not b.get("servicio")]
                if mine:
                    agenda = {"franjas": [{k: deepcopy(v) for k, v in b.items() if k != "servicio"} for b in mine]}
                    if exc:
                        agenda["excepciones"] = deepcopy(exc)
                    moves[s["id"]] = agenda
                    moved += len(mine)
        total = _all_band_count(doctor)
        out.append((doctor, moves, total == 0 or moved >= total))
    return out


def _release(doctor_id):
    """What the panel's own disable does besides hiding: the doctor's login and parked requests."""
    from app.core import db_booking, db_operators
    cuenta = db_operators.operator_by_doctor_id(doctor_id)
    if cuenta and cuenta.get("activo") and cuenta.get("rol") == "medico":
        db_operators.operator_deactivate(cuenta["usuario"])
    db_booking.unassign_pending_of_doctor(doctor_id)


def migrate():
    """Apply `plan` to the live catalog. Returns {"services": n, "hidden": [ids], "kept": [ids]}.
    A row stays («kept») when a window found no home or it has upcoming appointments."""
    from app.core import db_catalog, db_slots
    from app.patient_web import catalog
    result = {"services": 0, "hidden": [], "kept": []}
    with db_catalog.catalog_schedule_lock() as conn:
        catalog.invalidate()
        doctors = catalog.admin_list("medicos")
        services = catalog.admin_list("servicios")
        by_id = {s["id"]: s for s in services}
        for doctor, moves, complete in plan(doctors, services):
            did = doctor["id"]
            if not complete:
                result["kept"].append(did)
                continue
            if db_slots.doctor_upcoming_appointments(did, doctor.get("nombre") or "") not in (0, None):
                result["kept"].append(did)
                continue
            clean = {k: v for k, v in doctor.items() if not k.startswith("_")}
            for sid, agenda in moves.items():
                service = by_id[sid]
                if schedule_policy.has_schedule(service):
                    # a colleague row of this run already gave it hours: merge, skipping identical windows
                    have = service["agenda"].get("franjas") or []
                    agenda = dict(agenda, franjas=have + [b for b in agenda["franjas"] if b not in have])
                doc = {k: v for k, v in service.items() if not k.startswith("_")}
                doc["agenda"] = agenda
                db_catalog.catalog_upsert("servicios", sid, doc, connection=conn)
                service["agenda"] = agenda
                clean = schedule_policy.reset_doctor(clean, service)
                result["services"] += 1
            db_catalog.catalog_upsert("medicos", did, clean, borrado=True, connection=conn)
            _release(did)
            result["hidden"].append(did)
    catalog.invalidate()
    return result
