"""An account's animal keeps the month it was born in, when its age was given in months.

Revision ID: 0059_patient_animals_birth_month
Revises: 0058_cartel_follows_mode
Create Date: 2026-11-27

`patient_animals.birth_year` alone could only say «menos de 1 año» for a puppy or a kitten, and the
form asked for the age in years, so an eight-month-old cat was typed as «0,67». The form now takes
the age in years or in months; an age in months is stored as a birth year plus `birth_month` (1-12),
and read back as «8 meses» while the animal is under one year. NULL = the month is not known (the
age was given in whole years): every existing row. Idempotent. Forward-only.
"""
from alembic import op

revision = "0059_patient_animals_birth_month"
down_revision = "0058_cartel_follows_mode"
branch_labels = None
depends_on = None


def upgrade():
    # IF EXISTS: an install stamped mid-chain without the animals tables (the revision tests) is left alone.
    op.execute("ALTER TABLE IF EXISTS patient_animals ADD COLUMN IF NOT EXISTS birth_month smallint")


def downgrade():
    raise NotImplementedError("forward-only: the column holds what the owners typed since")
