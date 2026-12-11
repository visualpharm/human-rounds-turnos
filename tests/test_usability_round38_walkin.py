"""Usability round 38, J5: a walk-in sign with hours names its next window.

J5 (c4, live): on a Friday, «Pediatría: Demanda espontánea» at CAPS Ostende
(«Martes de 8 a 12 h») said «Vení en el día» in the search, while its sibling
row «Pediatría: niño enfermo» read «Mar 8 cerrado; Mié 9 de 13 a 16». The
coming Monday and Tuesday were closed (a bridge day and a holiday), and the
reading of the sign (`hours_parse.estado`) looked seven days ahead plus one
day per closed day: the next open Tuesday, eleven days away, was past that
horizon, so the reading found nothing and the row fell back to the words of a
walk-in with no hours.

The fix landed separately on main in 7933beb69 (the next window is searched
until it is found, at most 60 days ahead), held by
tests/test_walkin_next_window_horizon.py. These tests add what that file does
not hold: the closed Tuesday is still named (`salta`) and the row reads
«Mar N cerrado; Mar N de 8 a 12», a doctor's leave on that Tuesday reads the
same, and every walk-in sign of the example pack, read on a Friday with each
of its own days of the coming week closed, still names a dated window.
"""

import datetime
import json
import os
import sys
import unittest

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
from app.core import hours_parse, i18n  # noqa: E402

ROOT = os.path.dirname(TEST_DIR)
_TUESDAY = "Martes de 8 a 12 h"


def _friday():
    """The Friday of next week at 10:00 (the reading is computed for it)."""
    hoy = datetime.date.today()
    viernes = hoy + datetime.timedelta(days=(4 - hoy.weekday()) % 7 + 7)
    return datetime.datetime(viernes.year, viernes.month, viernes.day, 10, 0)


def _iso(now, dias):
    return (now.date() + datetime.timedelta(days=dias)).isoformat()


class _Es(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)


class ATuesdayOnlySignWithItsTuesdayClosed(_Es):
    """The c4 row: Friday, Monday and Tuesday closed."""

    def test_the_reading_finds_the_next_tuesday(self):
        now = _friday()
        e = hours_parse.estado(_TUESDAY, now, [_iso(now, 3), _iso(now, 4)])
        self.assertEqual(e.get("dia"), 2, e)
        self.assertEqual(e.get("off"), 11, e)
        self.assertEqual(e.get("fecha"), _iso(now, 11), e)
        self.assertEqual(e.get("salta"), 4, e)

    def test_the_row_names_the_closed_tuesday_and_the_dated_window(self):
        from app.patient_web import site_listing_render as R
        now = _friday()
        w = R.walkin_state(_TUESDAY, now, frozenset({_iso(now, 3), _iso(now, 4)}))
        self.assertIsNotNone(w)
        self.assertFalse(w["open"])
        self.assertEqual(w["iso"], _iso(now, 11))
        self.assertRegex(w["texto"], r"^Mar \d+( \w+)? cerrado; Mar \d+( \w+)? de 8 a 12$")

    def test_a_doctors_leave_on_that_tuesday_reads_the_same(self):
        now = _friday()
        e = hours_parse.estado(_TUESDAY, now, [], off=[_iso(now, 4)])
        self.assertEqual((e.get("dia"), e.get("off")), (2, 11), e)


def _example_walkins():
    with open(os.path.join(ROOT, "packs", "example-town", "servicios.json"), encoding="utf-8") as f:
        data = json.load(f)
    filas = data.get("servicios", data) if isinstance(data, dict) else data
    from app.patient_web import site_schedule
    out = []
    for s in filas:
        h = (s or {}).get("horario") or ""
        if s.get("modo") not in ("walkin", "walkin_con_orden") or not h:
            continue
        if site_schedule.round_the_clock(h) or hours_parse._parse_monthly(hours_parse._norm(h)):
            continue
        if hours_parse.parse(h):
            out.append((s.get("id"), h))
    return out


class EveryWalkinSignOfThePackNamesAWindow(_Es):
    """Every walk-in sign with weekly hours (odontología, demanda espontánea,
    all of them), read on a Friday with each of its own days of the coming
    week closed: never «nothing ahead»."""

    def test_each_sign_reads_a_dated_window(self):
        from app.patient_web import site_listing_render as R
        signos = _example_walkins()
        self.assertGreater(len(signos), 3, signos)
        now = _friday()
        for sid, h in signos:
            semana = hours_parse.parse(h)
            propios = {d for d, ops in semana.items() if ops}
            # close every day of the next week that the sign opens on
            cerrados = frozenset(_iso(now, k) for k in range(1, 8)
                                 if ((now.date() + datetime.timedelta(days=k)).isoweekday() % 7) in propios)
            with self.subTest(servicio=sid, horario=h):
                w = R.walkin_state(h, now, cerrados)
                self.assertIsNotNone(w, (sid, h, sorted(cerrados)))
                if not w["open"] and w["off"] > 0:
                    self.assertGreater(w["iso"], max(cerrados), w)


if __name__ == "__main__":
    unittest.main()
