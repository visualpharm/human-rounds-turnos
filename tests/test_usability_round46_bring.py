"""Usability round 46, J5 (demo c5): a Mis turnos card said nothing of what
to bring when the service has no preparation guide (the demo's Cardiología).

The WhatsApp reminder already had the default — «Qué llevar: Tu DNI», plus
«la orden médica» when the turno came with an order or its service asks for
one, plus whatever the guide says to bring. The card now reads the SAME list
(`send.bring_items`, the one source `_wa_bring` joins into a line), carried
on the patient's own row as `llevar`; the card's side is
`tests/usability-round46-card.test.mjs`. Nothing is invented for a service
with no guide: only the DNI and the order."""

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

from app.modules.turnos import api_models, prep_model  # noqa: E402,F401
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.notifications import send  # noqa: E402

GUIA = [{"estudio": "Ecografía", "traer": ["Estudios anteriores", "Tu DNI"], "ayuno_horas": 0}]


def _row(**kw):
    base = {
        "id": 7, "servicio_id": "cardiologia", "centro_slug": "hospital",
        "estado": "aprobada", "turno_dt": None, "preferencia_horario": None,
        "motivo_rechazo": None, "created": None, "dni": "90000001",
        "nombre": "Prueba", "apellido": "Uno", "ai_json": {},
    }
    base.update(kw)
    return base


class OneSourceForWhatToBring(unittest.TestCase):
    def test_the_dni_alone_for_a_service_without_order_or_guide(self):
        with mock.patch.object(send, "_service_mode", return_value="turno"):
            self.assertEqual(send.bring_items(_row(), [], "es"), ["Tu DNI"])

    def test_the_order_when_the_service_asks_for_one(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud_con_orden"):
            self.assertEqual(send.bring_items(_row(), [], "es"), ["Tu DNI", "la orden médica"])

    def test_the_order_when_the_turno_came_with_one(self):
        with mock.patch.object(send, "_service_mode", return_value="turno"):
            self.assertEqual(send.bring_items(_row(orden_key="k"), [], "es"), ["Tu DNI", "la orden médica"])

    def test_the_guide_adds_its_own_without_repeating_the_dni(self):
        with mock.patch.object(send, "_service_mode", return_value="turno"):
            self.assertEqual(send.bring_items(_row(), GUIA, "es"), ["Tu DNI", "estudios anteriores"])

    def test_the_whatsapp_line_is_the_same_list(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud_con_orden"):
            self.assertEqual(send._wa_bring(_row(), [], "es"), "Tu DNI y la orden médica")


class TheCardRowCarriesIt(unittest.TestCase):
    def _pub(self, modo, **kw):
        with mock.patch.object(send, "_service_mode", return_value=modo), \
                mock.patch.object(br, "_service_preparation", return_value=[]):
            return br._public_row(_row(**kw))

    def test_a_service_without_guide_still_says_the_dni(self):
        self.assertEqual(self._pub("turno")["llevar"], ["Tu DNI"])

    def test_and_the_order_when_it_asks_for_one(self):
        self.assertEqual(self._pub("solicitud_con_orden")["llevar"], ["Tu DNI", "la orden médica"])

    def test_the_patient_model_declares_it(self):
        self.assertIn("llevar", api_models.PatientRequest.model_fields)


if __name__ == "__main__":
    unittest.main()
