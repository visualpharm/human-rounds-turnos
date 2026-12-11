"""test_usability_round21.py — agent usability study 2026-11-29, round 21.

The service page prints its one-off dates under its own weekly grid; they
say «Además, …» there too, as on the doctor's page (J7). No Postgres needed.
"""

import datetime
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.patient_web import site_page_service, site_schedule  # noqa: E402


class TheServicePageSaysTheDateIsExtra(unittest.TestCase):
    # J7: «Cuándo se atiende · Martes · 07:30 – 12:15 … Martes 15 de diciembre ·
    # 08:00 – 12:00» read as a second weekly Tuesday.
    def test_extra_dates_under_the_service_week(self):
        extra = [{"fecha": "2026-12-15", "desde": "08:00", "hasta": "12:00"}]
        with patch.object(site_page_service, "_service_extra_dates", return_value=extra), \
                patch.object(site_schedule.site_base, "_today_art", return_value=datetime.date(2026, 11, 29)):
            html = site_page_service._service_extra_dates_html({"id": "gine"})
        self.assertIn("Además, el martes 15 de diciembre", html)


if __name__ == "__main__":
    unittest.main()
