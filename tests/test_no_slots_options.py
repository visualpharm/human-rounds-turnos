"""«Ahora no hay turnos» (contraparte técnica, hospital, 2026-10-17): the empty wizard grid
says when turnos appear again (from the booking horizon and the real
schedules), whom to call, and the patient's own case text reaches the desk."""

import datetime
import os
import unittest
from unittest import mock

from app.patient_web import patient_site_router, site_availability, site_catalog, site_centers, site_page_service
from app.patient_web import site_slot_lines

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Monday 2026-07-06, 07:00 ART.
_LUNES = datetime.datetime(2026, 7, 6, 7, 0)
_MARTES = {"dias": [2], "desde": "08:00", "hasta": "10:00", "cada_min": 20}


def _service(agenda, **extra):
    return dict({"id": "svc-x", "nombre": "Medicina general", "centro": "caps-x",
                 "modo": "turno", "agenda": agenda}, **extra)


class TestNextOpening(unittest.TestCase):
    def test_date_is_the_first_hidden_slot_minus_the_horizon(self):
        # Horizon 3 days (today + 2): Tuesday 07-07 is inside, so close it;
        # the next Tuesday 07-14 opens 3-1 = 2 days before, Sunday 07-12.
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 3,
                      "excepciones": [{"fecha": "2026-07-07", "tipo": "cerrado"}]})
        self.assertEqual(site_availability._agenda_slots(s["agenda"], now=_LUNES, service=s), [])
        self.assertEqual(site_availability._next_opening(s, now=_LUNES),
                         {"estado": "fecha", "dia": "2026-07-12", "hora": ""})

    def test_opening_time_travels_with_the_date(self):
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 3, "apertura_turnos": "08:00",
                      "excepciones": [{"fecha": "2026-07-07", "tipo": "cerrado"}]})
        self.assertEqual(site_availability._next_opening(s, now=_LUNES),
                         {"estado": "fecha", "dia": "2026-07-12", "hora": "08:00"})

    def test_a_slot_that_opens_later_today_says_today(self):
        # Horizon 2 with an 08:00 opening: at 07:00 only today counts, the
        # Tuesday slot enters the window today at 08:00.
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 2, "apertura_turnos": "08:00"})
        self.assertEqual(site_availability._next_opening(s, now=_LUNES),
                         {"estado": "fecha", "dia": "2026-07-06", "hora": "08:00"})

    def test_no_future_web_slot_says_so_without_a_date(self):
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0, "reservado": 3})]})
        self.assertEqual(site_availability._next_opening(s, now=_LUNES), {"estado": "sin_fechas"})

    def test_walk_in_and_no_schedule_omit_the_line(self):
        walkin = _service({"franjas": [_MARTES]}, modo="walkin")
        self.assertIsNone(site_availability._next_opening(walkin, now=_LUNES))
        self.assertIsNone(site_availability._no_slots_info(walkin, now=_LUNES))
        sin_agenda = _service({})
        with mock.patch.object(site_catalog, "_doctors", return_value=[]):
            self.assertIsNone(site_availability._next_opening(sin_agenda, now=_LUNES))


