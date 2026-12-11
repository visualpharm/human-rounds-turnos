"""test_chat_pages_i18n.py — the chat finds the pack's «enlaces» pages
(telemedicina, zoonosis, donar sangre) and speaks the visitor's language.

Two defects seen live on the demo, in an English conversation:
  1. «telemedicine» answered «No encontré "telemedicina" como servicio»: the
     search tool only looked at services, never at the pack's enlaces pages,
     and an ambiguous first message left the reply language to the model.
  2. link labels in Spanish («Medicina general», «Pediatría», «Médicos y
     profesionales»): the model copied the Spanish spelling the prompt handed
     it, and the link took whatever spelling the answer used.

Run: TURNOS_FAKE_AI=1 python3 -m unittest discover -s tests -p "test_chat_pages_i18n.py"
"""

import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import config  # noqa: E402
config.ENV_PATH = ""

from app.core import db_accounts  # noqa: E402
from app.core import i18n  # noqa: E402
from app.core import pack_l10n  # noqa: E402
from app.core import translate  # noqa: E402
from app.modules.chat import chat_agent  # noqa: E402
from app.modules.chat import chat_language  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import catalog  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_chat_pages_i18n",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))

HAVE_DB = False
DB_SKIP_REASON = ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _FakeHandler:
    def __init__(self, lang=None):
        self.path = "/"
        self.command = "GET"
        self.headers = {"Cookie": f"lang={lang}"} if lang else {}
        self.wfile = io.BytesIO()

    def send_response(self, code):
        pass

    def send_header(self, k, v):
        pass

    def end_headers(self):
        pass


_ENLACES = [
    {"id": "telemedicina", "nombre": "Telemedicina",
     "descripcion": "Consulta médica desde tu casa.", "href": "/telemedicine",
     "palabras": ["videoconsulta", "consulta virtual"]},
    {"id": "donar-sangre", "nombre": "Donar sangre",
     "descripcion": "Donación voluntaria.", "href": "/blood-donation",
     "palabras": ["donación de sangre", "donante"]},
]


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON)
        self._token = None
        self._orig_links = catalog.links
        self._orig_services = catalog.services
        self._orig_specialties = catalog.specialties
        catalog.links = lambda: [dict(e) for e in _ENLACES]
        catalog.services = lambda: []
        catalog.specialties = lambda: [
            {"nombre": "Pediatría", "cluster": "pediatria"},
            {"nombre": "Medicina general", "cluster": "clinica"}]
        self._patch_links_source()
        pack_l10n.invalidate_memo()
        self.addCleanup(pack_l10n.invalidate_memo)
        self.addCleanup(i18n.invalidate)
        self.addCleanup(config._reset_cache_para_tests)
        _env.set_env(self, LANGUAGES="es,en")
        config._reset_cache_para_tests()
        i18n.invalidate()
        with __import__("psycopg").connect(_db.test_url, autocommit=True) as c:
            with c.cursor() as cur:
                cur.execute("DELETE FROM translations")
        translate.invalidate_rows()

    def _patch_links_source(self):
        from app.patient_web import site_centers
        self._orig_site_links = site_centers._links
        site_centers._links = lambda localize=True: (
            pack_l10n.localize("enlaces", [dict(e) for e in _ENLACES])
            if localize else [dict(e) for e in _ENLACES])

    def tearDown(self):
        from app.patient_web import site_centers
        site_centers._links = self._orig_site_links
        catalog.links = self._orig_links
        catalog.services = self._orig_services
        catalog.specialties = self._orig_specialties
        if self._token is not None:
            i18n.unbind(self._token)

    def _bind(self, lang):
        value, token = i18n.bind(_FakeHandler(lang))
        self._token = token
        return value

    def _override(self, kind, ident, field, text, lang="en"):
        translate.set_override(pack_l10n.key(kind, ident, field), lang, text)


