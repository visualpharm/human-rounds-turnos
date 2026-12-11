"""Only a change «Pacientes de hoy» shows bumps the day revision and wakes the desks.

Revision ID: 0049_day_queue_trigger_columns
Revises: 0048_day_queue_events_trigger
Create Date: 2026-11-20

The trigger of 0047/0048 fired on every change of `booking_requests`: a reminder sweep, the
confirmation token, HSI's sync state, the case chat — none of which the day queue shows — still
bumped the revision of the day, wrote a queue event and made every open desk reread its day, and a
sweep over many rows held the commit-time advisory lock once per row. The trigger now fires only on
an UPDATE OF the columns the day queue reads (`QUEUE_COLUMNS`: the turno's time, place, doctor,
patient, status, attendance, confirmation, order, AI reading) and returns early when none of them
actually changed, and when neither the old nor the new row is approved: the queue, its free hours
and the calendar list approved turnos only, so a pending request with a time, its AI reading, its
rejection or its deletion is on no desk. Approving one counts, and so does every change after.

The advisory lock stays one for the whole table, taken at commit only (the trigger is deferred):
the event ids must follow commit order, because one feed cursor covers every day — a lock per day
would let a later id of one day commit before an earlier id of another day and the feed would move
past the earlier one for good. Measured on 2026-11-20 (docs/decisions/2026-11.md, 8 desks marking
on 8 different days): a commit takes a median 3 ms with this lock, 2 ms with one per day (the p95
and max of that run, 17 and 115 ms, moved with the machine's load as much as with the lock); a sweep of
4000 reminders held the other days' commits up to 0.22 s (median 22 ms) and now fires nothing
(1 ms); a sweep of 4000 rows of a column the queue shows still holds them for its own commit
(0.21 s) — the price of ids in commit order. Forward-only.
"""
from alembic import op

revision = "0049_day_queue_trigger_columns"
down_revision = "0048_day_queue_events_trigger"
branch_labels = None
depends_on = None

# What the day queue reads of a booking request (doctor_appointments._appointment_public,
# _belongs_to, _free_of_day; db_slots.list_approved_day) — a change of any other column is not
# on any desk's screen. A new column the queue shows goes here in a new revision.
QUEUE_COLUMNS = (
    "status", "appointment_at", "center_slug", "assigned_doctor", "assigned_doctor_id",
    "slot_doctor_id", "service_id", "first_name", "last_name", "dni", "birth_date", "sex",
    "contact", "requester_dni", "created", "overbooking", "ai_json", "hsi_patient_id",
    "attendance", "attendance_updated_at", "attendance_updated_by", "confirmation",
    "referral_path", "referral_mime",
)

_OLD = ", ".join("OLD." + c for c in QUEUE_COLUMNS)
_NEW = ", ".join("NEW." + c for c in QUEUE_COLUMNS)

BUMP_SQL = """
CREATE OR REPLACE FUNCTION day_queue_revisions_bump() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    old_day date;
    new_day date;
BEGIN
    IF TG_OP = 'UPDATE' AND ROW(%(new)s) IS NOT DISTINCT FROM ROW(%(old)s) THEN
        RETURN NULL;
    END IF;
    -- The queue lists approved turnos only: a row neither side of which is approved is on no
    -- desk (OLD is NULL on INSERT, NEW on DELETE).
    IF NOT (COALESCE(NEW.status = 'aprobada', false) OR COALESCE(OLD.status = 'aprobada', false)) THEN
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
DROP TRIGGER IF EXISTS day_queue_revisions_bump ON booking_requests;
CREATE CONSTRAINT TRIGGER day_queue_revisions_bump
    AFTER INSERT OR DELETE OR UPDATE OF %(cols)s ON booking_requests
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION day_queue_revisions_bump();
""" % {"old": _OLD, "new": _NEW, "cols": ", ".join(QUEUE_COLUMNS)}


def upgrade():
    op.get_bind().exec_driver_sql(BUMP_SQL)


def downgrade():
    raise NotImplementedError("forward-only")
