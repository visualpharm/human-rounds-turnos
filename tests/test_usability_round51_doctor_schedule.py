"""Usability round 51, J1: a doctor's dated extra day sits under the service and centre that book it.

One doctor, two centres. At the first centre two services share the Wednesday afternoon; at the
second, Diabetología and Endocrinología share the Friday morning, and the second centre's own
entry opens one extra Monday. The booking offers that Monday for every service the second
centre's windows book (`doctor_windows.for_service`), and nowhere else. «Cuándo atiende» said it
once, under the one service its fallback names (Diabetología), so the Endocrinología block of the
same centre never showed it: a pair whose weekly day was already in the week never read a later
dated extra at all.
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

from app.modules.turnos import doctor_windows  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from app.patient_web import site_base, site_catalog, site_doctor_schedule, site_doctors  # noqa: E402

# Monday 2026-12-07 at the installation; the extra Monday is two weeks later.
_NOW = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=site_base._ART)
_EXTRA = "2026-12-21"

_CENTROS = {"centros": [
    {"slug": "caps-norte", "name": "CAPS Norte", "address": "Calle 1"},
    {"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 2"},
]}
_SERVICIOS = {"servicios": [
    {"id": "diabetes-norte", "nombre": "Diabetología", "centro": "caps-norte", "cluster": "diabetes", "modo": "turno"},
    {"id": "nutricion-norte", "nombre": "Nutrición", "centro": "caps-norte", "cluster": "diabetes", "modo": "turno"},
    {"id": "diabetes-sur", "nombre": "Diabetología", "centro": "caps-sur", "cluster": "diabetes", "modo": "turno"},
    {"id": "endocrino-sur", "nombre": "Endocrinología", "centro": "caps-sur", "cluster": "diabetes", "modo": "turno"},
]}


def _franja(dias, desde, hasta, servicio):
    return {"dias": dias, "desde": desde, "hasta": hasta, "cada_min": 20, "servicio": servicio}


def _medico(extra):
    return {"id": "doc-dos-sedes", "nombre": "Ema Lago", "especialidad": "Diabetología",
            "cluster": "diabetes", "centro": "caps-norte",
            "centros": [
                {"centro": "caps-norte", "franjas": [
                    _franja([3], "13:00", "20:00", "diabetes-norte"),
                    _franja([3], "13:00", "20:00", "nutricion-norte")]},
                {"centro": "caps-sur", "franjas": [
                    _franja([5], "08:30", "11:20", "diabetes-sur"),
                    _franja([5], "08:30", "11:20", "endocrino-sur")],
                 "excepciones": [dict(extra, tipo="extra", fecha=_EXTRA, cada_min=20)]},
            ]}


class _Base(unittest.TestCase):
    extra = {"desde": "08:00", "hasta": "12:00"}

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="r51-doctor-schedule-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": [_medico(self.extra)]})):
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
        self.m = site_doctors._doctor_by_id("doc-dos-sedes")

    @staticmethod
    def _clear_caches():
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def _booked_on_extra(self):
        """{(centre, service)} the booking offers on the extra Monday."""
        out = set()
        for s in site_catalog._services():
            for ag in doctor_windows.for_service(self.m, s):
                if any(e.get("tipo") == "extra" and e.get("fecha") == _EXTRA
                       for e in ag.get("excepciones") or []):
                    out.add((s["centro"], s["id"]))
        return out

    def _shown_on_extra(self):
        return {(f["centro"], f["servicio_id"]) for f in site_doctor_schedule._schedule_lines(self.m, _NOW)
                if f["fecha"] == _EXTRA}


class UntaggedExtraAtOneCentre(_Base):
    def test_the_extra_sits_under_every_service_that_books_it_at_its_centre_only(self):
        self.assertEqual(self._booked_on_extra(), {("caps-sur", "diabetes-sur"), ("caps-sur", "endocrino-sur")})
        self.assertEqual(self._shown_on_extra(), self._booked_on_extra())

    def test_the_page_says_the_extra_once_in_one_block_of_its_centre(self):
        html = site_doctor_schedule._schedule_table_html(self.m, now=_NOW)
        self.assertEqual(html.count("lunes 21 de diciembre"), 1, html)
        sur = html[html.index("CAPS Sur"):]
        self.assertIn("lunes 21 de diciembre", sur)
        # one block names both services of the second centre, the extra under it
        self.assertIn("Diabetología</a>, <a", sur)
        self.assertIn("Endocrinología", sur)


if __name__ == "__main__":
    unittest.main()
