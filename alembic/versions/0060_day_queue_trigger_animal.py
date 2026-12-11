"""The day queue trigger also fires on the animal a turno is for.

Revision ID: 0060_day_queue_trigger_animal
Revises: 0059_patient_animals_birth_month
Create Date: 2026-11-28

The day queue shows the animal of a Zoonosis turno (`doctor_appointments._appointment_public` reads
`booking_requests.animal`), but the trigger of 0051 fires only on UPDATE OF the columns it lists, so
a change of the animal reached no other desk. The same function and trigger as 0051, with `animal`
added to the columns. Forward-only.
"""
import importlib.util
import os

from alembic import op

revision = "0060_day_queue_trigger_animal"
down_revision = "0059_patient_animals_birth_month"
branch_labels = None
depends_on = None

_PREVIOUS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "0051_day_queue_trigger_hsi.py")
_spec = importlib.util.spec_from_file_location("day_queue_trigger_0051", _PREVIOUS)
_prev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_prev)

# What the day queue reads of a booking request; a new column the queue shows goes here in a new revision.
QUEUE_COLUMNS = _prev.QUEUE_COLUMNS + ("animal",)

BUMP_SQL = _prev.BUMP_SQL.replace(
    ", ".join("OLD." + c for c in _prev.QUEUE_COLUMNS), ", ".join("OLD." + c for c in QUEUE_COLUMNS)).replace(
    ", ".join("NEW." + c for c in _prev.QUEUE_COLUMNS), ", ".join("NEW." + c for c in QUEUE_COLUMNS)).replace(
    "UPDATE OF " + ", ".join(_prev.QUEUE_COLUMNS), "UPDATE OF " + ", ".join(QUEUE_COLUMNS))

# The replaces must have matched: a silent no-op would re-create the trigger without `animal`.
assert BUMP_SQL != _prev.BUMP_SQL and BUMP_SQL.count("animal") >= 3, "0051's trigger text changed shape"


def upgrade():
    # The column of 0054, idempotent: an install stamped mid-chain (the revision tests) may lack it.
    op.execute("ALTER TABLE booking_requests ADD COLUMN IF NOT EXISTS animal jsonb")
    op.get_bind().exec_driver_sql(BUMP_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
