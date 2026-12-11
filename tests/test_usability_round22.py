"""test_usability_round22.py — agent usability study 2026-11-30, round 22.

J6: «Confirmá tu solicitud» of a turno that confirms itself named nobody,
and the receipt then named the doctor the server put on it. The hold of the
time now answers with that same doctor, resolved by the same two functions
the confirmation uses. No Postgres needed.
"""

import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.turnos import booking_create, booking_requests, booking_horizon, slot_holds  # noqa: E402

_DIA, _HORA = "2026-12-01", "14:40"


class TheHoldNamesWhoConfirmsTheTime(unittest.TestCase):
    def _confirming(self, servicio, owner="m7", doctor=("ANA GARCÍA", "m7")):
        # the caller hands over the service record it already loaded: no reload
        with patch.object(booking_requests, "_service_full", side_effect=AssertionError("reloaded")), \
                patch.object(booking_requests, "_resolve_slot_doctor", return_value=owner) as resolve, \
                patch.object(booking_create, "_auto_confirm_doctor", return_value=doctor) as auto:
            out = booking_create.confirming_doctor("clinica", _DIA, _HORA, prefer="m9", servicio=servicio)
        return out, resolve, auto

    def test_a_turno_that_confirms_itself_names_the_slot_owner(self):
        out, resolve, auto = self._confirming({"id": "clinica", "auto_confirmar": True})
        # the receipt's name: format.person_name of the doctor the turno will carry
        self.assertEqual(out, {"id": "m7", "nombre": "Ana García"})
        servicio = {"id": "clinica", "auto_confirmar": True}
        resolve.assert_called_once_with("clinica", _DIA, _HORA, prefer="m9", servicio=servicio)
        auto.assert_called_once_with("clinica", "m7", servicio=servicio)

    def test_a_request_the_desk_reviews_names_nobody(self):
        # the desk may assign anyone: Confirmá keeps «lo asigna el centro»
        out, resolve, _auto = self._confirming({"id": "clinica", "modo": "solicitud"})
        self.assertIsNone(out)
        resolve.assert_not_called()

    def test_a_time_no_doctor_of_the_pool_holds_names_nobody(self):
        out, _resolve, _auto = self._confirming({"id": "clinica", "auto_confirmar": True},
                                                owner=None, doctor=(None, None))
        self.assertIsNone(out)

    def test_the_hold_answer_carries_the_doctor(self):
        body = json.dumps({"servicio_id": "clinica", "dia": _DIA, "hora": _HORA,
                           "medico_id": "m9"}).encode()
        with patch.object(slot_holds, "_allowed", return_value=True), \
                patch.object(slot_holds, "_service_by_id", return_value={"id": "clinica", "modo": "solicitud"}), \
                patch.object(slot_holds, "_service_holdable", return_value=True), \
                patch.object(booking_horizon, "check_slot", return_value=None), \
                patch.object(slot_holds, "try_take", return_value=True), \
                patch.object(booking_create, "confirming_doctor",
                             return_value={"id": "m7", "nombre": "Ana García"}) as quien:
            status, payload = slot_holds.create_hold("203.0.113.9", body, lambda: 15)
        self.assertEqual(status, 200)
        self.assertEqual(payload["medico"], {"id": "m7", "nombre": "Ana García"})
        quien.assert_called_once_with("clinica", _DIA, _HORA, prefer="m9",
                                      servicio={"id": "clinica", "modo": "solicitud"})

    def test_a_renewal_resolves_no_doctor(self):
        # the keep-alive of every step: the doctor the take named stays on the client
        body = json.dumps({"servicio_id": "clinica", "dia": _DIA, "hora": _HORA, "token": "t",
                           "medico_id": "m9", "renovar": True}).encode()
        with patch.object(slot_holds, "_allowed", return_value=True), \
                patch.object(slot_holds, "_service_by_id", return_value={"id": "clinica"}), \
                patch.object(slot_holds, "_service_holdable", return_value=True), \
                patch.object(booking_horizon, "check_slot", return_value=None), \
                patch.object(slot_holds, "try_take", return_value=True), \
                patch.object(booking_create, "confirming_doctor") as quien:
            status, payload = slot_holds.create_hold("203.0.113.9", body, lambda: 15)
        self.assertEqual(status, 200)
        self.assertNotIn("medico", payload)
        quien.assert_not_called()

    def test_a_failed_lookup_never_costs_the_hold(self):
        body = json.dumps({"servicio_id": "clinica", "dia": _DIA, "hora": _HORA}).encode()
        with patch.object(slot_holds, "_allowed", return_value=True), \
                patch.object(slot_holds, "_service_by_id", return_value={"id": "clinica"}), \
                patch.object(slot_holds, "_service_holdable", return_value=True), \
                patch.object(booking_horizon, "check_slot", return_value=None), \
                patch.object(slot_holds, "try_take", return_value=True), \
                patch.object(booking_create, "confirming_doctor", side_effect=RuntimeError("catálogo")):
            status, payload = slot_holds.create_hold("203.0.113.9", body, lambda: 15)
        self.assertEqual(status, 200)
        self.assertNotIn("medico", payload)


class OneRuleForATurnoThatConfirmsItself(unittest.TestCase):
    """The hold's name and the confirmation itself ask ONE helper whether a
    service's turno confirms itself, so the two cannot drift apart."""

    def test_both_paths_ask_the_one_helper(self):
        servicio = {"id": "clinica", "auto_confirmar": True}
        with patch.object(booking_create, "_confirms_itself", return_value=False) as rule, \
                patch.object(booking_requests, "_resolve_slot_doctor") as resolve:
            self.assertIsNone(booking_create.confirming_doctor("clinica", _DIA, _HORA, servicio=servicio))
        rule.assert_called_once_with(servicio)
        resolve.assert_not_called()
        b = SimpleNamespace(sid=1, ai_json=None, servicio_id="clinica", allow_auto_confirmation=True,
                            slot_dt=object(), limite_medico_id="m7")
        with patch.object(booking_requests, "_service_full", return_value=servicio), \
                patch.object(booking_create, "_confirms_itself", return_value=False) as rule:
            self.assertIsNone(booking_create._step_auto_confirmation(b))
        rule.assert_called_once_with(servicio)

    def test_the_rule(self):
        self.assertTrue(booking_create._confirms_itself({"auto_confirmar": True}))
        self.assertFalse(booking_create._confirms_itself({"modo": "solicitud"}))
        self.assertFalse(booking_create._confirms_itself(None))


if __name__ == "__main__":
    unittest.main()
