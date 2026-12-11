"""A slot lies entirely inside the doctor's window (start + step <= «Hasta»).

One rule, `schedule_policy.slot_starts` / `slot_fits`, for every place that cuts
a window: the patient/desk grid, the first free slot, the day queue's minutes,
the counters, `check_slot` and the percentage-overbooking count. A range that
is not a multiple of the step (8:00-9:25 every 10 min) never offers 9:20.
Already-booked turnos are never touched: this only governs OFFERING new slots.

Correr:  python3 -m unittest discover -s tests -p "test_slot_inside_window.py"
"""

import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.modules.turnos import doctor_appointments, schedule_policy  # noqa: E402
from app.patient_web import site_availability  # noqa: E402

# Monday 2026-12-07 07:00 ART.
_LUNES = datetime.datetime(2026, 12, 7, 7, 0)
_ODD = {"dias": [1], "desde": "08:00", "hasta": "09:25", "cada_min": 10}
_EVEN = {"dias": [1], "desde": "08:00", "hasta": "09:20", "cada_min": 10}
_TAIL = ["08:00", "08:10", "08:20", "08:30", "08:40", "08:50", "09:00", "09:10"]


class SlotInsideWindow(unittest.TestCase):
    def test_odd_range_grid_stops_before_the_tail(self):
        hours = sorted(site_availability._agenda_day_hours([_ODD], [], _LUNES.date(), _LUNES))
        self.assertEqual(hours, _TAIL)

    def test_even_range_is_unchanged(self):
        hours = sorted(site_availability._agenda_day_hours([_EVEN], [], _LUNES.date(), _LUNES))
        self.assertEqual(hours, _TAIL)
        self.assertEqual(len(hours), 8)

    def test_counter_and_grid_agree(self):
        for band in (_ODD, _EVEN):
            grid = site_availability._agenda_day_hours([band], [], _LUNES.date(), _LUNES)
            count = doctor_appointments._slots_by_day([band], [], 1, _LUNES)
            self.assertEqual(count.get("2026-12-07"), len(grid))
            self.assertEqual(
                doctor_appointments._minutes_of_day([band], [], "2026-12-07"), sorted(grid))

    def test_first_free_slot_skips_the_tail(self):
        # Everything up to 09:10 already past: the tail 09:20 is not offered.
        late = datetime.datetime(2026, 12, 7, 9, 15)
        self.assertIsNone(site_availability._next_in_window(
            late.date(), "08:00", "09:25", 10, late))
        self.assertEqual(site_availability._next_in_window(
            late.date(), "08:00", "09:20", 10, _LUNES), 8 * 60)

    def test_slot_fits(self):
        start, end = 8 * 60, 9 * 60 + 25
        self.assertTrue(schedule_policy.slot_fits(start, end, 10, 9 * 60 + 10))
        self.assertFalse(schedule_policy.slot_fits(start, end, 10, 9 * 60 + 20))
        self.assertFalse(schedule_policy.slot_fits(start, end, 10, 8 * 60 + 5))
        self.assertTrue(schedule_policy.slot_fits(start, 9 * 60 + 20, 10, 9 * 60 + 10))

    def test_window_shorter_than_one_step_offers_nothing(self):
        self.assertEqual(list(schedule_policy.slot_starts(480, 485, 10)), [])


if __name__ == "__main__":
    unittest.main()
