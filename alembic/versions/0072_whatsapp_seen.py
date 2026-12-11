"""The ids of the WhatsApp messages already received: whatsapp_seen.

Revision ID: 0072_whatsapp_seen
Revises: 0071_ai_costs_window_key
Create Date: 2026-12-01

A provider delivers the same message again when our 200 is late or lost (Meta retries for days); nothing
recorded which messages had been processed, so a repeat ran the chat turn and the reply twice. One row
per message id (Meta's `wamid…`, WAHA's id: opaque, no number, no text) when the webhook first sees it;
the housekeeping removes rows older than seven days. Idempotent. Forward-only.
"""
from alembic import op

revision = "0072_whatsapp_seen"
down_revision = "0071_ai_costs_window_key"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS whatsapp_seen (
            message_id text NOT NULL,
            seen_at timestamp with time zone NOT NULL DEFAULT now(),
            CONSTRAINT whatsapp_seen_pkey PRIMARY KEY (message_id)
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS whatsapp_seen_seen_at_idx ON whatsapp_seen (seen_at)")


def downgrade():
    raise NotImplementedError("forward-only")
