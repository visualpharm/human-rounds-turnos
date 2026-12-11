"""The day queue trigger also announces the HSI push result (hsi_status, hsi_appointment_id).

Revision ID: 0051_day_queue_trigger_hsi
Revises: 0050_patient_data_changes
Create Date: 2026-11-25

«Pacientes de hoy» reads `hsi_status` and `hsi_appointment_id` (the HSI push result, the HSI
autocancel), but the trigger of 0049 did not watch them: a change of only those columns reached no
other open desk until the next unrelated change. Same function as 0049 with the two columns added
to the watched list; written idempotently (CREATE OR REPLACE, DROP TRIGGER IF EXISTS).
Forward-only.
"""
from alembic import op

revision = "0051_day_queue_trigger_hsi"
down_revision = "0050_patient_data_changes"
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
    "referral_path", "referral_mime", "hsi_status", "hsi_appointment_id",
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
