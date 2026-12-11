"""Usability round 48, J4 (pinamar, c2): the search results' walk-in row of
the GP at CAPS Ostende read «Jue 10 de 8 a 12:30» while its service page read
«Jue 10 de 8 a 12:30 y de 14 a 16» (round 47, J5): the cell kept its one
window, so a patient who can only come in the afternoon read from the list
that the service does not see people then.

Rule: the listing's cell names every window of the day it reads, through the
one reading the service page uses (`site_listing_render.walkin_rest_of_day`).
A one-window day reads as before; a sign with groups names every window of
each day too since round 49, J2."""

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
from app.patient_web import site_base  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

HORARIO = "Martes de 8 a 10:30 h; Martes de 16 a 20 h; Jueves de 8 a 12:30 h; Jueves de 14 a 16 h"
SABADO = datetime.datetime(2026, 12, 5, 10, 0)     # the next day is Tuesday 8
COLS = [{"t": "proximo", "key": "proximo"}]


def _celda(horario, now=SABADO):
    with mock.patch.object(site_base, "_now_art", return_value=now), \
            mock.patch.object(R, "closed_days", return_value=frozenset()):
        _, token = i18n.bind_lang("es")
        try:
            return R.enrich_walkins(COLS, [{"id": "gp", "proximo": {"horario": horario}}])[0]["proximo"]
        finally:
            i18n.unbind(token)


class EveryWindowInTheCellTest(unittest.TestCase):
    def test_the_cell_names_both_windows_of_the_day(self):
        abre = _celda(HORARIO)["abre"]
        self.assertTrue(abre["dow"].endswith("de 8 a 10:30 y de 16 a 20"), abre["dow"])

    def test_the_cell_and_the_service_page_say_the_same(self):
        with mock.patch.object(R, "closed_days", return_value=frozenset()):
            _, token = i18n.bind_lang("es")
            try:
                w = R.walkin_state(HORARIO, SABADO, frozenset())
                pagina = R.walkin_rest_of_day(HORARIO, w)
            finally:
                i18n.unbind(token)
        self.assertEqual(_celda(HORARIO)["abre"]["dow"], pagina)

    def test_the_cell_still_sorts_by_the_first_window(self):
        self.assertEqual(_celda(HORARIO)["sort"], "12026-12-0808:00")

    def test_a_one_window_day_reads_as_before(self):
        dow = _celda("Lunes a viernes de 8 a 12 h")["abre"]["dow"]
        self.assertNotIn(" y de ", dow)
        self.assertTrue(dow.endswith("de 8 a 12"), dow)

    def test_a_sign_with_groups_names_every_window_too(self):
        # round 49 J2 reverses «a sign with groups reads as before»: its line
        # is one, in date order, with every window of each day it names
        # (tests/test_usability_round49_walkin.py)
        horario = "Lunes de 8 a 11:30 h (odontopediatría); Jueves de 8 a 11:30 h; Jueves de 14 a 16 h"
        dow = _celda(horario)["abre"]["dow"]
        self.assertEqual(dow, "Lun 7 de 8 a 11:30 (odontopediatría); Jue 10 de 8 a 11:30 y de 14 a 16")


if __name__ == "__main__":
    unittest.main()
