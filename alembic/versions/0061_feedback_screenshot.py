"""A staff opinion may carry a picture of the screen it was written on.

Revision ID: 0061_feedback_screenshot
Revises: 0060_day_queue_trigger_animal
Create Date: 2026-11-29

The panel's floating «Tu opinión» button sends, beside the words, the screen the person was on and
(unless they untick it) a picture of that screen. The picture is a file under `data/feedback/`, like a
referral under `data/ordenes/`; `feedback_messages.screenshot` holds its file name, '' = none: every
existing row. Idempotent. Forward-only.
"""
from alembic import op

revision = "0061_feedback_screenshot"
down_revision = "0060_day_queue_trigger_animal"
branch_labels = None
depends_on = None


def upgrade():
    # IF EXISTS: an install stamped mid-chain without the table (the revision tests) is left alone.
    op.execute("ALTER TABLE IF EXISTS feedback_messages ADD COLUMN IF NOT EXISTS screenshot text NOT NULL DEFAULT ''")


def downgrade():
    raise NotImplementedError("forward-only: the column names the pictures stored since")
