"""test_site_identity.py — white-label fase 2: sitio.json en el paquete de datos,
site_identity.py renderea la identidad (localidad, hospital, textos de marca) en las
páginas estáticas server-rendered (index.html, about.html, privacy.html,
terms.html) vía placeholders {{sitio.*}}, y en patient_web/site_*.py vía llamadas
directas a site_identity.get().

Sigue el patrón de test_datos_dir.py: el seam es TURNOS_WEBDATA_DIR + limpiar
los caches que cachean por nombre de archivo (catalog._JSON_CACHE,
site_base._CACHE, site_identity._CACHE).
"""

import io
import os
import re
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import site_identity  # noqa: E402
from app.patient_web import site_base, site_catalog, site_page_centers, site_page_doctors
from app.patient_web import catalog  # noqa: E402
from app.core import theme  # noqa: E402

# webdata-ejemplo/ retired 2026-07-30 in favor of packs/example-town/ (same 7
# files, byte-identical) -- see docs/architecture/data-packs.md.
EJEMPLO_DIR = os.path.join(ROOT, "packs", "example-town")


class FakeHandler:
    """Response holder shaped like the old legacy-handler fixture (status,
    headers dict, wfile buffer) — `_get()` below fills it from the renderer
    the NATIVE router calls, so the page assertions below keep their shape
    with no legacy transport involved."""

    def __init__(self, path):
        self.path = path
        self.wfile = io.BytesIO()
        self.status = None
        self.sent_headers = {}


def _get(path):
    """Render one public page exactly the way `core/site_identity_router.
    _render`/`_make_text_endpoint` do — `site_identity.render_page(<the
    _PAGES entry for this path>)` — packaging the (body, content-type)
    result as a FakeHandler. (ok, handler), or (False, None) for a path no
    public page owns (the native router never claims it either)."""
    filename = site_identity._PAGES.get(path)
    if filename is None:
        return False, None
    result = site_identity.render_page(filename)
    if result is None:
        return False, None
    h = FakeHandler(path)
    body, ctype = result
    h.status = 200
    h.sent_headers["Content-Type"] = ctype
    h.wfile.write(body)
    return True, h


