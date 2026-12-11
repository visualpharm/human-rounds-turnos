"""Characterization of `availability_pages.render_doctor_page` before it was cut into steps.

The page is one big f-string; every case below renders it through the public entry point and pins the
whole output (length + sha256) plus the fragments a reader can check by eye. Page bytes must not move
when the function is restructured: a hash that changes means the output changed, not that the test is
stale. The page has no per-language branches (it is Spanish only); the branches it does have are the
avatar (sprite / photo / initials, with or without zoom), the coverage card (all insurers / list /
particular, with or without copay), the availability band (friendly time / raw fallback / none), the
online badge and the optional JSON-LD image.
"""

import hashlib
import json
import pathlib
import re
import sys
import unittest
from unittest.mock import patch

import _env

_env.process_defaults(TURNOS_ENV_FILE="/dev/null", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.patient_web import availability_pages  # noqa: E402


def _row(**over):
    base = {
        "nombre": "Dr. BETO LOPEZ",
        "slug": "beto-lopez",
        "especialidad": "Cardiología",
        "clinica": "Centro Modelo",
        "grupos": ["Cardiología"],
        "online": False,
        "obras_sociales": [],
        "rating": 4.25,
    }
    base.update(over)
    return base


# A date far in the past or future gives a fixed label whatever day the suite runs:
# "Hoy 10:30" for the past, "<weekday> dd/mm, HH:MM" beyond a week.
_PAST = "2001-02-03 10:30:00"
_FUTURE = "2999-01-01 08:15:00"  # a Tuesday

_SPRITE = {
    "image": "/sprites/doc.webp?v=3",
    "bg_size": "1200px 800px",
    "bg_pos": "-100px -200.5px",
}

CASES = {
    "initials_only": _row(),
    "male_online_future_osde": _row(
        nombre="Dr. CARLOS GOMEZ", slug="carlos-gomez", online=True, obras_sociales=["OSDE"],
        proximo_turno=_FUTURE),
    "female_photo_zoom_past_turno": _row(
        nombre="Dra. ANA PEREZ", slug="ana-perez", gender="f", online=True, foto="/fotos/ana.jpg",
        photo_zoom="/fotos/ana-big.jpg", obras_sociales=["Swiss Medical", "Mutual Rara", "IOMA"],
        proximo_turno=_PAST),
    "photo_zoom_falls_back_to_foto": _row(foto="/fotos/beto.jpg", display_name="Dr. Beto L."),
    "sprite_avatar": _row(
        gender="f", profile_sprite=_SPRITE, foto="/fotos/x.jpg", photo_zoom="/fotos/x-big.jpg"),
    "sprite_without_photo_or_zoom": _row(profile_sprite=_SPRITE),
    "sprite_with_zoom_only": _row(profile_sprite=_SPRITE, photo_zoom="/fotos/zoom-only.jpg"),
    "all_insurers_with_copay_amount": _row(
        acepta_todas=True, obras_sociales=["OSDE"], copago=True, copago_monto="$ 4.500"),
    "all_insurers_with_copay_no_amount": _row(acepta_todas=True, copago=True),
    "list_with_copay_amount": _row(obras_sociales=["PAMI", "Galeno"], copago=True, copago_monto="$ 2.000"),
    "lowercase_unknown_insurer_letter": _row(obras_sociales=["obra del sur"]),
    "particular_with_copay_no_amount": _row(copago=True),
    "particular_plain": _row(obras_sociales=None),
    "friendly_empty_uses_raw_fmt": _row(
        proximo_turno="not a date", proximo_turno_fmt="Lunes 12/10 9:00", online=True),
    "friendly_and_fmt_both_empty": _row(proximo_turno="not a date", online=True),
    "friendly_wins_over_fmt": _row(proximo_turno=_FUTURE, proximo_turno_fmt="ignored text"),
    "explicit_esp_slug_known_gendered": _row(esp_slug="ginecologia", gender="f", grupos=[]),
    "explicit_esp_slug_unknown_male": _row(esp_slug="algo-raro", grupos=["Grupo A", "Grupo B"]),
    "derived_slug_from_accented_especialidad": _row(
        especialidad="Traumatología y Kinesiología", clinica="Clínica Ñandú"),
    "escaping_everywhere": _row(
        nombre='Dr. <B>"&" ZETA', display_name='Dra. <i>"Q"</i> & Co', gender="f", foto='/f/"x".jpg',
        clinica='Clínica <script>&"x"', obras_sociales=['<Obra> & "Co"'], copago=True,
        copago_monto="<$1>", online=True, proximo_turno_fmt="<b>pronto</b>", proximo_turno="x"),
    "blank_name_initials_fallback": _row(nombre="  "),
    "single_word_name": _row(nombre="Madonna", slug="madonna"),
    "three_word_name_initials": _row(nombre="Juan Carlos de la Cruz", slug="jc"),
    "rating_rounds": _row(rating=3.96),
}

# length, sha256 of the full page for each case, taken from the code before the cut.
# Re-pinned once, at f5d58596a: the server now paints the brand inside `header#stznav` (+147 bytes,
# the one line `<header id="stznav" data-section="medicos">…</header>`, identical in every case).
# Re-pinned 2026-11-30 (one initials portrait): .pf-av-i lost its own tint and border, and the
# initials skip a title wherever it stands (format.initials), so every page moved by those bytes.
EXPECTED = {
    'initials_only': (12794, '86d67608bc25aa84d142fe573feeec213a5f328cd79c1c74e9209c0c3d5fe993'),
    'male_online_future_osde': (13039, 'fe6bc3bf734a6304bb966d96ecd120c600eb0ca5c3d3484585759fde88628251'),
    'female_photo_zoom_past_turno': (13679, '688df5a6853e3b449392fee4bf9ef23c9c58db08dce82f263529fac18e6be93d'),
    'photo_zoom_falls_back_to_foto': (12999, '55779dd09da889b7455962e14376d94b0cd686926e90500c466ff989997af3fc'),
    'sprite_avatar': (13142, '7d46b77329d1611da977212fd64fbe50e3bf8ee6a4a6ce642b5c3f0c531d3ade'),
    'sprite_without_photo_or_zoom': (12949, '8c3294e7c30f5aee50c050a05b98fe1ba361dee12ddec56342fdead3183e9ce5'),
    'sprite_with_zoom_only': (13116, '28312467dc64cafd63b0cf92d6c9b5f5803700edc1c25f8a02952b3363f864b7'),
    'all_insurers_with_copay_amount': (12932, '1ed8a893a5d91bf012f060ecf3b0eb9ee2e5f6e7656eae0e855ec094f2c9eb42'),
    'all_insurers_with_copay_no_amount': (12921, '0f66a068f24ccd9ae86f6ea3a7350cac7d9908cd6f28bec4ffdd1b223bc292a9'),
    'list_with_copay_amount': (13455, '8488b8145fbfec9c37ff238fdb116fdd465dc7c9fc193855813df12e744d8851'),
    'lowercase_unknown_insurer_letter': (12841, '8d175297014672f054c41f719ae3391715ff452532184c3e9f13545878d87d6c'),
    'particular_with_copay_no_amount': (12929, '62e31bc22025f10a7fd497d40260f322bf8a6fca02a1e4fdc63b9d2079710bbe'),
    'particular_plain': (12794, '86d67608bc25aa84d142fe573feeec213a5f328cd79c1c74e9209c0c3d5fe993'),
    'friendly_empty_uses_raw_fmt': (12802, 'a2d55c816512b5fb9004a42f3afa2141f8b7108129802a549acb850f5f980e3a'),
    'friendly_and_fmt_both_empty': (12813, 'd62c333ec1fb96673460371696d616be793c377b93a7798b41098d27795994bb'),
    'friendly_wins_over_fmt': (12783, 'b6b9a7897356258577226df1cbf3223df54c2efa833720d8dfbd2eaa8321b349'),
    'explicit_esp_slug_known_gendered': (12799, '5cfe0bd8d77be232bd79f9cc73ef0545b4ffbbbfa7bf910069cdee40c8f25389'),
    'explicit_esp_slug_unknown_male': (12753, 'ac5311d8bbb7093234d56006bd90b4f7d18cc1e2521554956e8298dd9bd9a07d'),
    'derived_slug_from_accented_especialidad': (12920, '288f74034ff23e0e88236d937a439f57e107f98dba9d006c7ecfeb709bd27625'),
    'escaping_everywhere': (13590, '45532587fbcc2a2bb2708f2cd36d59970f27c7ce6319ce30e98dc182b3b6ce19'),
    'blank_name_initials_fallback': (12721, '7f56d3e1e143d50f190a3d799c1d3df32ac0b7b5bee23bf4c59cf3e1fedb7c4d'),
    'single_word_name': (12745, '9a958f5b17f59dd7f38bcd6e6cb270bf622ddbb9e7a31af88e46be41dfdcd1e2'),
    'three_word_name_initials': (12826, 'e7db76d151ad42834e57b0926b2fc7c9b749dc2f98f0275b95ae21bcd2f0aec6'),
    'rating_rounds': (12794, '87422accc53ae4cdb40026ef0635818d2575f2fda9fe8f40fedb4ed6d8d54d48'),
}


_TEST_LOGODEV_KEY = "pk_test-logo"


def _render(row):
    stubs = (
        patch.object(
            availability_pages.site_identity, "get",
            side_effect=lambda key: {"city": "Villa Ejemplo", "province": "Provincia Modelo"}.get(key, "")),
        patch.object(availability_pages.theme, "brand_name", return_value="Human Rounds"),
        patch.object(availability_pages.theme, "current", return_value="human-rounds"),
        patch.object(availability_pages.theme, "favicon", return_value="<fav>"),
        patch.object(availability_pages.theme, "fonts", return_value="<fonts>"),
        patch.object(
            availability_pages.seo, "canonical_url", side_effect=lambda path: "https://example.test" + path),
        patch.object(availability_pages.seo, "head", side_effect=lambda t, d, p: "<seo|%s|%s|%s>" % (t, d, p)),
        patch.object(availability_pages.static_fingerprint, "url", side_effect=lambda path: "/static/" + path),
        patch.object(availability_pages, "_logodev_key", return_value=_TEST_LOGODEV_KEY),
    )
    for stub in stubs:
        stub.start()
    try:
        return availability_pages.render_doctor_page(row)
    finally:
        for stub in reversed(stubs):
            stub.stop()


def _text(name):
    return _render(CASES[name]).decode("utf-8")


class TestDoctorPageBytes(unittest.TestCase):
    def test_every_case_is_pinned_byte_for_byte(self):
        got = {}
        for name, row in CASES.items():
            body = _render(dict(row))
            got[name] = (len(body), hashlib.sha256(body).hexdigest())
        if not EXPECTED:
            self.fail("fill EXPECTED:\n" + "\n".join("    %r: %r," % (k, v) for k, v in got.items()))
        self.assertEqual(sorted(got), sorted(EXPECTED))
        for name in CASES:
            with self.subTest(name):
                self.assertEqual(got[name], EXPECTED[name])

    def test_render_is_pure_and_returns_utf8_bytes(self):
        row = dict(CASES["female_photo_zoom_past_turno"])
        before = json.dumps(row, sort_keys=True)
        first = _render(row)
        self.assertIsInstance(first, bytes)
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        self.assertEqual(_render(row), first)
        self.assertTrue(first.startswith(b"<!DOCTYPE html>\n<html lang=\"es\" data-theme=\"human-rounds\">"))
        self.assertTrue(first.endswith(b"</body>\n</html>"))

    def test_missing_required_key_raises_keyerror(self):
        row = _row()
        del row["clinica"]
        with self.assertRaises(KeyError):
            _render(row)
        row = _row()
        del row["rating"]
        with self.assertRaises(KeyError):
            _render(row)


class TestDoctorPageSections(unittest.TestCase):
    """Readable assertions on the pieces, so a failing hash comes with a reason."""

    def test_avatar_initials_without_photo(self):
        page = _text("initials_only")
        # «Dr. BETO LOPEZ»: the title is not a letter (format.initials)
        self.assertIn('<div class="pf-av pf-av-i">BL</div>', page)
        self.assertNotIn("pf-photo-btn\" type", page)

    def test_avatar_photo_with_zoom_button(self):
        page = _text("female_photo_zoom_past_turno")
        self.assertIn(
            '<button class="pf-photo-btn" type="button" data-photo-zoom="/fotos/ana-big.jpg" '
            'data-photo-alt="Dra. ANA PEREZ"', page)
        self.assertIn('<img class="pf-av" src="/fotos/ana.jpg" alt="Dra. ANA PEREZ" loading="lazy"></button>', page)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page).group(1))
        self.assertEqual(ld["image"], "/fotos/ana.jpg")
        self.assertEqual(ld["name"], "Dra. Dra. ANA PEREZ")

    def test_zoom_falls_back_to_foto_and_display_name_wins(self):
        page = _text("photo_zoom_falls_back_to_foto")
        self.assertIn('data-photo-zoom="/fotos/beto.jpg" data-photo-alt="Dr. Beto L."', page)
        self.assertIn("<h1", page)

    def test_sprite_avatar_scales_tiles_to_76px(self):
        page = _text("sprite_avatar")
        self.assertIn(
            'style="background-image:url(/sprites/doc.webp?v=3);'
            'background-size:912.00px 608.00px;background-position:-76.00px -152.38px;"', page)
        self.assertIn('role="img"', page)
        self.assertNotIn('<img class="pf-av"', page)

    def test_sprite_without_zoom_has_no_button(self):
        page = _text("sprite_without_photo_or_zoom")
        self.assertIn('<div class="pf-av" role="img"', page)
        self.assertNotIn("data-photo-zoom=", page)

    def test_sprite_with_zoom_only_zooms_that_source(self):
        page = _text("sprite_with_zoom_only")
        self.assertIn('data-photo-zoom="/fotos/zoom-only.jpg"', page)
        self.assertIn('<div class="pf-av" role="img"', page)

    def test_online_badge_both_ways(self):
        self.assertIn('<span class="pf-badge pf-badge-on"><span class="pf-dot"></span>Tiene turnos online</span>',
                      _text("male_online_future_osde"))
        self.assertIn('<span class="pf-badge pf-badge-off">Sin turnos online por ahora</span>', _text("initials_only"))

    def test_coverage_all_insurers_and_copay(self):
        page = _text("all_insurers_with_copay_amount")
        self.assertIn('<div class="pf-cob-wrap"><span class="pf-todas">Todas las obras sociales</span></div>', page)
        self.assertIn("Coseguro/co-pago de $ 4.500 en la consulta</div>", page)
        self.assertNotIn("OSDE", page)
        self.assertIn("Coseguro/co-pago en la consulta</div>", _text("all_insurers_with_copay_no_amount"))

    def test_coverage_list_chips_logo_and_letter(self):
        page = _text("female_photo_zoom_past_turno")
        self.assertIn('href="/cobertura/swiss-medical"><img src="https://img.logo.dev/swissmedical.com.ar?', page)
        self.assertIn('<a class="pf-cob" href="/cobertura/mutual-rara"><span class="pf-cob-i">M</span><span>Mutual Rara</span></a>', page)
        self.assertNotIn("pf-copay", page.split("</style>")[1])
        self.assertIn('<span class="pf-cob-i">O</span><span>obra del sur</span>', _text("lowercase_unknown_insurer_letter"))

    def test_logo_token_comes_from_the_environment(self):
        self.assertIn("token=%s&amp;" % _TEST_LOGODEV_KEY, _text("female_photo_zoom_past_turno"))
        _env.set_env(self, TURNOS_LOGODEV_KEY=None)
        self.assertEqual(availability_pages._insurer_logo_tag("Swiss Medical"), "")
        _env.set_env(self, TURNOS_LOGODEV_KEY=" pk_from-env ")
        self.assertIn("token=pk_from-env&amp;size=28", availability_pages._insurer_logo_tag("Swiss Medical"))

    def test_coverage_particular_with_and_without_copay(self):
        plain = _text("particular_plain")
        self.assertIn("Atiende de forma particular.</div>", plain)
        self.assertNotIn("Coseguro", plain)
        both = _text("particular_with_copay_no_amount")
        self.assertIn("Atiende de forma particular.</div><div class=\"pf-copay\"", both)

    def test_band_variants(self):
        future = _text("male_online_future_osde")
        self.assertIn('<div class="pf-band"><span class="pf-band-ico"', future)
        self.assertIn('<div class="pf-band-k">Próximo turno disponible</div>', future)
        self.assertIn('<div class="pf-band-v">Mar 01/01, 08:15</div>', future)
        past = _text("female_photo_zoom_past_turno")
        self.assertIn('<div class="pf-band-v">Hoy 10:30</div>', past)
        raw = _text("friendly_empty_uses_raw_fmt")
        self.assertIn('<div class="pf-band-v">Lunes 12/10 9:00</div>', raw)
        none = _text("friendly_and_fmt_both_empty")
        self.assertIn('<div class="pf-band pf-band-off">', none)
        self.assertIn('<div class="pf-band-k">Turnos online</div>', none)
        self.assertIn('<div class="pf-band-v">Sin turnos online por ahora</div>', none)
        self.assertIn('<div class="pf-band-v">Mar 01/01, 08:15</div>', _text("friendly_wins_over_fmt"))

    def test_title_description_and_paths(self):
        page = _text("explicit_esp_slug_known_gendered")
        self.assertIn("<seo|Dra. Dr. BETO LOPEZ — Ginecóloga en Villa Ejemplo, Provincia Modelo | Human Rounds|", page)
        self.assertIn("|/ginecologia/beto-lopez>", page)
        self.assertIn('<a href="/ginecologia/">Cardiología</a>', page)
        other = _text("explicit_esp_slug_unknown_male")
        self.assertIn("Dr. Dr. BETO LOPEZ — Médico en Villa Ejemplo", other)
        self.assertIn('<a href="/algo-raro/">Grupo A</a>', other)
        derived = _text("derived_slug_from_accented_especialidad")
        self.assertIn("|/traumatologia-y-kinesiologia/beto-lopez>", derived)
        self.assertIn('href="/clinica/clinica-nandu"', derived)
        self.assertIn("traumatólogo", derived)

    def test_escaping_and_initials_edge_cases(self):
        page = _text("escaping_everywhere")
        body = page.split("</style>")[1]
        self.assertNotIn("<script>&", body)
        self.assertNotIn("<i>", body)
        self.assertIn("Clínica &lt;script&gt;&amp;&quot;x&quot;</a>", body)
        self.assertIn('src="/f/&quot;x&quot;.jpg"', body)
        self.assertIn("&lt;b&gt;pronto&lt;/b&gt;", body)
        self.assertIn("&lt;$1&gt;", page)
        self.assertIn('<div class="pf-av pf-av-i">', _text("blank_name_initials_fallback"))
        self.assertIn('<div class="pf-av pf-av-i">M</div>', _text("single_word_name"))
        self.assertIn('<div class="pf-av pf-av-i">JC</div>', _text("three_word_name_initials"))
        self.assertIn("★ 4.0</span> Google", _text("rating_rounds"))
        self.assertIn("★ 4.2</span> Google", _text("initials_only"))


if __name__ == "__main__":
    unittest.main()
