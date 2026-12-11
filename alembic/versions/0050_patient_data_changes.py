"""The log of the desk's edits of a patient's data: who changed what, from which value to which.

Revision ID: 0050_patient_data_changes
Revises: 0049_day_queue_trigger_columns
Create Date: 2026-11-25

At the hospital meeting of 2026-11-25 a turno stayed in the doctor's agenda as «paciente sin
nombre»: somebody had erased the name by hand and nothing said who, when, or what it was before.
One additive table: every edit of a patient's name, surname, birth date, sex, phone or email made
by staff — on the patient's account (`target = 'cuenta'`) or on the copy a turno keeps
(`target = 'turno'`, with `request_id`) — writes one row in the same transaction as the edit,
holding the operator, the field, the value before and the value after. A restore is an edit like
any other and writes its own row, with `restores_id` naming the row it undid.

The values are personal data: the table is in `core/personal_data.REGISTRY` (exported with the
person, erased with them) and in `DNI_MOVED_COLUMNS` (a DNI correction moves the history with the
person). Deliberately not a foreign key — see docs/architecture/claves-foraneas.md. Forward-only.
"""
from alembic import op

revision = "0050_patient_data_changes"
down_revision = "0049_day_queue_trigger_columns"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS patient_data_changes (
            id bigserial NOT NULL,
            dni text NOT NULL,
            request_id integer,
            target text NOT NULL,
            field text NOT NULL,
            old_value text NOT NULL DEFAULT '',
            new_value text NOT NULL DEFAULT '',
            operator text NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT now(),
            restores_id bigint,
            CONSTRAINT patient_data_changes_pkey PRIMARY KEY (id),
            CONSTRAINT patient_data_changes_target_check CHECK (target IN ('cuenta', 'turno')),
            CONSTRAINT patient_data_changes_field_check CHECK (
                field IN ('nombre', 'apellido', 'nacimiento', 'sexo', 'contacto', 'email'))
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS patient_data_changes_dni_idx "
               "ON patient_data_changes (dni, changed_at)")
    op.execute("CREATE INDEX IF NOT EXISTS patient_data_changes_request_idx "
               "ON patient_data_changes (request_id)")


def downgrade():
    raise NotImplementedError("the patient data change log is forward-only")
