"""test_usability_round53_review.py — code review of usability round 53, the server's half.

R6: the cancel confirmation says «Ya no te avisamos si se libera un turno antes» only when the server
confirmed the notice is off. The opt-out after a cancel is best-effort (a failure never undoes the
cancel), and the detail's `lista_espera_activo` reads a failed lookup as «off» — so neither says the
notice stopped. The cancel's answer carries `aviso_apagado`: True only when the waitlist read after
the opt-out succeeded and found no active notice; False when it is still active or the read failed.

No database: the row is built by hand, the collaborators are recorders.

Run:  python3 -m unittest discover -s tests -p test_usability_round53_review.py
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.modules.turnos import api_models  # noqa: E402
from app.modules.turnos import booking_patient  # noqa: E402
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.modules.turnos import booking_requests_store as store  # noqa: E402
from app.modules.turnos import waitlist  # noqa: E402

DNI = "90000053"
FUTURE = datetime.now(timezone.utc) + timedelta(days=3)


def _row(**over):
    row = {"id": 53, "servicio_id": "cardiologia", "centro_slug": "hospital", "estado": "aprobada",
           "turno_dt": FUTURE, "preferencia_horario": None, "motivo_rechazo": None, "created": None,
           "dni": DNI, "nombre": "Prueba", "apellido": "Cincuenta", "ai_json": {}}
    row.update(over)
    return row


class TestCancelSaysWhetherTheNoticeIsOff(unittest.TestCase):
    def _cancel(self, active, opt_out_error=None):
        cancelled = _row(estado="cancelada", cancelled_actor="paciente")
        with mock.patch.object(store, "get_booking_request", return_value=_row()), \
                mock.patch.object(store, "cancel", return_value=cancelled), \
                mock.patch.object(store, "holds_release_booking_request"), \
                mock.patch.object(store, "waitlist_active", **active), \
                mock.patch.object(br, "_emr_sync_enabled", return_value=False), \
                mock.patch.object(br, "_entrevista_field", return_value=None), \
                mock.patch.object(waitlist, "opt_out", side_effect=opt_out_error), \
                mock.patch.object(waitlist, "release_slot"):
            status, body = booking_patient.cancel_request(DNI, 53)
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        # the documented answer names the field
        self.assertIn("aviso_apagado", api_models.CancelOut.model_fields)
        api_models.CancelOut(**body)
        return body

    def test_a_confirmed_opt_out_says_the_notice_is_off(self):
        self.assertIs(self._cancel({"return_value": False}).get("aviso_apagado"), True)

    def test_a_notice_still_active_is_not_said_off(self):
        body = self._cancel({"return_value": True}, opt_out_error=RuntimeError("db"))
        self.assertIs(body.get("aviso_apagado"), False)

    def test_a_failed_read_is_not_said_off(self):
        # the detail reads it as off (best-effort), the confirmation must not
        body = self._cancel({"side_effect": RuntimeError("db")})
        self.assertIs(body["solicitud"].get("lista_espera_activo"), False)
        self.assertIs(body.get("aviso_apagado"), False)


if __name__ == "__main__":
    unittest.main()
