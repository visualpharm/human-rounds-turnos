"""The next walk-in window is searched until it is found, at most 60 days
ahead, the same in `app/core/hours_parse.py` and `static/platform/hours.mjs`
(usability round 38, J5).

On Friday 2026-12-04 with Monday 7 and Tuesday 8 closed, a Tuesday-only sign
(«Martes de 8 a 12 h») had no next window: the search looked 7 days ahead
plus one per closed day, stopped on Wednesday 9 and never reached Tuesday 15,
so the listing row kept the server's «Vení en el día». The same happened to a
Friday-only sign across Christmas and New Year, two closed Fridays in a row.

Run:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_walkin_next_window_horizon.py
"""

import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import unittest

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import hours_parse  # noqa: E402
from app.patient_web import site_listing_render  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSTALLATION_TZ = "America/Argentina/Buenos_Aires"

TUESDAYS = "Martes de 8 a 12 h"
FRIDAYS = "Viernes de 8 a 12 h"
MON_TUE_CLOSED = ["2026-12-07", "2026-12-08"]
CHRISTMAS_NEW_YEAR = ["2026-12-25", "2027-01-01"]
NOTHING_AHEAD = {"abierto": False, "proxima": None}


def _tuesdays_closed(count):
    """The first `count` Tuesdays from Tuesday 2026-12-08, closed."""
    first = datetime.date(2026, 12, 8)
    return [(first + datetime.timedelta(days=7 * k)).isoformat() for k in range(count)]


# (label, sign, instant in the installation's clock, closed days)
CASES = [
    ("friday 10:00, Mon+Tue closed, Tuesday-only", TUESDAYS, (2026, 12, 4, 10, 0), MON_TUE_CLOSED),
    ("friday 13:12, Mon+Tue closed, Tuesday-only", TUESDAYS, (2026, 12, 4, 13, 12), MON_TUE_CLOSED),
    ("thursday before Christmas, Friday-only", FRIDAYS, (2026, 12, 24, 10, 0), CHRISTMAS_NEW_YEAR),
    ("Christmas day, Friday-only", FRIDAYS, (2026, 12, 25, 9, 0), CHRISTMAS_NEW_YEAR),
    ("saturday after Christmas, Friday-only", FRIDAYS, (2026, 12, 26, 9, 0), CHRISTMAS_NEW_YEAR),
    ("eight Tuesdays closed: the ninth is day 60", TUESDAYS, (2026, 12, 4, 10, 0), _tuesdays_closed(8)),
    ("nine Tuesdays closed: the tenth is past the cap", TUESDAYS, (2026, 12, 4, 10, 0), _tuesdays_closed(9)),
    ("no closure: next Tuesday", TUESDAYS, (2026, 12, 4, 10, 0), []),
]


def _estado(case):
    _label, sign, inst, closed = case
    return hours_parse.estado(sign, datetime.datetime(*inst), closed)


class NextWindowBehindClosedDaysTest(unittest.TestCase):
    def test_tuesday_only_behind_closed_monday_and_tuesday_is_next_tuesday(self):
        for case in CASES[:2]:
            e = _estado(case)
            self.assertNotEqual(e, NOTHING_AHEAD, case[0])
            self.assertFalse(e["abierto"], case[0])
            self.assertEqual((e["dia"], e["off"], e["min"], e.get("fecha")), (2, 11, 480, "2026-12-15"), case[0])

    def test_friday_only_across_christmas_and_new_year_is_friday_8_january(self):
        for case, off in zip(CASES[2:5], (15, 14, 13)):
            e = _estado(case)
            self.assertNotEqual(e, NOTHING_AHEAD, case[0])
            self.assertEqual((e["dia"], e["off"], e.get("fecha")), (5, off, "2027-01-08"), case[0])

    def test_the_search_stops_at_sixty_days(self):
        e = _estado(CASES[5])
        self.assertEqual((e["off"], e.get("fecha")), (60, "2027-02-02"))
        self.assertEqual(_estado(CASES[6]), NOTHING_AHEAD)

    def test_without_closures_nothing_changes(self):
        e = _estado(CASES[7])
        self.assertEqual((e["dia"], e["off"], e.get("fecha")), (2, 4, None))


class ListingRowTest(unittest.TestCase):
    """The listing row the server draws: a dated window, not «Vení en el día»
    (walkin_state None leaves that text in the cell)."""

    def test_the_row_reads_tuesday_15(self):
        w = site_listing_render.walkin_state(TUESDAYS, datetime.datetime(2026, 12, 4, 10, 0), MON_TUE_CLOSED)
        self.assertIsNotNone(w)
        self.assertFalse(w["open"])
        self.assertEqual(w["iso"], "2026-12-15")
        self.assertNotIn("Vení en el día", w["texto"])


SCRIPT = (
    "import * as H from './static/platform/hours.mjs';"
    "const cases = JSON.parse(process.argv[1]);"
    "console.log(JSON.stringify(cases.map((c) => H.estado(c[1], new Date(c[2]), c[3]))));")


def _utc(inst):
    """The installation's wall clock (UTC-3, no DST) as a UTC ISO instant."""
    return (datetime.datetime(*inst) + datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:00Z")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PythonAndJavascriptAgreeTest(unittest.TestCase):
    def test_same_window_for_every_case(self):
        payload = [[label, sign, _utc(inst), closed] for label, sign, inst, closed in CASES]
        done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, json.dumps(payload)],
                              cwd=ROOT, capture_output=True, text=True, timeout=60,
                              env={**os.environ, "TZ": INSTALLATION_TZ})
        self.assertEqual(done.returncode, 0, done.stderr)
        for case, js in zip(CASES, json.loads(done.stdout)):
            self.assertEqual(json.loads(json.dumps(_estado(case))), js, case[0])


if __name__ == "__main__":
    unittest.main()
