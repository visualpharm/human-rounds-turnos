"""A turno removed in HSI is cancelled here by itself and the patient is told (Ivan, 2026-11-25).

The inbound reconciliation used to leave the turno approved with the conflict
`remote_appointment_cancelled_or_blocked`; now an observation «cancelled» of a LINKED, approved,
future turno with no attendance and no local intent in flight cancels it through the desk's own
path (event «cancelada» by actor «HSI», slot freed, waitlist, one cancellation email) and writes
nothing back to HSI. «blocked» (a diary slot that may still hold the patient) stays a conflict.
Against a real Postgres: the cancel's row lock, the event and the conflict closing are SQL.
"""

import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _clock  # noqa: E402
import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.core import db_hsi  # noqa: E402
from app.modules.turnos import booking_requests  # noqa: E402
from app.modules.turnos import hsi_journal  # noqa: E402
from app.notifications import send as notifications  # noqa: E402
import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_hsi_autocancel")
HAVE_DB = False
DB_SKIP_REASON = ""
_DIARY = "diary-perez"
_AT = "2026-11-27T09:30:00-03:00"
_APPT_IDS = []


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _sql(sql, params=None):
    with db._connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else []


class AutoCancelCase(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "test database unavailable")
        _clock.freeze(self, "2026-11-25T12:00:00Z")
        db_hsi.hsi_mirror_schedule(_DIARY, "staff-7", {"id": _DIARY, "professional_name": "Pérez Juan"})
        mail = patch.object(notifications.mail, "send", return_value=True)
        self.mail = mail.start()
        self.addCleanup(mail.stop)
        self.email = patch.object(notifications, "_destination_email", return_value="ana@example.org")
        self.email.start()
        self.addCleanup(self.email.stop)
        _sql("DELETE FROM hsi_sync_conflicts")  # the file's other tests leave theirs open

    def _approved(self, dni, at=_AT):
        _APPT_IDS.append(8100 + len(_APPT_IDS) + 1)  # unique per test: a reused id would be a duplicate link
        appt_id = str(_APPT_IDS[-1])
        sid = db_booking.create_booking_request(
            dni, "Ana", "Prueba", "1980-01-01", "ana@example.org", "cardiologia", "hospital",
            solicitante_dni=dni)
        db_booking.approve(sid, datetime.fromisoformat(at),
                           {"estado": "ok", "appointment_id": appt_id, "patient_id": "p-" + dni},
                           medico_asignado="Pérez Juan", resuelta_por="test")
        return sid, appt_id

    def _observe(self, appt_id, dni, state, at=_AT, again=False):
        appt = {"id": appt_id, "schedule_id": _DIARY, "patient_id": "p-" + dni,
                "scheduled_at": at, "state": state,
                "patient": {"id": "p-" + dni, "document_number": dni}}
        source = "test:%s:%s" % (appt_id, state)
        if not again:
            db_hsi.hsi_inbox_record(source, "appointment", appt_id, appt)
        return hsi_journal._reconcile_appointment(appt, source, source_new=not again), source

    def _conflicts(self, sid, open_only=True):
        return [r["reason"] for r in _sql(
            "SELECT reason FROM hsi_sync_conflicts WHERE entity_type='appointment' AND entity_id=%s"
            + (" AND resolved_at IS NULL" if open_only else ""), (str(sid),))]


