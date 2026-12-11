"""Every write of an appointment on a day reaches the other desks' «Pacientes de hoy» feed.

Until Alembic 0048 only an attendance mark wrote a `day_queue_events` row: a cancel, a new turn
from the desk, an approval, a move, a restore reached the other desks only on their next read.
Each test below performs one write path the way its caller does and reads the feed as a SECOND
desk would (`queue_events.stream`, the same function the SSE route runs): one `queue-update` for
the local day the write touched, carrying that day's revision, and no duplicate frame."""

import asyncio
import json
import os
import sys
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.core import db_slots  # noqa: E402
from app.core import tz as _tz  # noqa: E402
from app.modules.turnos import queue_events  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_queue_events_paths")

_ADMIN = {"rol": "admin", "centros_permitidos": None}
_DOCTOR_ANA = {"rol": "medico", "medico_id": "med-1", "medico_nombre": "Ana Medica",
               "centros_permitidos": None}
_OTHER_CENTER = {"rol": "admin", "centros_permitidos": {"centro-z"}}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _truncate():
    with db._connect() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE day_queue_events, day_queue_revisions, attendance_events, "
                    "appointment_events, booking_requests CASCADE")


def _at(days=0, hour=10):
    return (datetime.now(_tz.tzinfo()) + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _day(when):
    return when.astimezone(_tz.tzinfo()).date().isoformat()


def _pending(center="centro-a"):
    return db_booking.create_booking_request(
        "30000001", "Paciente", "Prueba", "1990-01-01", None,
        "cardiologia", center, None, actor="mesa:ana")


def _approved(when=None, center="centro-a", doctor_id="med-1", doctor="Ana Medica"):
    sid = _pending(center)
    db_booking.approve(sid, when or _at(), resuelta_por="mesa:ana",
                       medico_asignado=doctor, medico_asignado_id=doctor_id)
    return sid


def _feed(cursor, identity):
    """The `queue-update` frames a desk with `identity` reads after `cursor`: one replay pass and
    one wait, as the route's stream runs them."""

    class _Listener:
        async def wait(self, timeout):
            return None

        async def close(self):
            pass

    checks = {"n": 0}

    async def disconnected():
        checks["n"] += 1
        return checks["n"] > 2

    async def drain():
        frames = []
        async for frame in queue_events.stream(_Listener(), cursor, identity, disconnected):
            frames.append(frame.decode("utf-8"))
        return frames

    updates = []
    for frame in asyncio.run(drain()):
        lines = dict(line.split(": ", 1) for line in frame.strip().split("\n") if ": " in line)
        if lines.get("event") == "queue-update":
            updates.append(json.loads(lines["data"]))
    return updates


class QueueEventsEveryPathTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "Postgres unavailable")
        _truncate()

    def tearDown(self):
        if HAVE_DB:
            _truncate()

    def _cursor(self):
        return db_slots.day_queue_event_high_water()

    def assertOneUpdate(self, cursor, day, identity=_ADMIN):
        self.assertEqual(_feed(cursor, identity),
                         [{"day": day, "revision": db_slots.day_revision(day)}])

    # -- the paths of the task, one by one ----------------------------------------------------

    def test_a_new_turn_from_the_desk_today(self):
        # The desk's «Nuevo turno»: the request is created and approved for today.
        cursor = self._cursor()
        _approved()
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_request_created_without_a_time_is_not_on_any_day(self):
        cursor = self._cursor()
        _pending()
        self.assertEqual(_feed(cursor, _ADMIN), [])

    def test_an_approval_from_the_requests_queue(self):
        # The patient's own request from the site (pending) approved by the desk for today.
        sid = _pending()
        cursor = self._cursor()
        db_booking.approve(sid, _at(hour=11), resuelta_por="mesa:luis",
                           medico_asignado="Ana Medica", medico_asignado_id="med-1")
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_cancel(self):
        sid = _approved()
        cursor = self._cursor()
        db_booking.cancel(sid, actor="mesa:ana")
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_cancel_by_the_patient(self):
        sid = _approved(when=_at(days=1))
        cursor = self._cursor()
        db_booking.cancel(sid, actor="paciente")
        self.assertOneUpdate(cursor, _day(_at(days=1)))

    def test_a_rejection_of_an_approved_turn(self):
        sid = _approved()
        cursor = self._cursor()
        db_booking.reject(sid, "conflicto", resuelta_por="hsi", desde=("aprobada",))
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_restore_of_a_cancelled_turn(self):
        sid = _approved()
        db_booking.cancel(sid, actor="mesa:ana")
        cursor = self._cursor()
        db_booking.approve(sid, _at(), resuelta_por="mesa:ana", restaurar=True,
                           medico_asignado="Ana Medica", medico_asignado_id="med-1")
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_move_to_another_day_reaches_both_days(self):
        sid = _approved()
        cursor = self._cursor()
        db_booking.reassign_appointment(sid, _at(days=1, hour=9), actor="mesa:ana")
        today, tomorrow = _day(_at()), _day(_at(days=1))
        self.assertEqual(
            sorted(_feed(cursor, _ADMIN), key=lambda u: u["day"]),
            [{"day": today, "revision": db_slots.day_revision(today)},
             {"day": tomorrow, "revision": db_slots.day_revision(tomorrow)}])

    def test_a_move_within_the_day_is_one_update(self):
        sid = _approved()
        cursor = self._cursor()
        db_booking.reassign_appointment(sid, _at(hour=15), actor="mesa:ana")
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_correction_of_the_patient_data(self):
        sid = _approved()
        cursor = self._cursor()
        db_booking.update_booking_patient_data(sid, {"nombre": "Paciente Corregido"})
        self.assertOneUpdate(cursor, _day(_at()))

    def test_an_attendance_mark_and_its_correction(self):
        sid = _approved(when=_at(hour=0))
        cursor = self._cursor()
        db_booking.mark_attendance(sid, "presente", "mesa:ana")
        self.assertOneUpdate(cursor, _day(_at()))
        cursor = self._cursor()
        db_booking.mark_attendance(sid, "ausente", "mesa:ana")
        self.assertOneUpdate(cursor, _day(_at()))

    def test_a_patient_confirmation(self):
        sid = _approved(when=_at(days=1))
        cursor = self._cursor()
        db_booking.mark_confirmation(sid, "si", canal="email")
        self.assertOneUpdate(cursor, _day(_at(days=1)))

    def test_a_write_from_outside_the_domain_functions(self):
        # HSI's import, a script, a fix: any write of the row is counted, no caller to remember.
        sid = _approved()
        cursor = self._cursor()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET status='cancelada' WHERE id=%s", (sid,))
        self.assertOneUpdate(cursor, _day(_at()))

    # -- one frame per day and read, scoped like the domain ------------------------------------

    def test_a_transaction_that_writes_a_row_several_times_is_one_update(self):
        sid = _approved()
        cursor = self._cursor()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET appointment_at=%s WHERE id=%s", (_at(hour=12), sid))
            cur.execute("UPDATE booking_requests SET appointment_at=%s WHERE id=%s", (_at(hour=13), sid))
            cur.execute("UPDATE booking_requests SET first_name='Otra' WHERE id=%s", (sid,))
        self.assertOneUpdate(cursor, _day(_at()))

    def test_each_read_is_one_update_per_day_at_the_revision_after_it(self):
        # A sweep commits many rows in a row: the feed reads them in one batch and rereads the
        # day's revision once, after all of them.
        first, second = _approved(), _approved(when=_at(hour=11))
        cursor = self._cursor()
        today = _day(_at())
        db_booking.cancel(first, actor="mesa:ana")
        self.assertEqual(_feed(cursor, _ADMIN), [{"day": today, "revision": db_slots.day_revision(today)}])
        between = self._cursor()
        db_booking.cancel(second, actor="mesa:ana")
        last = [{"day": today, "revision": db_slots.day_revision(today)}]
        self.assertEqual(_feed(between, _ADMIN), last)
        self.assertEqual(_feed(cursor, _ADMIN), last, "two transactions in one batch")

    def test_the_old_doctor_learns_the_turn_left_them(self):
        sid = _approved()
        cursor = self._cursor()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET assigned_doctor_id='med-2', "
                        "assigned_doctor='Bruno Medico' WHERE id=%s", (sid,))
        self.assertOneUpdate(cursor, _day(_at()), identity=_DOCTOR_ANA)

    def test_another_doctor_and_another_center_hear_nothing(self):
        cursor = self._cursor()
        _approved(doctor_id="med-2", doctor="Bruno Medico")
        self.assertEqual(_feed(cursor, _DOCTOR_ANA), [])
        self.assertEqual(_feed(cursor, _OTHER_CENTER), [])

    def test_a_rolled_back_write_sends_nothing(self):
        sid = _approved()
        cursor = self._cursor()
        with self.assertRaises(RuntimeError):
            with db._connect() as conn, conn.cursor() as cur:
                cur.execute("UPDATE booking_requests SET status='cancelada' WHERE id=%s", (sid,))
                raise RuntimeError("rollback")
        self.assertEqual(_feed(cursor, _ADMIN), [])

    def test_the_rows_hold_no_person(self):
        _approved()
        columns = set(db_slots.day_queue_events_after(0)[0])
        self.assertEqual(columns, {"id", "appointment_day", "appointment_at",
                                   "center_slug", "assigned_doctor_id", "assigned_doctor",
                                   "day", "revision"})

    def test_a_batch_over_several_days_is_one_read_of_the_database(self):
        # The feed's wake reads the rows AND each day's revision in one statement: one connection
        # per wake, however many days the batch names (it used to be one more per day).
        from unittest import mock

        cursor = self._cursor()
        days = [_at(0), _at(1), _at(2)]
        for when in days:
            _approved(when)
        real, opened = db._connect, []

        def counting(*args, **kwargs):
            opened.append(1)
            return real(*args, **kwargs)

        with mock.patch.object(db, "_connect", side_effect=counting):
            got = _feed(cursor, _ADMIN)
        self.assertEqual([u["day"] for u in got], [_day(w) for w in days])
        self.assertEqual(len(opened), 2, "the wake with rows and the wake that finds none")

    def test_the_revision_of_a_row_is_the_revision_of_its_local_day(self):
        # 22:30 in the installation is the next UTC date: the row's revision still sums its
        # local day, exactly as `day_revision` does, and a day of the same batch keeps its own.
        late = _at(1, hour=22).replace(minute=30)
        _approved(late)
        _approved(_at(1, hour=9))
        _approved(_at(3))
        rows = db_slots.day_queue_events_after(0)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row["day"], _tz.local_date(row["appointment_at"]))
            self.assertEqual(row["revision"], db_slots.day_revision(row["day"].isoformat()))
        self.assertEqual(rows[0]["day"].isoformat(), _day(late))
        self.assertEqual(rows[0]["revision"], 2)


if __name__ == "__main__":
    unittest.main()
