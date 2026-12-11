"""The day queue trigger also fires on the key of an order file.

Revision ID: 0066_day_queue_referral_key
Revises: 0065_referral_key
Create Date: 2026-11-30

The day queue shows whether a turno has its order (`doctor_appointments`, through
`core/referral_storage.present`), which now reads `booking_requests.referral_key` too (0065), but the
trigger of 0060 fires only on UPDATE OF the columns it lists, so an order attached by key reached no
other desk. The same function and trigger as 0060, with `referral_key` added to the columns.
Forward-only.
"""
import importlib.util
import os

from alembic import op

revision = "0066_day_queue_referral_key"
down_revision = "0065_referral_key"
branch_labels = None
depends_on = None

_PREVIOUS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "0060_day_queue_trigger_animal.py")
_spec = importlib.util.spec_from_file_location("day_queue_trigger_0060", _PREVIOUS)
_prev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_prev)

# What the day queue reads of a booking request; a new column the queue shows goes here in a new revision.
QUEUE_COLUMNS = _prev.QUEUE_COLUMNS + ("referral_key",)

BUMP_SQL = _prev.BUMP_SQL.replace(
    ", ".join("OLD." + c for c in _prev.QUEUE_COLUMNS), ", ".join("OLD." + c for c in QUEUE_COLUMNS)).replace(
    ", ".join("NEW." + c for c in _prev.QUEUE_COLUMNS), ", ".join("NEW." + c for c in QUEUE_COLUMNS)).replace(
    "UPDATE OF " + ", ".join(_prev.QUEUE_COLUMNS), "UPDATE OF " + ", ".join(QUEUE_COLUMNS))

# The replaces must have matched: a silent no-op would re-create the trigger without `referral_key`.
assert BUMP_SQL != _prev.BUMP_SQL and BUMP_SQL.count("referral_key") >= 3, "0060's trigger text changed shape"


def upgrade():
    # The columns of 0054 and 0065, idempotent: an install stamped mid-chain (the revision tests) may lack
    # them, and the trigger names both.
    op.execute("ALTER TABLE booking_requests ADD COLUMN IF NOT EXISTS animal jsonb")
    op.execute("ALTER TABLE booking_requests ADD COLUMN IF NOT EXISTS referral_key text")
    op.get_bind().exec_driver_sql(BUMP_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
