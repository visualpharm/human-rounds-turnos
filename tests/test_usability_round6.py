"""test_usability_round6.py — agent usability study 2026-11-28, round 6.

A preparation keyword counts only at the start of a word: kinesiology
(«rehabilitación») no longer gets the CT-scan guide because «tac» sits inside
it. No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.turnos import prep_model  # noqa: E402
from app.patient_web import site_catalog, site_preparation  # noqa: E402

_GUIDES = [
    {"id": "tomografia-general", "match": ["tac", "tomografia"]},
    {"id": "kinesio", "match": ["kinesiologia"]},
]


class KeywordAtWordStart(unittest.TestCase):
    def test_keyword_in(self):
        self.assertFalse(prep_model.keyword_in("tac", "kinesiologia y rehabilitacion"))
        self.assertTrue(prep_model.keyword_in("tac", "tac de cerebro"))
        self.assertTrue(prep_model.keyword_in("tac", "rehabilitacion y tac"))
        self.assertTrue(prep_model.keyword_in("ecografia", "ecografias obstetricas"))
        self.assertFalse(prep_model.keyword_in("", "tac"))

    def test_rehabilitation_gets_no_ct_guide(self):
        with patch.object(site_catalog, "_preparations", return_value=[_GUIDES[0]]):
            self.assertIsNone(site_preparation._prep_match("Kinesiología y rehabilitación"))
            self.assertEqual(site_preparation._prep_match("Tomografía (TAC)")["id"], "tomografia-general")
            self.assertEqual(site_preparation._prep_match("TAC de tórax")["id"], "tomografia-general")


class ServiceGuideStandingInForTheOrder(unittest.TestCase):
    """J83: the card adds «si tu orden indica otro ayuno, seguí tu orden» when
    the guide it shows is the service's, even if analyze-order stored it."""

    def _row(self, ai):
        from app.modules.turnos import booking_requests
        return booking_requests._public_row({
            "id": "s1", "dni": "1", "servicio_id": "laboratorio", "estado": "pendiente",
            "ai_json": ai, "orden_path": "/no/such/file.pdf"})

    def test_flagged_guide_says_the_order_wins(self):
        out = self._row({"preparacion": [{"id": "lab", "ayuno_horas": 8}], "preparacion_de_servicio": True})
        self.assertIs(out.get("prep_de_servicio"), True)

    def test_guide_read_off_the_order_says_it_too(self):
        # Round 8 J104: the matched guide's hours are still the catalog's.
        out = self._row({"preparacion": [{"id": "lab", "ayuno_horas": 8}]})
        self.assertIs(out.get("prep_de_servicio"), True)

    def test_no_order_sent_no_line(self):
        from app.modules.turnos import booking_requests
        out = booking_requests._public_row({
            "id": "s1", "dni": "1", "servicio_id": "laboratorio", "estado": "pendiente",
            "ai_json": {"preparacion": [{"id": "lab", "ayuno_horas": 8}]}})
        self.assertNotIn("prep_de_servicio", out)


class ChatSaysAutoConfirmedServicesConfirmAtOnce(unittest.TestCase):
    """J86: the chat told every bookable service «el hospital lo confirma»."""

    def test_auto_confirm_is_confirmed_on_booking(self):
        from app.modules.chat import chat_tools
        with patch.object(site_catalog, "admission_center", return_value=None):
            auto = chat_tools._como_se_atiende({"modo": "solicitud", "auto_confirmar": True})
            plain = chat_tools._como_se_atiende({"modo": "solicitud"})
            orden = chat_tools._como_se_atiende({"modo": "solicitud_con_orden", "auto_confirmar": True})
            walkin = chat_tools._como_se_atiende({"modo": "walkin", "apertura_mismo_dia": True})
        self.assertNotIn("el hospital lo confirma", auto)
        self.assertIn("confirmado en el momento", auto)
        self.assertIn("el hospital lo confirma", plain)
        self.assertIn("ORDEN", orden)
        self.assertIn("confirmado en el momento", orden)
        self.assertIn("por orden de llegada", walkin)


if __name__ == "__main__":
    unittest.main()
