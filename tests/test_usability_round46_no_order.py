"""Usability round 46, J4 (demo, c6): «No tengo la orden» of Ginecología y
Obstetricia (Con orden) sent a pregnant patient to Medicina General for a
referral, though Control prenatal, at the same Maternity Center, serves the
same need and asks for no order.

Rule: the way without the referral first names the service of the same
centre that needs no order and shares a lay phrase with the one asked for
(`site_page_service.no_order_sibling`), then — still — Medicina General. The
wizard carries it in its data (`sin_orden`) and the service page's no-order
line says it too; the client side is `tests/usability-round46-no-order.test.mjs`.
"""

import json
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

from app.patient_web import site_catalog  # noqa: E402
from app.patient_web import site_page_service as sps  # noqa: E402

with open(os.path.join(ROOT, "packs", "example-town", "servicios.json"), encoding="utf-8") as _f:
    PACK = json.load(_f)["servicios"]


def _by_id(sid):
    return next(s for s in PACK if s["id"] == sid)


class TheSiblingOfTheSameNeed(unittest.TestCase):
    def test_gine_obstetricia_names_control_prenatal(self):
        sib = sps.no_order_sibling(_by_id("ginecologia-obstetricia-maternity"), PACK)
        self.assertIsNotNone(sib)
        self.assertEqual(sib["id"], "control-prenatal-maternity")

    def test_a_study_with_no_shared_phrase_has_none(self):
        # PAP and the obstetric scan share no lay phrase with a no-order row there
        self.assertIsNone(sps.no_order_sibling(_by_id("pap-maternity"), PACK))
        self.assertIsNone(sps.no_order_sibling(_by_id("ecografia-obstetrica-maternity"), PACK))

    def test_never_another_centre_a_walk_in_or_general_medicine(self):
        gine = _by_id("ginecologia-obstetricia-maternity")
        prenatal = _by_id("control-prenatal-maternity")
        otro = dict(prenatal, centro="riverside-clinic")
        self.assertIsNone(sps.no_order_sibling(gine, [gine, otro]))
        sin_turno = dict(prenatal, modo="walkin")
        self.assertIsNone(sps.no_order_sibling(gine, [gine, sin_turno]))
        clinica = dict(prenatal, id="medicina-general-x", nombre="Medicina general")
        self.assertIsNone(sps.no_order_sibling(gine, [gine, clinica]))

    def test_a_service_without_an_order_has_none(self):
        self.assertIsNone(sps.no_order_sibling(_by_id("control-prenatal-maternity"), PACK))


class TheServicePageSaysIt(unittest.TestCase):
    def test_the_no_order_line_names_the_sibling_and_keeps_general_medicine(self):
        with mock.patch.object(site_catalog, "_services", return_value=PACK):
            html = sps._no_order_html(_by_id("ginecologia-obstetricia-maternity"))
        self.assertIn('href="/service/control-prenatal-maternity"', html)
        self.assertIn("Control prenatal", html)
        self.assertIn("Medicina General", html)
        self.assertLess(html.index("Control prenatal"), html.index("Medicina General"))

    def test_without_a_sibling_the_line_is_as_before(self):
        with mock.patch.object(site_catalog, "_services", return_value=PACK):
            html = sps._no_order_html(_by_id("pap-maternity"))
        self.assertNotIn("/service/", html)
        self.assertIn("Medicina General", html)


if __name__ == "__main__":
    unittest.main()
