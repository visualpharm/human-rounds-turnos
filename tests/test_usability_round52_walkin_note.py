"""Usability round 52, J3: a walk-in group's own note reaches its service page.

The groups page (/d/grupos) says a group's `nota` (a first visit is a brief interview); the
group's own service page (/service/<id>) said nothing of it. Both now read one helper,
`site_centers.workshop_note`, and the service page lists the note under «Requisitos».

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round52_walkin_note.py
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
from app.patient_web import site_base, site_catalog, site_centers, site_page_centers, site_page_service  # noqa: E402

_NOW = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=site_base._ART)
_NOTA = "Si es tu primera vez, el equipo hace una entrevista breve para orientarte."

_CENTROS = {"centros": [{"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 2"}]}
_SERVICIOS = {"servicios": [
    {"id": "grupo-sur", "nombre": "Grupo de adolescentes", "centro": "caps-sur", "cluster": "grupos",
     "categoria": "grupos", "modo": "walkin", "nota": _NOTA,
     "cartel": "Acercate al CAPS durante el horario del grupo.",
     "horarios": [{"dias": [3], "desde": "15:00", "hasta": "17:00"}]},
    {"id": "grupo-con-lede", "nombre": "Grupo de ansiedad", "centro": "caps-sur", "cluster": "grupos",
     "categoria": "grupos", "modo": "walkin", "nota": _NOTA,
     "descripcion": "Acercate durante el horario del grupo. " + _NOTA,
     "horarios": [{"dias": [1], "desde": "12:00", "hasta": "14:00"}]},
    {"id": "grupo-sin-nota", "nombre": "Grupo de caminata", "centro": "caps-sur", "cluster": "grupos",
     "categoria": "grupos", "modo": "walkin",
     "horarios": [{"dias": [4], "desde": "09:00", "hasta": "10:00"}]},
]}


class WalkinNote(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="r52-note-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": []})):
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

    @staticmethod
    def _clear_caches():
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def _requisitos(self, sid):
        html = site_page_service._page_service_body(sid, None)
        self.assertTrue(html)
        html = html.decode("utf-8") if isinstance(html, bytes) else html
        inicio = html.find('<ul class="svc-req">')
        return html[inicio:html.find("</ul>", inicio)] if inicio >= 0 else ""

    def test_the_service_page_says_the_groups_note_under_requisitos(self):
        self.assertIn(f"<li>{_NOTA}</li>", self._requisitos("grupo-sur"))

    def test_one_helper_for_both_surfaces(self):
        s = site_catalog._service_by_id("grupo-sur")
        self.assertEqual(site_centers.workshop_note(s), _NOTA)
        self.assertEqual(site_page_centers._workshop_note(s), _NOTA)

    def test_a_group_without_a_note_adds_no_line(self):
        req = self._requisitos("grupo-sin-nota")
        self.assertTrue(req)
        self.assertEqual(req.count("<li>"), 2)

    def test_a_lede_that_already_says_the_note_says_it_once(self):
        html = site_page_service._page_service_body("grupo-con-lede", None)
        html = html.decode("utf-8") if isinstance(html, bytes) else html
        self.assertIn(_NOTA, html[html.find('<p class="svc-lede">'):][:300])
        self.assertNotIn(_NOTA, self._requisitos("grupo-con-lede"))

    def test_a_closed_group_says_only_its_notice(self):
        with mock.patch.object(site_catalog, "service_closure",
                               lambda s: {"titulo": "Cerrado", "texto": "Vuelve en enero."}):
            self.assertNotIn(_NOTA, self._requisitos("grupo-sur"))


if __name__ == "__main__":
    unittest.main()
