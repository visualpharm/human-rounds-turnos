"""The six-day cut of the slot grid counts days that still have a free hour.

salud, 2026-11-16: «no se puede asignar turnos en diciembre en este
profesional». An endocrinologist attending Monday to Wednesday, 12:00-13:30
every 15 minutes: the grid offered the first six days of the agenda WITH
hours, counted before the taken ones were dropped. November held those six
days, so the desk's «Crear turno» never reached December (its month calendar
is drawn from the same list), and a patient whose first six days were full
saw «no hay turnos» with free days inside the window.

  - the desk (inside `booking_horizon.staff()`) gets every day of its window;
  - for the patient the cut counts only days that keep a free hour.
"""
import os
import sys
import unittest
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from unittest import mock  # noqa: E402

from app.core import config  # noqa: E402
from app.modules.turnos import booking_horizon, site_holidays  # noqa: E402
from app.patient_web import site_availability  # noqa: E402

# Monday 2026-11-16, before the first hour.
NOW = datetime(2026, 11, 16, 9, 0)
AGENDA = {"franjas": [{"dias": [1, 2, 3], "desde": "12:00", "hasta": "13:30", "cada_min": 15}]}
# The first six days of that agenda: 16, 17, 18, 23, 24, 25 of November.
FIRST_SIX = ("2026-11-16", "2026-11-17", "2026-11-18", "2026-11-23", "2026-11-24", "2026-11-25")


def _days(slots):
    return sorted({t["dia"] for t in slots})


class _Pinned(unittest.TestCase):
    """No holidays and the default window, whatever the database of the run holds
    (23/11/2026 is a national holiday in the country pack)."""

    def setUp(self):
        for patcher in (mock.patch.object(site_holidays, "by_date", return_value={}),
                        mock.patch.object(config, "_db_overrides", return_value={})):
            patcher.start()
            self.addCleanup(patcher.stop)


class TestDeskReachesEveryDayOfItsWindow(_Pinned):
    def test_the_queue_sees_every_day_too(self):
        days = _days(site_availability._agenda_slots(AGENDA, now=NOW, all_days=True))
        self.assertIn("2026-12-15", days)
        self.assertEqual(tuple(days[:6]), FIRST_SIX)

    def test_patient_grid_keeps_six_days(self):
        self.assertEqual(tuple(_days(site_availability._agenda_slots(AGENDA, now=NOW))), FIRST_SIX)

    def test_desk_grid_reaches_december(self):
        with booking_horizon.staff():
            days = _days(site_availability._agenda_slots(AGENDA, now=NOW))
        for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-09", "2026-12-14", "2026-12-15"):
            self.assertIn(day, days)
        self.assertGreater(len(days), site_availability._SLOTS_DAYS)

    def test_wizard_calendar_gets_every_free_day(self):
        # usability round 17, J1: «Otras fechas» greyed free days past the cut
        with site_availability.whole_window():
            days = _days(site_availability._agenda_slots(AGENDA, now=NOW))
            self.assertEqual(site_availability._desk_or_six(list(range(9))), list(range(9)))
        self.assertIn("2026-12-14", days)
        self.assertGreater(len(days), site_availability._SLOTS_DAYS)
        # outside the block the patient's bands keep the cut
        self.assertEqual(tuple(_days(site_availability._agenda_slots(AGENDA, now=NOW))), FIRST_SIX)

    def test_desk_day_keeps_every_hour(self):
        with booking_horizon.staff():
            slots = site_availability._agenda_slots(AGENDA, now=NOW)
        self.assertEqual([t["hora"] for t in slots if t["dia"] == "2026-12-01"],
                         ["12:00", "12:15", "12:30", "12:45", "13:00", "13:15"])


class TestPatientCutCountsFreeDays(_Pinned):
    def test_full_days_do_not_use_up_the_cut(self):
        taken = lambda dia, hora: dia in FIRST_SIX   # noqa: E731
        days = _days(site_availability._agenda_slots(AGENDA, now=NOW, taken=taken))
        self.assertEqual(days[0], "2026-11-30")
        self.assertIn("2026-12-01", days)
        self.assertLessEqual(len(days), site_availability._SLOTS_DAYS)
        self.assertFalse(set(days) & set(FIRST_SIX))

    def test_a_day_with_one_free_hour_counts_and_shows_only_it(self):
        taken = lambda dia, hora: dia == "2026-11-16" and hora != "13:15"   # noqa: E731
        slots = site_availability._agenda_slots(AGENDA, now=NOW, taken=taken)
        self.assertEqual([t["hora"] for t in slots if t["dia"] == "2026-11-16"], ["13:15"])
        self.assertEqual(tuple(_days(slots)), FIRST_SIX)

    def test_the_patient_window_still_ends_the_grid(self):
        taken = lambda dia, hora: True   # noqa: E731
        self.assertEqual(site_availability._agenda_slots(AGENDA, now=NOW, taken=taken), [])
        days = _days(site_availability._agenda_slots(
            AGENDA, now=NOW, taken=lambda dia, hora: dia < "2026-12-14"))
        # 31 days from 16/11: the last bookable day is 16/12.
        self.assertEqual(days, ["2026-12-14", "2026-12-15", "2026-12-16"])


if __name__ == "__main__":
    unittest.main()
