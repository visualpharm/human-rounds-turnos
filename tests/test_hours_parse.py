"""Paridad de `app/core/hours_parse.py` con `static/platform/hours.mjs`: el
servidor dibuja la tabla de los listados con el mismo estado «abierto / próxima
apertura» que calcula el navegador. Mismos textos, mismos instantes, misma
respuesta; si un lado cambia, este test señala cuál."""

import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
# The installation's zone: hours.mjs reads the clock of the installation, so the script's
# wall-clock instants mean the same hour whatever zone the container runs in.
INSTALLATION_TZ = "America/Argentina/Buenos_Aires"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import hours_parse  # noqa: E402

TEXTS = [
    "Lunes a viernes de 8 a 16",
    "Lun a Vie 08:00 a 12:00 y 14:00 a 18:00",
    "Lunes, miércoles y viernes de 9 a 13",
    "Lun a Vie 8 a 12 - Sáb 9 a 11",
    "Sábado y domingo de 10 a 14",
    "Todos los días de 8 a 20",
    "Martes 14:30",
    "Lun a Jue 7:30 a 12:30 / Vie 7:30 a 11",
    "Primer lunes del mes 9 a 12",
    "Último viernes hábil del mes 10",
    "Atención telefónica",
    # round 21, J4: who an opening is for, in brackets (the reference pack's
    # dental rows)
    "Lunes de 8Hs (odontopediatría), Miércoles de 8Hs (odontopediatría), Jueves de 8Hs, Viernes de 8Hs",
    "Lunes 8Hs, Martes de 8Hs (odontopediatria), Martes 13Hs, Miércoles 8Hs",
    "Lunes (pediatría) a las 9",
    "Lunes de 8 a 12 y de 14 a 18 (odontopediatría)",
    "Lunes de 8Hs, Lunes de 8Hs (odontopediatría)",
    "Lunes a viernes de 8 a 14 (odontopediatría)",
    "",
    None,
]
# (year, month, day, hour, minute) — weekdays, a weekend, a holiday, edges of a range.
INSTANTS = [
    (2026, 11, 16, 7, 59), (2026, 11, 16, 8, 0), (2026, 11, 16, 11, 59), (2026, 11, 16, 12, 0),
    (2026, 11, 16, 16, 30), (2026, 11, 20, 23, 59), (2026, 11, 21, 9, 30), (2026, 11, 22, 10, 0),
    (2026, 12, 25, 9, 0), (2026, 12, 31, 8, 0), (2027, 1, 1, 9, 0),
]
# Site holidays (site_holidays.py): one on a Monday of the instants, a run of
# three, one on the first business day of December, one on a Saturday.
CLOSED = ["2026-11-16", "2026-11-23", "2026-11-24", "2026-11-25", "2026-12-01", "2026-11-21"]

SCRIPT = (
    "import * as H from './static/platform/hours.mjs';"
    "const texts = JSON.parse(process.argv[1]); const inst = JSON.parse(process.argv[2]);"
    "const closed = JSON.parse(process.argv[3]);"
    "const at = (i) => new Date(i[0], i[1] - 1, i[2], i[3], i[4]);"
    "const out = texts.map((t) => ({ parse: H.parse(t),"
    " estado: inst.map((i) => H.estado(t, at(i))),"
    " cerrado: inst.map((i) => H.estado(t, at(i), closed)) }));"
    "console.log(JSON.stringify(out));")


def _plain(value):
    """JSON round trip: int keys become strings, dict order is irrelevant."""
    return json.loads(json.dumps(value))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class HoursParseParityTest(unittest.TestCase):
    def test_python_and_javascript_agree_on_every_text_and_instant(self):
        done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, json.dumps(TEXTS),
                               json.dumps(INSTANTS), json.dumps(CLOSED)],
                              cwd=ROOT, capture_output=True, text=True, timeout=60,
                              env={**os.environ, "TZ": INSTALLATION_TZ})
        self.assertEqual(done.returncode, 0, done.stderr)
        js = json.loads(done.stdout)
        for text, expected in zip(TEXTS, js):
            self.assertEqual(_plain(hours_parse.parse(text)), expected["parse"], f"parse {text!r}")
            for inst, want in zip(INSTANTS, expected["estado"]):
                got = hours_parse.estado(text, datetime.datetime(*inst))
                self.assertEqual(_plain(got), want, f"estado {text!r} at {inst}")
            for inst, want in zip(INSTANTS, expected["cerrado"]):
                got = hours_parse.estado(text, datetime.datetime(*inst), CLOSED)
                self.assertEqual(_plain(got), want, f"estado {text!r} at {inst} with {CLOSED}")


class NotedOpeningTest(unittest.TestCase):
    """Round 21, J4: «(odontopediatría)» was dropped, so a children's hour
    read as everyone's in the hours box and in «Abre mañana, 08:00»."""
    TEXT = "Lunes de 8Hs (odontopediatría), Miércoles de 8Hs (odontopediatría), Jueves de 8Hs, Viernes de 8Hs"

    def test_the_note_rides_on_its_own_opening(self):
        week = hours_parse.parse(self.TEXT)
        self.assertEqual(week[1], [{"start": 480, "end": None, "nota": "odontopediatría"}])
        self.assertEqual(week[4], [{"start": 480, "end": None}])

    def test_the_sign_names_the_plain_hours_first(self):
        # Sunday 22 Nov: Monday is the children's day, Thursday everyone's
        e = hours_parse.estado(self.TEXT, datetime.datetime(2026, 11, 22, 10, 0))
        self.assertEqual((e["dia"], e.get("nota")), (4, None))

    def test_only_noted_hours_ahead_say_who_they_are_for(self):
        e = hours_parse.estado("Lunes de 8Hs (odontopediatría)", datetime.datetime(2026, 11, 22, 10, 0))
        self.assertEqual((e["dia"], e["off"], e["nota"]), (1, 1, "odontopediatría"))

    def test_the_note_is_of_the_last_hour_only(self):
        # code review of round 21: the morning before the noted afternoon stays everyone's
        week = hours_parse.parse("Lunes de 8 a 12 y de 14 a 18 (odontopediatría)")
        self.assertEqual(week[1], [{"start": 480, "end": 720},
                                   {"start": 840, "end": 1080, "nota": "odontopediatría"}])

    def test_a_plain_hour_written_before_keeps_no_note(self):
        week = hours_parse.parse("Lunes de 8Hs, Lunes de 8Hs (odontopediatría)")
        self.assertEqual(week[1], [{"start": 480, "end": None}])

    def test_open_now_says_who_it_is_for(self):
        # Monday 23 Nov, 10:00, inside the noted hours
        e = hours_parse.estado("Lunes de 8 a 14 (odontopediatría)", datetime.datetime(2026, 11, 23, 10, 0))
        self.assertEqual((e["abierto"], e.get("nota")), (True, "odontopediatría"))
        from app.patient_web import site_listing_render
        w = site_listing_render.walkin_state("Lunes de 8 a 14 (odontopediatría)",
                                             datetime.datetime(2026, 11, 23, 10, 0))
        self.assertTrue(w["texto"].endswith(" (odontopediatría)"), w)
        self.assertEqual(w["paraQuien"], " (odontopediatría)")


if __name__ == "__main__":
    unittest.main()
