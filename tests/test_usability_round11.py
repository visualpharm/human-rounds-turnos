"""test_usability_round11.py — agent usability study 2026-11-29, round 11.

«Mis turnos» lists what to bring with the order line as the booked service
says it: a guide read off an order goes through prep_model.para_modo, like
Confirmá and the emails. No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.patient_web import catalog  # noqa: E402

_GUIDE = {"id": "eco", "traer": ["DNI"], "orden": {"opcional": "Orden si la tenés", "requerida": "Orden médica"}}


class CardBringsTheOrderAsTheServiceSaysIt(unittest.TestCase):
    def _row(self, modo):
        from app.modules.turnos import booking_requests
        with patch.object(catalog, "service_by_id", return_value={"id": "eco", "modo": modo}):
            return booking_requests._public_row({
                "id": "s1", "dni": "1", "servicio_id": "eco", "estado": "pendiente",
                "ai_json": {"preparacion": [dict(_GUIDE)]}})

    def test_order_only_service_requires_it_first(self):
        prep = self._row("solicitud_con_orden")["preparacion"][0]
        self.assertEqual(prep["traer"], ["Orden médica", "DNI"])
        self.assertNotIn("orden", prep)

    def test_other_service_keeps_it_optional_and_last(self):
        prep = self._row("solicitud")["preparacion"][0]
        self.assertEqual(prep["traer"], ["DNI", "Orden si la tenés"])


if __name__ == "__main__":
    unittest.main()