class TestDefaultPublicIdentity(unittest.TestCase):
    """An unconfigured public checkout serves fictional example-town only."""

    def setUp(self):
        # Registered before set_env: cleanups run last-in first-out, so the caches are dropped after the environment is back.
        for cache in (site_identity._CACHE, catalog._JSON_CACHE, site_base._CACHE):
            self.addCleanup(cache.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=None, TURNOS_PUBLIC_ORIGIN=None)
        site_identity._CACHE.clear()
        catalog._JSON_CACHE.clear()
        site_base._CACHE.clear()
        # Avoid ambient DB configuration while proving the source default.
        self._theme_cache_bak = dict(theme._cache)
        theme._cache["v"] = "humanrounds"
        theme._cache["t"] = time.time()

    def tearDown(self):
        theme._cache.clear()
        theme._cache.update(self._theme_cache_bak)

    def test_get_basico(self):
        self.assertEqual(site_identity.get("city"), "Sampleton")
        self.assertEqual(site_identity.get("hospital"), "Sampleton Hospital")
        self.assertEqual(site_identity.get("main_center"), "sampleton-hospital")
        self.assertEqual(site_identity.get("emergency_number"), "112")

    def test_get_clave_inexistente_cae_al_default_neutro(self):
        self.assertEqual(site_identity.get("clave_que_no_existe"), "")
        self.assertEqual(site_identity.get("clave_que_no_existe", "default explícito"), "default explícito")

    def test_render_reemplaza_placeholders(self):
        out = site_identity.render("Hola {{sitio.city}} y {{sitio.hospital}}")
        self.assertEqual(out, "Hola Sampleton y Sampleton Hospital")

    def test_render_escapa_el_valor_no_el_texto_alrededor(self):
        # el placeholder puede vivir dentro de marcado con "&"/"<" propios del
        # HTML estático (no deben tocarse); sólo el VALOR sustituido se escapa.
        orig_load = site_identity._load
        try:
            site_identity._load = lambda: {"campo": "A & B <script>"}
            out = site_identity.render("<p>Tom &amp; Jerry: {{sitio.campo}}</p>")
            self.assertEqual(out, "<p>Tom &amp; Jerry: A &amp; B &lt;script&gt;</p>")
        finally:
            site_identity._load = orig_load

    def test_render_sin_placeholders_no_toca_nada(self):
        self.assertEqual(site_identity.render("<p>texto plano</p>"), "<p>texto plano</p>")

    def test_home_uses_only_public_fictional_identity(self):
        ok, h = _get("/")
        self.assertTrue(ok)
        self.assertEqual(h.status, 200)
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("Sampleton", body)
        self.assertIn("Human Rounds", body)
        self.assertIn('<meta name="description"', body)
        self.assertIn('<link rel="canonical" href="http://127.0.0.1:7700/">', body)
        self.assertIn('<meta property="og:title"', body)
        self.assertNotIn("Pinamar", body)
        self.assertNotIn("{{sitio.", body)
        self.assertEqual(h.sent_headers.get("Content-Type"), "text/html; charset=utf-8")

    def test_index_html_alias_sirve_lo_mismo_que_home(self):
        ok1, h1 = _get("/")
        ok2, h2 = _get("/index.html")
        self.assertTrue(ok1 and ok2)
        self.assertEqual(h1.wfile.getvalue(), h2.wfile.getvalue())

    def test_about_uses_only_public_fictional_identity(self):
        ok, h = _get("/about.html")
        self.assertTrue(ok)
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("Sampleton", body)
        self.assertIn("Human Rounds", body)
        self.assertIn('<span class="about-hero__intro">Acerca de</span>', body)
        self.assertIn('<span class="about-hero__name">Sampleton Turnos</span>', body)
        self.assertNotIn("Pinamar", body)
        self.assertNotIn("Se integra con HSI", body)
        self.assertNotIn("Es un prototipo", body)
        self.assertNotIn("Urgencias: llamá", body)
        self.assertNotIn("Ver los servicios", body)
        self.assertNotIn("{{sitio.", body)

    def test_privacidad_y_terminos_sin_placeholders_sueltos(self):
        ok1, h1 = _get("/privacy.html")
        ok2, h2 = _get("/terms.html")
        self.assertTrue(ok1 and ok2)
        b1 = h1.wfile.getvalue().decode("utf-8")
        b2 = h2.wfile.getvalue().decode("utf-8")
        self.assertIn("Sampleton Hospital y las clínicas", b1)
        self.assertIn("Sampleton", b2)
        self.assertNotIn("Pinamar", b1)
        self.assertNotIn("Pinamar", b2)
        self.assertNotIn("{{sitio.", b1)
        self.assertNotIn("{{sitio.", b2)

    def test_llms_txt_sirve_contexto_publico(self):
        ok, h = _get("/llms.txt")
        self.assertTrue(ok)
        self.assertEqual(h.status, 200)
        self.assertEqual(h.sent_headers.get("Content-Type"), "text/plain; charset=utf-8")
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("# Human Rounds", body)
        self.assertIn("Sampleton", body)
        self.assertIn("http://127.0.0.1:7700/doctors", body)
        self.assertNotIn("Pinamar", body)
        self.assertNotIn("{{sitio.", body)

    def test_ruta_ajena_no_matchea(self):
        ok, _ = _get("/no-existe.html")
        self.assertFalse(ok)

    def test_home_and_dynamic_pages_render_the_same_footer(self):
        home = site_identity.render_page("index.html")[0].decode("utf-8")
        doctors = site_page_doctors._page_doctors().decode("utf-8")
        footer = re.compile(r'<footer class="site">.*?</footer>', re.S)
        self.assertEqual(footer.search(home).group(0), footer.search(doctors).group(0))

    def test_hospital_py_usa_sitio_get_no_placeholders(self):
        html = site_page_doctors._page_doctors().decode()
        self.assertIn("Sampleton", html)
        self.assertNotIn("Pinamar", html)
        self.assertNotIn("{{sitio.", html)


