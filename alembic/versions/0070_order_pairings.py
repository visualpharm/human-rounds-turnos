"""The phone-to-computer order pairings: order_pairings.

Revision ID: 0070_order_pairings
Revises: 0069_shared_state
Create Date: 2026-11-30

A pairing («Sacale una foto con el celular», modules/turnos/order_pairing.py) was a JSON file in
`data/ordenes/pending/pairs/` and its one attach an `O_EXCL` marker beside it: the file lived on one
container's disk (the owner, 2026-11-30: no file on one process's disk) and the marker serialized only
that machine. Here: one row per code, the desk secret as its SHA-256, the order token once attached
(compare-and-set: `order_token IS NULL`), times as epoch seconds; it lives 15 minutes. Idempotent.
Forward-only.
"""
from alembic import op

revision = "0070_order_pairings"
down_revision = "0069_shared_state"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS order_pairings (
            code text NOT NULL,
            desk_hash text NOT NULL,
            servicio_id text NOT NULL DEFAULT ''::text,
            created double precision NOT NULL,
            expires double precision NOT NULL,
            order_token text,
            order_confirmed boolean NOT NULL DEFAULT false,
            CONSTRAINT order_pairings_pkey PRIMARY KEY (code)
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS order_pairings_expires_idx ON order_pairings (expires)")


def downgrade():
    raise NotImplementedError("forward-only")
