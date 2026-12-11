"""Usability round 56, J7 (c5, marcapasos-hospital): the «Solicitud enviada»
receipt of a pending request said nothing of what to bring, while the Mis
turnos card of the same request said «Qué llevar: Tu DNI y la orden médica»
(decisions 2026-12, round 46 J5 and round 48 J5).

Every success answer of `create_request` now carries the request's own list
(`llevar`, `booking_requests.receipt_bring` → `_public_row`, one source with
the card); the receipt prints it as one line when the service has no guide
(`tests/usability-round56-receipt.test.mjs`).

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round56_receipt.py
"""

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

from app.modules.turnos import booking_create as bc  # noqa: E402
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.notifications import send  # noqa: E402


def _row(**kw):
    base = {
        "id": 41, "servicio_id": "marcapasos-hospital", "centro_slug": "hospital",
        "estado": "pendiente", "turno_dt": None, "preferencia_horario": None,
        "motivo_rechazo": None, "created": None, "dni": "90000001",
        "solicitante_dni": "90000001", "nombre": "Prueba", "apellido": "Uno", "ai_json": {},
    }
    base.update(kw)
    return base


class TheReceiptCarriesWhatToBring(unittest.TestCase):
    def _bring(self, row, modo="solicitud_con_orden"):
        with mock.patch.object(br.store, "get_booking_request", return_value=row), \
                mock.patch.object(send, "_service_mode", return_value=modo), \
                mock.patch.object(br, "_service_preparation", return_value=[]):
            return br.receipt_bring(41)

    def test_the_receipt_list_is_the_cards_list(self):
        self.assertEqual(self._bring(_row()), ["Tu DNI", "la orden médica"])

    def test_a_service_without_order_says_the_dni(self):
        self.assertEqual(self._bring(_row(), modo="turno"), ["Tu DNI"])

    def test_a_turno_for_someone_else_names_whose_dni(self):
        llevar = self._bring(_row(dni="90000002", nombre="BENJAMÍN TOMÁS"), modo="turno")
        self.assertEqual(llevar, ["DNI de Benjamín y el tuyo"])

    def test_an_unreadable_row_says_nothing_and_breaks_nothing(self):
        with mock.patch.object(br.store, "get_booking_request", side_effect=RuntimeError("db down")):
            self.assertEqual(br.receipt_bring(41), [])
        with mock.patch.object(br.store, "get_booking_request", return_value=None):
            self.assertEqual(br.receipt_bring(41), [])

    def test_every_success_shape_carries_it(self):
        # pending, approved and the lost-race answers end in _with_interview;
        # the idempotent replay goes through it too
        with mock.patch.object(br, "_entrevista_field", return_value=None), \
                mock.patch.object(br, "receipt_bring", return_value=["Tu DNI", "la orden médica"]):
            out = bc._with_interview({"ok": True, "id": 41, "estado": "pendiente"}, 41, None)
            self.assertEqual(out["llevar"], ["Tu DNI", "la orden médica"])
            with mock.patch.object(bc, "_name_assigned_doctor"):
                replay = bc._respuesta_idem_existente({"id": 41, "estado": "pendiente", "ai_json": {}}, None)
            self.assertEqual(replay["llevar"], ["Tu DNI", "la orden médica"])


if __name__ == "__main__":
    unittest.main()