class TestEnlacesDeCentroCanonicos(unittest.TestCase):
    """La home imprime /center/<slug>: un pack que aún trae /centro/<slug> no
    se toca, se normaliza al renderizar (el viejo sólo hace 301)."""

    def setUp(self):
        site_identity._CACHE.clear()

    def tearDown(self):
        site_identity._CACHE.clear()

    def _with_links(self, html):
        orig = site_identity._load
        site_identity._load = lambda: {"network_links_html": html}
        self.addCleanup(setattr, site_identity, "_load", orig)

    def test_centro_viejo_se_imprime_como_center(self):
        self._with_links('del <a class="stz-link" href="/centro/uno">Uno</a> y '
                         '<a class="stz-link" href=\'/centro/dos\'>Dos</a>')
        out = site_identity.get("network_links_html")
        self.assertIn('href="/center/uno"', out)
        self.assertIn("href='/center/dos'", out)
        self.assertNotIn("/centro/", out)

    def test_center_y_otros_enlaces_quedan_igual(self):
        html = ('<a href="/center/uno">Uno</a> <a href="/centros-x">X</a> '
                '<a href="/doctor/centro/y">Y</a> centro/ en texto')
        self._with_links(html)
        self.assertEqual(site_identity.get("network_links_html"), html)

    def test_home_renderizada_no_enlaza_centro_viejo(self):
        self._with_links('del <a class="stz-link" href="/centro/uno">Uno</a>')
        body, _ = site_identity.render_page("index.html")
        body = body.decode("utf-8")
        self.assertIn('href="/center/uno"', body)
        self.assertNotIn('href="/centro/', body)

    def test_ruta_vieja_sigue_redirigiendo(self):
        from app.core import legacy_urls
        self.assertEqual(legacy_urls._new_page_path("/centro/uno"), "/center/uno")


