"""Code review of usability round 46 (the no-order sibling of J4).

R1: a sibling that is closed (a closing notice) or otherwise offers no
appointment right now is never the no-order alternative — its «Sacar turno»
would end on the closure notice.
R2: the sibling serves the same NEED: the same area (`cluster`) as the
service asked for, never one generic lay word shared across areas
(Cardiología con orden and Enfermería both say «presión»).
N1: the service page names the sibling even where no Medicina General link
exists, as the wizard does.
N2: age ranges are compared once normalised (`{}` vs `{"min": None}`, "15" vs 15).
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


GINE = _by_id("ginecologia-obstetricia-maternity")
PRENATAL = _by_id("control-prenatal-maternity")


class AClosedSiblingIsNoAlternative(unittest.TestCase):
    def test_a_temporarily_closed_sibling_is_not_offered(self):
        cerrado = dict(PRENATAL, announcement={"closed": True, "body": "Cerrado por obras."})
        self.assertIsNone(sps.no_order_sibling(GINE, [GINE, cerrado]))

    def test_the_open_sibling_still_is(self):
        self.assertEqual(sps.no_order_sibling(GINE, [GINE, PRENATAL])["id"], PRENATAL["id"])

    def test_the_page_falls_back_to_general_medicine_only(self):
        cerrado = dict(PRENATAL, announcement={"closed": True, "body": "Cerrado por obras."})
        with mock.patch.object(site_catalog, "_services", return_value=[GINE, cerrado]), \
                mock.patch.object(sps, "referral_doctors_href", return_value="/d/clinica"):
            html = sps._no_order_html(GINE)
        self.assertNotIn("/service/", html)
        self.assertIn("Medicina General", html)


class TheSiblingSharesTheNeed(unittest.TestCase):
    CARDIO = {"id": "cardiologia-x", "nombre": "Cardiología", "centro": "sampleton-hospital",
              "modo": "solicitud_con_orden", "cluster": "cardiologia", "edad": {"min": None, "max": None},
              "palabras": ["cardiología", "corazón", "presión"]}
    ENFER = {"id": "enfermeria-x", "nombre": "Enfermería", "centro": "sampleton-hospital",
             "modo": "solicitud", "cluster": "enfermeria", "edad": {"min": None, "max": None},
             "palabras": ["presión", "tensión arterial", "enfermería"]}

    def test_one_generic_word_across_areas_is_no_sibling(self):
        self.assertIsNone(sps.no_order_sibling(self.CARDIO, [self.CARDIO, self.ENFER]))

    def test_the_same_area_with_a_shared_phrase_is(self):
        control = dict(self.ENFER, id="control-cardio-x", nombre="Control cardiológico",
                       cluster="cardiologia", palabras=["presión", "control del corazón"])
        self.assertEqual(sps.no_order_sibling(self.CARDIO, [self.CARDIO, control])["id"], "control-cardio-x")

    def test_the_catch_all_area_is_no_common_need(self):
        # «Otras especialidades» gathers unrelated services (pinamar shape:
        # Dermatología con orden and Cirugía both there, one shared word)
        derma = dict(self.CARDIO, id="dermatologia-x", nombre="Dermatología", cluster="otras",
                     palabras=["dermatología", "piel", "lunar"])
        ciru = dict(self.ENFER, id="cirugia-x", nombre="Cirugía", cluster="otras",
                    palabras=["cirugía", "lunar"])
        comodin = [{"id": "otras", "nombre": "Otras especialidades", "catch_all": True}]
        with mock.patch.object(site_catalog, "_clusters", return_value=comodin):
            self.assertIsNone(sps.no_order_sibling(derma, [derma, ciru]))
        # the same two in a real area are siblings (the rule is the catch-all flag, not the id)
        with mock.patch.object(site_catalog, "_clusters", return_value=[dict(comodin[0], catch_all=False)]):
            self.assertEqual(sps.no_order_sibling(derma, [derma, ciru])["id"], "cirugia-x")

    def test_j4_still_holds_on_the_pack(self):
        self.assertEqual(sps.no_order_sibling(GINE, PACK)["id"], PRENATAL["id"])


class ThePageAgreesWithTheWizard(unittest.TestCase):
    def test_the_sibling_is_named_without_a_general_medicine_link(self):
        with mock.patch.object(site_catalog, "_services", return_value=[GINE, PRENATAL]), \
                mock.patch.object(sps, "referral_doctors_href", return_value=""):
            html = sps._no_order_html(GINE)
        self.assertIn('href="/service/control-prenatal-maternity"', html)


class AgeRangesNormalised(unittest.TestCase):
    def test_empty_none_and_string_bounds_are_the_same_range(self):
        gine = dict(GINE, edad={})
        self.assertIsNotNone(sps.no_order_sibling(gine, [gine, dict(PRENATAL, edad={"min": None})]))
        gine15 = dict(GINE, edad={"min": "15", "max": None})
        self.assertIsNotNone(sps.no_order_sibling(gine15, [gine15, dict(PRENATAL, edad={"min": 15})]))

    def test_a_different_range_still_is_none(self):
        gine15 = dict(GINE, edad={"min": 15})
        self.assertIsNone(sps.no_order_sibling(gine15, [gine15, dict(PRENATAL, edad={"min": 0, "max": 14})]))


if __name__ == "__main__":
    unittest.main()
