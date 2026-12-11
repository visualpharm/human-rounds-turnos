"""A service page names the one-off days its professionals open for it under
«Cuándo se atiende»: the weekly grid said Wednesday, Friday and Saturday
afternoons while «Quién atiende» offered «vie 11 dic, 08:00» (usability
round 13, J3, Ecocardiograma on pinamar). A day already gone, a day closed
and another service's extra stay out.

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_service_extra_dates.py
"""

import datetime
import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _clock  # noqa: E402
import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.modules.turnos import doctor_windows  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402

_NOW = datetime.datetime(2026, 11, 29, 10, 0)
_SVC = {"id": "eco", "centro": "hosp"}
_DOC = {"id": "d1", "nombre": "Doc Uno"}
_SRC = {"centro": "hosp", "servicio": "eco", "franjas": [{"dias": [3], "desde": "10:00", "hasta": "12:00"}],
        "excepciones": [
            {"tipo": "cerrado", "desde_fecha": "2026-11-19", "hasta_fecha": "2026-12-10"},
            {"tipo": "extra", "fecha": "2026-12-11", "desde": "08:00", "hasta": "12:00"},
            {"tipo": "extra", "fecha": "2026-11-20", "desde": "08:00", "hasta": "12:00"},
            {"tipo": "extra", "fecha": "2026-12-05", "desde": "08:00", "hasta": "12:00"},
            # a Wednesday's copy of the regular Wednesday band says nothing new
            {"tipo": "extra", "fecha": "2026-12-16", "desde": "10:00", "hasta": "12:00"},
            # a window that ends before it starts, and one months away
            {"tipo": "extra", "fecha": "2026-12-17", "desde": "12:00", "hasta": "08:00"},
            {"tipo": "extra", "fecha": "2027-03-01", "desde": "08:00", "hasta": "12:00"},
        ]}


class ServiceExtraDatesTest(unittest.TestCase):
    def _run(self, srcs):
        with mock.patch.object(P, "service_doctors", return_value=([_DOC], [_DOC])), \
                mock.patch.object(doctor_windows, "for_service", return_value=srcs):
            return P._service_extra_dates(_SVC, now=_NOW)

    def test_only_the_coming_open_one_off_day(self):
        self.assertEqual(self._run([_SRC]), [{"fecha": "2026-12-11", "desde": "08:00", "hasta": "12:00"}])

    def test_two_professionals_on_the_same_day_read_once(self):
        self.assertEqual(len(self._run([_SRC, dict(_SRC)])), 1)

    def test_no_extra_no_lines(self):
        self.assertEqual(self._run([{"franjas": _SRC["franjas"], "excepciones": []}]), [])
        with mock.patch.object(P, "_service_extra_dates", return_value=[]):
            self.assertEqual(P._service_extra_dates_html(_SVC), "")

    def test_the_line_names_the_date(self):
        # Two weeks before the mocked day: with the real clock the line says
        # «mañana» on the 10th of December instead of naming the month.
        _clock.freeze(self, "2026-11-27T15:00:00Z")
        with mock.patch.object(P, "_service_extra_dates",
                               return_value=[{"fecha": "2026-12-11", "desde": "08:00", "hasta": "12:00"}]):
            html = P._service_extra_dates_html(_SVC)
        self.assertIn("diciembre", html)
        self.assertIn("de 8 a 12", html)


if __name__ == "__main__":
    unittest.main()
