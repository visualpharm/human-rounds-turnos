"""test_usability_round20.py — agent usability study 2026-11-29, round 20.

A service grid that names nobody offers the people who see patients there;
each one now carries the times it holds, so Confirmá can name the one person
behind a chosen time instead of offering a choice nobody can make (J3).
No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.patient_web import patient_site_router, site_availability, site_page_service  # noqa: E402

_GRID = {"medicos": [{"medico": "", "dias": []}]}
_PEOPLE = [{"id": "ana-perez", "nombre": "Ana Perez"}, {"id": "beto-gomez", "nombre": "Beto Gómez"}]
_HOURS = {
    "ana-perez": [{"dia": "2026-12-01", "hora": "08:00"}, {"dia": "2026-12-01", "hora": "08:00"}],
    "beto-gomez": [{"dia": "2026-12-02", "hora": "10:30"}],
}


def _own_grid(_sv, ref, exclude_token=None):
    turnos = _HOURS.get(ref)
    return {"medicos": [{"medico": ref, "medico_id": ref, "turnos": turnos}]} if turnos else {}


class EachPersonCarriesTheTimesTheyHold(unittest.TestCase):
    def test_times_per_person(self):
        with patch.object(site_page_service, "service_doctors", return_value=(_PEOPLE, _PEOPLE)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=_own_grid):
            out = patient_site_router._with_professionals({"id": "fono"}, _GRID)
        horas = {p["id"]: p["horas"] for p in out["profesionales"]}
        self.assertEqual(horas["ana-perez"], ["2026-12-01T08:00"])
        self.assertEqual(horas["beto-gomez"], ["2026-12-02T10:30"])


class AnExtraDateUnderTheWeekSaysItIsExtra(unittest.TestCase):
    # J5: under «Jueves · 08:00 – 12:00» a bare «Miércoles 9 de diciembre» read
    # as a second weekly day; it now says «Además, el miércoles 9 de diciembre».
    def test_label(self):
        from app.patient_web import site_schedule
        filas = [{"dias": [4], "desde": "08:00", "hasta": "12:00", "fecha": ""},
                 {"dias": [3], "desde": "09:00", "hasta": "11:00", "fecha": "2026-12-09"}]
        with patch.object(site_schedule.site_base, "_today_art", return_value=__import__("datetime").date(2026, 11, 29)):
            lineas = site_schedule._week_lines(filas, 0)
        self.assertEqual(lineas[0]["label"], "Jueves")
        self.assertEqual(lineas[1]["label"], "Además, el miércoles 9 de diciembre")
        # alone, the date needs no «Además»
        with patch.object(site_schedule.site_base, "_today_art", return_value=__import__("datetime").date(2026, 11, 29)):
            sola = site_schedule._week_lines(filas[1:], 0)
        self.assertTrue(sola[0]["label"].startswith("Miércoles 9 de diciembre"))


class TheCardNamesTheRoom(unittest.TestCase):
    # J6: the receipt and «Mis turnos» said «Sampleton Hospital — Main Rd. 123»
    # and left out the posted «Consultorio 5».
    def _row(self, **kw):
        from app.modules.turnos import booking_requests
        from app.patient_web import catalog
        row = {"id": None, "servicio_id": "trauma", "centro_slug": "hospital", "estado": "rechazada",
               "turno_dt": None, "requested_at": None, "created": None, "orden_path": None}
        row.update(kw)
        with patch.object(catalog, "service_by_id", return_value={"id": "trauma", "consultorio": "5"}), \
                patch.object(booking_requests, "_appointment_has_elapsed", return_value=False):
            return booking_requests._public_row(row)

    def test_room_on_the_row(self):
        self.assertEqual(self._row()["consultorio"], "Consultorio 5")

    @staticmethod
    def _read(rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()

    def test_the_card_and_the_receipt_print_it(self):
        # One card for every state of a turno (platform/appointment-card.mjs).
        src = self._read("static/platform/appointment-card.mjs")
        self.assertIn('(it.consultorio ? ", " + esc(it.consultorio) : "")', src)
        wiz = self._read("app/modules/turnos/service.mjs")
        # The wizard no longer prints the room itself (twice, for the card and
        # the receipt): it hands the one shared card the room it was given.
        self.assertEqual(wiz.count('consultorio: data.consultorio || ""'), 1)
        self.assertNotIn("data.consultorio ?", wiz)
        page = self._read("app/patient_web/site_page_service.py")
        self.assertIn('"consultorio": site_centers._room_text(s["consultorio"])', page)


if __name__ == "__main__":
    unittest.main()
