"""The animals an account registers for the Zoonosis service (never patients).

Revision ID: 0055_patient_animals
Revises: 0054_booking_animal
Create Date: 2026-11-26

One table, `patient_animals`: the dogs and cats a person adds to their own account to book a
castration or a vaccine. They are NOT patients (no DNI, no clinical history, no HSI): only the
owner's account and the Zoonosis desk read them. `owner_dni` hangs from `users(dni)` like the
other account children (RESTRICT on delete, CASCADE on a DNI change). Forward-only.
"""
from alembic import op

revision = "0055_patient_animals"
down_revision = "0054_booking_animal"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE TABLE IF NOT EXISTS patient_animals ("
        " id serial PRIMARY KEY,"
        " owner_dni text NOT NULL,"
        " species text NOT NULL DEFAULT 'perro',"
        " name text NOT NULL,"
        " breed text NOT NULL DEFAULT '',"
        " sex text,"
        " birth_year smallint,"
        " weight_kg numeric(5,1),"
        " height_cm smallint,"
        " neutered boolean NOT NULL DEFAULT false,"
        " neutered_on date,"
        " active boolean NOT NULL DEFAULT true,"
        " created timestamptz DEFAULT now(),"
        " updated timestamptz DEFAULT now(),"
        " CONSTRAINT patient_animals_species_check CHECK (species = ANY (ARRAY['perro'::text, 'gato'::text, 'otro'::text])),"
        " CONSTRAINT patient_animals_sex_check CHECK (sex IS NULL OR sex = ANY (ARRAY['M'::text, 'F'::text])),"
        " CONSTRAINT fk_patient_animals_owner_dni FOREIGN KEY (owner_dni) REFERENCES users(dni)"
        " ON UPDATE CASCADE ON DELETE RESTRICT)")
    op.execute("CREATE INDEX IF NOT EXISTS patient_animals_owner_dni_idx ON patient_animals (owner_dni)")


def downgrade():
    raise NotImplementedError("the animals table is forward-only")
