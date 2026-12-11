"""test_usability_round5.py — agent usability study 2026-11-28, round 5.

The server side of J69 (the chat's slots follow the center its reply names)
and J73 (the booking limit the wizard can say before the time grid). No
Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.chat import chat_agent  # noqa: E402
from app.modules.turnos import booking_limits  # noqa: E402
from app.patient_web import catalog, site_availability, site_page_service  # noqa: E402


def _slots():
    return [
        {"dia": "2026-12-01", "hora": "14:40", "href": "/a", "nombre": "Clínica", "centro": "Hospital de Pinamar"},
        {"dia": "2026-12-15", "hora": "12:20", "href": "/b", "nombre": "Medicina general", "centro": "CAPS Pinamar"},
        {"dia": "2026-12-16", "hora": "16:00", "href": "/c", "nombre": "Medicina general", "centro": "CAPS Valeria del Mar"},
        {"dia": "2026-12-18", "hora": "14:00", "href": "/d", "nombre": "Medicina general", "centro": "CAPS Valeria del Mar"},
    ]


class ChatSlotsOfTheNamedCenter(unittest.TestCase):
    def test_reply_naming_one_center_keeps_only_its_slots(self):
        out = chat_agent._turnos_del_centro_nombrado(
            _slots(), "El más cercano es el CAPS Valeria del Mar, en Guanca 300. Estos son sus turnos:")
        self.assertEqual([t["href"] for t in out], ["/c", "/d"])

    def test_reply_naming_no_center_keeps_every_slot(self):
        out = chat_agent._turnos_del_centro_nombrado(_slots(), "Estos son los primeros turnos de clínica:")
        self.assertEqual(len(out), 4)

    def test_reply_naming_every_center_keeps_every_slot(self):
        texto = "Hay en Hospital de Pinamar, CAPS Pinamar y CAPS Valeria del Mar."
        self.assertEqual(len(chat_agent._turnos_del_centro_nombrado(_slots(), texto)), 4)

    def test_slots_of_one_center_are_left_alone(self):
        uno = [t for t in _slots() if t["centro"] == "CAPS Pinamar"]
        self.assertEqual(chat_agent._turnos_del_centro_nombrado(uno, "En el Hospital de Pinamar no hay."), uno)

    def test_the_prompt_asks_for_one_center_first(self):
        with patch.object(catalog, "centers", return_value=[{"name": "CAPS Ostende", "address": "Biarritz 100"}]):
            ctx = chat_agent._centers_context()
        self.assertIn("ONE center", ctx)
        self.assertIn("only that center's times", ctx)


class WizardBookingLimit(unittest.TestCase):
    def test_the_service_number_when_no_doctor_sets_its_own(self):
        with patch.object(catalog, "doctors", return_value=[{"id": "m1"}]), \
                patch.object(booking_limits, "site_default", return_value=1):
            self.assertEqual(site_page_service._wizard_booking_limit({"id": "s", "turnos_activos_max": 3}), 3)
            self.assertEqual(site_page_service._wizard_booking_limit({"id": "s"}), 1)

    def test_none_when_a_doctor_of_the_service_sets_its_own(self):
        medico = {"id": "m1", "turnos_activos_max": 4}
        with patch.object(catalog, "doctors", return_value=[medico]), \
                patch.object(site_availability, "_doctor_service_agendas", return_value=[{"dia": 1}]):
            self.assertIsNone(site_page_service._wizard_booking_limit({"id": "s"}))

    def test_a_doctor_of_another_service_does_not_count(self):
        medico = {"id": "m1", "turnos_activos_max": 4}
        with patch.object(catalog, "doctors", return_value=[medico]), \
                patch.object(site_availability, "_doctor_service_agendas", return_value=[]), \
                patch.object(booking_limits, "site_default", return_value=1):
            self.assertEqual(site_page_service._wizard_booking_limit({"id": "s"}), 1)

    def test_none_at_a_center_that_sees_animals(self):
        with patch.object(site_page_service.site_centers, "sees_animals", return_value=True):
            self.assertIsNone(site_page_service._wizard_booking_limit({"id": "castracion", "centro": "zoonosis"}))

    def test_a_service_with_its_own_schedule_ignores_the_doctors(self):
        medico = {"id": "m1", "turnos_activos_max": 4}
        s = {"id": "s", "turnos_activos_max": 2, "agenda": {"dias": ["lunes"]}}
        with patch.object(catalog, "doctors", return_value=[medico]), \
                patch.object(site_availability, "_doctor_service_agendas", return_value=[{"dia": 1}]):
            self.assertEqual(site_page_service._wizard_booking_limit(s), 2)


if __name__ == "__main__":
    unittest.main()
