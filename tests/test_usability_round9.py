"""test_usability_round9.py — agent usability study 2026-11-28, round 9.

The choice of who attends lists a person whose hours open later (J119); the
order's fasting line sits right under the fasting hours on the service page
(J122); a doctor's row names the center of the time it offers (a doctor of the
hospital on pinamar). No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.turnos import prep_model  # noqa: E402


class ChoiceListsLaterHours(unittest.TestCase):
    def test_a_person_whose_hours_open_later_is_offered(self):
        from app.patient_web import patient_site_router, site_availability, site_page_service
        people = [{"id": "ana", "nombre": "Ana Pérez"}, {"id": "beto", "nombre": "Beto Gómez"},
                  {"id": "caro", "nombre": "Caro Díaz"}]
        grid = {"medicos": [{"dias": []}]}
        own = lambda _sv, ref, exclude_token=None: {"medicos": [{"medico_id": ref}]} if ref == "ana" else {"medicos": []}  # noqa: E731
        opening = lambda _sv, ref: {"estado": "fecha", "fecha": "2026-12-22"} if ref == "beto" else {"estado": "sin_fechas"}  # noqa: E731
        with patch.object(site_page_service, "service_doctors", return_value=(people, people)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=own), \
                patch.object(site_availability, "_next_opening", side_effect=opening):
            out = patient_site_router._with_professionals({"id": "trauma"}, grid)
        self.assertEqual([p["id"] for p in out.get("profesionales") or []], ["ana", "beto"])


class OrderFastingSitsUnderTheHours(unittest.TestCase):
    _E = {"id": "lab", "nombre": "Análisis", "ayuno": {"required": True, "horas": 8},
          "traer": ["DNI"]}

    def test_the_line_follows_the_hours_not_the_bring_list(self):
        html = prep_model.cuerpo_html(self._E, '<p class="gana">x</p>')
        self.assertLess(html.index('class="prep-key"'), html.index('class="gana"'))
        self.assertLess(html.index('class="gana"'), html.index('class="prep-cols"'))

    def test_no_fasting_no_line(self):
        sin = {"id": "x", "nombre": "X", "traer": ["DNI"]}
        self.assertNotIn("gana", prep_model.cuerpo_html(sin, '<p class="gana">x</p>'))
        self.assertEqual(prep_model.cuerpo_html(self._E), prep_model.cuerpo_html(self._E, ""))


class RowNamesTheCenterOfItsTime(unittest.TestCase):
    def test_the_slot_center_wins_over_the_home_center(self):
        from app.patient_web import site_centers, site_doctors, site_listing
        centers = {"hospital": {"slug": "hospital", "name": "Hospital de Pinamar"},
                   "ostende": {"slug": "ostende", "name": "CAPS Ostende"}}
        m = {"id": "vega", "nombre": "Julio Vera", "centro": "hospital", "especialidad": "Traumatología"}
        sv = {"id": "trauma-ostende", "nombre": "Traumatología", "centro": "ostende"}
        with patch.object(site_centers, "_centers_by_slug", return_value=centers), \
                patch.object(site_doctors, "_doctor_tagged_services", return_value=[]):
            row = site_listing._doctor_listing_row(m, sv)
            home = site_listing._doctor_listing_row(m, dict(sv, centro="hospital"))
        self.assertEqual(row["centro"], "CAPS Ostende")
        self.assertEqual(home["centro"], "Hospital de Pinamar")


if __name__ == "__main__":
    unittest.main()