class TestHomeFoot(unittest.TestCase):
    """The foot of the home. The folded «Todas las especialidades» block that
    sat above the footer is gone (demo review 2026-11-15: it repeated the
    specialties grid above it); the /d/<id> pages stay reachable from that
    grid and from /sitemap.xml. The footer keeps its 4 links."""

    def setUp(self):
        # Registered before set_env: cleanups run last-in first-out, so the caches are dropped after the environment is back.
        for cache in (site_identity._CACHE, catalog._JSON_CACHE, site_base._CACHE):
            self.addCleanup(cache.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=EJEMPLO_DIR)
        site_identity._CACHE.clear()
        catalog._JSON_CACHE.clear()
        site_base._CACHE.clear()
        self._theme_cache_bak = dict(theme._cache)
        theme._cache["v"] = "humanrounds"
        theme._cache["t"] = time.time()

    def tearDown(self):
        theme._cache.clear()
        theme._cache.update(self._theme_cache_bak)

    def _home(self):
        body, _ = site_identity.render_page("index.html")
        return body.decode("utf-8")

    def test_sin_bloque_de_especialidades_plegadas(self):
        html = self._home()
        self.assertNotIn('class="browse"', html)
        self.assertNotIn(".browse", html)
        self.assertNotIn("Todas las especialidades", html)

    def test_las_secciones_siguen_en_el_sitemap(self):
        from app.patient_web import sitemap
        with open(sitemap.__file__, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"/d/diagnostico"', src)
        self.assertIn("con_contenido", src)

    def test_el_pie_sigue_con_cuatro_enlaces(self):
        html = self._home()
        footer = re.search(r'<footer class="site">.*?</footer>', html, re.S).group(0)
        # The notice lines above the links (Urgencias: <tel:107>, 2026-10-22)
        # are prose, not footer links.
        links = re.sub(r'<p class="fnotice[^"]*">.*?</p>', "", footer, flags=re.S)
        self.assertEqual(len(re.findall(r"<a ", links)), 4)
        # El pie es UN componente compartido: la home no le agrega sangrado ni padding propio.
        self.assertNotIn("footer.site{border-top", html)
        self.assertNotIn("-16px 0;padding:var(--home-gap-m) 16px", html)

    def test_credito_de_la_plataforma_solo_fuera_de_human_rounds(self):
        """«Funciona con Human Rounds» (responsable del producto, 2026-10-17): en una instalación
        con otra marca (Pinamar) el pie lo enlaza; en la demo, con la marca
        Human Rounds, sería redundante y no sale."""
        footer = lambda h: re.search(r'<footer class="site">.*?</footer>', h, re.S).group(0)
        self.assertNotIn("fcredit", footer(self._home()))
        theme._cache["v"] = "pinamar"
        theme._cache["t"] = time.time()
        site_base._CACHE.clear()
        site_identity._CACHE.clear()
        f = footer(self._home())
        self.assertIn('<a class="fcredit" href="https://humanrounds.org/?lang=es">Funciona con Human Rounds</a>', f)


class TestSitioOjoManso(unittest.TestCase):
    """Con TURNOS_WEBDATA_DIR=packs/example-town: sirve Sampleton, sin
    absolutamente nada de Pinamar — ni en las páginas estáticas ni en las
    páginas server-rendered de patient_web/site_*.py."""

    def setUp(self):
        # Registered before set_env: cleanups run last-in first-out, so the caches are dropped after the environment is back.
        for cache in (site_identity._CACHE, catalog._JSON_CACHE, site_base._CACHE):
            self.addCleanup(cache.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=EJEMPLO_DIR)
        site_identity._CACHE.clear()
        catalog._JSON_CACHE.clear()
        site_base._CACHE.clear()
        self._merge_bak = catalog.merge_with_overlay
        catalog.merge_with_overlay = lambda tipo, base: (list(base), {})
        # Sampleton (packs/example-town) only ships paired with the
        # generic/demo theme in every real deployment ("pinamar" is the
        # MUNICIPALITY's own theme id + catalog, an impossible pairing with
        # this fictional pack). theme.brand_name() reads the active theme, so
        # pin it here — otherwise theme.current()'s default ("pinamar")
        # legitimately renders the word "Pinamar" and these "sin Pinamar"
        # assertions would be testing a combination that can't happen.
        self._theme_cache_bak = dict(theme._cache)
        theme._cache["v"] = "humanrounds"
        theme._cache["t"] = time.time()

    def tearDown(self):
        catalog.merge_with_overlay = self._merge_bak
        theme._cache.clear()
        theme._cache.update(self._theme_cache_bak)

    def test_get_basico(self):
        self.assertEqual(site_identity.get("city"), "Sampleton")
        self.assertEqual(site_identity.get("hospital"), "Sampleton Hospital")
        self.assertEqual(site_identity.get("main_center"), "sampleton-hospital")

    def test_home_sirve_ojo_manso_sin_pinamar(self):
        ok, h = _get("/")
        self.assertTrue(ok)
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("Sampleton", body)
        self.assertNotIn("Pinamar", body)
        self.assertNotIn("{{sitio.", body)

    def test_acerca_sirve_ojo_manso_sin_pinamar(self):
        ok, h = _get("/about.html")
        self.assertTrue(ok)
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("Sampleton", body)
        self.assertNotIn("Pinamar", body)
        self.assertNotIn("{{sitio.", body)

    def test_hospital_py_paginas_sin_pinamar(self):
        html_medicos = site_page_doctors._page_doctors().decode()
        self.assertIn("Sampleton", html_medicos)
        self.assertNotIn("Pinamar", html_medicos)

        html_centros = site_page_centers._page_centers().decode()
        self.assertIn("Sampleton", html_centros)
        self.assertNotIn("Pinamar", html_centros)

    def test_footer_de_hospital_py_dice_ojo_manso(self):
        # 2026-09-14: The mission/tagline line ("Hecha y sostenida por vecinos
        # de…") has been removed from the footer per the product owner's zero-small-print rule.
        # This test now verifies that the site identity (city name) is correctly
        # substituted in the remaining footer links ("Acerca de..." → "Acerca de
        # Sampleton") and that the removed tagline is absent.
        html = site_page_doctors._page_doctors().decode()
        self.assertIn("Sampleton", html)
        self.assertNotIn("Hecha y sostenida por vecinos de Sampleton.", html)
        self.assertNotIn("Pinamar", html)


class TestSitioSinArchivo(unittest.TestCase):
    """sitio.json falta por completo (paquete de datos que no lo trae, o un
    directorio vacío): el motor arranca igual, con defaults neutros, sin
    crashear y sin dejar placeholders sin resolver."""

    def setUp(self):
        import tempfile
        self._tmp = tempfile.mkdtemp(prefix="sana-sin-sitio-")
        # Copiamos lo mínimo de packs/example-town salvo sitio.json, para que
        # site_catalog._services()/_centers() sigan andando sin romperse.
        import shutil
        for name in os.listdir(EJEMPLO_DIR):
            if name == "sitio.json":
                continue
            src = os.path.join(EJEMPLO_DIR, name)
            if not os.path.isfile(src):
                continue  # asset subdirs (fotos-medicos/, ordenes-demo/) — not flat pack files
            shutil.copy(src, os.path.join(self._tmp, name))
        # Registered before set_env: cleanups run last-in first-out, so the caches are dropped after the environment is back.
        for cache in (site_identity._CACHE, catalog._JSON_CACHE, site_base._CACHE):
            self.addCleanup(cache.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=self._tmp)
        site_identity._CACHE.clear()
        catalog._JSON_CACHE.clear()
        site_base._CACHE.clear()
        self._merge_bak = catalog.merge_with_overlay
        catalog.merge_with_overlay = lambda tipo, base: (list(base), {})

    def tearDown(self):
        import shutil
        catalog.merge_with_overlay = self._merge_bak
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_get_devuelve_defaults_neutros(self):
        self.assertEqual(site_identity.get("city"), "la localidad")
        self.assertEqual(site_identity.get("hospital"), "el hospital")
        self.assertEqual(site_identity.get("emergency_number"), "112")

    def test_home_bootea_sin_crash_ni_placeholders_sueltos(self):
        ok, h = _get("/")
        self.assertTrue(ok)
        self.assertEqual(h.status, 200)
        body = h.wfile.getvalue().decode("utf-8")
        self.assertIn("la localidad", body)
        self.assertNotIn("{{sitio.", body)

    def test_hospital_py_no_crashea(self):
        html = site_page_doctors._page_doctors().decode()
        self.assertNotIn("{{sitio.", html)

    def test_base_url_pineado_gana_al_host(self):
        # Client Host input never selects absolute-link destinations.
        class H:
            headers = {"Host": "evil.example.com"}
            client_address = ("1.2.3.4", 0)
        with _env.patched_env(TURNOS_PUBLIC_ORIGIN="https://sana-turnos.brieflysites.com/"):
            self.assertEqual(site_identity.base_url(H()), "https://sana-turnos.brieflysites.com")
        # A fresh checkout shares SEO's safe loopback development origin.
        self.assertEqual(site_identity.base_url(H()), "http://127.0.0.1:7700")
        self.assertEqual(site_identity.base_url(None), "http://127.0.0.1:7700")


class TestOverridesDeSettings(unittest.TestCase):
    """Fase 4 (2026-07-30): un subconjunto curado de claves top-level de
    sitio.json es editable desde Settings sin tocar el paquete de datos —
    config.get("SITE_ID_<CLAVE>") gana si está seteado."""

    def setUp(self):
        site_identity._CACHE.clear()

    def tearDown(self):
        site_identity._CACHE.clear()

    def test_override_gana_al_paquete(self):
        from unittest.mock import patch
        with patch("app.core.config.get", return_value="Hospital de Otra Ciudad"):
            self.assertEqual(site_identity.get("hospital"), "Hospital de Otra Ciudad")

    def test_sin_override_usa_el_paquete(self):
        from unittest.mock import patch
        with patch("app.core.config.get", return_value=None):
            valor = site_identity.get("hospital")
        self.assertNotEqual(valor, "")  # sigue resolviendo del sitio.json/defaults

    def test_clave_no_overridable_ignora_config(self):
        from app.core import config
        from unittest.mock import patch
        real_get = config.get
        vistas = []

        def spy(key, *a, **k):
            vistas.append(key)
            return real_get(key, *a, **k)

        with patch("app.core.config.get", side_effect=spy):
            site_identity.get("hero.titulo")
        self.assertFalse(any(k.startswith("SITE_ID_") for k in vistas),
                         "no debería consultar SITE_ID_* para una clave no overridable")

    def test_responsable_de_los_datos_por_instalacion(self):
        # Dos sitios pueden compartir el paquete: el responsable de los datos
        # (que elige la versión institucional de los textos legales) lo pone
        # el entorno de cada instalación, no el sitio.json.
        from unittest.mock import patch
        with patch("app.core.config.get", side_effect=lambda k, *a, **kw:
                   "Municipalidad de Pinamar" if k == "SITE_ID_DATA_CONTROLLER" else None):
            self.assertEqual(site_identity.get("data_controller"), "Municipalidad de Pinamar")
        with patch("app.core.config.get", return_value=None):
            self.assertFalse(site_identity.get("data_controller"))


class TestHomeLedeEnteraTraducida(unittest.TestCase):
    """Usability round 23 J4: the Portuguese home read «os serviços de os
    centros de saúde» — the catalog sentence and the pack's link fragment were
    translated apart, so «de os» never became «dos». The whole sentence, with
    its link, is one sweep entry now; a miss keeps the old two-halves render."""

    LINKS = 'de <a class="stz-link" href="/centers">los centros de salud de Sampleton</a>'
    PT = ('Agende consultas e encontre os serviços dos '
          '<a class="stz-link" href="/centers">centros de saúde de Sampleton</a>.')

    def setUp(self):
        from unittest.mock import patch
        from app.core import i18n, translate
        self.i18n = i18n
        site_identity._CACHE.clear()
        self.addCleanup(site_identity._CACHE.clear)
        self.sitio = {"network_links_html": self.LINKS}
        orig = site_identity._load
        site_identity._load = lambda: self.sitio
        self.addCleanup(setattr, site_identity, "_load", orig)
        p = patch.object(translate, "pack_language", return_value="es")
        p.start()
        self.addCleanup(p.stop)
        self.cache = {}

        def cached(key, text, lang, pack_lang=None):
            hit = self.cache.get((key, i18n.primary_language(lang)))
            return hit[1] if hit and hit[0] == text else text
        p2 = patch.object(translate, "cached_text", side_effect=cached)
        p2.start()
        self.addCleanup(p2.stop)

    def _in(self, lang):
        _, token = self.i18n.bind_lang(lang)
        self.addCleanup(self.i18n.unbind, token)
        return site_identity.get("home_lede_html")

    def test_la_frase_entera_va_al_barrido_con_su_enlace(self):
        entries = dict(site_identity.sitio_entries())
        src = entries[site_identity.HOME_LEDE_KEY]
        self.assertIn("servicios " + self.LINKS, src)
        self.assertTrue(src.endswith("."))

    def test_pt_con_la_frase_en_cache_dice_dos(self):
        src = dict(site_identity.sitio_entries("pt"))[site_identity.HOME_LEDE_KEY]
        self.cache[(site_identity.HOME_LEDE_KEY, "pt")] = (src, self.PT)
        out = self._in("pt")
        self.assertEqual(out, self.PT)
        self.assertNotIn("de os", out)

    # Usability round 26 J10: the Portuguese demo read «Saque turnos e encontre…»,
    # the machine's version of the Spanish sentence, over the catalog's own
    # «Agende consultas e encontre os serviços …». The stock sentence is the
    # catalog's in every language; the sweep only fits the pack's link fragment
    # into it.
    MAQUINA = ('Saque turnos e encontre os serviços dos '
               '<a class="stz-link" href="/centers">centros de saúde de Sampleton</a>.')

    def test_la_fuente_del_barrido_es_la_frase_del_catalogo_del_idioma(self):
        src = dict(site_identity.sitio_entries("pt"))[site_identity.HOME_LEDE_KEY]
        self.assertEqual(src, "Agende consultas e encontre os serviços " + self.LINKS + ".")
        # castellano e inglés (escritos a mano) y el idioma del pack: la frase del pack
        pack = dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY]
        self.assertIn("servicios " + self.LINKS, pack)
        self.assertEqual(dict(site_identity.sitio_entries("en"))[site_identity.HOME_LEDE_KEY], pack)

    def test_la_frase_de_maquina_del_castellano_no_tapa_la_del_catalogo(self):
        pack = dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY]
        self.cache[(site_identity.HOME_LEDE_KEY, "pt")] = (pack, self.MAQUINA)
        out = self._in("pt")
        self.assertTrue(out.startswith("Agende consultas e encontre os serviços "), out)
        self.assertNotIn("Saque", out)

    def test_una_respuesta_que_cambia_las_palabras_del_catalogo_no_se_muestra(self):
        src = dict(site_identity.sitio_entries("pt"))[site_identity.HOME_LEDE_KEY]
        self.cache[(site_identity.HOME_LEDE_KEY, "pt")] = (src, self.MAQUINA)
        out = self._in("pt")
        self.assertTrue(out.startswith("Agende consultas e encontre os serviços "), out)
        self.assertNotIn("Saque", out)
        self.assertIn('href="/centers"', out)

    def test_un_idioma_sin_frase_propia_toma_la_traduccion_entera(self):
        # sin catálogo para el idioma la frase es la del pack: la traduce entera
        src = dict(site_identity.sitio_entries("nl"))[site_identity.HOME_LEDE_KEY]
        self.assertEqual(src, dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY])
        nl = 'Maak afspraken bij <a class="stz-link" href="/centers">de gezondheidscentra</a>.'
        self.cache[(site_identity.HOME_LEDE_KEY, "nl")] = (src, nl)
        self.assertEqual(self._in("nl"), nl)

    def test_el_barrido_pide_las_entradas_del_idioma(self):
        for rel in ("app/ops/translate_warmup.py", "scripts/translate_pack.py", "scripts/export_pack_l10n.py"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                src = f.read()
            self.assertIn("site_identity.sitio_entries(lang)", src, rel)
            self.assertNotIn("site_identity.sitio_entries()", src, rel)

    def test_traduccion_vieja_o_ausente_cae_a_las_dos_mitades(self):
        self.cache[(site_identity.HOME_LEDE_KEY, "pt")] = ("otro texto", self.PT)
        out = self._in("pt")
        self.assertNotEqual(out, self.PT)
        self.assertIn('href="/centers"', out)

    def test_castellano_es_la_frase_del_pack(self):
        out = self._in("es")
        self.assertIn("servicios " + self.LINKS, out)

    def test_un_hero_lede_propio_no_entra_al_barrido(self):
        self.sitio["hero_lede"] = "Accedé a turnos médicos desde un solo lugar."
        keys = [k for k, _ in site_identity.sitio_entries()]
        self.assertNotIn(site_identity.HOME_LEDE_KEY, keys)

    def test_el_ingles_escrito_a_mano_gana_a_la_frase_de_maquina(self):
        src = dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY]
        machine = 'Book and find the services of <a href="/centers">x</a>.'
        self.cache[(site_identity.HOME_LEDE_KEY, "en")] = (src, machine)
        out = self._in("en")
        self.assertNotEqual(out, machine)
        self.assertTrue(out.startswith(self.i18n.t("home.hero.lede", "en").split("{{")[0]))

    def test_el_castellano_tampoco_toma_una_frase_cacheada(self):
        src = dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY]
        self.cache[(site_identity.HOME_LEDE_KEY, "es")] = (src, "otra cosa")
        self.assertNotEqual(self._in("es"), "otra cosa")

    def test_un_sitio_en_la_frase_del_catalogo_se_resuelve(self):
        from unittest.mock import patch
        self.sitio["city"] = "Sampleton"
        orig = self.i18n.t_or

        def t_or(key, default, lang=None, **kw):
            if key == "home.hero.lede":
                return "Turnos en {{sitio.city}}: los servicios {{sitio.network_links_html}}."
            return orig(key, default, lang, **kw)
        with patch.object(self.i18n, "t_or", side_effect=t_or):
            for lang in ("es", "en", "pt"):
                out = self._in(lang)
                self.assertIn("Turnos en Sampleton:", out)
                self.assertNotIn("{{sitio.", out)
                src = dict(site_identity.sitio_entries())[site_identity.HOME_LEDE_KEY]
                self.assertNotIn("{{sitio.", src)

    def test_la_home_usa_la_frase_entera(self):
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as f:
            self.assertIn("sitio('home_lede_html')", f.read())


