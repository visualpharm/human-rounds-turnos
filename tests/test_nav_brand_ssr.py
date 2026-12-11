"""test_nav_brand_ssr.py — the public top bar arrives with its brand from the server.

Demo review 2026-11-16 (/news at 390): under the demo strip there was an empty
band about 140 px tall. Every public shell sent an empty `<header id="stznav">`
and reserved its height with `#stznav:empty{min-height}`; nav.mjs fills it only
after its i18n import, so the first paint showed an empty bar. Now the server
paints the brand (mark + name) with the same markup nav.mjs draws, and the
pre-mount look lives in human-rounds.css under `#stznav:not(.stznav)`.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_nav_brand_ssr.py
"""
import json
import os
import re
import unittest
from unittest.mock import patch

from app.core import site_identity, theme
from app.patient_web import site_shell

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HEADER = re.compile(r'<header id="stznav"[^>]*>(.*?)</header>', re.S)
_PRE = ":where(#stznav:not(.stznav))"
_GEOMETRY = {"width", "height", "gap", "margin-left", "padding", "padding-left",
             "padding-right", "max-width", "font-size", "line-height",
             "letter-spacing", "font-weight"}


def _golden():
    with open(os.path.join(_ROOT, "tests", "golden", "nav_brand.json"), encoding="utf-8") as f:
        return json.load(f)


