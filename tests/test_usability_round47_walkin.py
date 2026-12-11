"""Usability round 47, J5 (pinamar, c2): «Próxima atención» on the GP walk-in
at CAPS Ostende read «Jue 10 de 8 a 12:30» and hid the same day's 14 to 16
(«Jueves de 8 a 12:30 h; Jueves de 14 a 16 h»): a patient who can only come
in the afternoon read that the service does not see people then.

Rule: the walk-in reading of the service page and the chat
(`site_availability.walkin_reading`) names every window of the day it reads,
«Jue 10 de 8 a 12:30 y de 14 a 16». Since round 48 (J4) the listing's cell
says it too (tests/test_usability_round48_walkin.py)."""

import datetime
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.patient_web import site_availability, site_base, site_page_service  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

HORARIO = "Martes de 8 a 10:30 h; Martes de 16 a 20 h; Jueves de 8 a 12:30 h; Jueves de 14 a 16 h"
SVC = {"id": "medicina-general-centro-cultural-ostende", "modo": "walkin", "horario": HORARIO}


def _leer(now, horario=HORARIO):
    with mock.patch.object(site_base, "_now_art", return_value=now), \
            mock.patch.object(R, "closed_days", return_value=frozenset()), \
            mock.patch.object(site_availability, "_walkin_cell", return_value={"horario": horario}):
        i18n.bind("es")
        return site_availability.walkin_reading(dict(SVC, horario=horario)), site_page_service._walkin_next_html(dict(SVC, horario=horario))


class EveryWindowOfTheDayTest(unittest.TestCase):
    def test_the_next_day_names_both_of_its_windows(self):
        # Saturday 5 December, 10:00: the next day is Tuesday 8
        w, html = _leer(datetime.datetime(2026, 12, 5, 10, 0))
        self.assertIn("de 8 a 10:30 y de 16 a 20", w["texto"])
        self.assertIn("Próxima atención:", html)
        self.assertIn("de 8 a 10:30 y de 16 a 20", html)

    def test_a_window_later_the_same_day_is_named_after_the_first(self):
        # Wednesday 9 December, 20:00: tomorrow, Thursday 10
        w, _html = _leer(datetime.datetime(2026, 12, 9, 20, 0))
        self.assertTrue(w["texto"].endswith("de 8 a 12:30 y de 14 a 16"), w["texto"])

    def test_once_the_first_window_is_over_the_later_one_is_the_next(self):
        # Thursday 10 December, 13:00: between the two windows
        w, _html = _leer(datetime.datetime(2026, 12, 10, 13, 0))
        self.assertTrue(w["texto"].endswith("de 14 a 16"), w["texto"])
        self.assertNotIn(" y de ", w["texto"])

    def test_a_one_window_day_reads_as_before(self):
        w, _html = _leer(datetime.datetime(2026, 12, 5, 10, 0), "Lunes a viernes de 8 a 12 h")
        self.assertNotIn(" y de ", w["texto"])


if __name__ == "__main__":
    unittest.main()
