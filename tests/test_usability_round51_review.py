"""Usability round 51, review fixes R1 and R4: a one-off extra day of this week keeps its date.

One doctor, Endocrinología every Friday 08:30–11:20 at CAPS Sur, the centre's own entry opening
one untagged extra Wednesday (2026-12-09) this week. Now is Monday 2026-12-07.

R1: the extra was filed as a weekly window of the centre's tagged service, so the later-days walk
took that pair as seen and skipped its regular Fridays: with this Friday closed the regular
Friday vanished, and the one-off Wednesday read as every week.
R4: with the extra's hours equal to the Friday band's, the undated extra merged into one row,
«Miércoles y viernes 08:30 a 11:20».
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

from app.patient_web import catalog  # noqa: E402
from app.patient_web import site_base, site_doctor_schedule, site_doctors  # noqa: E402

_NOW = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=site_base._ART)
_EXTRA = "2026-12-09"
_FRIDAY = "2026-12-11"

_CENTROS = {"centros": [{"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 2"}]}
_SERVICIOS = {"servicios": [
    {"id": "endocrino-sur", "nombre": "Endocrinología", "centro": "caps-sur", "cluster": "endocrino", "modo": "turno"},
]}


def _medico(extra, friday_closed):
    excepciones = [dict(extra, tipo="extra", fecha=_EXTRA, cada_min=20)]
    if friday_closed:
        excepciones.append({"tipo": "cerrado", "fecha": _FRIDAY})
    return {"id": "doc-extra", "nombre": "Ema Lago", "especialidad": "Endocrinología",
            "cluster": "endocrino", "centro": "caps-sur",
            "centros": [{"centro": "caps-sur",
                         "franjas": [{"dias": [5], "desde": "08:30", "hasta": "11:20", "cada_min": 20,
                                      "servicio": "endocrino-sur"}],
                         "excepciones": excepciones}]}


class _Base(unittest.TestCase):
    extra = {"desde": "08:00", "hasta": "12:00"}
    friday_closed = False

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="r51-review-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": [_medico(self.extra, self.friday_closed)]})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(self._clear_caches)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir, TURNOS_FAKE_AI="1")
        self._clear_caches()
        for target, attr, value in ((site_base, "_now_art", lambda: _NOW),
                                    (site_base, "_with_overlay", lambda tipo, base: base)):
            p = mock.patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)
        self.m = site_doctors._doctor_by_id("doc-extra")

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


class R1ExtraWithThisFridayClosed(_Base):
    friday_closed = True

    def test_the_regular_friday_after_the_closure_stays_and_the_extra_keeps_its_date(self):
        self.assertEqual(self.lines(), [
            ("", [5], "08:30", "11:20", "endocrino-sur"),
            (_EXTRA, [3], "08:00", "12:00", "endocrino-sur"),
        ])
        html = self.html()
        self.assertIn("miércoles 9 de diciembre", html)
        self.assertNotIn(">Miércoles<", html)
        self.assertIn("Viernes", html)


class R1ExtraWithThisFridayOpen(_Base):
    def test_the_one_off_wednesday_never_reads_as_weekly(self):
        self.assertEqual(self.lines(), [
            ("", [5], "08:30", "11:20", "endocrino-sur"),
            (_EXTRA, [3], "08:00", "12:00", "endocrino-sur"),
        ])
        html = self.html()
        self.assertIn("miércoles 9 de diciembre", html)
        self.assertNotIn(">Miércoles<", html)


class R4ExtraWithTheFridayHours(_Base):
    extra = {"desde": "08:30", "hasta": "11:20"}

    def test_a_first_week_extra_with_the_band_hours_keeps_its_date(self):
        self.assertEqual(self.lines(), [
            ("", [5], "08:30", "11:20", "endocrino-sur"),
            (_EXTRA, [3], "08:30", "11:20", "endocrino-sur"),
        ])
        html = self.html()
        self.assertNotIn("Miércoles y viernes", html)
        self.assertIn("miércoles 9 de diciembre", html)


if __name__ == "__main__":
    unittest.main()
