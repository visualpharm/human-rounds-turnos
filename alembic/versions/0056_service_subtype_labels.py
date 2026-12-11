"""Three child-care services take a sub-type that reads on its own in a flat list.

Revision ID: 0056_service_subtype_labels
Revises: 0055_patient_animals
Create Date: 2026-11-26

A service filed under a group (`grupo`) is listed by its sub-type (`variante`), so «Psicología -
Infantil» and «Psiquiatría - Infantil» of one center both read «Infantil» and, clashing, fell back
to their long names. The data pack now says «Admisión infantil» (the two psychology admission
services) and «Psiquiatría infantil», but a panel row already holds its `variante` and a row's own
key wins over the pack (`db_catalog.PACK_ONLY_FIELDS`), so an installation that carries those rows
(salud.pinamar.gob.ar gets its data only from a release) keeps the old value. This revision sets the
new value on the three rows.

Only a row whose `variante` is exactly «Infantil» is touched: a value the staff set to something
else stays, and so does a row that is not there (a fresh install has none, the pack answers).
Idempotent: after the first run no row matches. Data only, the schema does not move. Forward-only.
"""
from alembic import op

revision = "0056_service_subtype_labels"
down_revision = "0055_patient_animals"
branch_labels = None
depends_on = None

_LABELS = (
    ("admision-psicologia-infantil-valeria", "Admisión infantil"),
    ("psicologia-infantil-ostende", "Admisión infantil"),
    ("psiquiatria-infantil-valeria", "Psiquiatría infantil"),
)


def upgrade():
    for service_id, label in _LABELS:
        op.execute(
            "UPDATE catalog SET doc = jsonb_set(doc, '{variante}', to_jsonb('%s'::text)), updated = now()"
            " WHERE type = 'servicios' AND id = '%s' AND doc ->> 'variante' = 'Infantil'"
            % (label, service_id))


def downgrade():
    raise NotImplementedError(
        "forward-only: the sub-type labels are data the staff may have edited since")
