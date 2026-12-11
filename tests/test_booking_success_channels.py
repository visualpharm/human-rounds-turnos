"""The answer to a new booking says where its confirmation will reach the person (`avisos`), by the
notices' own rule (`send.move_channels`), so the success page never promises WhatsApp where the
installation's WhatsApp notices are off, and names both channels when both write (usability round
7z, finding 72: «Puse WhatsApp y esperaba que me avisaran ahí, pero al final dice email»).
No database: the stored request and the account are stubbed."""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.modules.turnos import booking_create  # noqa: E402
from app.notifications import otp_send  # noqa: E402
from app.notifications import send  # noqa: E402

ROW = {"id": 41, "dni": "27888999", "solicitante_dni": "27888999", "contacto": "2254 555 666"}
ACCOUNT = {"dni": "27888999", "email": "ana@example.com"}


class TestBookingSuccessChannels(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(booking_create.store, "get_booking_request",
                                       side_effect=lambda sid: dict(ROW) if sid == 41 else None))
        self.enterContext(patch.object(send, "_account_user", return_value=dict(ACCOUNT)))

    def _answer(self):
        return booking_create._with_channels((200, {"ok": True, "id": 41, "estado": "pendiente"}))

    def test_whatsapp_notices_off_the_answer_names_email_alone(self):
        with patch.object(otp_send, "notificacion_permitida", return_value=False):
            status, payload = self._answer()
        self.assertEqual(status, 200)
        self.assertEqual(payload["avisos"], ["email"])

    def test_whatsapp_notices_on_the_answer_names_both(self):
        with patch.object(otp_send, "wa_provider", return_value="meta"), \
                patch.object(otp_send, "notificacion_permitida", return_value=True):
            _, payload = self._answer()
        self.assertEqual(payload["avisos"], ["email", "whatsapp"])

    def test_a_refusal_passes_untouched(self):
        refusal = (409, {"error": "limite_turnos_activos"})
        self.assertIs(booking_create._with_channels(refusal), refusal)

    def test_an_unreadable_request_leaves_the_field_out(self):
        with patch.object(booking_create.store, "get_booking_request", side_effect=RuntimeError("down")):
            _, payload = self._answer()
        self.assertNotIn("avisos", payload)

    def test_create_request_answers_through_it(self):
        with patch.object(booking_create, "_CREATE_STEPS", ()), \
                patch.object(booking_create, "_answer_pending", return_value=(200, {"ok": True, "id": 41})), \
                patch.object(otp_send, "notificacion_permitida", return_value=False):
            _, payload = booking_create.create_request({"dni": "27888999"}, {})
        self.assertEqual(payload["avisos"], ["email"])


if __name__ == "__main__":
    unittest.main()
