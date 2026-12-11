"""test_group_resched.py — the desk moves in one step the turnos that sit inside a closed agenda
(hospital meeting, 2026-11-25: «reprogramación en grupos»).

- `GET /api/admin/requests/group-reschedule` proposes, for each affected turno, the first free minute of
  the same service in the same center (any distance in the future, no 30-day cut), else the same
  service in another center, else «sin lugar»; two patients never get the same minute.
- `POST` of the same path runs each confirmed move through the single reschedule: event «reasignada»,
  approval notice with the new time and place, and a second click moves and notifies nobody twice.

The closure itself (the doctor's schedule answering `turno_medico_horario_cerrado`) is faked at the
`booking_capacity` boundary: what is under test is what the desk does with it.
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1")
_env.process_defaults(TURNOS_SKIP_HSI="1")
_env.process_defaults(TURNOS_ADMIN_PASS="group-resched-test-pass")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
config.ENV_PATH = ""

import _dbtest  # noqa: E402
from app.core import db, db_booking, tz  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.admin_panel import admin_appointments  # noqa: E402
from app.modules.turnos import booking_capacity  # noqa: E402
from app.modules.turnos import booking_horizon  # noqa: E402
from app.modules.turnos import booking_requests as bkr  # noqa: E402
from app.notifications import send as notifications  # noqa: E402
from app import main as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_group_resched",
                          seed=lambda: db_booking.get_booking_request(-1))

_SERVICIO = "medicina-general-riverside-clinic"
_CENTRO = "riverside-clinic"
_OTRO_SERVICIO = "medicina-general-lakeview-clinic"
_OTRO_CENTRO = "lakeview-clinic"
_CERRADA = "Dra Cierre"

HAVE_DB = False
DB_SKIP_REASON = ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _cookies(rol="admin", usuario="mesa.grupo"):
    return {"st_admin": admin_auth._mint_token(usuario, rol)}


def _minuto(dias, hora=9, minuto=0):
    base = (datetime.now(timezone.utc) + timedelta(days=dias)).astimezone(tz.tzinfo())
    return base.replace(hour=hora, minute=minuto, second=0, microsecond=0)


_DIA_CERRADO = _minuto(5).date()


def _closed(medico, turno_dt, row, medico_id=None, **kw):
    """The schedule answer: the doctor's agenda is closed on the closure's day, free anywhere else."""
    if medico == _CERRADA and turno_dt.astimezone(tz.tzinfo()).date() == _DIA_CERRADO:
        return None, "turno_medico_horario_cerrado"
    return {}, None


def _libre(dias, hora, medico="Dr Libre"):
    cuando = _minuto(dias, hora)
    return {"dia": cuando.strftime("%Y-%m-%d"), "hora": cuando.strftime("%H:%M"), "medico": medico}


def _aprobada(dni, hora, apellido="Cierre", medico=_CERRADA, servicio=_SERVICIO, centro=_CENTRO):
    sid = db_booking.create_booking_request(dni, "Nora", apellido, "1958-01-01", None, servicio, centro)
    db_booking.approve(sid, _minuto(5, hora), servicio_id=servicio, medico_asignado=medico,
                       centro_slug=centro)
    return sid


class _Case(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin DB de test")
        self.client = TestClient(app_module.app)
        # The database is shared by the module: what an earlier test left approved would take minutes.
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET status = 'cancelada' WHERE status = 'aprobada'")
            conn.commit()
        # The booking window of every agenda (a move looks twice as far); the tests of the far agenda
        # read 90 days → 180 unless one sets its own.
        self.ventana = 90
        window = patch.object(booking_horizon, "days_for", side_effect=lambda *a, **k: self.ventana)
        window.start()
        self.addCleanup(window.stop)
        serves = patch.object(bkr, "_doctor_serves_service", return_value=True)
        serves.start()
        self.addCleanup(serves.stop)
        patcher = patch.object(booking_capacity, "_doctor_appointment_in_schedule", side_effect=_closed)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _offers(self, por_servicio, lejos=None):
        """What the desk grid offers per service id (the rest offers nothing). `lejos` is what the agenda
        holds past the desk's window: it is only seen by a read that asked for the far horizon."""
        def fake(identity, qs):
            sid = (qs.get("servicio_id") or [""])[0]
            libres = list(por_servicio.get(sid, []))
            if booking_horizon._STAFF.get() > booking_horizon.STAFF_DAYS:
                libres += list((lejos or {}).get(sid, []))
            return {"libres": libres}
        patcher = patch.object(admin_appointments, "slots_data", side_effect=fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _proposal(self, *ids, rol="admin"):
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies(rol))
        self.assertEqual(r.status_code, 200, r.text)
        return {t["id"]: t for t in r.json()["turnos"] if t["id"] in ids}

    def _apply(self, moves, rol="admin"):
        with patch.object(notifications, "notify_rescheduled") as aviso:
            r = self.client.post("/api/admin/requests/group-reschedule", json={"movimientos": moves},
                                 cookies=_cookies(rol))
        return r, aviso