class TestChipsDelCorpusTraducido(unittest.TestCase):
    """Usability round 23 J5: the Portuguese demo showed the Spanish chips
    (no `search_examples_pt`). With no generated list, each chip becomes the
    corpus's own localized text for the service field it names."""

    CANON = [
        {"id": "ped", "nombre": "Pediatría", "palabras": ["niños"]},
        {"id": "odo", "nombre": "Odontología general", "palabras": []},
        {"id": "eg", "nombre": "Ecografía general", "palabras": []},
        {"id": "ea", "nombre": "Ecografía abdominal", "palabras": []},
        {"id": "eo", "nombre": "Ecografía obstétrica", "palabras": []},
        {"id": "clin", "nombre": "Medicina General", "palabras": ["fiebre", "gripe"]},
    ]
    PT = [
        {"id": "ped", "nombre": "Pediatria", "palabras": ["crianças"]},
        {"id": "odo", "nombre": "Odontologia geral", "palabras": []},
        {"id": "eg", "nombre": "Ultrassonografia geral", "palabras": []},
        {"id": "ea", "nombre": "Ultrassonografia abdominal", "palabras": []},
        {"id": "eo", "nombre": "Ultrassonografia obstétrica", "palabras": []},
        {"id": "clin", "nombre": "Clínica Geral", "palabras": ["febre", "gripe"]},
    ]
    CHIPS = ["Pediatría", "Odontología", "Ecografía", "Fiebre", "Lakeview", "Karam"]

    def setUp(self):
        from unittest.mock import patch
        from app.core import i18n, translate
        from app.patient_web import site_catalog
        site_identity._CACHE.clear()
        self.addCleanup(site_identity._CACHE.clear)
        self.sitio = {"search_examples": list(self.CHIPS)}
        orig = site_identity._load
        site_identity._load = lambda: self.sitio
        self.addCleanup(setattr, site_identity, "_load", orig)
        site_identity._CHIPS_MEMO.clear()
        self.addCleanup(site_identity._CHIPS_MEMO.clear)
        self.state = object()
        self.calls = 0

        def services(localize=True):
            self.calls += 1
            return [dict(r) for r in (self.PT if localize else self.CANON)]
        for p in (patch.object(translate, "pack_language", return_value="es"),
                  patch.object(site_catalog, "_services", side_effect=services),
                  patch.object(site_catalog, "services_state",
                               side_effect=lambda lang: self.state),
                  patch.object(site_catalog, "services_state_eq",
                               side_effect=lambda a, b: a is b)):
            p.start()
            self.addCleanup(p.stop)
        _, token = i18n.bind_lang("pt")
        self.addCleanup(i18n.unbind, token)

    def test_un_nombre_que_conserva_la_palabra_la_conserva(self):
        self.CANON = [{"id": "g", "nombre": "Guardia Pinamar", "palabras": []}]
        self.PT = [{"id": "g", "nombre": "Pronto-socorro Pinamar", "palabras": []}]
        self.assertEqual(site_identity._chips_from_corpus(["Pinamar"]), ["Pinamar"])

    def test_un_voto_dividido_deja_el_chip(self):
        self.CANON = [{"id": "a", "nombre": "Control de niño", "palabras": []},
                      {"id": "b", "nombre": "Control prenatal", "palabras": []}]
        self.PT = [{"id": "a", "nombre": "Acompanhamento infantil da criança", "palabras": []},
                   {"id": "b", "nombre": "Consulta pré-natal de rotina", "palabras": []}]
        self.assertEqual(site_identity._chips_from_corpus(["Control"]), ["Control"])

    def test_los_chips_se_calculan_una_vez_por_estado(self):
        first = site_identity._chips_from_corpus(list(self.CHIPS))
        calls = self.calls
        self.assertEqual(site_identity._chips_from_corpus(list(self.CHIPS)), first)
        self.assertEqual(self.calls, calls)
        self.state = object()  # the catalog or its translations moved
        self.PT = [dict(r) for r in self.CANON]
        self.assertEqual(site_identity._chips_from_corpus(list(self.CHIPS)), self.CHIPS)
        self.assertGreater(self.calls, calls)

    def test_pt_sin_lista_generada_usa_el_texto_del_corpus(self):
        self.assertEqual(site_identity._search_examples(self.sitio),
                         ["Pediatria", "Odontologia", "Ultrassonografia", "Febre",
                          "Lakeview", "Karam"])
        html = site_identity.get("search_examples_html")
        self.assertIn('href="/?q=Ultrassonografia"', html)
        self.assertNotIn("Ecografía", html)

    def test_una_lista_generada_gana(self):
        self.sitio["search_examples_pt"] = ["Criança", "Dentes"]
        self.assertEqual(site_identity._search_examples(self.sitio), ["Criança", "Dentes"])

    def test_sin_traduccion_en_cache_queda_el_chip(self):
        self.PT = [dict(r) for r in self.CANON]
        self.assertEqual(site_identity._search_examples(self.sitio), self.CHIPS)


if __name__ == "__main__":
    unittest.main()
