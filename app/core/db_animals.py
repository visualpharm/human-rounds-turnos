"""core/db_animals.py: the animals an account registers for the Zoonosis service (`patient_animals`).

Pets are NOT patients: no DNI of their own, no clinical history, no HSI, never listed among a person's
dependents nor on a clinical screen. A row belongs to ONE account (`owner_dni`); every read and write
here is scoped by it, so one account never sees or edits another's animals.
"""

from datetime import date

import sqlalchemy as sa

from app.core import clock
from app.core import db
from app.core import tz
from app.core import sqlcore
from app.core import schema_model as sm

_A = sm.patient_animals
_B = sm.booking_requests
_OPEN = ("pendiente", "aprobada")


def _still_open(now):
    """A booking of an animal that still holds its place: pending or approved, and its time (the
    appointment, else the time it asked for) not yet gone by, or no time at all. A pending request
    whose time passed is «No llego a confirmarse» in «Mis turnos»: not the turn ahead in «Mis
    animales», and it no longer keeps the animal from asking again (round 7z, finding 71). The same
    rule for the list, the account's open services and the booking guard."""
    when = sa.func.coalesce(_B.c.appointment_at, _B.c.requested_at)
    return sa.and_(_B.c.status.in_(_OPEN), sa.or_(when.is_(None), when > now))


def _age(year, month, today=None):
    """`(whole years, months)` of an animal born in `year` (and `month`, when the person gave the age in
    months). The months are told only under one year («8 meses», never under 1); `(None, None)` with no
    birth year."""
    if not year:
        return None, None
    today = today or clock.today()
    if not month:
        return max(today.year - year, 0), None
    total = max((today.year - year) * 12 + today.month - month, 0)
    return total // 12, (max(total, 1) if total < 12 else None)


def birth_of(years=None, months=None, today=None):
    """`(birth_year, birth_month)` for an age given in whole years (`birth_month` None: the month is not
    known) or in months."""
    today = today or clock.today()
    if months is not None:
        index = today.year * 12 + today.month - 1 - int(months)
        return index // 12, index % 12 + 1
    if years is not None:
        return today.year - int(years), None
    return None, None


def _public(row):
    """The wire shape of one animal (Spanish keys, as the rest of the account API)."""
    if row is None:
        return None
    year = row.get("birth_year")
    years, months = _age(year, row.get("birth_month"))
    return {
        "id": row["id"],
        "especie": row["species"],
        "nombre": row["name"],
        "raza": row.get("breed") or "",
        "sexo": {"M": "macho", "F": "hembra"}.get(row.get("sex") or ""),
        "anio_nacimiento": year,
        "edad_anios": years,
        "edad_meses": months,
        "peso_kg": float(row["weight_kg"]) if row.get("weight_kg") is not None else None,
        "altura_cm": row.get("height_cm"),
        "castrado": bool(row.get("neutered")),
        "castrado_en": row["neutered_on"].isoformat() if row.get("neutered_on") else None,
    }


def list_animals(owner_dni):
    """The active animals of one account, oldest first."""
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.select(*_A.c).where(
            _A.c.owner_dni == owner_dni, _A.c.active.is_(True)).order_by(_A.c.id)).fetchall()
    return [_public(r) for r in rows]


def get_animal(owner_dni, animal_id):
    """One active animal of the account, or None (also when it belongs to someone else)."""
    try:
        animal_id = int(animal_id)
    except (TypeError, ValueError):
        return None
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(*_A.c).where(
            _A.c.id == animal_id, _A.c.owner_dni == owner_dni, _A.c.active.is_(True))).fetchone()
    return _public(row)


def save_animal(owner_dni, values, animal_id=None):
    """Creates the animal (or edits the account's own `animal_id`) from the already-validated column
    `values`; returns its wire shape, or None when `animal_id` is not this account's."""
    with db._connect() as conn, conn.cursor() as cur:
        if animal_id is None:
            row = sqlcore.run(cur, sa.insert(_A).values(owner_dni=owner_dni, **values)
                              .returning(*_A.c)).fetchone()
        else:
            row = sqlcore.run(cur, sa.update(_A).where(
                _A.c.id == int(animal_id), _A.c.owner_dni == owner_dni, _A.c.active.is_(True)
            ).values(updated=sa.func.now(), **values).returning(*_A.c)).fetchone()
    return _public(row)


def remove_animal(owner_dni, animal_id):
    """Takes the animal off the account's list (the row stays: past bookings keep their copy). True when
    it was this account's."""
    with db._connect() as conn, conn.cursor() as cur:
        return sqlcore.run(cur, sa.update(_A).where(
            _A.c.id == int(animal_id), _A.c.owner_dni == owner_dni, _A.c.active.is_(True)
        ).values(active=False, updated=sa.func.now())).rowcount > 0


