"""What patients write in the «Tu opinión» form: what is missing, what they would like to do.

Revision ID: 0052_feedback_messages
Revises: 0051_day_queue_trigger_hsi
Create Date: 2026-11-25

One additive table. A message is the person's own words, so it may name them: `dni` is filled
silently when the person was signed in, `contact` only when a visitor typed one. `status` is the
desk's own flag (nuevo / hecho / descartado) and `note` its remark. `forwarded` records that the
message was passed on by email to the address the installation set (empty = never forwarded).
The table is in `core/personal_data.REGISTRY`. Forward-only.
"""
from alembic import op

revision = "0052_feedback_messages"
down_revision = "0051_day_queue_trigger_hsi"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS feedback_messages (
            id bigserial NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            message text NOT NULL,
            dni text,
            contact text NOT NULL DEFAULT '',
            lang text NOT NULL DEFAULT '',
            page text NOT NULL DEFAULT '',
            status text NOT NULL DEFAULT 'nuevo',
            note text NOT NULL DEFAULT '',
            forwarded boolean NOT NULL DEFAULT false,
            CONSTRAINT feedback_messages_pkey PRIMARY KEY (id),
            CONSTRAINT feedback_messages_status_check CHECK (status IN ('nuevo', 'hecho', 'descartado'))
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS feedback_messages_created_idx "
               "ON feedback_messages (created_at DESC)")


def downgrade():
    raise NotImplementedError("the feedback messages are forward-only")
