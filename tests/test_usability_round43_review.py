"""Code review of usability round 43, finding 9: «Próxima atención» by date.

A walk-in sign whose hours are partly for a group («odontopediatría») named
its own next window first and each other group's after it: on a Saturday,
«Jue 10 de 8 a 11:30; Lun 7 de 8 a 11:30 (odontopediatría)» — the Monday
read as later than the Thursday. The windows go by date, each keeping its
group, in the one reading every surface prints
(`site_listing_render.walkin_state`): the search and centre rows
(`enrich_walkins`), the walk-in service page (`_walkin_next_html`) and the
chat (`site_availability.walkin_reading`). Open now stays first. Twin of
listing.mjs walkinLectura/walkinVentanas (tests/usability-round43-review.test.mjs).

(Findings 1-5 and 8 are search.mjs and the home page: the .mjs file.)
"""
import datetime
import unittest
from unittest import mock

import _env  # noqa: E402,F401

from app.core import i18n  # noqa: E402
from app.patient_web import site_availability, site_base, site_page_service  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

HORARIO = ("Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); "
           "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h")
SABADO = datetime.datetime(2026, 12, 5, 10, 0)            # Saturday 5, 10:00 ART (naive, as _now_art)
POR_FECHA = "Lun 7 de 8 a 11:30 (odontopediatría); Jue 10 de 8 a 11:30"


class _Es(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)


class TheWindowsGoByDate(_Es):
    def test_the_reading_names_the_earlier_window_first(self):
        w = R.walkin_state(HORARIO, SABADO, frozenset())
        self.assertFalse(w["open"])
        self.assertEqual(w["texto"], POR_FECHA)
        # the cell still sorts by the sign's own window
        self.assertEqual(w["iso"], "2026-12-10")

    def test_the_search_row_says_it_too(self):
        cols = [{"t": "proximo", "key": "proximo"}]
        rows = [{"id": "odontologia-r43", "proximo": {"horario": HORARIO}}]
        with mock.patch.object(site_base, "_now_art", return_value=SABADO), \
                mock.patch.object(R, "closed_days", return_value=frozenset()):
            out = R.enrich_walkins(cols, rows)
        self.assertEqual(out[0]["proximo"]["abre"]["dow"], POR_FECHA)

    def test_the_service_page_says_it_too(self):
        s = {"id": "odontologia-r43", "nombre": "Odontología", "modo": "walkin"}
        leer = lambda *a, **k: R.walkin_state(HORARIO, SABADO, frozenset())  # noqa: E731
        with mock.patch.object(site_availability, "walkin_reading", side_effect=leer):
            html = site_page_service._walkin_next_html(s)
        self.assertIn("Próxima atención: " + POR_FECHA, html)

    def test_open_now_stays_first(self):
        jueves = datetime.datetime(2026, 12, 10, 9, 0)
        w = R.walkin_state(HORARIO, jueves, frozenset())
        self.assertTrue(w["open"])
        self.assertTrue(w["texto"].startswith("Atiende ahora"), w["texto"])
        self.assertIn("Lun 14 de 8 a 11:30 (odontopediatría)", w["texto"])


if __name__ == "__main__":
    unittest.main()