class BusquedaDePaginas(_Base):
    def test_telemedicine_en_ingles_encuentra_la_pagina(self):
        self._override("enlaces", "telemedicina", "nombre", "Telemedicine")
        self._bind("en")
        out = chat_tools._tool_search(None, {"query": "telemedicine"}, None)
        self.assertEqual([p["href"] for p in out.get("paginas") or []],
                         ["/telemedicine"])
        self.assertEqual(out["paginas"][0]["nombre"], "Telemedicine")
        self.assertNotIn("nota", out)

    def test_donate_blood_encuentra_donar_sangre(self):
        self._override("enlaces", "donar-sangre", "nombre", "Donate blood")
        self._bind("en")
        out = chat_tools._tool_search(None, {"query": "donate blood"}, None)
        self.assertEqual([p["href"] for p in out.get("paginas") or []],
                         ["/blood-donation"])

    def test_en_espanol_tambien_y_con_el_nombre_del_pack(self):
        self._bind("es")
        out = chat_tools._tool_search(None, {"query": "telemedicina"}, None)
        self.assertEqual([p["href"] for p in out.get("paginas") or []],
                         ["/telemedicine"])
        self.assertEqual(out["paginas"][0]["nombre"], "Telemedicina")

    def test_una_consulta_que_no_es_pagina_no_trae_paginas(self):
        self._bind("es")
        out = chat_tools._tool_search(None, {"query": "cardiologia"}, None)
        self.assertFalse(out.get("paginas"))

    def test_el_enlace_sale_con_el_nombre_del_visitante(self):
        self._override("enlaces", "telemedicina", "nombre", "Telemedicine")
        self._bind("en")
        out = chat_tools._tool_search(None, {"query": "telemedicine"}, None)
        enlaces = chat_tools.enlaces_para(
            "telemedicine", "Yes, there is a video visit.",
            [("search_services", out)], lang="en")
        self.assertIn({"label": "Telemedicine", "href": "/telemedicine"}, enlaces)


class NombresEnElIdiomaDelVisitante(_Base):
    def setUp(self):
        super().setUp()
        translate.set_override("page.doctors.title", "en", "Doctors and professionals")
        self._override("especialidades", "Pediatría", "nombre", "Pediatrics")

    def test_el_contexto_del_prompt_no_da_la_forma_castellana_en_ingles(self):
        self._bind("en")
        contexto = chat_agent._section_names_context("en")
        self.assertNotIn("Médicos y profesionales", contexto)
        self.assertNotIn("Mis turnos", contexto)

    def test_el_contexto_en_espanol_sigue_igual(self):
        self._bind("es")
        self.assertIn("Médicos y profesionales",
                      chat_agent._section_names_context("es"))

    def test_una_respuesta_en_ingles_pierde_los_nombres_en_castellano(self):
        self._bind("en")
        texto = chat_tools.localizar_nombres(
            "See Médicos y profesionales, or **Pediatría**.", "en")
        self.assertNotIn("Médicos y profesionales", texto)
        self.assertNotIn("Pediatría", texto)
        self.assertIn("Pediatrics", texto)

    def test_en_espanol_el_texto_no_cambia(self):
        self._bind("es")
        original = "Mirá Médicos y profesionales y Pediatría."
        self.assertEqual(chat_tools.localizar_nombres(original, "es"), original)


class IdiomaAmbiguo(unittest.TestCase):
    def test_un_primer_mensaje_ambiguo_cae_al_idioma_de_la_pagina(self):
        self.assertEqual(chat_language.detect("telemedicine"), "")
        regla = chat_language.rule("telemedicine", pagina="en")
        self.assertIn("English", regla)
        self.assertIn("[en]", regla)

    def test_un_mensaje_claro_no_lo_mueve_la_pagina(self):
        regla = chat_language.rule("Hola, necesito un turno de medicina general",
                                   pagina="en")
        self.assertIn("[es]", regla)
        self.assertNotIn("[en]", regla)


if __name__ == "__main__":
    unittest.main()
