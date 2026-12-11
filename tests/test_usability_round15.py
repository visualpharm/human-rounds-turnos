"""Agent usability study 2026-11-29, round 15: the service page's «Cuándo se
atiende» says the hours the booking offers (Pinamar's Radiografía said «8 a
11 h» over a 07:00 slot, J4)."""

import datetime
import unittest
from unittest import mock

from app.modules.turnos import doctor_windows
from app.patient_web import site_availability, site_page_service

# Wednesday 2026-12-02, 10:00 ART.
_NOW = datetime.datetime(2026, 12, 2, 10, 0)
_SVC = {"id": "radiografia-x", "nombre": "Radiografía", "centro": "h", "modo": "turno",
        "horario": "Lunes a viernes de 8 a 11 h"}


class TestHoursFromAgenda(unittest.TestCase):
    def _hours(self, fuentes, svc=_SVC):
        with mock.patch.object(site_page_service, "service_doctors", return_value=([{"id": "m"}], [])), \
                mock.patch.object(doctor_windows, "for_service", return_value=fuentes), \
                mock.patch.object(site_availability, "_offers_appointments", return_value=True):
            return site_page_service._horario_de_agenda(svc, now=_NOW)

    def test_the_offered_hours_replace_the_posted_text(self):
        f = [{"franjas": [{"dias": [1, 2, 3, 4, 5], "desde": "07:00", "hasta": "11:00"}]}]
        self.assertEqual(self._hours(f), "Lunes a viernes de 7 a 11 h")

    def test_two_professionals_and_split_days_read_as_a_pack_writes_them(self):
        f = [{"franjas": [{"dias": [1, 3, 5], "desde": "08:30", "hasta": "11:30"}]},
             {"franjas": [{"dias": [1, 3, 5], "desde": "10:00", "hasta": "12:00"},
                          {"dias": [6], "desde": "09:00", "hasta": "12:00"}]}]
        self.assertEqual(self._hours(f),
                         "Lunes, miércoles y viernes de 8.30 a 12 h y sábado de 9 a 12 h")

    def test_no_window_keeps_the_posted_text(self):
        self.assertEqual(self._hours([]), "")

    def test_the_older_flat_agenda_counts_too(self):
        f = [{"franjas": [{"dias": [1, 3], "desde": "08:00", "hasta": "11:00"}]},
             {"dias": [2, 4], "desde": "14:00", "hasta": "18:00"}]
        self.assertEqual(self._hours(f),
                         "Lunes y miércoles de 8 a 11 h y martes y jueves de 14 a 18 h")

    def test_a_band_that_already_ended_is_not_shown(self):
        # ended Tuesday 2026-12-01; today is Wednesday the 2nd
        f = [{"franjas": [{"dias": [1, 2, 3, 4, 5], "desde": "07:00", "hasta": "11:00"},
                          {"dias": [1, 2], "desde": "14:00", "hasta": "16:00", "vigente_hasta": "2026-12-01"}]}]
        self.assertEqual(self._hours(f), "Lunes a viernes de 7 a 11 h")

    def test_a_note_in_the_posted_text_is_never_overwritten(self):
        self.assertTrue(site_page_service._solo_horario("Lunes a viernes de 8 a 11 h"))
        self.assertTrue(site_page_service._solo_horario("Lunes a viernes de 8 a 12 h y domingos de 9 a 12 h"))
        self.assertTrue(site_page_service._solo_horario(""))
        self.assertFalse(site_page_service._solo_horario("Lunes a viernes de 8 a 11 h, por orden de llegada"))
        self.assertFalse(site_page_service._solo_horario("Extracciones de 7 a 9 h, retiro de resultados de 11 a 13 h"))


if __name__ == "__main__":
    unittest.main()