def mark_neutered(owner_dni, animal_id, on=None):
    """Marks the animal as neutered (the visit to the castration service happened). Idempotent."""
    with db._connect() as conn, conn.cursor() as cur:
        return sqlcore.run(cur, sa.update(_A).where(
            _A.c.id == int(animal_id), _A.c.owner_dni == owner_dni, _A.c.neutered.is_(False)
        ).values(neutered=True, neutered_on=on or date.today(), updated=sa.func.now())).rowcount > 0


def last_answers(owner_dni, animal_ids):
    """`{animal id: {question id: answer}}` from each animal's latest request that carries answers, so
    «Continuar con Toby» does not ask again what the person already said."""
    ids = [str(int(i)) for i in animal_ids]
    if not ids:
        return {}
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.select(_B.c.animal).where(
            _B.c.requester_dni == owner_dni, _B.c.animal["animal_id"].astext.in_(ids),
            _B.c.animal["respuestas"].isnot(None)).order_by(_B.c.id)).fetchall()
    out = {}
    for row in rows:  # oldest first, so the latest overwrites
        animal = row["animal"] or {}
        out[int(animal["animal_id"])] = {a["id"]: a["respuesta"] for a in animal.get("respuestas") or []
                                         if isinstance(a, dict) and a.get("id")}
    return out


def open_services(owner_dni, now=None):
    """`{animal id: [service ids]}` of the account's bookings that name an animal and still hold their
    place (`_still_open`)."""
    now = now or clock.now()
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.select(_B.c.animal, _B.c.service_id).where(
            _B.c.requester_dni == owner_dni, _still_open(now),
            _B.c.animal["animal_id"].isnot(None))).fetchall()
    out = {}
    for row in rows:
        out.setdefault(int(row["animal"]["animal_id"]), []).append(row["service_id"])
    return out


def open_bookings(owner_dni, now=None):
    """`{animal id: [{id, servicio, estado, turno}]}`: the account's bookings still ahead that name an
    animal, the soonest first. A pending one counts with the time it asked for (or none); any of them
    only while that time has not passed (`_still_open`). `turno` is an ISO datetime, or None."""
    now = now or clock.now()
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.select(
            _B.c.id, _B.c.animal, _B.c.service_id, _B.c.status, _B.c.appointment_at,
            _B.c.requested_at).where(
            _B.c.requester_dni == owner_dni, _still_open(now),
            _B.c.animal["animal_id"].isnot(None)).order_by(_B.c.id)).fetchall()
    out = {}
    for row in rows:
        when = row.get("appointment_at") or row.get("requested_at")
        out.setdefault(int(row["animal"]["animal_id"]), []).append({
            "id": row["id"], "servicio": row["service_id"], "estado": row["status"],
            "turno": tz.iso(when) if when else None})
    for items in out.values():
        items.sort(key=lambda b: (b["turno"] is None, b["turno"] or "", b["id"]))
    return out


def open_request_of(owner_dni, animal_id, service_id, now=None):
    """The id of a booking of this animal for this service that still holds its place (`_still_open`),
    or None: one animal holds one open booking per service (the person's own limit counts people, not
    their animals)."""
    now = now or clock.now()
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(_B.c.id).where(
            _B.c.requester_dni == owner_dni, _B.c.service_id == service_id, _still_open(now),
            _B.c.animal["animal_id"].astext == str(int(animal_id))).limit(1)).fetchone()
    return row["id"] if row else None


def desk_list():
    """Every active animal with its owner and its visits, for the Zoonosis desk's Animales table.

    `[{**public animal, dueno: {dni, nombre, contacto}, visitas: [{fecha, servicio, estado, asistencia}]}]`,
    newest animal first; a visit is any booking that names the animal (pending, approved, done or not)."""
    _U = sm.users
    with db._connect() as conn, conn.cursor() as cur:
        animals = sqlcore.run(cur, sa.select(
            *_A.c, _U.c.first_name, _U.c.last_name, _U.c.contact).select_from(
            _A.join(_U, _U.c.dni == _A.c.owner_dni)).where(
            _A.c.active.is_(True)).order_by(_A.c.id.desc())).fetchall()
        visits = sqlcore.run(cur, sa.select(
            _B.c.animal, _B.c.service_id, _B.c.status, _B.c.attendance, _B.c.appointment_at,
            _B.c.requested_at, _B.c.created).where(
            _B.c.animal["animal_id"].isnot(None),
            _B.c.status.notin_(("cancelada", "rechazada"))).order_by(_B.c.id.desc())).fetchall()
    by_animal = {}
    for v in visits:
        when = v.get("appointment_at") or v.get("requested_at") or v.get("created")
        by_animal.setdefault(int(v["animal"]["animal_id"]), []).append({
            "fecha": tz.iso(when) if when else None, "servicio": v["service_id"],
            "estado": v["status"], "asistencia": v.get("attendance")})
    out = []
    for r in animals:
        item = _public(r)
        item["dueno"] = {"dni": r["owner_dni"],
                         "nombre": " ".join(x for x in (r.get("first_name"), r.get("last_name")) if x),
                         "contacto": r.get("contact") or ""}
        item["visitas"] = by_animal.get(r["id"], [])
        out.append(item)
    return out
