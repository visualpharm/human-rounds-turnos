"""test_usability_round53_account.py — usability round 53, «Mis turnos», the server's half.

J3: «Cancelados» goes by the time each turno was cancelled, newest first. The request keeps that
instant (`cancelled_at`, wire name `cancelada_en`) and the account's list already reads it from the
database; the patient projection now hands it on, for a cancelled row only, in the installation's
wall clock like `turno_dt`.

J4: the cancel confirmation says the earlier-slot notice stopped. The server stops it on every cancel,
a pending request's too — before, only an approved turno's was turned off, and a cancelled pending
request kept its opt-in marked active.

No database: the rows are built by hand, the collaborators are recorders.

Run:  python3 -m unittest discover -s tests -p test_usability_round53_account.py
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

FUTURE = datetime.now(timezone.utc) + timedelta(days=3)


def _row(**over):
    row = {"id": 53, "servicio_id": "cardiologia", "centro_slug": "hospital", "estado": "cancelada",
           "turno_dt": None, "preferencia_horario": None, "motivo_rechazo": None, "created": None,
           "dni": "90000053", "nombre": "Prueba", "apellido": "Cincuenta", "ai_json": {},
           "cancelled_actor": "paciente"}
    row.update(over)
    return row


class TestCancelledAtReachesThePatient(unittest.TestCase):
    def test_a_cancelled_row_carries_when_it_was_cancelled_in_wall_clock(self):
        cuando = datetime(2026, 12, 7, 14, 30, tzinfo=timezone.utc)
        out = br._public_row(_row(cancelada_en=cuando))
        self.assertEqual(out.get("cancelada_en"), "2026-12-07T11:30:00-03:00")
        # the typed answer of GET /api/requests lets it through
        self.assertEqual(api_models.PatientRequest(**out).cancelada_en, "2026-12-07T11:30:00-03:00")

    def test_a_row_that_is_not_cancelled_does_not(self):
        out = br._public_row(_row(estado="aprobada", turno_dt=FUTURE,
                                  cancelada_en=datetime(2026, 12, 1, tzinfo=timezone.utc)))
        self.assertNotIn("cancelada_en", out)

    def test_a_cancelled_row_without_the_instant_says_nothing(self):
        self.assertNotIn("cancelada_en", br._public_row(_row()))


class TestEveryCancelStopsTheNotice(unittest.TestCase):
    def _after(self, estado, turno_dt):
        with mock.patch.object(store, "holds_release_booking_request"), \
                mock.patch.object(br, "_emr_sync_enabled", return_value=False), \
                mock.patch.object(waitlist, "opt_out") as opt_out, \
                mock.patch.object(waitlist, "release_slot") as release:
            booking_patient._after_cancel(53, estado, turno_dt, {"id": 53, "servicio_id": "s", "centro_slug": "c"}, False)
        return opt_out, release

    def test_a_pending_request_cancelled_stops_its_notice(self):
        opt_out, release = self._after("pendiente", None)
        opt_out.assert_called_once_with(53)
        release.assert_not_called()  # no booked slot to offer

    def test_an_approved_turno_stops_it_and_offers_its_slot(self):
        opt_out, release = self._after("aprobada", FUTURE)
        opt_out.assert_called_once_with(53)
        release.assert_called_once_with("s", "c", FUTURE)

    def test_a_failing_opt_out_never_undoes_the_cancel(self):
        with mock.patch.object(store, "holds_release_booking_request"), \
                mock.patch.object(br, "_emr_sync_enabled", return_value=False), \
                mock.patch.object(waitlist, "opt_out", side_effect=RuntimeError("db")):
            out = booking_patient._after_cancel(53, "pendiente", None, {"id": 53}, False)
        self.assertEqual(out, {"id": 53})


if __name__ == "__main__":
    unittest.main()
