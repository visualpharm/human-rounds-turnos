"""Every write of an appointment tells the other desks, from the one place that counts it.

Revision ID: 0048_day_queue_events_trigger
Revises: 0047_day_queue_revisions
Create Date: 2026-11-20

Until now only an attendance mark (`db_booking.mark_attendance`) wrote a `day_queue_events` row and
woke the «Pacientes de hoy» streams; a cancelled appointment, a new one from the desk, an approval,
a move, a patient's own booking reached the other desks only on their next read. The deferred
trigger of revision 0047 already sees every insert, change and delete of `booking_requests`: it now
also writes the invalidation and the NOTIFY, so a new write path cannot forget them.

One row per side of the change — where the appointment was and where it is now (time, center,
doctor) — both when they differ, so the desk of the old day or the old doctor learns it left. The
row keeps the appointment INSTANT, not a day: the installation's time zone stays out of the database
and the feed derives the local day (`queue_events`), one frame per day of each batch it reads
however many rows the batch holds. The ids follow commit order: the rows
are written under the transaction advisory lock 0047 takes before its counters, held to commit, so
a feed never moves its cursor past a row that is still to commit. The NOTIFY payload is empty and
the same for all, so Postgres folds a transaction's notifications into one. Rows written before this
revision keep their `appointment_day`. No person is stored. Forward-only.
"""
from alembic import op

revision = "0048_day_queue_events_trigger"
down_revision = "0047_day_queue_revisions"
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
    IF old_day IS NOT NULL THEN
        INSERT INTO day_queue_events (appointment_at, center_slug, assigned_doctor_id, assigned_doctor)
        VALUES (OLD.appointment_at, OLD.center_slug, OLD.assigned_doctor_id, OLD.assigned_doctor);
    END IF;
    -- The new side only when it routes somewhere the old side did not (OLD is NULL on INSERT).
    IF new_day IS NOT NULL AND (old_day IS NULL
        OR (NEW.appointment_at, NEW.center_slug, NEW.assigned_doctor_id, NEW.assigned_doctor)
           IS DISTINCT FROM (OLD.appointment_at, OLD.center_slug, OLD.assigned_doctor_id, OLD.assigned_doctor)) THEN
        INSERT INTO day_queue_events (appointment_at, center_slug, assigned_doctor_id, assigned_doctor)
        VALUES (NEW.appointment_at, NEW.center_slug, NEW.assigned_doctor_id, NEW.assigned_doctor);
    END IF;
    PERFORM pg_notify('turnos_day_queue', '');
    RETURN NULL;
END
$$;
"""


def upgrade():
    op.get_bind().exec_driver_sql(
        """
        ALTER TABLE day_queue_events ALTER COLUMN appointment_day DROP NOT NULL;
        ALTER TABLE day_queue_events ADD COLUMN IF NOT EXISTS appointment_at timestamptz;
        """)
    op.get_bind().exec_driver_sql(BUMP_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
