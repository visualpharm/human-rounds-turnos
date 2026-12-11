"""State several processes share: shared_state.

Revision ID: 0069_shared_state
Revises: 0068_job_results
Create Date: 2026-11-30

The queue worker becomes a service of its own with no disk shared with the web (the owner, 2026-11-30),
so the small state both write — the pause after a Meta WhatsApp rate limit and Meta's last error, kept
until now in `data/private/meta-wa-state.json` under a `flock` — moves here: one row per key, a JSON
object, updated under a row lock (core/shared_state.py). Numbers, codes and instants only. Idempotent.
Forward-only.
"""
from alembic import op

revision = "0069_shared_state"
down_revision = "0068_job_results"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS shared_state (
            key text NOT NULL,
            value jsonb NOT NULL DEFAULT '{}'::jsonb,
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT shared_state_pkey PRIMARY KEY (key)
        )""")


def downgrade():
    raise NotImplementedError("forward-only")
