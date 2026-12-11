"""Usability round 49, J2 (pinamar, c2): the walk-in «Próxima atención» of a
CAPS dental service whose hours are partly for children read «Mañana, lunes 7
cerrado; Mié 9 de 8 a 11:30; Mar 8 cerrado; Mar 15 dic de 8 a 11:30
(odontopediatría)»: the closed days out of date order, each group's line
glued after the other's, and Tuesday 15's adult afternoon (13 to 16:30) never
named, so a parent who can only come in the afternoon read that there was none.

Rule: a sign with groups, not open now, says ONE line in date order: each
closed day once, at its date, and each day it names with EVERY window of
that day, the group's ones labelled by the sign's own note. The service page
(`site_availability.walkin_reading`) and the search row (`enrich_walkins`)
print the same line. Twin of listing.mjs walkinVentanas
(tests/usability-round49-walkin.test.mjs)."""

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
from app.patient_web import site_availability, site_base  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

# The c2 sign as the pack writes it.
HORARIO = ("Lunes de 8 a 11:30 h; Lunes de 13 a 16:30 h; Martes de 8 a 11:30 h (odontopediatría); "
           "Martes de 13 a 16:30 h; Miércoles de 8 a 11:30 h; Jueves de 8 a 11:30 h; Viernes de 13 a 17 h")
DOMINGO = datetime.datetime(2026, 12, 6, 10, 0)   # Sunday 6
FERIADO = frozenset({"2026-12-08"})               # Tuesday 8, a national holiday
LUNES_CERRADO = ("2026-12-07",)                   # the service shut on Monday 7

C2 = ("Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a 11:30; "
      "Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30")


def _es(fn):
    _, token = i18n.bind_lang("es")
    try:
        return fn()
    finally:
        i18n.unbind(token)


class OneLineInDateOrderTest(unittest.TestCase):
    def test_c2_reads_one_line_by_date_with_every_window_of_the_day(self):
        w = _es(lambda: R.walkin_state(HORARIO, DOMINGO, FERIADO, LUNES_CERRADO))
        self.assertFalse(w["open"], w)
        self.assertEqual(w["texto"], C2)
        # the sign's own window still sorts the row
        self.assertEqual((w["iso"], w["hora"]), ("2026-12-09", "08:00"))

    def test_a_closed_day_both_groups_skip_is_said_once(self):
        # Monday 7, 18:00: Tuesday 8 is the holiday both groups' Tuesdays fall on
        lunes = datetime.datetime(2026, 12, 7, 18, 0)
        texto = _es(lambda: R.walkin_state(HORARIO, lunes, FERIADO))["texto"]
        self.assertEqual(texto.count("cerrado"), 1, texto)
        self.assertEqual(texto, "Mañana, martes 8 cerrado; Mié 9 de 8 a 11:30; "
                                "Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30")

    def test_the_service_page_and_the_search_row_say_the_same(self):
        cell = {"horario": HORARIO, "cerrado": list(LUNES_CERRADO)}
        with mock.patch.object(site_base, "_now_art", return_value=DOMINGO), \
                mock.patch.object(R, "closed_days", return_value=FERIADO), \
                mock.patch.object(site_availability, "_walkin_cell", return_value=dict(cell)):
            pagina = _es(lambda: site_availability.walkin_reading({"id": "odonto", "modo": "walkin"}))
            fila = _es(lambda: R.enrich_walkins([{"t": "proximo", "key": "proximo"}],
                                                [{"id": "odonto", "proximo": dict(cell)}])[0]["proximo"])
        self.assertEqual(pagina["texto"], C2)
        self.assertEqual(fila["abre"]["dow"], C2)

    def test_a_group_open_now_stays_first(self):
        # Tuesday 15, 9:00: the children's morning is on, the adults' at 13
        martes = datetime.datetime(2026, 12, 15, 9, 0)
        texto = _es(lambda: R.walkin_state(HORARIO, martes, FERIADO))["texto"]
        self.assertEqual(texto, "Atiende ahora hasta las 11:30 (odontopediatría); Hoy de 13 a 16:30")

    def test_a_child_asking_still_reads_the_childrens_window_alone(self):
        w = _es(lambda: R.walkin_state(HORARIO, DOMINGO, FERIADO, LUNES_CERRADO, nota="odontopediatría"))
        self.assertEqual(w["texto"], "Mar 8 cerrado; Mar 15 dic de 8 a 11:30 (odontopediatría)")


if __name__ == "__main__":
    unittest.main()