class TestProposal(_Case):

    def test_the_same_center_comes_first_even_far_away(self):
        sid = _aprobada("31777001", 9)
        # 45 days out: the 30-day rule of the patient's own reschedule does not apply here.
        self._offers({_SERVICIO: [_libre(45, 10)], _OTRO_SERVICIO: [_libre(6, 10)]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["servicio_id"], nuevo["nivel"]), (_SERVICIO, "mismo_centro"))
        self.assertEqual((nuevo["dia"], nuevo["hora"]), (_libre(45, 10)["dia"], "10:00"))

    def test_the_same_doctor_wins_a_tie_and_is_named_so(self):
        sid = _aprobada("31777002", 9)
        self._offers({_SERVICIO: [_libre(7, 10, "Dr Libre"), _libre(7, 10, _CERRADA)]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["medico"], nuevo["nivel"]), (_CERRADA, "mismo_medico"))

    def test_the_same_doctor_the_day_after_beats_another_doctor_days_before(self):
        # Usability 2026-11-26: the patients went 4 days EARLIER to another doctor while their own had
        # room the day after the closure. Order: same doctor (nearest the closed minute, after or
        # before), then another doctor of the service, then another center.
        sid = _aprobada("31777040", 9)
        self._offers({_SERVICIO: [_libre(1, 9, "Dr Libre"), _libre(6, 9, _CERRADA), _libre(2, 9, _CERRADA)],
                      _OTRO_SERVICIO: [_libre(5, 10, "Dr Lejos")]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["medico"], nuevo["dia"], nuevo["nivel"]),
                         (_CERRADA, _libre(6, 9)["dia"], "mismo_medico"))

    def test_the_same_doctor_before_the_closure_when_that_is_nearer(self):
        sid = _aprobada("31777041", 9)
        self._offers({_SERVICIO: [_libre(4, 9, _CERRADA), _libre(9, 9, _CERRADA), _libre(5, 11, "Dr Libre")]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["medico"], nuevo["dia"]), (_CERRADA, _libre(4, 9)["dia"]))

    def test_another_doctor_of_the_center_before_another_center(self):
        sid = _aprobada("31777042", 9)
        self._offers({_SERVICIO: [_libre(20, 9, "Dr Libre")], _OTRO_SERVICIO: [_libre(5, 10, "Dr Lejos")]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["medico"], nuevo["nivel"]), ("Dr Libre", "mismo_centro"))

    def test_another_center_only_when_the_center_has_no_room(self):
        sid = _aprobada("31777003", 9)
        self._offers({_SERVICIO: [], _OTRO_SERVICIO: [_libre(8, 11)]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["servicio_id"], nuevo["centro_slug"], nuevo["nivel"]),
                         (_OTRO_SERVICIO, _OTRO_CENTRO, "otro_centro"))

    def test_no_room_anywhere_is_sin_lugar(self):
        sid = _aprobada("31777004", 9)
        self._offers({})
        self.assertIsNone(self._proposal(sid)[sid]["nuevo"])

    def test_two_patients_never_get_the_same_minute(self):
        a, b = _aprobada("31777005", 9), _aprobada("31777006", 10)
        self._offers({_SERVICIO: [_libre(9, 10), _libre(9, 11)]})
        p = self._proposal(a, b)
        self.assertNotEqual((p[a]["nuevo"]["dia"], p[a]["nuevo"]["hora"]),
                            (p[b]["nuevo"]["dia"], p[b]["nuevo"]["hora"]))

    def test_a_turno_already_in_hsi_keeps_its_agenda(self):
        sid = _aprobada("31777007", 9)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET hsi_appointment_id = 'H1' WHERE id = %s", (sid,))
            conn.commit()
        self._offers({_SERVICIO: [_libre(7, 10, "Dr Libre")], _OTRO_SERVICIO: [_libre(7, 10)]})
        self.assertIsNone(self._proposal(sid)[sid]["nuevo"])
        self._offers({_SERVICIO: [_libre(7, 10, _CERRADA)]})
        self.assertEqual(self._proposal(sid)[sid]["nuevo"]["nivel"], "mismo_medico")

    def test_only_closed_turnos_are_affected(self):
        libre = _aprobada("31777008", 9, medico="Dr Otro")
        self._offers({_SERVICIO: [_libre(9, 10)]})
        self.assertNotIn(libre, self._proposal(libre))

    def test_the_strip_asks_only_the_number_and_the_list_has_no_proposal(self):
        sid = _aprobada("31777020", 9)
        self._offers({_SERVICIO: [_libre(7, 10)]})
        c = self.client.get("/api/admin/requests/group-reschedule?solo=total", cookies=_cookies())
        self.assertEqual(c.json()["total"], 1)
        self.assertNotIn("turnos", c.json())
        r = self.client.get("/api/admin/requests/group-reschedule", cookies=_cookies())
        fila = [t for t in r.json()["turnos"] if t["id"] == sid][0]
        self.assertIsNone(fila["nuevo"])

    def test_listing_the_turnos_writes_an_access_log_row(self):
        from app.core import access_log
        _aprobada("31777021", 9)
        with patch.object(access_log, "record_many") as rec:
            self.client.get("/api/admin/requests/group-reschedule", cookies=_cookies())
        rec.assert_called_once()
        self.assertEqual(rec.call_args.args[1], "solicitudes")
        self.assertTrue(rec.call_args.args[2])

    def test_a_doctor_session_gets_nothing(self):
        _aprobada("31777009", 9)
        r = self.client.get("/api/admin/requests/group-reschedule", cookies=_cookies("medico"))
        self.assertTrue(r.status_code in (401, 403) or r.json()["turnos"] == [])

    # ---- the closing wizard (product owner, 2026-11-26) ----

    def test_another_doctor_of_the_service_takes_it_without_a_conflict(self):
        sid = _aprobada("31777030", 9)
        self._offers({_SERVICIO: [_libre(7, 10, "Dr Libre")]})
        turno = self._proposal(sid)[sid]
        self.assertEqual((turno["nuevo"]["medico"], turno["nuevo"]["nivel"]), ("Dr Libre", "mismo_centro"))
        self.assertIsNone(turno["conflicto"])

    def test_past_the_desks_window_the_nearest_defined_agenda_is_proposed(self):
        sid = _aprobada("31777031", 9)
        lejano = _libre(booking_horizon.STAFF_DAYS + 30, 10, _CERRADA)
        self._offers({}, lejos={_SERVICIO: [lejano]})
        turno = self._proposal(sid)[sid]
        self.assertEqual((turno["nuevo"]["dia"], turno["nuevo"]["lejos"]), (lejano["dia"], True))
        self.assertIsNone(turno["conflicto"])

    def test_the_desks_window_wins_over_the_far_agenda(self):
        sid = _aprobada("31777032", 9)
        self._offers({_SERVICIO: [_libre(60, 10)]},
                     lejos={_SERVICIO: [_libre(booking_horizon.STAFF_DAYS + 5, 10, _CERRADA)]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["dia"], nuevo["lejos"]), (_libre(60, 10)["dia"], False))

    def test_sin_lugar_only_when_no_agenda_is_defined_and_it_is_a_conflict(self):
        sid = _aprobada("31777033", 9)
        self._offers({}, lejos={})
        turno = self._proposal(sid)[sid]
        self.assertIsNone(turno["nuevo"])
        self.assertEqual((turno["conflicto"], turno["opciones"]), ("sin_lugar", []))

    def test_a_30_day_window_reaches_day_50_but_not_day_70(self):
        self.ventana = 30
        cerca, lejos = _libre(50, 10, _CERRADA), _libre(70, 10, _CERRADA)
        sid = _aprobada("31777040", 9)
        self._offers({}, lejos={_SERVICIO: [cerca]})
        self.assertEqual(self._proposal(sid)[sid]["nuevo"]["dia"], cerca["dia"])
        sid2 = _aprobada("31777041", 9, apellido="Lejos")
        self._offers({}, lejos={_SERVICIO: [lejos]})
        turno = self._proposal(sid2)[sid2]
        self.assertIsNone(turno["nuevo"])
        self.assertEqual(turno["conflicto"], "sin_lugar")

    def test_a_90_day_window_reaches_180_days(self):
        self.ventana = 90
        dentro, fuera = _libre(175, 10, _CERRADA), _libre(185, 10, _CERRADA)
        sid = _aprobada("31777042", 9)
        self._offers({}, lejos={_SERVICIO: [dentro]})
        self.assertEqual(self._proposal(sid)[sid]["nuevo"]["dia"], dentro["dia"])
        sid2 = _aprobada("31777043", 9, apellido="Lejos")
        self._offers({}, lejos={_SERVICIO: [fuera]})
        self.assertIsNone(self._proposal(sid2)[sid2]["nuevo"])

    def test_another_center_is_a_conflict_the_desk_settles(self):
        sid = _aprobada("31777034", 9)
        self._offers({_OTRO_SERVICIO: [_libre(8, 11)]})
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies())
        turno = [t for t in r.json()["turnos"] if t["id"] == sid][0]
        self.assertEqual(turno["conflicto"], "otro_centro")
        self.assertEqual(r.json()["conflictos"], 1)

    def test_the_options_lead_with_the_proposal_and_never_offer_a_minute_proposed_to_another(self):
        a, b = _aprobada("31777035", 9), _aprobada("31777036", 10)
        self._offers({_SERVICIO: [_libre(7, 10), _libre(7, 11), _libre(8, 10), _libre(9, 10, "Dr Dos")]})
        p = self._proposal(a, b)
        for propio, otro in ((a, b), (b, a)):
            minutos = [(o["dia"], o["hora"], o["medico"]) for o in p[propio]["opciones"]]
            nuevo = p[propio]["nuevo"]
            self.assertEqual(minutos[0], (nuevo["dia"], nuevo["hora"], nuevo["medico"]))
            self.assertEqual(len(minutos), len(set(minutos)))
            ajeno = p[otro]["nuevo"]
            self.assertNotIn((ajeno["dia"], ajeno["hora"], ajeno["medico"]), minutos)
        # one per doctor and day: another day and another doctor are both there
        self.assertIn((_libre(8, 10)["dia"], "Dr Libre"), [(o["dia"], o["medico"]) for o in p[a]["opciones"]])
        self.assertIn("Dr Dos", [o["medico"] for o in p[a]["opciones"]])

    def test_the_wizard_asks_for_one_service_or_one_doctor(self):
        a = _aprobada("31777037", 9)
        b = _aprobada("31777038", 10, servicio=_OTRO_SERVICIO, centro=_OTRO_CENTRO)
        self._offers({})

        def ids(query):
            r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1&" + query, cookies=_cookies())
            return {t["id"] for t in r.json()["turnos"]}
        self.assertEqual(ids("servicio_id=" + _SERVICIO) & {a, b}, {a})
        self.assertEqual(ids("servicio_id=" + _OTRO_SERVICIO) & {a, b}, {b})
        c = self.client.get("/api/admin/requests/group-reschedule?solo=total&servicio_id=" + _SERVICIO,
                            cookies=_cookies())
        self.assertEqual(c.json()["total"], 1)
        from app.patient_web import catalog
        with patch.object(catalog, "doctor_by_id", return_value={"nombre": _CERRADA}):
            self.assertEqual(ids("medico_id=dra-cierre") & {a, b}, {a, b})
        with patch.object(catalog, "doctor_by_id", return_value={"nombre": "Dr Otro"}):
            self.assertEqual(ids("medico_id=dr-otro") & {a, b}, set())


