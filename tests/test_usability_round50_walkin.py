"""Usability round 50, J1 (pinamar, c2): the walk-in «Próxima atención» of the
CAPS dental emergencies read «Mañana, lunes 7 cerrado; Mié 9 de 11:30 a 12»
on Sunday 6: Tuesday 8, a holiday on a weekday the sign lists as open, was
skipped silently, so the patient could not tell whether Tuesday was open (the
sibling dental row said «Mar 8 cerrado»). The hospital laboratory row read
the same «Mañana, lunes 7 cerrado; Mié 9 desde las 6:15» (c4).

Old rule: hours_parse.estado named only the FIRST closed day it skipped
(`salta`). New rule: it names EVERY closed day it skips that held a window
of its own weekday (`saltas`, in date order; `salta` stays the first), and
the one line says each of them once, at its date, in every surface — the
service page, the search row and the chat that read walkin_state. Twin of
hours.mjs / listing.mjs (tests/usability-round50-walkin.test.mjs)."""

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

from app.core import hours_parse, i18n  # noqa: E402
from app.patient_web import site_availability, site_base  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

# The c2 sign as the live page carries it.
URGENCIAS = ("Lunes de 11:30 a 12 h; Lunes de 16:30 a 17 h; Martes de 11:30 a 12 h; "
             "Martes de 16:30 a 17 h; Miércoles de 11:30 a 12 h; Jueves de 11:30 a 12 h")
# The c4 laboratory sign.
LABORATORIO = "Lunes a viernes a las 6:15 h"
DOMINGO = datetime.datetime(2026, 12, 6, 10, 0)            # Sunday 6
CERRADOS = frozenset({"2026-12-07", "2026-12-08"})         # Monday 7 and Tuesday 8 shut

C2 = "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 11:30 a 12"


def _es(fn):
    _, token = i18n.bind_lang("es")
    try:
        return fn()
    finally:
        i18n.unbind(token)


class EveryClosedDayTest(unittest.TestCase):
    def test_estado_keeps_every_skipped_closed_day(self):
        e = hours_parse.estado(URGENCIAS, DOMINGO, CERRADOS)
        self.assertEqual(e.get("saltas"), [1, 2], e)
        self.assertEqual(e.get("salta"), 1, e)

    def test_c2_names_monday_and_tuesday(self):
        w = _es(lambda: R.walkin_state(URGENCIAS, DOMINGO, CERRADOS))
        self.assertEqual(w["texto"], C2)

    def test_a_holiday_and_the_service_shut_day_both_named(self):
        # Tuesday 8 the holiday, Monday 7 the service's own closure
        w = _es(lambda: R.walkin_state(URGENCIAS, DOMINGO, frozenset({"2026-12-08"}), ("2026-12-07",)))
        self.assertEqual(w["texto"], C2)

    def test_the_laboratory_row_names_both(self):
        w = _es(lambda: R.walkin_state(LABORATORIO, DOMINGO, CERRADOS))
        self.assertEqual(w["texto"], "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 desde las 6:15")

    def test_a_closed_day_with_no_hours_of_its_own_is_not_named(self):
        # Saturday 12 is shut too, but Saturdays have no hours: nothing to say
        sabado = datetime.datetime(2026, 12, 10, 13, 0)   # Thursday 10, after 12
        w = _es(lambda: R.walkin_state(URGENCIAS, sabado, frozenset({"2026-12-12"})))
        self.assertNotIn("cerrado", w["texto"])

    def test_the_service_page_and_the_search_row_say_the_same(self):
        cell = {"horario": URGENCIAS, "cerrado": []}
        with mock.patch.object(site_base, "_now_art", return_value=DOMINGO), \
                mock.patch.object(R, "closed_days", return_value=CERRADOS), \
                mock.patch.object(site_availability, "_walkin_cell", return_value=dict(cell)):
            pagina = _es(lambda: site_availability.walkin_reading({"id": "odonto-urg", "modo": "walkin"}))
            fila = _es(lambda: R.enrich_walkins([{"t": "proximo", "key": "proximo"}],
                                                [{"id": "odonto-urg", "proximo": dict(cell)}])[0]["proximo"])
        self.assertEqual(pagina["texto"], C2)
        self.assertEqual(fila["abre"]["dow"], C2)


if __name__ == "__main__":
    unittest.main()