def _read(*parts):
    with open(os.path.join(_ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def _rules(css):
    """{(media, selector): {prop: value}} for flat CSS with one @media level."""
    out = {}

    def body(block, media):
        for sel, decls in re.findall(r"([^{}]+)\{([^{}]*)\}", block):
            for one in sel.split(","):
                d = out.setdefault((media, one.strip()), {})
                for decl in decls.split(";"):
                    if ":" in decl:
                        k, v = decl.split(":", 1)
                        d[k.strip()] = v.strip()

    pos = 0
    for m in re.finditer(r"@media\s*\(([^)]*)\)\s*\{((?:[^{}]*\{[^{}]*\})*)\s*\}", css):
        body(css[pos:m.start()], "")
        body(m.group(2), m.group(1).replace(" ", ""))
        pos = m.end()
    body(css[pos:], "")
    return out


def _nav_mjs_css():
    src = _read("static", "platform", "nav.mjs")
    start = src.index("function injectStyles()")
    chunk = src[src.index("var css =", start):src.index('var st = document.createElement("style")', start)]
    lines = [ln for ln in chunk.splitlines() if not ln.strip().startswith("//")]
    return "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', "\n".join(lines)))


def _pre_mount_css():
    css = re.sub(r"/\*.*?\*/", "", _read("static", "root", "human-rounds.css"), flags=re.S)
    return "\n".join(ln for ln in css.splitlines() if _PRE in ln)


def _header_inner(html):
    m = _HEADER.search(html)
    return m.group(1) if m else None


def _text(page):
    if isinstance(page, bytes):
        return page.decode("utf-8")
    body = getattr(page, "body", page)
    return body.decode("utf-8") if isinstance(body, bytes) else body


class TestNavBrandMarkup(unittest.TestCase):
    def test_short_name_matches_nav_mjs_markup(self):
        html = theme.nav_brand_html("humanrounds")
        self.assertEqual(
            html,
            '<div class="stznav-inner"><a class="stznav-brand" href="/">'
            '<span class="stznav-mark"></span>'
            '<span class="stznav-name">Human Rounds</span></a></div>',
        )

    def test_server_brand_is_the_shared_golden(self):
        # tests/nav-chat-button.test.mjs compares nav.mjs html() with the same file.
        golden = _golden()
        for tid in ("humanrounds", "pinamar"):
            with self.subTest(theme=tid):
                self.assertEqual(theme.nav_brand_html(tid), golden[tid])

    def test_long_name_takes_the_long_class_and_spanish_lang(self):
        # Same as tests/nav-chat-button.test.mjs pins for nav.mjs on pinamar.
        html = theme.nav_brand_html("pinamar")
        self.assertIn(
            '<span class="stznav-name-long" lang="es">Turnos de salud pública en Pinamar</span>',
            html,
        )
        self.assertNotIn('class="stznav-name"', html)


class TestPublicShellsCarryTheBrand(unittest.TestCase):
    def setUp(self):
        p = patch.object(theme, "current", return_value="humanrounds")
        p.start()
        self.addCleanup(p.stop)
        self.brand = theme.nav_brand_html("humanrounds")

    def test_every_shell_chrome_paints_the_brand(self):
        for chrome in ("full", "focus", "chat"):
            with self.subTest(chrome=chrome):
                html = _text(site_shell._shell("Novedades", "novedades", "<p>x</p>", desc="Novedades del sitio", canonical="/news", chrome=chrome))
                self.assertEqual(_header_inner(html), self.brand)

    def test_jinja_pages_paint_the_brand(self):
        for name in ("index.html", "privacy.html", "terms.html", "about.html"):
            with self.subTest(page=name):
                rendered = site_identity.render_page(name)
                self.assertIsNotNone(rendered, name)
                self.assertEqual(_header_inner(_text(rendered[0])), self.brand)

    def test_no_shell_reserves_an_empty_header_any_more(self):
        css = _text(site_shell._shell("Novedades", "novedades", "<p>x</p>", desc="Novedades del sitio", canonical="/news"))
        self.assertNotIn("#stznav:empty", css)
        with open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8") as f:
            self.assertNotIn("#stznav:empty", f.read())

    def test_pre_mount_css_is_scoped_until_nav_mjs_takes_over(self):
        with open(os.path.join(_ROOT, "static", "root", "human-rounds.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(":where(#stznav:not(.stznav)) .stznav-mark{", css)
        self.assertIn(":where(#stznav:not(.stznav)) .stznav-name{", css)


class TestPreMountGeometryMatchesNavMjs(unittest.TestCase):
    """The pre-mount look copies nav.mjs's own rules: a drift makes the brand
    jump at mount, the very shift this change removed."""

    def setUp(self):
        self.nav = _rules(_nav_mjs_css())
        self.pre = {}
        for (media, sel), decls in _rules(_pre_mount_css()).items():
            self.assertTrue(sel.startswith(_PRE), sel)
            rest = sel[len(_PRE):].strip()
            self.pre[(media, rest or ".stznav")] = decls

    def _nav_value(self, media, sel, prop):
        # nav.mjs's value at that width: its media rule, else its base rule.
        for key in ((media, sel), ("", sel)):
            if prop in self.nav.get(key, {}):
                return self.nav[key][prop]
        return None

    def test_parser_reads_both_sheets(self):
        self.assertIn(("", ".stznav-mark"), self.nav)
        self.assertIn(("max-width:420px", ".stznav-mark"), self.nav)
        self.assertIn(("max-width:420px", ".stznav-mark"), self.pre)
        self.assertIn(("", ".stznav"), self.pre)

    def test_every_pre_mount_declaration_is_nav_mjs_own(self):
        # Only the pre-mount host/row need these: the mounted bar gets its height
        # from the menu beside the brand.
        own = {(".stznav", "display"), (".stznav-inner", "box-sizing"), (".stznav-inner", "min-height")}
        for (media, sel), decls in self.pre.items():
            for prop, value in decls.items():
                if (sel, prop) in own:
                    continue
                with self.subTest(media=media, sel=sel, prop=prop):
                    self.assertEqual(self._nav_value(media, sel, prop), value)

    def test_nav_mjs_brand_geometry_is_copied_before_mount(self):
        for (media, sel), decls in self.nav.items():
            if sel not in (".stznav-brand", ".stznav-mark", ".stznav-name", ".stznav-name-long"):
                continue
            for prop, value in decls.items():
                if prop not in _GEOMETRY:
                    continue
                with self.subTest(media=media, sel=sel, prop=prop):
                    self.assertEqual(self.pre.get((media, sel), {}).get(prop), value)


class TestEveryHeaderSiteCarriesTheBrand(unittest.TestCase):
    def test_every_template_with_the_bar_renders_the_brand(self):
        with_bar = []
        for name in sorted(os.listdir(os.path.join(_ROOT, "templates"))):
            if not name.endswith(".html"):
                continue
            src = _read("templates", name)
            if '<header id="stznav"' in src:
                with_bar.append(name)
                with self.subTest(template=name):
                    self.assertRegex(src, r'<header id="stznav"[^>]*>\{\{ nav_brand\(\) \}\}</header>')
        self.assertGreaterEqual(len(with_bar), 7, with_bar)

    def test_health_data_shell_paints_the_brand(self):
        from app.patient_web import health_data
        with patch.object(theme, "current", return_value="humanrounds"):
            html = _text(health_data._public_shell("Datos", "Datos de salud", "/datos", "datos", "<p>x</p>"))
        self.assertEqual(_header_inner(html), theme.nav_brand_html("humanrounds"))

    def test_pinamar_shell_paints_its_long_name_and_theme(self):
        with patch.object(theme, "current", return_value="pinamar"):
            html = _text(site_shell._shell("Novedades", "novedades", "<p>x</p>", desc="Novedades del sitio", canonical="/news"))
        self.assertEqual(_header_inner(html), theme.nav_brand_html("pinamar"))
        self.assertIn('data-theme="pinamar"', html)


if __name__ == "__main__":
    unittest.main()
