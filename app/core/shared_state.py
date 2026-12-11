"""shared_state.py — small state that several processes share (the web, the queue worker), in Postgres.

The owner's rule (2026-11-30): the queue worker becomes a service of its own, with no disk shared with
the web, so state that two processes read and write lives in the database, not in a file on the data
volume. One row per key in `shared_state`, a JSON object. `update(key, change)` reads it under a row
lock (`SELECT ... FOR UPDATE`) in one transaction, so two writers never lose each other's change — what
a `flock` beside the file did before. Never personal data: numbers, codes, instants.

Keys (a closed list):
- `meta_wa` — the pause after a Meta WhatsApp rate limit, Meta's last error and the last verification
  code's state (`notifications/otp_send.py`).
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as _pg

from app.core import db, sqlcore
from app.core import schema_model as sm

KEYS = ("meta_wa",)


def _check(key):
    if key not in KEYS:
        raise ValueError(f"unknown shared state {key!r}")
    return key


def read(key):
    """The state under `key` (a dict; {} when nothing was ever written). Raises when the database does not
    answer: the caller decides what holds then."""
    t = sm.shared_state
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.value).where(t.c.key == _check(key))).fetchone()
    value = row["value"] if row else None
    return dict(value) if isinstance(value, dict) else {}


def update(key, change):
    """Reads the state under `key` with its row locked, calls `change(state)` and writes the dict of
    changes it returns (empty or None: nothing is written); returns the state as it is after. One
    transaction: another writer waits for this one."""
    t = sm.shared_state
    with db._connect() as conn:
        with conn.cursor() as cur:
            sqlcore.run(cur, _pg.insert(t).values(key=_check(key), value={}).on_conflict_do_nothing(
                index_elements=[t.c.key]))
            row = sqlcore.run(cur, sa.select(t.c.value).where(t.c.key == key).with_for_update()).fetchone()
            state = dict(row["value"]) if row and isinstance(row["value"], dict) else {}
            changes = change(dict(state)) or {}
            if changes:
                state.update(changes)
                sqlcore.run(cur, sa.update(t).where(t.c.key == key).values(value=state,
                                                                           updated_at=sa.func.now()))
        conn.commit()
    return state
