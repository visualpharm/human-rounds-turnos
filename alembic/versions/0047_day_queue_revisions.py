"""A revision number for each day of appointments, kept by the database.

Revision ID: 0047_day_queue_revisions
Revises: 0046_portal_binding_events
Create Date: 2026-11-20

«Pacientes de hoy» reads a whole day and can receive the answers of two reads, or of a read and
the desk's own write, in the wrong order: a read that reached the database before a mark was
committed and lands after it puts the old state back on screen. Every inserted, changed or deleted
appointment now bumps a counter of each UTC date its old and new times fall on, in the same
transaction, so a read that sees a counter sees every write it counts. The day queue sums the
counters of the UTC dates its local day covers (`db_slots.day_revision`) and the screen never
applies an answer older than the one it shows. UTC dates keep the installation's time zone out of
the database. No person is stored: a date and a number. Forward-only.

The trigger is a row-level constraint trigger deferred to commit: the counter rows are locked only
while the transaction commits, never between two of its statements. Before its first counter a
transaction takes one advisory lock (held to its end), so two transactions that changed
appointments of the same two days in the opposite order queue for a few milliseconds of commit
instead of deadlocking on the counters.
"""
from alembic import op

revision = "0047_day_queue_revisions"
down_revision = "0046_portal_binding_events"
branch_labels = None
depends_on = None

BUMP_SQL = """
CREATE OR REPLACE FUNCTION day_queue_revisions_bump() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    old_day date;
    new_day date;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN
        RETURN NULL;
    END IF;
    IF TG_OP IN ('UPDATE', 'DELETE') AND OLD.appointment_at IS NOT NULL THEN
        old_day := (OLD.appointment_at AT TIME ZONE 'UTC')::date;
    END IF;
    IF TG_OP IN ('UPDATE', 'INSERT') AND NEW.appointment_at IS NOT NULL THEN
        new_day := (NEW.appointment_at AT TIME ZONE 'UTC')::date;
    END IF;
    IF old_day IS NULL AND new_day IS NULL THEN
        RETURN NULL;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('day_queue_revisions'));
    INSERT INTO day_queue_revisions AS r (utc_day, revision)
        SELECT d, 1 FROM (SELECT DISTINCT d FROM unnest(ARRAY[old_day, new_day]) AS u(d)
                          WHERE d IS NOT NULL) s
        ORDER BY d
    ON CONFLICT (utc_day) DO UPDATE SET revision = r.revision + 1;
    RETURN NULL;
END
$$;
DROP TRIGGER IF EXISTS day_queue_revisions_bump ON booking_requests;
CREATE CONSTRAINT TRIGGER day_queue_revisions_bump
    AFTER INSERT OR UPDATE OR DELETE ON booking_requests
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION day_queue_revisions_bump();
"""


def upgrade():
    op.get_bind().exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS day_queue_revisions (
            utc_day   date NOT NULL,
            revision  bigint NOT NULL,
            CONSTRAINT day_queue_revisions_pkey PRIMARY KEY (utc_day)
        );
        """)
    op.get_bind().exec_driver_sql(BUMP_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
