"""core/db_patient_changes.py — the log of the desk's edits of a patient's data.

Every edit of a patient's name, surname, birth date, sex, phone or email made by staff writes one row
per field that really changed (`patient_data_changes`, alembic 0050): who, when, the field, the value
before and the value after. The row is written on the SAME cursor as the edit, so an edit that rolls
back leaves no row and an edit that lands never lacks one. `target` says which copy changed: the
patient's account (`cuenta`) or the copy a turno keeps (`turno`, with its `request_id`). A restore is an
edit like any other and writes its own row, with `restores_id` naming the one it undid.

The values are personal data: the table is in `core/personal_data.REGISTRY` (exported with the person,
erased with them), and a DNI correction moves it (`db_accounts.DNI_MOVED_COLUMNS`).
"""
from datetime import date, datetime

import sqlalchemy as sa

from app.core import db
from app.core import db_wire
from app.core import schema_model as sm
from app.core import sqlcore

t = sm.patient_data_changes

# The wire name of each field -> the column holding it on `users` and on `booking_requests`
# (a turno keeps no email: its copy only compares the columns it has).
FIELD_COLUMNS = {
    "nombre": "first_name", "apellido": "last_name", "nacimiento": "birth_date",
    "sexo": "sex", "contacto": "contact", "email": "email",
}
# What may never be restored to «nothing»: a turno or an account without a name is the bug this log came from.
NEVER_EMPTY = ("nombre", "apellido", "nacimiento", "sexo")


def norm(value):
    """The text a value is compared and logged as: no None, no dates, no stray blanks."""
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    return str(value).strip()


def changes_between(antes, despues):
    """[(field, old, new)] for each field present in both dicts (keyed by column) whose text differs."""
    out = []
    for campo, col in FIELD_COLUMNS.items():
        if col not in antes or col not in despues:
            continue
        viejo, nuevo = norm(antes[col]), norm(despues[col])
        if viejo != nuevo:
            out.append((campo, viejo, nuevo))
    return out


class StaleRestore(Exception):
    """The row to undo is no longer the latest word on its field: a later edit changed the value, or
    a restore of it was already made."""


def guard_restore(cur, restores_id, antes):
    """Inside the edit's transaction, with the edited row already locked (`antes` is what it holds):
    raises StaleRestore unless `restores_id` is still undoable. Two restores of the same row serialize
    on that lock, so the second one sees the first one's row; nothing is read from outside the
    transaction and no history window can hide a restore."""
    ch = sqlcore.run(cur, sa.select(t).where(t.c.id == restores_id)).fetchone()
    if ch is None:
        raise StaleRestore("the change does not exist")
    if sqlcore.run(cur, sa.select(t.c.id).where(t.c.restores_id == restores_id).limit(1)).fetchone():
        raise StaleRestore("already restored")
    col = FIELD_COLUMNS.get(ch["field"])
    # A column the copy does not keep (a turno has no email) is not compared; one that is NULL/empty
    # now still is: «nothing» must equal what the change wrote.
    if col in antes and norm(antes[col]) != norm(ch["new_value"]):
        raise StaleRestore("the value changed afterwards")


def record(cur, dni, target, request_id, changes, operator, restores_id=None):
    """Write the rows of `changes` on the caller's cursor. Returns the ids written."""
    ids = []
    for campo, viejo, nuevo in changes:
        row = sqlcore.run(cur, sa.insert(t).values(
            dni=str(dni or "").strip(), request_id=request_id, target=target, field=campo,
            old_value=viejo, new_value=nuevo, operator=str(operator or "?"),
            restores_id=restores_id).returning(t.c.id)).fetchone()
        ids.append(row["id"])
    return ids


def record_diff(cur, dni, target, request_id, antes, despues, operator, restores_id=None):
    """The diff of two column dicts, written. Returns the ids written."""
    return record(cur, dni, target, request_id, changes_between(antes, despues), operator, restores_id)


def history(dni, limit=60, request_id=None):
    """The person's log, newest first (both targets). With `request_id`: the account's rows and THAT
    turno's only, filtered before the limit so another turno's edits never push these out of it."""
    cond = t.c.dni == str(dni or "").strip()
    if request_id is not None:
        cond = sa.and_(cond, sa.or_(t.c.target == "cuenta", t.c.request_id == request_id))
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.select(t).where(cond)
                           .order_by(t.c.changed_at.desc(), t.c.id.desc()).limit(limit)).fetchall()
    return [db_wire._wire(r, "patient_data_changes") for r in rows]


def get(change_id):
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t).where(t.c.id == change_id)).fetchone()
    return db_wire._wire(row, "patient_data_changes") if row else None
