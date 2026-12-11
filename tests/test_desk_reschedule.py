"""test_desk_reschedule.py — the desk moves an approved appointment and takes
one out of the agenda (hospital meeting, 2026-11-25: «sacaron el turno y el
turno sigue, pero ahora es paciente sin nombre … ir a programar turnos
también tenemos que hacer»).

- `POST /api/admin/requests/<id>/reschedule` moves an approved, future
  appointment to another minute of the same service with the desk's own
  booking rules: the old minute is free again, the audit event «reasignada»
  names the desk user, the patient gets the approval email with the new time.
- A cancelled appointment leaves the doctor's agenda and frees its minute
  (pinned here so «sin nombre» can never be a cancelled row that stays).
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1")
_env.process_defaults(TURNOS_SKIP_HSI="1")
_env.process_defaults(TURNOS_ADMIN_PASS="desk-reschedule-test-pass")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
config.ENV_PATH = ""

import _dbtest  # noqa: E402
from app.core import db_booking, tz  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.notifications import send as notifications  # noqa: E402
from app import main as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_desk_reschedule",
                          seed=lambda: db_booking.get_booking_request(-1))

_SERVICIO = "medicina-general-riverside-clinic"
_CENTRO = "riverside-clinic"

HAVE_DB = False
DB_SKIP_REASON = ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _cookies(rol="admin", usuario="mesa.reprograma"):
    return {"st_admin": admin_auth._mint_token(usuario, rol)}


def _aprobada(dni, cuando, apellido="Reprogramar"):
    sid = db_booking.create_booking_request(
        dni, "Nora", apellido, "1958-01-01", None, _SERVICIO, _CENTRO)
    db_booking.approve(sid, cuando)
    return sid


def _minuto(dias, hora=9):
    base = (datetime.now(timezone.utc) + timedelta(days=dias)).astimezone(tz.tzinfo())
    return base.replace(hour=hora, minute=0, second=0, microsecond=0)


def _body(cuando):
    return {"dia": cuando.strftime("%Y-%m-%d"), "hora": cuando.strftime("%H:%M")}


class _Case(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin DB de test")
        self.client = TestClient(app_module.app)

    def _move(self, sid, cuando, rol="admin"):
        with patch.object(notifications, "notify_rescheduled") as aviso:
            r = self.client.post(f"/api/admin/requests/{sid}/reschedule", json=_body(cuando),
                                 cookies=_cookies(rol))
        return r, aviso


class TestDeskReschedule(_Case):

    def test_an_approved_appointment_moves_to_the_new_minute(self):
        viejo, nuevo = _minuto(5), _minuto(6, 10)
        sid = _aprobada("31666001", viejo)
        r, aviso = self._move(sid, nuevo)
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual(r.json()["solicitud"]["estado"], "aprobada")
        row = db_booking.get_booking_request(sid)
        self.assertEqual(row.get("turno_dt"), nuevo)
        ultimo = db_booking.appointment_events(sid)[-1]
        self.assertEqual((ultimo["kind"], ultimo["actor"]), ("reasignada", "mesa:mesa.reprograma"))
        aviso.assert_called_once()
        self.assertEqual(aviso.call_args.args[0]["turno_dt"], nuevo)

    def test_the_old_minute_is_free_for_someone_else(self):
        viejo, nuevo = _minuto(7), _minuto(8)
        sid = _aprobada("31666002", viejo)
        self.assertEqual(self._move(sid, nuevo)[0].status_code, 200)
        otro = _aprobada("31666003", viejo, apellido="Ocupa")
        self.assertEqual(db_booking.get_booking_request(otro).get("estado"), "aprobada")

    def test_a_minute_already_taken_is_refused(self):
        viejo, nuevo = _minuto(9), _minuto(10)
        sid = _aprobada("31666004", viejo)
        _aprobada("31666005", nuevo, apellido="Ocupa")
        r, aviso = self._move(sid, nuevo)
        self.assertEqual(r.status_code, 409, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("turno_dt"), viejo)
        aviso.assert_not_called()

    def test_the_same_minute_is_refused_without_a_fake_move(self):
        cuando = _minuto(16)
        sid = _aprobada("31666012", cuando)
        eventos = len(db_booking.appointment_events(sid))
        r, aviso = self._move(sid, cuando)
        self.assertEqual(r.status_code, 409, r.json())
        self.assertIn("ya está en ese horario", r.json()["error"])
        aviso.assert_not_called()
        self.assertEqual(len(db_booking.appointment_events(sid)), eventos)
        self.assertEqual(db_booking.get_booking_request(sid).get("turno_dt"), cuando)

    def test_a_past_target_is_refused(self):
        sid = _aprobada("31666006", _minuto(4))
        r, aviso = self._move(sid, _minuto(-1))
        self.assertEqual(r.status_code, 400, r.json())
        aviso.assert_not_called()

    def test_a_past_appointment_is_not_moved(self):
        sid = _aprobada("31666007", datetime.now(timezone.utc) - timedelta(hours=2))
        r, _ = self._move(sid, _minuto(3))
        self.assertEqual(r.status_code, 409, r.json())

    def test_a_cancelled_appointment_is_not_moved(self):
        sid = _aprobada("31666008", _minuto(11))
        with patch.object(notifications, "notify_cancelled"):
            self.client.post(f"/api/admin/requests/{sid}/cancel", json={}, cookies=_cookies())
        r, _ = self._move(sid, _minuto(12))
        self.assertEqual(r.status_code, 409, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("estado"), "cancelada")

    def test_an_appointment_with_attendance_marked_is_not_moved(self):
        cuando = _minuto(16)
        sid = _aprobada("31666012", cuando)
        db_booking.mark_attendance(sid, "presente", "mesa", exigir_no_futuro=False)
        r, aviso = self._move(sid, _minuto(17))
        self.assertEqual(r.status_code, 409, r.json())
        self.assertIn("asistencia", r.json()["error"])
        self.assertEqual(db_booking.get_booking_request(sid).get("turno_dt"), cuando)
        aviso.assert_not_called()

    def test_the_row_lock_rechecks_what_the_route_read_before(self):
        # The route reads the turno, then moves it; between the two a colleague may mark attendance or
        # the minute may pass. The move rechecks under the row lock (desk_move=True).
        from app.core import db
        NotMovable = db_booking.NotMovable
        a = _aprobada("31666013", _minuto(18))
        db_booking.mark_attendance(a, "presente", "mesa", exigir_no_futuro=False)
        with self.assertRaises(NotMovable) as cm:
            db_booking.reassign_appointment(a, _minuto(19), {"estado": "skip"}, actor="mesa:x",
                                            slot_capacity=1, desk_move=True)
        self.assertEqual(cm.exception.reason, "asistencia")
        b = _aprobada("31666014", _minuto(20))
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET overbooking = TRUE WHERE id = %s", (b,))
            conn.commit()
        with self.assertRaises(NotMovable) as cm:
            db_booking.reassign_appointment(b, _minuto(21), {"estado": "skip"}, actor="mesa:x",
                                            slot_capacity=1, desk_move=True)
        self.assertEqual(cm.exception.reason, "sobreturno")
        c = _aprobada("31666015", datetime.now(timezone.utc) - timedelta(hours=3))
        with self.assertRaises(NotMovable) as cm:
            db_booking.reassign_appointment(c, _minuto(22), {"estado": "skip"}, actor="mesa:x",
                                            slot_capacity=1, desk_move=True)
        self.assertEqual(cm.exception.reason, "pasado")
        d = _aprobada("31666017", _minuto(26))
        with patch.object(notifications, "notify_cancelled"):
            self.client.post(f"/api/admin/requests/{d}/cancel", json={}, cookies=_cookies())
        with self.assertRaises(NotMovable) as cm:
            db_booking.reassign_appointment(d, _minuto(27), {"estado": "skip"}, actor="mesa:x",
                                            slot_capacity=1, desk_move=True)
        self.assertEqual(cm.exception.reason, "inactivo")

    def test_a_move_to_another_day_answers_with_the_old_days_revision(self):
        viejo, nuevo = _minuto(23), _minuto(25)
        sid = _aprobada("31666016", viejo)
        r, _ = self._move(sid, nuevo)
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual(r.json().get("revision_dia"), viejo.strftime("%Y-%m-%d"))

    def test_no_session_is_401(self):
        sid = _aprobada("31666009", _minuto(13))
        r = self.client.post(f"/api/admin/requests/{sid}/reschedule", json=_body(_minuto(14)))
        self.assertEqual(r.status_code, 401)


class TestCancelLeavesTheAgenda(_Case):

    def test_a_desk_cancelled_appointment_is_gone_from_the_agenda_and_its_minute_is_free(self):
        cuando = _minuto(15)
        sid = _aprobada("31666010", cuando)
        with patch.object(notifications, "notify_cancelled"):
            r = self.client.post(f"/api/admin/requests/{sid}/cancel", json={}, cookies=_cookies())
        self.assertEqual(r.status_code, 200, r.json())
        futuros = db_booking.list_approved_future_for_doctor(None)
        self.assertNotIn(sid, [x["id"] for x in futuros])
        otro = _aprobada("31666011", cuando, apellido="Ocupa")
        self.assertEqual(db_booking.get_booking_request(otro).get("estado"), "aprobada")


if __name__ == "__main__":
    unittest.main()
