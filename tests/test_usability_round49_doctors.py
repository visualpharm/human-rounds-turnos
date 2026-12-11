"""Usability round 49, J1 (pinamar, c1): on /service/<cardiología of a CAPS>
«Quién atiende» each doctor's next date and its «Más horarios» link came from
that doctor's earliest slot at ANY centre: two cardiologists whose home is
another centre showed «mié 9» and «sáb 26 dic» and linked into the hospital's
and another CAPS's booking, while the service's own grid offered them other days.

Rule: a doctor row drawn on a service's page reads that doctor's next time in
THIS service at THIS centre only — the windows the service's grid books — and
links into this service's booking; a doctor with no slot here reads as a doctor
without slots, never a date somewhere else."""

import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.patient_web import catalog, site_base, site_catalog, site_listing, site_page_service  # noqa: E402

# Sunday 6 December 2026: Monday 7 is the earliest day of the home centres.
NOW = datetime.datetime(2026, 12, 6, 10, 0)

_CENTROS = {"centros": [
    {"slug": "hospital", "name": "Hospital", "address": "Calle 1"},
    {"slug": "caps-valeria", "name": "CAPS Valeria", "address": "Calle 2"},
    {"slug": "caps-ostende", "name": "CAPS Ostende", "address": "Calle 3"},
]}
_SERVICIOS = {"servicios": [
    {"id": "cardio-hospital", "nombre": "Cardiología", "centro": "hospital",
     "cluster": "cardiologia", "modo": "solicitud"},
    {"id": "cardio-valeria", "nombre": "Cardiología", "centro": "caps-valeria",
     "cluster": "cardiologia", "modo": "solicitud"},
    {"id": "cardio-ostende", "nombre": "Cardiología", "centro": "caps-ostende",
     "cluster": "cardiologia", "modo": "solicitud"},
]}


def _band(dias, servicio=None):
    fr = {"dias": dias, "desde": "08:00", "hasta": "10:00", "cada_min": 20}
    if servicio:
        fr["servicio"] = servicio
    return [fr]


def _doctors(tags):
    """The c1 shape: two cardiologists whose home is another centre, both with
    hours at CAPS Valeria, each with an EARLIER day at home. `tags`: whether
    the windows name their service (pinamar's pack does; the live overlay did not)."""
    t = (lambda sid: sid) if tags else (lambda sid: None)
    return {"medicos": [
        # home hospital on Mondays (7th), Valeria on Wednesdays (9th)
        {"id": "doc-hospital", "nombre": "Ana Uno", "especialidad": "Cardiología",
         "cluster": "cardiologia", "centro": "hospital",
         "centros": [{"centro": "hospital", "franjas": _band([1], t("cardio-hospital"))},
                     {"centro": "caps-valeria", "franjas": _band([3], t("cardio-valeria"))}]},
        # home Ostende on Mondays (7th), Valeria on Thursdays (10th)
        {"id": "doc-ostende", "nombre": "Berta Dos", "especialidad": "Cardiología",
         "cluster": "cardiologia", "centro": "caps-ostende",
         "centros": [{"centro": "caps-ostende", "franjas": _band([1], t("cardio-ostende"))},
                     {"centro": "caps-valeria", "franjas": _band([4], t("cardio-valeria"))}]},
    ]}


class _Pack(unittest.TestCase):
    def _load(self, medicos):
        self._tmp = tempfile.mkdtemp(prefix="r49-doctors-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", medicos)):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(self._clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        self._clear()

    @staticmethod
    def _clear():
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def _rows(self, sid):
        """{doctor id: (next day, the time's link, «Más horarios»)} as the service page draws them."""
        with mock.patch.object(site_base, "_now_art", return_value=NOW):
            _, tok = i18n.bind_lang("es")
            try:
                svc = catalog.service_by_id(sid)
                html, _js = site_page_service._service_request_doctors_html(svc)
            finally:
                i18n.unbind(tok)
        out = {}
        for tr in re.findall(r'<tr class="lst-rowlink[^"]*" data-href="/doctor/([^"]+)">(.*?)</tr>', html, re.S):
            mid, cells = tr
            time = re.search(r'class="lst-time[^"]*" href="([^"]+)"', cells)
            more = re.search(r'class="lst-more[^"]*" href="([^"]+)"', cells)
            out[mid] = (time and time.group(1).replace("&amp;", "&"), more and more.group(1).replace("&amp;", "&"))
        return out


class ServicePageDoctorDatesTest(_Pack):
    def _check(self, tags):
        self._load(_doctors(tags))
        rows = self._rows("cardio-valeria")
        self.assertEqual(set(rows), {"doc-hospital", "doc-ostende"}, rows)
        self.assertEqual(rows["doc-hospital"][0],
                         "/service/cardio-valeria/book?slot=2026-12-09T08:00&medico=doc-hospital")
        self.assertEqual(rows["doc-ostende"][0],
                         "/service/cardio-valeria/book?slot=2026-12-10T08:00&medico=doc-ostende")
        for mid, (_time, more) in rows.items():
            self.assertTrue(more.startswith("/service/cardio-valeria/book?slots=1"), (mid, more))

    def test_untagged_hours_read_this_centre_only(self):
        self._check(tags=False)

    def test_tagged_hours_read_this_centre_only(self):
        self._check(tags=True)

    def test_no_slot_here_reads_as_a_doctor_without_slots(self):
        medicos = _doctors(tags=False)
        # Valeria's hours closed for the whole horizon; home still has Mondays
        for m in medicos["medicos"]:
            for c in m["centros"]:
                if c["centro"] == "caps-valeria":
                    c["excepciones"] = [{"tipo": "cerrado", "desde_fecha": "2026-12-01",
                                         "hasta_fecha": "2027-12-31"}]
        self._load(medicos)
        rows = self._rows("cardio-valeria")
        for mid, (time, more) in rows.items():
            self.assertIsNone(time, (mid, time))
            self.assertFalse(more and "cardio-hospital" in more or more and "cardio-ostende" in more, (mid, more))

    def test_home_service_page_still_reads_its_own_days(self):
        self._load(_doctors(tags=False))
        rows = self._rows("cardio-hospital")
        self.assertEqual(rows["doc-hospital"][0],
                         "/service/cardio-hospital/book?slot=2026-12-07T08:00&medico=doc-hospital")


if __name__ == "__main__":
    unittest.main()
