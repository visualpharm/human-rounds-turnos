"""Usability round 31, J1 (c5): the demo keep-alive undid the visitor's own cancel.

The patient demo's walkthrough patient cancelled Cardiology on the account page; a
keep-alive tick (`demo_refresh` every five minutes -> `_asegurar_turno_destacado`)
put the row back to «aprobada» before the next chat message, so the chat — which
read the database fresh — said «Confirmed» while the open account page still
showed «Cancelada por vos». A cancellation the visitor just made stands; only an
old one (a visitor long gone) is repaired for the next visitor.
"""

import os
import sys
import unittest
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401
import _seed_demo_base as base  # noqa: E402
from _seed_demo_base import FROZEN, _Base, _q  # noqa: E402
import scripts.seed_demo_all as sd  # noqa: E402

_db, setUpModule, tearDownModule = base.per_module("sana_turnos_test_r31_demo")


class TestTheVisitorsCancelStands(_Base):

    def _futuras(self):
        return _q("SELECT id, status, appointment_at FROM booking_requests "
                  "WHERE dni=%s AND appointment_at > %s ORDER BY appointment_at",
                  (sd.DEMO_PATIENT["dni"], FROZEN))

    def _cancelar(self, rid, hace_min):
        _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id=%s",
           (FROZEN - timedelta(minutes=hace_min), rid))

    def _estado(self, rid):
        return _q("SELECT status FROM booking_requests WHERE id=%s", (rid,))[0]["status"]

    def test_a_cancel_made_minutes_ago_is_not_undone_by_the_tick(self):
        sd.seed(force=True)
        filas = self._futuras()
        self.assertGreaterEqual(len(filas), 2, filas)
        for fila in filas:
            self._cancelar(fila["id"], 3)
        sd._asegurar_turno_destacado()
        self.assertEqual([self._estado(f["id"]) for f in filas], ["cancelada"] * len(filas))

    def test_an_old_cancel_is_repaired_for_the_next_visitor(self):
        sd.seed(force=True)
        filas = self._futuras()
        for fila in filas:
            self._cancelar(fila["id"], sd._CANCELACION_RESPETADA_MIN + 5)
        self.assertTrue(sd._asegurar_turno_destacado())
        self.assertEqual([self._estado(f["id"]) for f in filas], ["aprobada"] * len(filas))


if __name__ == "__main__":
    unittest.main()
