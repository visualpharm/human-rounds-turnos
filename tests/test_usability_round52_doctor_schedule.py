"""Usability round 52, J1: «Cuándo atiende» describes the doctor's regular week.

A weekday closed only THIS week (a holiday, a one-day closure) stays a weekly day: the doctor's
page used to walk only the next seven days, so a Tuesday that is a holiday this week vanished
from the schedule while the same page offered next Tuesday's slots. Dated extras keep the
round 51 behaviour (said once, by date — R1 and R4 of its review).

One doctor at CAPS Sur, Endocrinología every Tuesday and Friday 08:30–11:20. Now is Monday
2026-12-07; Tuesday 2026-12-08 is closed (a site holiday, or the agenda's own closure).

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round52_doctor_schedule.py
"""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _env  # noqa: E402

from app.modules.turnos import site_holidays  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from app.patient_web import site_base, site_doctor_schedule, site_doctors  # noqa: E402

_NOW = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=site_base._ART)
_TUESDAY = "2026-12-08"
_EXTRA = "2026-12-09"

_CENTROS = {"centros": [{"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 2"}]}
_SERVICIOS = {"servicios": [
    {"id": "endocrino-sur", "nombre": "Endocrinología", "centro": "caps-sur", "cluster": "endocrino", "modo": "turno"},
]}


def _medico(excepciones):
    return {"id": "doc-week", "nombre": "Ema Lago", "especialidad": "Endocrinología",
            "cluster": "endocrino", "centro": "caps-sur",
            "centros": [{"centro": "caps-sur",
                         "franjas": [{"dias": [2, 5], "desde": "08:30", "hasta": "11:20", "cada_min": 20,
                                      "servicio": "endocrino-sur"}],
                         "excepciones": excepciones}]}


class _Base(unittest.TestCase):
    excepciones = ()
    feriados = {}

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="r52-week-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": [_medico([dict(e) for e in self.excepciones])]})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(self._clear_caches)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir, TURNOS_FAKE_AI="1")
        self._clear_caches()
        for target, attr, value in ((site_base, "_now_art", lambda: _NOW),
                                    (site_base, "_with_overlay", lambda tipo, base: base),
                                    (site_holidays, "by_date", lambda: dict(self.feriados))):
            p = mock.patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)
        self.m = site_doctors._doctor_by_id("doc-week")

    @staticmethod
    def _clear_caches():
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def lines(self):
        return sorted((f["fecha"], f["dias"], f["desde"], f["hasta"], f["servicio_id"])
                      for f in site_doctor_schedule._schedule_lines(self.m, _NOW))

    def html(self):
        return site_doctor_schedule._schedule_table_html(self.m, now=_NOW)


_WEEK = [("", [2, 5], "08:30", "11:20", "endocrino-sur")]


class AHolidayTuesdayStaysWeekly(_Base):
    feriados = {_TUESDAY: "Feriado"}

    def test_the_tuesday_closed_this_week_is_still_a_weekly_day(self):
        self.assertEqual(self.lines(), _WEEK)
        self.assertIn("Martes y viernes", self.html())


class AnAgendaClosureTuesdayStaysWeekly(_Base):
    excepciones = ({"tipo": "cerrado", "fecha": _TUESDAY},)

    def test_the_agendas_own_closure_this_week_keeps_the_weekly_tuesday(self):
        self.assertEqual(self.lines(), _WEEK)


class AWeekAwayKeepsTheRegularWeek(_Base):
    excepciones = ({"tipo": "cerrado", "desde_fecha": "2026-12-07", "hasta_fecha": "2026-12-13"},)

    def test_a_closed_week_still_reads_as_the_regular_week(self):
        self.assertEqual(self.lines(), _WEEK)


class AwayForTheWholeHorizon(_Base):
    excepciones = ({"tipo": "cerrado", "desde_fecha": "2026-12-01", "hasta_fecha": "2027-03-31"},)

    def test_a_weekday_that_never_opens_again_in_the_horizon_is_not_promised(self):
        self.assertEqual(self.lines(), [])


class R1ExtraWithTheTuesdayClosed(_Base):
    """Round 51 review R1 with this round's closed Tuesday: the regular week and the dated extra."""
    excepciones = ({"tipo": "cerrado", "fecha": _TUESDAY},
                   {"tipo": "extra", "fecha": _EXTRA, "desde": "08:00", "hasta": "12:00", "cada_min": 20})

    def test_the_weekly_days_and_the_dated_extra(self):
        self.assertEqual(self.lines(), [
            ("", [2, 5], "08:30", "11:20", "endocrino-sur"),
            (_EXTRA, [3], "08:00", "12:00", "endocrino-sur"),
        ])
        html = self.html()
        self.assertIn("Martes y viernes", html)
        self.assertIn("miércoles 9 de diciembre", html)
        self.assertNotIn(">Miércoles<", html)


class R4ExtraWithTheBandHoursAndTheTuesdayClosed(_Base):
    """Round 51 review R4 with this round's closed Tuesday: the extra at the band's hours keeps its date."""
    feriados = {_TUESDAY: "Feriado"}
    excepciones = ({"tipo": "extra", "fecha": _EXTRA, "desde": "08:30", "hasta": "11:20", "cada_min": 20},)

    def test_the_extra_never_merges_into_the_weekly_row(self):
        self.assertEqual(self.lines(), [
            ("", [2, 5], "08:30", "11:20", "endocrino-sur"),
            (_EXTRA, [3], "08:30", "11:20", "endocrino-sur"),
        ])
        html = self.html()
        self.assertNotIn("Martes, miércoles y viernes", html)
        self.assertIn("miércoles 9 de diciembre", html)


if __name__ == "__main__":
    unittest.main()
