"""Usability round 29, J1: the patient's own hold, from the page to the chat, on the real grid.

Case c2: a signed-in patient opened the chat's link to the booking page (the page took a hold on
Wednesday 08:20, under the ACCOUNT's token, `slot_holds.create_hold` with `owner_for`), came back
and confirmed the same time in the chat: «ese horario ya no está».

Round 28b's test only checked that `lo_propio_libre` bound the account's tokens
(`site_availability._OWN`); the grid the chat reads (`_slots_de` → `_appointments_for_service` →
`_taken_for`) never looked at them, so the real grid still hid the time. These tests take the hold
through the page's own endpoint and read the chat's grid and booking against the database.
"""
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import _env  # noqa: E402
import _dbtest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main as app_module  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402
from app.modules.turnos import booking_requests, slot_holds  # noqa: E402
from app.patient_web import catalog, site_availability, site_base, site_catalog  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_r29_hold", seed=lambda: db_booking.get_booking_request(-1))

# every day, all day: the first free time never depends on when the test runs
_AGENDA = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "00:00", "hasta": "23:40", "cada_min": 20}
_CENTROS = {"centros": [{"slug": "hospital", "name": "Hospital", "address": "Calle 1"}]}
_SERVICIOS = {"servicios": [{"id": "cardiologia-hospital", "nombre": "Cardiología",
                             "centro": "hospital", "modo": "solicitud", "agenda": _AGENDA}]}
PATIENT = {"dni": "27888999", "nombre": "Andrés", "apellido": "Prueba",
           "nacimiento": "1979-06-01", "sexo": "M", "contacto": "wa:11-5555"}
OTHER = {"dni": "27888111", "nombre": "Otra", "apellido": "Persona",
         "nacimiento": "1980-01-01", "sexo": "F", "contacto": "wa:11-6666"}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _truncate():
    if not _db.have_db:
        return
    import psycopg
    with psycopg.connect(_db.test_url, autocommit=True, connect_timeout=5) as c:
        with c.cursor() as cur:
            cur.execute("TRUNCATE slot_holds RESTART IDENTITY")
            cur.execute("TRUNCATE booking_requests RESTART IDENTITY CASCADE")
            cur.execute("TRUNCATE catalog")


class OwnHoldFromThePage(unittest.TestCase):
    def setUp(self):
        if not _db.have_db:
            self.skipTest(_db.skip_reason or "no database")
        _truncate()
        self._tmp = tempfile.mkdtemp(prefix="r29-hold-")
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, data in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                           ("medicos.json", {"medicos": []})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(data, f)
        self.addCleanup(slot_holds.invalidate)
        self.addCleanup(site_base._CACHE.clear)
        self.addCleanup(catalog.invalidate)
        self.addCleanup(catalog._JSON_CACHE.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()
        slot_holds._HITS.clear()
        self.addCleanup(shutil.rmtree, self._tmp, True)
        self.addCleanup(_truncate)
        self.svc = site_catalog._service_by_id("cardiologia-hospital")
        first = site_availability._agenda_slots(_AGENDA)[0]
        self.dia, self.hora = first["dia"], first["hora"]

    def _page_holds(self, who, browser_token):
        """The booking page's own take: `POST /api/slot-hold` with the session's patient."""
        with patch.object(slot_holds, "_session_user", lambda request: dict(who)):
            r = TestClient(app_module.app).post("/api/slot-hold", json={
                "servicio_id": "cardiologia-hospital", "dia": self.dia, "hora": self.hora,
                "token": browser_token})
        self.assertEqual(r.status_code, 200, r.text)

    def _offered(self, who):
        with chat_tools.lo_propio_libre(dict(who)):
            return {(t["dia"], t["hora"]) for t in chat_tools._slots_de(self.svc)}

    def test_the_time_the_patient_holds_on_the_page_is_offered_by_the_chat(self):
        self._page_holds(PATIENT, "browser-phone")
        self.assertIn((self.dia, self.hora), self._offered(PATIENT))

    def test_the_chat_books_the_time_the_patient_holds(self):
        self._page_holds(PATIENT, "browser-phone")
        intent = {"service_id": "cardiologia-hospital", "date": self.dia, "time": self.hora}
        with patch.object(booking_requests, "_get_user", lambda h: dict(PATIENT)), \
                patch.object(chat_tools.chat_store, "active_booking_request_by_slot", return_value=None):
            with chat_tools.lo_propio_libre(dict(PATIENT)):
                out = chat_tools._tool_request(dict(PATIENT), dict(intent), chat_tools.ToolInvocation(
                    confirmed_booking=dict(intent), language="es"))
        self.assertNotIn("horario_no_disponible", out, out)
        self.assertTrue(out.get("ok"), out)
        # J9: the booking names its own service page, not the specialty's
        self.assertEqual((out.get("servicio"), out.get("servicio_href")),
                         ("Cardiología", "/service/cardiologia-hospital"))

    def test_a_time_another_person_holds_stays_gone(self):
        self._page_holds(OTHER, "browser-other")
        self.assertNotIn((self.dia, self.hora), self._offered(PATIENT))
        intent = {"service_id": "cardiologia-hospital", "date": self.dia, "time": self.hora}
        with chat_tools.lo_propio_libre(dict(PATIENT)):
            out = chat_tools._tool_request(dict(PATIENT), dict(intent), chat_tools.ToolInvocation(
                confirmed_booking=dict(intent), language="es"))
        self.assertIn("horario_no_disponible", out)

    def test_without_the_patient_the_hold_still_hides_the_time(self):
        self._page_holds(PATIENT, "browser-phone")
        self.assertNotIn((self.dia, self.hora),
                         {(t["dia"], t["hora"]) for t in chat_tools._slots_de(self.svc)})


if __name__ == "__main__":
    unittest.main()