class TestNextDayLine(unittest.TestCase):
    """Usability round 14, J2: the calendar greyed the days past the patient
    window without a word — the line under it names the first of them and
    when it opens."""

    def setUp(self):
        from app.core import i18n
        from app.patient_web import site_base
        _, self._tok = i18n.bind_lang("es")
        self._i18n = i18n
        patcher = mock.patch.object(site_base, "_today_art", return_value=_LUNES.date())
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._i18n.unbind(self._tok)

    def test_names_the_first_greyed_day_and_its_opening(self):
        # Horizon 3 days: Tuesday 07-07 is on the grid, Tuesday 07-14 opens on Sunday 07-12.
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 3, "apertura_turnos": "08:00"})
        block = {"medico": "", "turnos": [{"dia": "2026-07-07", "hora": "08:00"}]}
        line = site_slot_lines._next_day_line(s, block, now=_LUNES)
        self.assertEqual(line["para"], "2026-07-14")
        self.assertEqual(line["texto"],
                         "Podés elegir hasta el martes 7 de julio. "
                         "Los turnos del martes 14 de julio se habilitan el domingo 12 de julio, 08:00.")

    def test_tomorrow_is_named_by_its_date(self):
        # «Los turnos del mañana, martes 7» was not a sentence
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 1, "apertura_turnos": "20:00"})
        line = site_slot_lines._next_day_line(s, {"medico": "", "turnos": []}, now=_LUNES)
        self.assertIsNotNone(line)
        self.assertEqual(line["para"], "2026-07-07")
        self.assertTrue(line["texto"].startswith("Los turnos del martes 7 de julio se habilitan "), line["texto"])

    def test_an_opening_tomorrow_names_its_month(self):
        # usability round 15, J5: «se habilitan mañana, lunes 30.» left the month out
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 8, "apertura_turnos": "08:00"})
        block = {"medico": "", "turnos": [{"dia": "2026-07-07", "hora": "08:00"}]}
        line = site_slot_lines._next_day_line(s, block, now=_LUNES)
        self.assertEqual(line["texto"],
                         "Podés elegir hasta el martes 7 de julio. "
                         "Los turnos del martes 14 de julio se habilitan mañana, martes 7 de julio, 08:00.")

    def test_a_day_already_on_the_grid_says_nothing(self):
        s = _service({"franjas": [_MARTES], "dias_anticipacion": 3})
        block = {"medico": "", "turnos": [{"dia": "2026-07-21", "hora": "08:00"}]}
        self.assertIsNone(site_slot_lines._next_day_line(s, block, now=_LUNES))

    def test_no_schedule_says_nothing(self):
        walkin = _service({"franjas": [_MARTES]}, modo="walkin")
        self.assertIsNone(site_slot_lines._next_day_line(walkin, {"turnos": []}, now=_LUNES))

    def test_one_doctors_window_names_the_doctor_and_the_others_reach(self):
        # usability round 19, J2: «Podés elegir hasta el jueves 10» read as the
        # whole service while others offered days until the 28th
        block = {"medico": "DIANA PEREZ", "medico_id": "perez-diana",
                 "turnos": [{"dia": "2026-07-07", "hora": "08:00"}, {"dia": "2026-07-09", "hora": "08:00"}]}
        line = {"para": "2026-07-14", "texto": "Podés elegir hasta el jueves 9 de julio. X.", "abre": "X."}
        out = site_slot_lines._others_until_line(line, block, "2026-07-20")
        self.assertEqual(out["texto"], "Con Diana Perez podés elegir hasta el jueves 9 de julio. "
                                       "Con otro profesional, hasta el lunes 20 de julio.")
        self.assertTrue(out["otros"])
        self.assertEqual(out["despues"], "X.")
        # with no opening line the window still says both
        self.assertTrue(site_slot_lines._others_until_line(None, block, "2026-07-20")["otros"])

    def test_others_ending_sooner_or_an_unnamed_grid_keep_the_line(self):
        block = {"medico": "Diana Perez", "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}
        line = {"texto": "Podés elegir hasta el jueves 9 de julio."}
        self.assertIs(site_slot_lines._others_until_line(line, block, "2026-07-09"), line)
        self.assertIs(site_slot_lines._others_until_line(line, block, None), line)
        self.assertIs(site_slot_lines._others_until_line(line, dict(block, medico=""), "2026-07-20"), line)


class TestRequestWithOrderKeepsItsDoor(unittest.TestCase):
    """Kinesiología (2026-11-16): a service that takes the request WITH a
    referral never says «No hay turnos disponibles» — its wizard takes the
    order and the center sets the date, slots or not."""

    def _cell(self):
        return {"kind": "solicitud", "sort": "2", "v": "Sacar turno"}

    def test_a_plain_request_learns_when_turnos_open(self):
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0})]}, modo="solicitud")
        with mock.patch.object(site_availability, "_habilita", return_value={"estado": "sin_fechas"}):
            self.assertEqual(site_availability._with_opening(self._cell(), s)["habilita"],
                             {"estado": "sin_fechas"})

    def test_a_request_with_order_keeps_sacar_turno(self):
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0})]}, modo="solicitud_con_orden")
        with mock.patch.object(site_availability, "_habilita", return_value={"estado": "sin_fechas"}):
            self.assertNotIn("habilita", site_availability._with_opening(self._cell(), s))
            plain = _service({"franjas": [_MARTES]}, modo="solicitud", id="svc-y")
            self.assertNotIn("habilita", site_availability._group_opening([plain, s], self._cell()))

    def test_a_request_with_order_still_says_a_known_opening_date(self):
        # only the date-less «No hay turnos» is the dead end; a real date stays
        # (and with it the row's remedies), review of 2026-11-16
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0})]}, modo="solicitud_con_orden")
        fecha = {"estado": "fecha", "dia": "2026-12-01", "hora": "08:00"}
        with mock.patch.object(site_availability, "_habilita", return_value=fecha):
            self.assertEqual(site_availability._with_opening(self._cell(), s)["habilita"], fecha)
            self.assertEqual(site_availability._group_opening([s], self._cell())["habilita"], fecha)


