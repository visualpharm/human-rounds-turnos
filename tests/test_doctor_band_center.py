"""A professional who works at several centers gets the center named under
«Primer turno libre»; one who works at one does not (usability round 13, J4:
one doctor attends three CAPS and the band offered a bare date).

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_doctor_band_center.py
"""

import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.patient_web import site_centers  # noqa: E402
from app.patient_web import site_page_doctors as D  # noqa: E402

_CENTERS = {"ostende": {"name": "CAPS Ostende"}, "valeria": {"name": "CAPS Valeria"}}


class DoctorBandCenterTest(unittest.TestCase):
    def _band(self, m, s):
        with mock.patch.object(site_centers, "_centers_by_slug", return_value=_CENTERS):
            return D._doctor_band_center_html(m, s)

    def test_several_centers_name_the_one_of_the_time(self):
        m = {"centro": "valeria", "centros": [{"centro": "valeria"}, {"centro": "ostende"}]}
        self.assertIn("CAPS Ostende", self._band(m, {"centro": "ostende"}))

    def test_one_center_says_nothing_more(self):
        m = {"centro": "valeria", "centros": [{"centro": "valeria"}, {"centro": "valeria"}]}
        self.assertEqual(self._band(m, {"centro": "valeria"}), "")
        self.assertEqual(self._band({"centro": "valeria"}, {"centro": "valeria"}), "")

    def test_no_service_no_line(self):
        m = {"centro": "valeria", "centros": [{"centro": "ostende"}]}
        self.assertEqual(self._band(m, None), "")


if __name__ == "__main__":
    unittest.main()
