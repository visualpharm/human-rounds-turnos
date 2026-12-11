"""Usability round 50, J4 — the server's copy of the column rule
(`site_listing_render.colapso_uniforme`, twin of listing.mjs
`colapsoUniforme`): a context column with no value in any shown row is not
drawn. On the hospital's page «sangre» left three rows at the hospital itself
under a «Centro» column kept for the one row at another venue."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.patient_web import site_listing, site_listing_render  # noqa: E402

SVC = [
    {"nombre": "Guardia", "href": "/service/g", "area": "Clínica", "lugar": ""},
    {"nombre": "Laboratorio", "href": "/service/l", "area": "Diagnóstico", "lugar": ""},
    {"nombre": "Oncología", "href": "/service/o", "area": "Otras", "lugar": "Hospital de Día"},
]


class TestEmptyContextColumn(unittest.TestCase):
    def setUp(self):
        self.cols = site_listing._cols("servicio", "area", "lugar")
        self.lugar = next(i for i, c in enumerate(self.cols) if c["key"] == "lugar")

    def test_the_whole_page_keeps_the_column(self):
        skip, _ = site_listing_render.colapso_uniforme(self.cols, SVC, SVC)
        self.assertNotIn(self.lugar, skip)

    def test_shown_rows_without_a_venue_drop_it(self):
        skip, _ = site_listing_render.colapso_uniforme(self.cols, SVC[:2], SVC)
        self.assertIn(self.lugar, skip)

    def test_a_section_keeps_its_columns(self):
        skip, _ = site_listing_render.colapso_uniforme(self.cols, SVC[:2], SVC, section=True)
        self.assertNotIn(self.lugar, skip)


if __name__ == "__main__":
    unittest.main()
