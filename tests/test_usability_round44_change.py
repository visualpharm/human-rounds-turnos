"""Usability round 44, A (c1): a turno booked with «Cualquiera» and then
changed opened the calendar locked on the doctor the system had assigned.

The row could not say «Cualquiera»: a time picked from the any-doctor grid
sends its one holder as `slot_medico_id` (the minute must be taken from
someone), and an approved row names its `medico_asignado_id` — the same two
fields a time picked from a named doctor's block leaves. So «Cambiar día»
took the assigned doctor as the patient's own choice.

Now the patient's choice travels with the request (`cualquiera`, stored in
`booking_requests.any_doctor`, Alembic 0086) and comes back on the
patient's own row, so the change keeps every doctor of the service open
(the page side is `tests/usability-round44-change.test.mjs`)."""

import os
import sys
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db_booking  # noqa: E402
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.modules.turnos import api_models  # noqa: E402

import _dbtest  # noqa: E402
import test_create_request_steps as steps  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_usab_r44_change")


def setUpModule():
    steps.setUpModule()
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class TheBookingSaysCualquiera(unittest.TestCase):
    def test_a_time_from_the_any_doctor_grid_is_stored_as_cualquiera(self):
        res = steps.run(body={**steps.SLOT, "slot_medico_id": "doc-1", "cualquiera": True})
        self.assertEqual(res.status, 200, res.body)
        self.assertIs(res.kw("create")["cualquiera"], True)

    def test_a_time_from_a_named_doctor_is_not(self):
        res = steps.run(body={**steps.SLOT, "slot_medico_id": "doc-1"})
        self.assertIs(res.kw("create")["cualquiera"], False)

    def test_only_a_true_counts(self):
        res = steps.run(body={**steps.SLOT, "slot_medico_id": "doc-1", "cualquiera": "no"})
        self.assertIs(res.kw("create")["cualquiera"], False)

    def test_the_body_model_declares_it(self):
        self.assertIn("cualquiera", api_models.BookingRequestIn.model_fields)
        self.assertIn("cualquiera", api_models.PatientRequest.model_fields)


class TheRowKeepsIt(unittest.TestCase):
    def setUp(self):
        if not _db.have_db:
            self.skipTest(_db.skip_reason)

    def _create(self, dni, **kw):
        return db_booking.create_booking_request_with_limit(
            dni, "Ana", "Paz", date(1980, 1, 2), "c", "endo-x", "caps-x", 5, slot_medico_id="doc-1", **kw)

    def test_stored_and_read_back_on_the_patients_row(self):
        fila = self._create("30111222", cualquiera=True)
        self.assertIs(fila["cualquiera"], True)
        self.assertIs(br._public_row(db_booking.get_booking_request(fila["id"]))["cualquiera"], True)

    def test_a_named_doctor_row_says_nothing(self):
        fila = self._create("30111333")
        self.assertIs(fila["cualquiera"], False)
        self.assertNotIn("cualquiera", br._public_row(db_booking.get_booking_request(fila["id"])))


if __name__ == "__main__":
    unittest.main()
