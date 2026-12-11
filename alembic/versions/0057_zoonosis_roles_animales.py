"""The two Zoonosis role presets gain the `animales` permission on installations that already seeded them.

Revision ID: 0057_zoonosis_roles_animales
Revises: 0056_service_subtype_labels
Create Date: 2026-11-27

`zoonosis_admin` and `zoonosis_mesa` were seeded into `roles` before the Animales screen existed, and
the seed is `ON CONFLICT DO NOTHING`, so a database that already holds the rows keeps the old
permission list and an account with that role never sees the screen (it answers 403). This revision
adds `animales` to the two built-in rows that lack it. A fresh install seeds the current preset and
matches nothing. Only the built-in rows are touched; a custom role keeps what the desk chose.
Idempotent. Data only, the schema does not move. Forward-only.
"""
from alembic import op

revision = "0057_zoonosis_roles_animales"
down_revision = "0056_service_subtype_labels"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "UPDATE roles SET permissions = array_append(permissions, 'animales')"
        " WHERE builtin AND slug IN ('zoonosis_admin', 'zoonosis_mesa')"
        " AND NOT ('animales' = ANY(permissions))")


def downgrade():
    raise NotImplementedError(
        "forward-only: the desk may have granted or removed the permission since")