class TestNoSlotsInfo(unittest.TestCase):
    def _centers(self, phone):
        return {"caps-x": {"slug": "caps-x", "name": "CAPS Ostende", "phone": phone}}

    def test_no_phone_even_when_the_center_has_one(self):
        # La contraparte técnica, 2026-10-18: «sacar la opción del teléfono» — the patient who
        # can't wait writes «Contanos tu caso» and the hospital calls back.
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0})]})
        with mock.patch.object(site_centers, "_centers_by_slug", return_value=self._centers("(02254) 49-1234")):
            info = site_availability._no_slots_info(s, now=_LUNES)
        self.assertEqual(info, {"apertura": {"estado": "sin_fechas"}})

    def test_slots_api_attaches_the_options_only_when_the_grid_is_empty(self):
        s = _service({"franjas": [dict(_MARTES, cupos={"web": 0})]})
        with mock.patch.object(site_catalog, "_service_by_id", return_value=s), \
                mock.patch.object(site_availability, "_appointments_for_service", return_value={}), \
                mock.patch.object(site_availability, "_no_slots_info",
                                  return_value={"apertura": {"estado": "sin_fechas"}}) as info:
            self.assertEqual(patient_site_router._service_slots_sync("svc-x", None, None, None),
                             {"sin_turnos": {"apertura": {"estado": "sin_fechas"}}})
        full = {"medicos": [{"turnos": [{"dia": "2026-07-07", "hora": "08:00"}]}]}
        # No doctor of the real catalog is offered for this synthetic service
        # (the grid names nobody, usability round 7, J91).
        with mock.patch.object(site_catalog, "_service_by_id", return_value=s), \
                mock.patch.object(site_page_service, "service_doctors", return_value=([], [])), \
                mock.patch.object(site_availability, "_appointments_for_service", return_value=full), \
                mock.patch.object(site_availability, "_no_slots_info") as info:
            out = patient_site_router._service_slots_sync("svc-x", None, None, None)
            # a grid with hours also says when to re-read it (refrescar_en, booking_horizon.expires_in)
            self.assertEqual(out.pop("refrescar_en", None) is not None, True)
            # round 35, F6: the Tuesdays kept off the web answer a tap with why
            # («no hay turnos para pedir», or a holiday) — never «lleno»;
            # round 37, J7: the days the schedule does not work say so too
            grises = out["medicos"][0].pop("dias_grises", [])
            self.assertTrue(all(g["estado"] in ("cerrado", "feriado", "no_atiende") for g in grises), grises)
            self.assertTrue(all(g["estado"] != "no_atiende" for g in grises
                                if datetime.date.fromisoformat(g["dia"]).weekday() == 1), grises)
            self.assertEqual(out, full)
            info.assert_not_called()


import _dbtest  # noqa: E402
from app.core import db_booking  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_no_slots",
                          seed=lambda: db_booking.get_booking_request(-1))
HAVE_DB, DB_SKIP_REASON = False, None


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class TestCaseTextPersists(unittest.TestCase):
    def test_the_case_is_stored_and_reaches_the_admin_queue(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        from app.core import db_booking
        fila = db_booking.create_booking_request_with_limit(
            "30111222", "Ana", "Pérez", "1980-01-01", "+5492254000000", "svc-x", "caps-x", 1,
            preferencia_horario="Cualquier horario",
            nota_paciente="Tengo un control post operatorio.")
        self.assertEqual(db_booking.get_booking_request(fila["id"])["nota_paciente"],
                         "Tengo un control post operatorio.")
        cola = [r for r in db_booking.list_admin() if r["id"] == fila["id"]]
        self.assertEqual(cola[0]["nota_paciente"], "Tengo un control post operatorio.")


class TestCaseTextReachesTheDesk(unittest.TestCase):
    def test_schema_wire_and_post_carry_the_case(self):
        from app.core import db_wire
        from app.core import db_schema
        self.assertIn("ADD COLUMN IF NOT EXISTS patient_note text", db_schema.BASELINE_SQL)
        self.assertEqual(db_wire._WIRE_BACK["booking_requests"]["patient_note"], "nota_paciente")
        with open(os.path.join(ROOT, "alembic", "versions", "0021_patient_note.py"), encoding="utf-8") as f:
            self.assertIn("patient_note", f.read())
        with open(os.path.join(ROOT, "app", "modules", "turnos", "booking_create.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('body.get("caso")', src)
        self.assertIn("nota_paciente=None if b.slot_dt is not None else b.nota_paciente", src)

    def test_desk_detail_shows_the_case(self):
        with open(os.path.join(ROOT, "static", "root", "admin-app.js"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("s.nota_paciente", src)
        self.assertIn('"admin.queue.solicitudes.caso_paciente"', src)


if __name__ == "__main__":
    unittest.main()