class TestApply(_Case):

    def test_a_confirmed_move_goes_through_the_single_reschedule_and_notifies_once(self):
        sid = _aprobada("31777010", 9)
        nuevo = _libre(12, 10)
        self._offers({_SERVICIO: [nuevo]})
        move = {"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre", **{k: nuevo[k] for k in ("dia", "hora")}}
        r, aviso = self._apply([move])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "movido"}])
        row = db_booking.get_booking_request(sid)
        self.assertEqual(row["medico_asignado"], "Dr Libre")
        self.assertEqual(row["turno_dt"].astimezone(tz.tzinfo()).strftime("%Y-%m-%d %H:%M"),
                         nuevo["dia"] + " " + nuevo["hora"])
        ultimo = db_booking.appointment_events(sid)[-1]
        self.assertEqual((ultimo["kind"], ultimo["actor"]), ("reasignada", "mesa:mesa.grupo"))
        aviso.assert_called_once()
        # a second click: already out of the closure, nothing moves, nobody is told again
        r2, aviso2 = self._apply([move])
        self.assertEqual(r2.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        aviso2.assert_not_called()

    def test_a_move_to_another_center_changes_service_and_center(self):
        sid = _aprobada("31777011", 10)
        nuevo = _libre(13, 11, "Dr Lakeview")
        self._offers({_OTRO_SERVICIO: [nuevo]})
        r, aviso = self._apply([{"id": sid, "servicio_id": _OTRO_SERVICIO, "medico": "Dr Lakeview",
                                 "dia": nuevo["dia"], "hora": nuevo["hora"]}])
        self.assertEqual(r.status_code, 200, r.text)
        row = db_booking.get_booking_request(sid)
        self.assertEqual((row["servicio_id"], row["centro_slug"]), (_OTRO_SERVICIO, _OTRO_CENTRO))
        self.assertEqual(aviso.call_args.args[0]["centro_slug"], _OTRO_CENTRO)

    def test_a_turno_outside_any_closure_is_not_moved(self):
        sid = _aprobada("31777012", 11, medico="Dr Otro")
        nuevo = _libre(14, 10)
        r, aviso = self._apply([{"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre",
                                 "dia": nuevo["dia"], "hora": nuevo["hora"]}])
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        aviso.assert_not_called()

    def test_a_taken_minute_is_reported_and_leaves_the_turno_where_it_was(self):
        sid = _aprobada("31777013", 12)
        ocupado = _minuto(15, 10)
        otro = db_booking.create_booking_request("31777014", "Ana", "Ocupa", "1958-01-01", None, _SERVICIO, _CENTRO)
        db_booking.approve(otro, ocupado, servicio_id=_SERVICIO, centro_slug=_CENTRO)
        r, aviso = self._apply([{"id": sid, "servicio_id": _SERVICIO, "medico": _CERRADA,
                                 "dia": ocupado.strftime("%Y-%m-%d"), "hora": "10:00"}])
        self.assertEqual(r.json()["resultados"][0]["estado"], "error")
        self.assertEqual(db_booking.get_booking_request(sid)["medico_asignado"], _CERRADA)
        aviso.assert_not_called()

    def test_the_same_id_twice_in_one_request_moves_and_notifies_once(self):
        sid = _aprobada("31777015", 9)
        nuevo = _libre(16, 10)
        self._offers({_SERVICIO: [nuevo]})
        move = {"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre", "dia": nuevo["dia"], "hora": nuevo["hora"]}
        r, aviso = self._apply([move, dict(move)])
        self.assertEqual([x["estado"] for x in r.json()["resultados"]], ["movido", "ya_movido"])
        aviso.assert_called_once()

    def test_a_malformed_id_is_an_error_not_a_500(self):
        r, aviso = self._apply([{"id": [1]}, {"id": {"a": 1}}, {"id": True}, {}])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([x["estado"] for x in r.json()["resultados"]], ["error"] * 4)
        aviso.assert_not_called()

    def test_a_forged_destination_is_refused(self):
        sid = _aprobada("31777016", 9)
        self._offers({_SERVICIO: [_libre(17, 10)]})
        ajeno = _libre(17, 15)  # a minute the server never offered
        r, aviso = self._apply([{"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre",
                                 "dia": ajeno["dia"], "hora": ajeno["hora"]}])
        self.assertEqual(r.json()["resultados"][0]["estado"], "error")
        r2, _ = self._apply([{"id": sid, "servicio_id": "servicio-que-no-existe", "medico": "Dr Libre",
                              "dia": ajeno["dia"], "hora": "10:00"}])
        self.assertEqual(r2.json()["resultados"][0]["estado"], "error")
        self.assertEqual(db_booking.get_booking_request(sid)["medico_asignado"], _CERRADA)
        aviso.assert_not_called()

    def test_a_free_minute_without_doctor_keeps_the_turnos_doctor(self):
        sid = _aprobada("31777017", 9)
        nuevo = _libre(18, 10, "")
        self._offers({_SERVICIO: [nuevo]})
        p = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual(p["medico"], _CERRADA)

    def test_two_doctors_in_the_same_minute_go_to_different_patients(self):
        a, b = _aprobada("31777018", 9), _aprobada("31777019", 10)
        self._offers({_SERVICIO: [_libre(19, 10, "Dr Uno"), _libre(19, 10, "Dr Dos")]})
        p = self._proposal(a, b)
        self.assertEqual({p[a]["nuevo"]["medico"], p[b]["nuevo"]["medico"]}, {"Dr Uno", "Dr Dos"})

    def test_a_minute_of_another_center_without_doctor_is_sin_lugar_and_never_blanks_the_doctor(self):
        sid = _aprobada("31777022", 9)
        sin_medico = _libre(20, 10, "")
        self._offers({_SERVICIO: [], _OTRO_SERVICIO: [sin_medico]})
        self.assertIsNone(self._proposal(sid)[sid]["nuevo"])
        # a forged confirmation of that same minute is refused too: the turno keeps its doctor
        r, aviso = self._apply([{"id": sid, "servicio_id": _OTRO_SERVICIO, "medico": "",
                                 "dia": sin_medico["dia"], "hora": sin_medico["hora"]}])
        self.assertEqual(r.json()["resultados"][0]["estado"], "error")
        row = db_booking.get_booking_request(sid)
        self.assertEqual((row["medico_asignado"], row["servicio_id"]), (_CERRADA, _SERVICIO))
        aviso.assert_not_called()

    def test_a_minute_of_another_center_with_doctor_is_still_proposed(self):
        sid = _aprobada("31777023", 9)
        self._offers({_SERVICIO: [], _OTRO_SERVICIO: [_libre(20, 10, ""), _libre(21, 10, "Dr Lakeview")]})
        nuevo = self._proposal(sid)[sid]["nuevo"]
        self.assertEqual((nuevo["medico"], nuevo["servicio_id"]), ("Dr Lakeview", _OTRO_SERVICIO))

    def test_a_repeated_confirmation_from_a_stale_read_moves_and_notifies_once(self):
        # Two clicks that both read the turno at its old minute (two processes: the in-process lock and the
        # affected() re-read do not see each other): the database refuses the second move.
        sid = _aprobada("31777024", 9)
        nuevo = _libre(22, 10)
        self._offers({_SERVICIO: [nuevo]})
        move = {"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre", "dia": nuevo["dia"], "hora": nuevo["hora"]}
        viejo = db_booking.get_booking_request(sid)
        from app.modules.turnos import group_resched
        with patch.object(notifications, "notify_rescheduled") as aviso:
            r1 = self.client.post("/api/admin/requests/group-reschedule", json={"movimientos": [move]}, cookies=_cookies())
            # the second process still sees the turno inside the closure
            with patch.object(group_resched, "affected", return_value=[(viejo, admin_appointments._service(_SERVICIO))]):
                r2 = self.client.post("/api/admin/requests/group-reschedule", json={"movimientos": [move]}, cookies=_cookies())
        self.assertEqual(r1.json()["resultados"], [{"id": sid, "estado": "movido"}])
        self.assertEqual(r2.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        aviso.assert_called_once()

    def test_the_store_refuses_a_move_from_a_minute_the_turno_has_left(self):
        # The database's own guard (row lock + compare-and-set), reached when two processes pass every
        # read-side check: the second move is refused inside the transaction, nothing is written.
        sid = _aprobada("31777025", 9)
        viejo = db_booking.get_booking_request(sid)["turno_dt"]
        db_booking.reassign_appointment(sid, _minuto(23, 10), desk_move=True, esperado_dt=viejo)
        with self.assertRaises(db_booking.NotMovable) as ctx:
            db_booking.reassign_appointment(sid, _minuto(24, 10), desk_move=True, esperado_dt=viejo)
        self.assertEqual(ctx.exception.reason, "ya_movido")
        self.assertEqual(db_booking.get_booking_request(sid)["turno_dt"], _minuto(23, 10))
        self.assertEqual([e["kind"] for e in db_booking.appointment_events(sid)].count("reasignada"), 1)

    # ---- the closing wizard (product owner, 2026-11-26) ----

    def test_a_move_past_the_desks_window_is_accepted(self):
        sid = _aprobada("31777040", 9)
        lejano = _libre(booking_horizon.STAFF_DAYS + 30, 10, _CERRADA)
        self._offers({}, lejos={_SERVICIO: [lejano]})
        r, aviso = self._apply([{"id": sid, "servicio_id": _SERVICIO, "medico": _CERRADA,
                                 "dia": lejano["dia"], "hora": lejano["hora"]}])
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "movido"}], r.text)
        self.assertEqual(db_booking.get_booking_request(sid)["turno_dt"].astimezone(tz.tzinfo())
                         .strftime("%Y-%m-%d %H:%M"), lejano["dia"] + " " + lejano["hora"])
        aviso.assert_called_once()

    def test_two_moves_of_one_request_never_land_on_the_same_minute(self):
        a, b = _aprobada("31777041", 9), _aprobada("31777042", 10)
        nuevo = _libre(25, 10)
        self._offers({_SERVICIO: [nuevo]})
        move = {"servicio_id": _SERVICIO, "medico": "Dr Libre", "dia": nuevo["dia"], "hora": nuevo["hora"]}
        r, aviso = self._apply([{"id": a, **move}, {"id": b, **move}])
        self.assertEqual([x["estado"] for x in r.json()["resultados"]], ["movido", "error"])
        self.assertEqual(r.json()["movidos"], 1)
        aviso.assert_called_once()
        cuando = {db_booking.get_booking_request(x)["turno_dt"] for x in (a, b)}
        self.assertEqual(len(cuando), 2)

    def test_cancelling_in_the_row_tells_the_patient_once(self):
        sid = _aprobada("31777043", 9)
        self._offers({})
        with patch.object(notifications, "notify_cancelled") as cancelado:
            r, aviso = self._apply([{"id": sid, "accion": "cancelar"}])
            r2, _ = self._apply([{"id": sid, "accion": "cancelar"}])
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "cancelado"}], r.text)
        self.assertEqual((r.json()["cancelados"], r.json()["movidos"]), (1, 0))
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "cancelada")
        self.assertEqual(r2.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        cancelado.assert_called_once()
        aviso.assert_not_called()

    def test_keeping_the_turno_makes_it_an_overbooking_and_tells_nobody(self):
        sid = _aprobada("31777044", 9)
        self._offers({})
        antes = db_booking.get_booking_request(sid)["turno_dt"]
        with patch.object(notifications, "notify_cancelled") as cancelado:
            r, aviso = self._apply([{"id": sid, "accion": "dejar"}])
            r2, _ = self._apply([{"id": sid, "accion": "dejar"}])
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "sobreturno"}], r.text)
        self.assertEqual(r.json()["dejados"], 1)
        row = db_booking.get_booking_request(sid)
        self.assertEqual((row["estado"], row["turno_dt"], bool(row["sobreturno"])), ("aprobada", antes, True))
        ultimo = db_booking.appointment_events(sid)[-1]
        self.assertEqual((ultimo["kind"], ultimo["actor"]), ("sobreturno", "mesa.grupo"))
        # out of the closure's list for good: a second click finds nothing to do
        self.assertEqual(r2.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        self.assertNotIn(sid, self._proposal(sid))
        aviso.assert_not_called()
        cancelado.assert_not_called()

    def test_an_unknown_action_is_an_error_and_changes_nothing(self):
        sid = _aprobada("31777045", 9)
        r, aviso = self._apply([{"id": sid, "accion": "borrar"}])
        self.assertEqual(r.json()["resultados"][0]["estado"], "error")
        self.assertEqual(db_booking.get_booking_request(sid)["estado"], "aprobada")
        aviso.assert_not_called()

    def test_empty_or_forbidden(self):
        self.assertEqual(self._apply([])[0].status_code, 400)
        self.assertIn(self._apply([{"id": 1}], rol="medico")[0].status_code, (401, 403))


_HORARIO = "Dra Horario"


def _new_hours(medico, turno_dt, row, medico_id=None, **kw):
    """The schedule answer after the doctor's hours were changed: her turnos of that day are outside."""
    if medico == _HORARIO and turno_dt.astimezone(tz.tzinfo()).date() == _DIA_CERRADO:
        return None, "turno_medico_fuera_de_agenda"
    return {}, None


def _was_inside(medico, turno_dt, row, medico_id=None):
    """Only the 9 o'clock turno sat in the hours that ended; the 17 o'clock one never was in any."""
    return turno_dt.astimezone(tz.tzinfo()).hour == 9


class TestTurnosTheNewHoursLeftOutside(_Case):
    """Usability I5, 2026-11-27: hours changed from a date leave booked patients outside; the same wizard
    lists and moves them. Which turnos those are is `booking_capacity.left_by_schedule_change`, faked here
    as the closure is (its own proof: tests/test_schedule_dates.py)."""

    def setUp(self):
        super().setUp()
        for name, fake in (("_doctor_appointment_in_schedule", _new_hours),
                           ("left_by_schedule_change", _was_inside)):
            patcher = patch.object(booking_capacity, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_turno_of_the_old_hours_is_listed_with_its_cause_and_a_proposal(self):
        sid = _aprobada("31777060", 9, medico=_HORARIO)
        self._offers({_SERVICIO: [_libre(6, 10, _HORARIO)]})
        turno = self._proposal(sid)[sid]
        self.assertEqual(turno["causa"], "horario")
        self.assertEqual(turno["nuevo"]["nivel"], "mismo_medico")

    def test_the_counter_says_how_many_the_hours_left_outside(self):
        _aprobada("31777063", 9, medico=_HORARIO)
        c = self.client.get("/api/admin/requests/group-reschedule?solo=total", cookies=_cookies()).json()
        self.assertGreaterEqual(c["total"], c["fuera_de_horario"])
        self.assertGreaterEqual(c["fuera_de_horario"], 1)

    def test_a_turno_that_never_was_inside_any_hours_is_not_listed(self):
        fuera = _aprobada("31777061", 17, medico=_HORARIO)
        self._offers({_SERVICIO: [_libre(6, 10, _HORARIO)]})
        self.assertNotIn(fuera, self._proposal(fuera))

    def test_the_move_goes_through_the_same_reschedule_and_notifies_once(self):
        sid = _aprobada("31777062", 9, medico=_HORARIO)
        nuevo = _libre(6, 10, _HORARIO)
        self._offers({_SERVICIO: [nuevo]})
        move = {"id": sid, "servicio_id": _SERVICIO, "medico": _HORARIO, "dia": nuevo["dia"], "hora": nuevo["hora"]}
        r, aviso = self._apply([move])
        self.assertEqual(r.json()["resultados"], [{"id": sid, "estado": "movido"}])
        self.assertEqual(db_booking.appointment_events(sid)[-1]["kind"], "reasignada")
        aviso.assert_called_once()
        r2, aviso2 = self._apply([move])
        self.assertEqual(r2.json()["resultados"], [{"id": sid, "estado": "ya_movido"}])
        aviso2.assert_not_called()

    def test_a_patient_the_new_hours_left_outside_carries_the_phone_to_call(self):
        """The wizard's «Sin aviso, llamar:» stood by a name with no number on this path (2026-11-27):
        a turno listed for its hours brings the phone, the record or neither, as a closed one does."""
        def fuera(dni, contacto):
            sid = db_booking.create_booking_request(dni, "Nora", "Horario", "1958-01-01", contacto, _SERVICIO, _CENTRO)
            db_booking.approve(sid, _minuto(5, 9, int(dni[-1]) * 10), servicio_id=_SERVICIO,
                               medico_asignado=_HORARIO, centro_slug=_CENTRO)
            return sid
        con_tel, sin_tel = fuera("31777071", "2254 51-9876"), fuera("31777072", "nora@example.org")
        self._offers({_SERVICIO: [_libre(6, 10, _HORARIO), _libre(6, 11, _HORARIO)]})
        from app.modules.turnos import group_resched
        with patch.object(group_resched, "_channels", return_value=[]):
            turnos = self._proposal(con_tel, sin_tel)
        self.assertEqual([turnos[con_tel]["causa"], turnos[sin_tel]["causa"]], ["horario", "horario"])
        self.assertEqual(turnos[con_tel]["telefono"], "2254 51-9876")
        self.assertIsNone(turnos[sin_tel]["telefono"])
        self.assertEqual(turnos[sin_tel]["dni"], "31777072")


class ClosedTurnosKeepTheirCause(_Case):
    def test_a_closed_day_is_cierre(self):
        sid = _aprobada("31777063", 9)
        self._offers({_SERVICIO: [_libre(9, 10)]})
        self.assertEqual(self._proposal(sid)[sid]["causa"], "cierre")


class TestTheNoticeBeforeTheButton(_Case):
    """Usability, 2026-11-26: before «Mover y avisar» the desk reads where each notice goes and the
    message itself — built by the code that sends it, not a copy."""

    def _channels(self, email=None, phone=False, wa=False):
        from app.notifications import otp_send
        for target, value in ((notifications, ("_destination_email", lambda row: email)),
                              (notifications, ("_destination_phone", lambda row: "2254000000" if phone else None)),
                              (otp_send, ("wa_provider", lambda: "meta" if wa else None)),
                              (otp_send, ("notificacion_permitida", lambda tel: True))):
            p = patch.object(target, value[0], side_effect=value[1])
            p.start()
            self.addCleanup(p.stop)

    def test_each_row_says_where_its_notice_goes(self):
        sid = _aprobada("31777101", 9)
        self._offers({_SERVICIO: [_libre(12, 10)]})
        self._channels()
        # The patient reads as in the calendar and the day's list: first name, then last name.
        self.assertEqual(self._proposal(sid)[sid]["paciente"], "Nora Cierre")
        self.assertEqual(self._proposal(sid)[sid]["avisos"], [])
        self._channels(email="nora@example.org", phone=True, wa=False)
        self.assertEqual(self._proposal(sid)[sid]["avisos"], ["email"])
        self._channels(email="nora@example.org", phone=True, wa=True)
        self.assertEqual(self._proposal(sid)[sid]["avisos"], ["email", "whatsapp"])

    def test_a_patient_no_notice_reaches_carries_the_phone_to_call(self):
        """Usability round 4, 2026-11-27: the last step lists whom to call, so the row nobody can be
        written to brings its phone; a row with a channel never does, nor one whose contact is an email."""
        def aprobada(dni, hora, contacto):
            sid = db_booking.create_booking_request(dni, "Nora", "Llamar", "1958-01-01", contacto, _SERVICIO, _CENTRO)
            db_booking.approve(sid, _minuto(5, hora), servicio_id=_SERVICIO, medico_asignado=_CERRADA,
                               centro_slug=_CENTRO)
            return sid
        con_tel = aprobada("31777103", 9, "2254 51-1234")
        con_mail = aprobada("31777104", 10, "nora@example.org")
        con_palabra = aprobada("31777105", 11, "vecina del 2B")
        self._offers({_SERVICIO: [_libre(12, 10), _libre(12, 11), _libre(12, 12)]})
        self._channels()
        turnos = self._proposal(con_tel, con_mail, con_palabra)
        self.assertIsNone(turnos[con_palabra]["telefono"], "a loose word is not a number to dial")
        self.assertEqual(turnos[con_tel]["avisos"], [])
        self.assertEqual(turnos[con_tel]["telefono"], "2254 51-1234")
        self.assertIsNone(turnos[con_mail]["telefono"])
        # With no notice and no phone the wizard links the patient's record: the row names the person.
        self.assertEqual(turnos[con_mail]["dni"], "31777104")
        self._channels(email="nora@example.org", phone=True, wa=True)
        self.assertNotIn("telefono", self._proposal(con_tel)[con_tel])

    def test_the_sample_is_the_message_the_move_sends(self):
        from app.notifications import otp_send
        sid = _aprobada("31777102", 9, apellido="Muestra")
        nuevo = _libre(12, 10)
        self._offers({_SERVICIO: [nuevo]})
        self._channels(email="nora@example.org", phone=True, wa=True)
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies())
        muestra = next(m for m in r.json()["muestras"] if m["accion"] == "mover")
        self.assertEqual(muestra["id"], sid)
        # The sample names the very option it is for, as the confirmation would send it.
        self.assertEqual({k: muestra[k] for k in ("servicio_id", "dia", "hora")},
                         {"servicio_id": _SERVICIO, "dia": nuevo["dia"], "hora": nuevo["hora"]})
        self.assertIn("10:00", muestra["despues"])
        self.assertIn("09:00", muestra["antes"])
        move = {"id": sid, "servicio_id": _SERVICIO, "medico": "Dr Libre", **{k: nuevo[k] for k in ("dia", "hora")}}
        with patch.object(notifications.mail, "send") as correo, \
                patch.object(otp_send, "enviar_notificacion") as wa:
            res = self.client.post("/api/admin/requests/group-reschedule", json={"movimientos": [move]},
                                   cookies=_cookies())
        self.assertEqual(res.json()["resultados"], [{"id": sid, "estado": "movido"}])
        to, subject, text = correo.call_args.args[:3]
        self.assertEqual((to, subject), ("nora@example.org", muestra["subject"]))
        # Every line of the sample is in the sent email, in its order; the email adds only the
        # per-appointment links (calendar, interview) the sample leaves out.
        enviadas = text.split("\n")
        pos = 0
        for linea in muestra["text"].split("\n"):
            pos = enviadas.index(linea, pos) + 1
        self.assertIn(muestra["despues"], muestra["text"])
        self.assertEqual(wa.call_args.args[1], muestra["whatsapp"])

    def test_the_sample_of_a_cancellation_is_the_message_the_cancel_sends(self):
        # Usability round 5 (2026-11-27): with «Cancelar» chosen the wizard showed the text of the
        # move. A conflict — the row the desk may cancel — carries its cancellation too, built by the
        # code that sends it.
        from app.notifications import otp_send
        sid = _aprobada("31777111", 9, apellido="Muestra")
        self._offers({_OTRO_SERVICIO: [_libre(12, 10)]})
        self._channels(email="nora@example.org", phone=True, wa=True)
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies())
        todas = [m for m in r.json()["muestras"] if m["id"] == sid]
        muestra = next(m for m in todas if m["accion"] == "cancelar")
        mover = next(m for m in todas if m["accion"] == "mover")
        self.assertNotIn("despues", muestra)
        self.assertEqual(muestra["antes"], mover["antes"])
        self.assertNotEqual((muestra["subject"], muestra["text"]), (mover["subject"], mover["text"]))
        with patch.object(notifications.mail, "send") as correo, \
                patch.object(otp_send, "enviar_notificacion") as wa:
            res = self.client.post("/api/admin/requests/group-reschedule",
                                   json={"movimientos": [{"id": sid, "accion": "cancelar"}]}, cookies=_cookies())
        self.assertEqual(res.json()["resultados"], [{"id": sid, "estado": "cancelado"}])
        to, subject, text = correo.call_args.args[:3]
        self.assertEqual((to, subject, text), ("nora@example.org", muestra["subject"], muestra["text"]))
        self.assertEqual(wa.call_args.args[1], muestra["whatsapp"])

    def test_the_cancellation_sample_is_of_a_conflict_however_many_turnos_have_a_place(self):
        # The samples of the moves are of the first turnos with a place; the conflict comes after them
        # in the list and still has its cancellation. A turno with a place is never cancelled here.
        con_lugar = [_aprobada("3177712%d" % i, 9 + i, apellido="Lugar") for i in range(4)]
        self._offers({_SERVICIO: [_libre(12 + i, 10) for i in range(4)]})
        self._channels(email="nora@example.org")
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies()).json()
        self.assertFalse([m for m in r["muestras"] if m["accion"] == "cancelar"])
        self.assertLessEqual(len({m["id"] for m in r["muestras"]}), 3)
        self.assertTrue({m["id"] for m in r["muestras"]} <= set(con_lugar))
        self._offers({}, lejos={})
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies()).json()
        self.assertEqual({m["accion"] for m in r["muestras"]}, {"cancelar"})
        self.assertEqual(len(r["muestras"]), 3)

    def test_every_option_of_a_row_has_its_own_sample(self):
        # The desk may pick another option in the row: the preview is of that day, hour and doctor.
        sid = _aprobada("31777112", 9, apellido="Muestra")
        self._offers({_SERVICIO: [_libre(12, 10), _libre(13, 11), _libre(14, 12, medico="Dr Dos")]})
        self._channels(email="nora@example.org")
        r = self.client.get("/api/admin/requests/group-reschedule?propuesta=1", cookies=_cookies())
        turno = next(t for t in r.json()["turnos"] if t["id"] == sid)
        clave = lambda x: (x["servicio_id"], x.get("medico"), x["dia"], x["hora"])  # noqa: E731
        esperadas = {clave(o) for o in [turno["nuevo"], *turno.get("opciones", [])]}
        mover = [m for m in r.json()["muestras"] if m["id"] == sid and m["accion"] == "mover"]
        self.assertEqual({clave(m) for m in mover}, esperadas)
        self.assertEqual(len(mover), len(esperadas))
        for m in mover:
            self.assertIn(m["despues"], m["text"])
        self.assertEqual(len({m["text"] for m in mover}), len(mover))


if __name__ == "__main__":
    unittest.main()
