"""The trail of portal bindings: which portal account opens which account, and when that changed.

Revision ID: 0046_portal_binding_events
Revises: 0045_dni_claims
Create Date: 2026-11-18

One additive, append-only table. On an installation behind the municipal portal a staff account
records the portal account id and its validated CUIT, and a patient account the portal account id.
Until now a CUIT corrected on the portal (someone validated with a colleague's Mi Argentina and fixed
it later) left the old value in place and locked the real owner out until somebody edited the
database by hand. The binding now follows the portal's current word (core/portal_binding.py), and
every change leaves one row here:
  bound          a portal account was bound to an account for the first time;
  cuit_changed   a staff account's recorded CUIT followed the portal's corrected one;
  cuit_released  a staff account lost a stale copy of a CUIT another portal account now holds;
  unbound        a patient account was let go by a portal account whose CUIT no longer is its DNI's;
  rebound        a patient account moved to the portal account that now holds its DNI's CUIT.
Only HMACs (core/access_log key) are stored: of the portal account id, of the CUIT, of the patient's
DNI; the staff account by username. Like the access log, the rows only ever grow (a trigger refuses
UPDATE and DELETE; the application role holds neither right). Forward-only.
"""
from alembic import op

revision = "0046_portal_binding_events"
down_revision = "0045_dni_claims"
branch_labels = None
depends_on = None

# portal_binding_events es de sólo agregado, igual que el registro de accesos:
# es la prueba de quién abría qué cuenta y desde cuándo. TRUNCATE no pasa por
# triggers de fila: lo cierra el rol de la aplicación.
GUARD_SQL = """
CREATE OR REPLACE FUNCTION portal_binding_events_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'portal_binding_events es de sólo agregado'
        USING ERRCODE = 'insufficient_privilege';
END
$$;
DROP TRIGGER IF EXISTS portal_binding_events_guard_row ON portal_binding_events;
CREATE TRIGGER portal_binding_events_guard_row
    BEFORE UPDATE OR DELETE ON portal_binding_events
    FOR EACH ROW EXECUTE FUNCTION portal_binding_events_guard();
"""


def upgrade():
    op.get_bind().exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS portal_binding_events (
            id              bigserial NOT NULL,
            ts              timestamptz NOT NULL DEFAULT now(),
            side            text NOT NULL,
            event           text NOT NULL,
            username        text,
            subject_hash    text NOT NULL DEFAULT '',
            portal_hash     text NOT NULL DEFAULT '',
            cuit_hash       text NOT NULL DEFAULT '',
            previous_hash   text NOT NULL DEFAULT '',
            CONSTRAINT portal_binding_events_pkey PRIMARY KEY (id),
            CONSTRAINT portal_binding_events_side_check CHECK (side IN ('staff', 'patient')),
            CONSTRAINT portal_binding_events_event_check CHECK (event IN
                ('bound', 'cuit_changed', 'cuit_released', 'unbound', 'rebound'))
        );
        CREATE INDEX IF NOT EXISTS portal_binding_events_subject_idx
            ON portal_binding_events (subject_hash, ts);
        CREATE INDEX IF NOT EXISTS portal_binding_events_username_idx
            ON portal_binding_events (username, ts);
        """)
    op.get_bind().exec_driver_sql(GUARD_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
