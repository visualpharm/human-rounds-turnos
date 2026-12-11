"""The fair-use window's key on each AI cost row: ai_costs.window_key.

Revision ID: 0071_ai_costs_window_key
Revises: 0070_order_pairings
Create Date: 2026-12-01

The fair-use gate (`ai/ai_costs.blocked`) counted an hour of a browser's unreadable uploads in the web
process's memory. Where the heavy-queue worker reads the order or the DNI photo (owner, 2026-11-30: heavy
work never in the web process), the worker records the call and the web never sees it, so the gate never
closed. Each cost row now carries the key the window counts under (`ip|browser` on the web, else the IP)
and the web counts the last hour in Postgres. Personal data like `ip`: blanked with it after 180 days and
on an erasure. Idempotent. Forward-only.
"""
from alembic import op

revision = "0071_ai_costs_window_key"
down_revision = "0070_order_pairings"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE ai_costs ADD COLUMN IF NOT EXISTS window_key text")
    op.execute("CREATE INDEX IF NOT EXISTS ai_costs_window_idx ON ai_costs (window_key, ts DESC)")


def downgrade():
    raise NotImplementedError("forward-only")
