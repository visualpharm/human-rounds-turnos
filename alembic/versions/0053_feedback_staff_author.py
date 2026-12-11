"""«Tu opinión» is now written by hospital staff: who wrote it, in which role and centre.

Revision ID: 0053_feedback_staff_author
Revises: 0052_feedback_messages
Create Date: 2026-11-26

Three additive text columns on `feedback_messages`: `author` (the signed-in staff member's login),
`role` and `center` (the centres of the account, empty = all). The screen the person wrote from
keeps living in the existing `page` column. Rows from the patient form (before 2026-11-26) keep
`author` empty and their `dni`/`contact`. Forward-only.
"""
from alembic import op

revision = "0053_feedback_staff_author"
down_revision = "0052_feedback_messages"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE feedback_messages ADD COLUMN IF NOT EXISTS author text NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE feedback_messages ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE feedback_messages ADD COLUMN IF NOT EXISTS center text NOT NULL DEFAULT ''")


def downgrade():
    raise NotImplementedError("the feedback messages are forward-only")