class TestCancelledInHsi(AutoCancelCase):
    def test_cancelled_in_hsi_cancels_here_with_one_email_and_one_event(self):
        sid, appt_id = self._approved("30300001")
        status, source = self._observe(appt_id, "30300001", "cancelled")
        self.assertEqual(status, "cancelled")
        row = db_booking.get_booking_request(sid)
        self.assertEqual(row["estado"], "cancelada")
        events = [e for e in db_booking.appointment_events(sid) if e["kind"] == "cancelada"]
        self.assertEqual([e["actor"] for e in events], [booking_requests.HSI_CANCEL_ACTOR])
        self.assertEqual(booking_requests.cancelled_by(db_booking.cancel_actor(sid)), "hsi")
        self.assertEqual(self.mail.call_count, 1)
        self.assertEqual(self.mail.call_args[0][0], "ana@example.org")
        self.assertEqual(self._conflicts(sid, open_only=False), [])
        self.assertEqual(_sql("SELECT state FROM hsi_inbox WHERE source_key=%s", (source,))[0]["state"],
                         "confirmed")
        # Nothing is queued towards HSI: it already holds the cancellation.
        self.assertFalse(db_hsi.hsi_outbox_inflight("appointment", sid))

    def test_a_repeated_tick_does_nothing_more_and_sends_no_second_email(self):
        sid, appt_id = self._approved("30300002")
        self._observe(appt_id, "30300002", "cancelled")
        for _tick in range(2):
            self.assertIn(self._observe(appt_id, "30300002", "cancelled", again=True)[0],
                          ("confirmed", "unchanged"))
        self.assertEqual(self.mail.call_count, 1)
        self.assertEqual(len([e for e in db_booking.appointment_events(sid) if e["kind"] == "cancelada"]), 1)

    def test_a_local_intent_in_flight_keeps_the_conflict(self):
        sid, appt_id = self._approved("30300003")
        with patch.object(db_hsi, "hsi_outbox_inflight", return_value=True):
            status, _source = self._observe(appt_id, "30300003", "cancelled")
        self.assertEqual(status, "conflict")
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "aprobada")
        self.assertEqual(self._conflicts(sid), ["remote_appointment_cancelled_or_blocked"])
        self.assertEqual(self.mail.call_count, 0)

    def test_blocked_stays_a_conflict_and_cancels_nothing(self):
        sid, appt_id = self._approved("30300004")
        status, _source = self._observe(appt_id, "30300004", "blocked")
        self.assertEqual(status, "conflict")
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "aprobada")
        self.assertEqual(self.mail.call_count, 0)

    def test_a_turno_already_past_or_with_attendance_is_left_to_the_desk(self):
        past, past_appt = self._approved("30300005", at="2026-11-20T09:30:00-03:00")
        self.assertEqual(self._observe(past_appt, "30300005", "cancelled", at="2026-11-20T09:30:00-03:00")[0],
                         "conflict")
        self.assertEqual(db_booking.get_booking_request(past)["estado"], "aprobada")
        self.assertEqual(self.mail.call_count, 0)

    def test_a_patient_without_email_is_cancelled_in_silence(self):
        sid = db_booking.create_booking_request(
            "30300006", "Ana", "Prueba", "1980-01-01", None, "cardiologia", "hospital",
            solicitante_dni="30300006")
        db_booking.approve(sid, datetime.fromisoformat(_AT), {"estado": "ok", "appointment_id": "8199"},
                           medico_asignado="Pérez Juan", resuelta_por="test")
        with patch.object(notifications, "_destination_email", return_value=None):
            self.assertEqual(self._observe("8199", "30300006", "cancelled")[0], "cancelled")
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "cancelada")
        self.assertEqual(self.mail.call_count, 0)

    def test_the_old_conflict_row_closes_and_the_sweep_catches_it_up(self):
        sid, appt_id = self._approved("30300007")
        appt = {"id": appt_id, "schedule_id": _DIARY, "patient_id": "p-30300007", "scheduled_at": _AT,
                "state": "cancelled"}
        # A conflict left by the release before this change, its appointment never seen again.
        db_hsi.hsi_conflict("appointment", sid, "inbound", "remote_appointment_cancelled_or_blocked",
                            db_booking.get_booking_request(sid), appt)
        self.assertEqual(hsi_journal._sweep_cancelled_conflicts(), 1)
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "cancelada")
        self.assertEqual(self._conflicts(sid), [])
        self.assertEqual(self.mail.call_count, 1)
        self.assertEqual(hsi_journal._sweep_cancelled_conflicts(), 0)
        self.assertEqual(self.mail.call_count, 1)

    def test_the_sweep_ignores_a_stale_payload_of_another_id_or_time(self):
        for dni, change in (("30300008", {"id": "99999"}), ("30300009", {"scheduled_at": "2026-12-01T10:00:00-03:00"})):
            sid, appt_id = self._approved(dni)
            appt = {"id": appt_id, "schedule_id": _DIARY, "patient_id": "p-" + dni, "scheduled_at": _AT,
                    "state": "cancelled"}
            appt.update(change)
            db_hsi.hsi_conflict("appointment", sid, "inbound", "remote_appointment_cancelled_or_blocked",
                                db_booking.get_booking_request(sid), appt)
            self.assertEqual(hsi_journal._sweep_cancelled_conflicts(), 0)
            self.assertEqual(db_booking.get_booking_request(sid)["estado"], "aprobada")
            self.assertEqual(self._conflicts(sid), ["remote_appointment_cancelled_or_blocked"])
        self.assertEqual(self.mail.call_count, 0)


class TestWhoAndWhen(unittest.TestCase):
    def test_hsi_is_told_apart_for_the_desk_and_read_as_the_centre_by_the_patient(self):
        self.assertEqual(booking_requests.cancelled_by("HSI"), "hsi")
        self.assertEqual(booking_requests.cancelled_by("ana"), "centro")
        row = {"id": 1, "estado": "cancelada", "cancelled_actor": "HSI", "dni": "1", "nombre": "A",
               "apellido": "B"}
        self.assertEqual(booking_requests._public_row(dict(row))["cancelada_por"], "centro")


if __name__ == "__main__":
    unittest.main()
