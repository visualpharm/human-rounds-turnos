"""Usability round 51, J7: «Horarios» lands on the top of «Dónde se atiende».

Every «Horarios» link of the listings points at `/service/<id>#horarios`. On a
service page the anchor sat on the weekly grid inside the «Dónde se atiende»
card, below the centre and its address, so the jump hid the place the hours
belong to. Rule: on the service page the card itself carries `id="horarios"`
(one anchor, the grid inside it carries none); the doctor's page and the
request page keep the grid's own anchor.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round51_service_anchor.py
"""
import re
import unittest
from unittest import mock

import _env  # noqa: F401
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.patient_web import site_catalog, site_centers, site_listing  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402

_SVC = {"id": "testeo", "nombre": "Testeo rápido", "centro": "caps-sur", "cluster": "testeos",
        "modo": "walkin", "horario": "Martes de 10 a 12 h"}
_CENTROS = {"caps-sur": {"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 1 100"}}


class TheAnchor(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)
        for target, attr, kw in ((site_catalog, "_doctors", {"return_value": []}),
                                 (site_catalog, "_announcements", {"return_value": []}),
                                 (site_catalog, "_service_by_id", {"return_value": dict(_SVC)}),
                                 (site_centers, "_centers_by_slug", {"return_value": dict(_CENTROS)})):
            p = mock.patch.object(target, attr, **kw)
            p.start()
            self.addCleanup(p.stop)

    def page(self):
        html = P._page_service_body("testeo", None)
        return html.decode() if isinstance(html, bytes) else str(html)

    def test_the_anchor_is_the_top_of_the_place_card(self):
        html = self.page()
        self.assertEqual(html.count('id="horarios"'), 1, "one anchor on the page")
        card = re.search(r'<section[^>]*id="horarios"[^>]*>\s*<h2[^>]*id="svc-place-title"', html)
        self.assertIsNotNone(card, "the anchor opens the «Dónde se atiende» card, before its title")
        # the weekly grid is still drawn inside the card, without an id of its own
        self.assertIn('<div data-semana data-titulo="Horarios"', html)

    def test_other_pages_keep_the_grids_anchor(self):
        self.assertIn('<div id="horarios" data-semana',
                      site_listing._week_markup("Lunes de 8 a 12 h", "Cuándo atiende"))
        self.assertIn('<div data-semana',
                      site_listing._week_markup("Lunes de 8 a 12 h", "Horarios", anchor=False))


if __name__ == "__main__":
    unittest.main()
