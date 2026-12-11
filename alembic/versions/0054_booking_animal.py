"""The optional animal of a desk booking at a center whose patients are pets (Zoonosis).

Revision ID: 0054_booking_animal
Revises: 0053_feedback_staff_author
Create Date: 2026-11-26

One nullable `animal` jsonb column on `booking_requests`: {especie, nombre, sexo, edad, nota}, every
key optional. Only the desk fills it, and only at a center with the «mascotas» switch. Forward-only.
"""
from alembic import op

revision = "0054_booking_animal"
down_revision = "0053_feedback_staff_author"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE booking_requests ADD COLUMN IF NOT EXISTS animal jsonb")


def downgrade():
    raise NotImplementedError("the animal column is forward-only")
