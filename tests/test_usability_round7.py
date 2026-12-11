"""test_usability_round7.py — agent usability study 2026-11-28, round 7.

A service grid that names nobody carries the people who see patients there,
so the wizard can offer to pick one (J91); at the same next opening the list
puts the place that needs no order first (J97). No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.patient_web import patient_site_router, site_availability, site_catalog, site_listing_render, site_page_service  # noqa: E402

_GRID = {"medicos": [{"medico": "", "dias": []}]}
_PEOPLE = [{"id": "ana-perez", "nombre": "ANA PEREZ"}, {"id": "beto-gomez", "nombre": "Beto Gómez"}]


_CARLA = {"id": "carla-diaz", "nombre": "Carla Díaz"}


def _own_grid(_sv, ref, exclude_token=None):
    # Ana and Beto have hours of their own here; Carla has none.
    return {"medicos": [{"medico": ref, "medico_id": ref, "turnos": [{"dia": "2026-12-01", "hora": "08:00"}]}]} \
        if ref in ("ana-perez", "beto-gomez") else {}


class ProfessionalsOnTheServiceGrid(unittest.TestCase):
    def _run(self, people, grid=_GRID):
        with patch.object(site_page_service, "service_doctors", return_value=(people, people)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=_own_grid):
            return patient_site_router._with_professionals({"id": "fono"}, grid)

    def test_two_people_are_offered_with_readable_names(self):
        out = self._run(_PEOPLE)
        self.assertEqual([p["id"] for p in out["profesionales"]], ["ana-perez", "beto-gomez"])
        self.assertEqual(out["profesionales"][0]["nombre"], "Ana Perez")

    def test_a_person_without_hours_of_their_own_is_not_offered(self):
        # the link would fall back to this same unnamed grid, or open an empty one
        out = self._run(_PEOPLE + [_CARLA])
        self.assertEqual([p["id"] for p in out["profesionales"]], ["ana-perez", "beto-gomez"])
        self.assertNotIn("profesionales", self._run([_PEOPLE[0], _CARLA]))

    def test_one_person_offers_no_choice(self):
        self.assertNotIn("profesionales", self._run(_PEOPLE[:1]))

    def test_a_grid_that_already_names_its_doctors_is_left_alone(self):
        grid = {"medicos": [{"medico": "Ana", "medico_id": "ana-perez", "dias": []}]}
        self.assertIs(self._run(_PEOPLE, grid), grid)
        # an external source's block names a person the catalog does not know
        named = {"medicos": [{"medico": "Juan Perez", "medico_id": "", "dias": []}]}
        self.assertIs(self._run(_PEOPLE, named), named)

    def test_the_slots_answer_carries_the_choice_only_over_the_service_grid(self):
        with patch.object(site_catalog, "_service_by_id", return_value={"id": "fono"}), \
                patch.object(patient_site_router, "_service_slots_only", return_value=_GRID), \
                patch.object(patient_site_router, "_with_professionals", return_value=_GRID) as pick:
            patient_site_router._service_slots_sync("fono", None, None, None)
            patient_site_router._service_slots_sync("fono", None, None, "ana-perez")
            patient_site_router._service_slots_sync("fono", None, "ana-perez", None)
        # a fixed doctor's grid alone goes without it; a preferred person's
        # grid keeps the others in reach (round 8 J108)
        self.assertEqual(pick.call_count, 2)
        self.assertEqual(pick.call_args_list[1].kwargs.get("preferred"), "ana-perez")


class NoOrderFirstAtTheSameOpening(unittest.TestCase):
    def test_tie_on_next_opening_puts_the_row_without_order_first(self):
        cols = [{"t": "proximo", "key": "proximo", "label": "Próximo"}, {"t": "orden", "key": "orden", "label": "Orden"}]
        when = {"sort": "2026-11-30T08:00", "text": "lun 30, 08:00"}
        rows = [
            {"nombre": "Guardia A", "proximo": when, "orden": True},
            {"nombre": "Guardia B", "proximo": when, "orden": False},
            {"nombre": "Guardia C", "proximo": {"sort": "2026-11-29T08:00", "text": "dom 29"}, "orden": True},
        ]
        lst = site_listing_render.Listing(cols, rows, {})
        lst.sort_key = "proximo"
        self.assertEqual([r["nombre"] for r in lst.visible()], ["Guardia C", "Guardia B", "Guardia A"])


if __name__ == "__main__":
    unittest.main()
