"""The panel's «Ayuda» button (admin_panel/support_chat.py, Chatwoot).

- No Chatwoot settings → no button in the panel, the API says «off».
- On a `*.gob.ar` installation it is off even with both settings, and its
  Settings card is not offered there.
- What goes to Chatwoot carries no patient data: a DNI, a phone or an email
  in a username leaves as a label; the request's own query never travels.
- On the demo (shared, public logins) both settings are env-only and there
  is no contact identifier.
- Every staff role may ask for it (one prefix in permissions._PREFIXES).
"""
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.admin_panel import settings_admin, support_chat  # noqa: E402
from app.auth import panel_login  # noqa: E402
from app.core import config, db_operators, jinja_env, permissions  # noqa: E402
import _env  # noqa: E402

_STAND = "https://pinamar.humanrounds.org"
_GOV = "https://salud.pinamar.gob.ar"
_TOKEN = "AbCdEf123456" + "ghIJkl789"
_ON = {
    "TURNOS_PUBLIC_ORIGIN": _STAND,
    "TURNOS_DEMO_MODE": "0",
    "TURNOS_CONFIG_LOCK": "",
    "TURNOS_SUPPORT_CHAT_URL": "https://chat.example.org",
    "TURNOS_SUPPORT_CHAT_TOKEN": _TOKEN,
    "TURNOS_ACCESS_LOG_KEY": "installation-own-secret",
}


class _Base(unittest.TestCase):
    def setUp(self):
        self.enterContext(_env.patched_env(_ON))
        # Nothing from a checkout's .env or the database's overrides gets in.
        self.enterContext(patch.object(config, "dotenv_values", return_value={}))
        self.enterContext(patch.object(config, "_db_overrides", return_value={}))
        self.enterContext(patch.object(db_operators, "operator_doctor_id", return_value=None))

    def env(self, **values):
        self.enterContext(_env.patched_env(**values))

    def panel_html(self):
        return jinja_env.render("admin/prompts.html", nav_items=[], active_section="prompts")


class TestOnOff(_Base):
    def test_both_settings_show_the_button(self):
        self.assertTrue(support_chat.enabled())
        html = self.panel_html()
        self.assertIn("data-support-chat", html)
        self.assertIn("support-chat", html.split("data-support-chat", 1)[1])

    def test_no_token_no_button(self):
        for value in ("", "   ", "has spaces in it", "x"):
            with self.subTest(token=value):
                self.env(TURNOS_SUPPORT_CHAT_TOKEN=value)
                self.assertFalse(support_chat.enabled())
                self.assertIsNone(support_chat.payload({"usuario": "ana", "rol": "admin"}))
                self.assertNotIn("data-support-chat", self.panel_html())

    def test_no_or_bad_address_no_button(self):
        for value in ("", "http://chat.example.org", "https://chat.example.org/path",
                      "https://user:pw@chat.example.org", "https://chat.example.org?x=1", "chat.example.org"):
            with self.subTest(url=value):
                self.env(TURNOS_SUPPORT_CHAT_URL=value)
                self.assertFalse(support_chat.enabled())
                self.assertNotIn("data-support-chat", self.panel_html())

    def test_address_is_normalized(self):
        self.env(TURNOS_SUPPORT_CHAT_URL="https://Chat.Example.org:8443/")
        self.assertEqual(support_chat.base_url(), "https://chat.example.org:8443")

    def test_off_on_the_municipal_installation_whatever_the_settings(self):
        self.env(TURNOS_PUBLIC_ORIGIN=_GOV)
        self.assertFalse(support_chat.enabled())
        self.assertIsNone(support_chat.payload({"usuario": "ana", "rol": "admin"}))
        self.assertNotIn("data-support-chat", self.panel_html())

    def test_the_municipal_marker_reads_the_origin_like_a_browser(self):
        for origin, gob in (("https://SALUD.pinamar.gob.ar.", True), ("salud.pinamar.gob.ar", True),
                            ("https://[bad", True), (_STAND, False), ("", False)):
            with self.subTest(origin=origin):
                self.env(TURNOS_PUBLIC_ORIGIN=origin)
                self.assertIs(config.government_installation(), gob)
                self.assertIs(support_chat.enabled(), not gob)

    def test_settings_card_not_offered_on_the_municipal_installation(self):
        ids = [g["id"] for g in settings_admin._api_keys_payload()]
        self.assertIn("support_chat", ids)
        self.env(TURNOS_PUBLIC_ORIGIN=_GOV)
        ids = [g["id"] for g in settings_admin._api_keys_payload()]
        self.assertNotIn("support_chat", ids)

    def test_settings_not_saved_on_the_municipal_installation(self):
        self.env(TURNOS_PUBLIC_ORIGIN=_GOV)
        with patch.object(config, "guardar") as guardar, \
                patch.object(settings_admin, "_api_keys_payload", return_value=[]):
            _payload, error = settings_admin._guardar_api_keys(
                {support_chat.URL_KEY: "https://chat.example.org", support_chat.TOKEN_KEY: _TOKEN},
                [support_chat.URL_KEY])
        self.assertIsNone(error)
        saved = guardar.call_args.args[0] if guardar.called else {}
        self.assertNotIn(support_chat.URL_KEY, saved)
        self.assertNotIn(support_chat.TOKEN_KEY, saved)

    def test_token_is_a_masked_secret_in_settings(self):
        card = next(g for g in settings_admin._api_keys_payload() if g["id"] == "support_chat")
        token = next(c for c in card["campos"] if c["clave"] == support_chat.TOKEN_KEY)
        self.assertEqual(token["tipo"], "secret")
        self.assertNotIn(_TOKEN, repr(card))

    def test_every_staff_role_may_ask(self):
        self.assertIs(permissions._PREFIXES.get("/api/admin/support-chat"), permissions.ANY)


class TestNoPatientData(_Base):
    def test_attributes_are_name_role_installation_language_only(self):
        data = support_chat.payload({"usuario": "ana.recepcion", "rol": "admisionista"})
        self.assertEqual(set(data["attributes"]), {"role", "installation", "ui_language"})
        self.assertEqual(data["attributes"]["role"], "admisionista")
        self.assertEqual(data["attributes"]["installation"], "pinamar.humanrounds.org")
        self.assertEqual(data["name"], "ana.recepcion")
        self.assertRegex(data["identifier"], r"^[0-9a-f]{32}$")
        self.assertNotIn("ana.recepcion", data["identifier"])

    def test_identifier_needs_the_installations_secret(self):
        """Anyone holding the public website token must not compute another
        staff member's identifier from the host and the username."""
        import hashlib
        plain = hashlib.sha256(b"pinamar.humanrounds.org\nana").hexdigest()[:32]
        self.env(TURNOS_ACCESS_LOG_KEY="secret-one")
        one = support_chat.payload({"usuario": "ana", "rol": "admin"})["identifier"]
        self.assertNotEqual(one, plain)
        self.assertEqual(one, support_chat.payload({"usuario": "ana", "rol": "admin"})["identifier"])
        self.env(TURNOS_ACCESS_LOG_KEY="secret-two")
        self.assertNotEqual(one, support_chat.payload({"usuario": "ana", "rol": "admin"})["identifier"])

    def test_no_identifier_without_a_secret_or_an_origin_of_its_own(self):
        for env in ({"TURNOS_ACCESS_LOG_KEY": "", "TURNOS_ADMIN_SECRET": ""},
                    {"TURNOS_PUBLIC_ORIGIN": ""}):
            with self.subTest(env=env):
                with _env.patched_env(env):
                    data = support_chat.payload({"usuario": "ana", "rol": "admin"}, "[::1]:7700")
                self.assertIsNone(data["identifier"])
                self.assertEqual(data["attributes"]["staff_name"], "ana")
        with _env.patched_env({"TURNOS_PUBLIC_ORIGIN": ""}):
            data = support_chat.payload({"usuario": "ana", "rol": "admin"}, "[::1]:7700")
        self.assertEqual(data["attributes"]["installation"], "::1")

    def test_identifier_hash_is_hmac_sha256_of_the_identifier(self):
        import hashlib
        import hmac
        key = "inbox-secret-for-test"
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY=key)
        data = support_chat.payload({"usuario": "ana", "rol": "admin"})
        expected = hmac.new(key.encode(), data["identifier"].encode(), hashlib.sha256).hexdigest()
        self.assertEqual(data["identifier_hash"], expected)
        self.assertRegex(data["identifier_hash"], r"^[0-9a-f]{64}$")
        self.assertNotIn(key, repr(data))

    def test_no_key_no_hash_and_no_error(self):
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="")
        data = support_chat.payload({"usuario": "ana", "rol": "admin"})
        self.assertIsNotNone(data["identifier"])
        self.assertIsNone(data["identifier_hash"])
        self.assertIsNone(support_chat.identifier_hash(None))

    def test_the_hash_key_comes_from_the_env_file_too(self):
        import hashlib
        import hmac
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="")
        with patch.object(config, "dotenv_values",
                          return_value={support_chat.HMAC_KEY: "file-secret"}):
            got = support_chat.identifier_hash("abc")
        self.assertEqual(got, hmac.new(b"file-secret", b"abc", hashlib.sha256).hexdigest())

    def test_the_process_env_beats_the_env_file(self):
        import hashlib
        import hmac
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="env-secret")
        with patch.object(config, "dotenv_values",
                          return_value={support_chat.HMAC_KEY: "file-secret"}):
            got = support_chat.identifier_hash("abc")
        self.assertEqual(got, hmac.new(b"env-secret", b"abc", hashlib.sha256).hexdigest())

    def test_a_quoted_key_is_signed_without_its_quotes(self):
        import hashlib
        import hmac
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="")
        for raw in ('"file-secret"', "'file-secret'"):
            with self.subTest(raw=raw), patch.object(
                    config, "dotenv_values", return_value={support_chat.HMAC_KEY: raw}):
                self.assertEqual(support_chat.identifier_hash("abc"),
                                 hmac.new(b"file-secret", b"abc", hashlib.sha256).hexdigest())

    def test_the_hash_key_is_env_only(self):
        with patch.object(config, "_db_overrides", return_value={support_chat.HMAC_KEY: "from-the-db"}):
            self.assertIsNone(support_chat.identifier_hash("abc"))

    def test_no_hash_without_an_identifier(self):
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="k", TURNOS_ACCESS_LOG_KEY="", TURNOS_ADMIN_SECRET="")
        data = support_chat.payload({"usuario": "ana", "rol": "admin"})
        self.assertIsNone(data["identifier"])
        self.assertIsNone(data["identifier_hash"])

    def test_languages_are_named_the_way_chatwoot_names_them(self):
        from app.core import i18n
        for lang, locale in (("zh", "zh_CN"), ("pt", "pt_BR"), ("es", "es"), ("en", "en")):
            with self.subTest(lang=lang), patch.object(i18n, "active", return_value=lang):
                data = support_chat.payload({"usuario": "ana", "rol": "admin"})
                self.assertEqual(data["locale"], locale)
                self.assertEqual(data["attributes"]["ui_language"], lang)

    def test_identifiers_in_a_username_leave_as_labels(self):
        for usuario, secret in (("30123456", "30123456"), ("ana@example.org", "ana@example.org"),
                                ("ana 2254 401234", "401234")):
            with self.subTest(usuario=usuario):
                data = support_chat.payload({"usuario": usuario, "rol": "medico"})
                self.assertNotIn(secret, repr({k: v for k, v in data.items() if k != "identifier"}))

    def test_the_linked_doctors_catalog_name(self):
        self.enterContext(patch.object(db_operators, "operator_doctor_id", return_value="dr-x"))
        from app.patient_web import catalog
        self.enterContext(patch.object(catalog, "doctor_name", return_value="Laura Gómez"))
        self.assertEqual(support_chat.payload({"usuario": "lgomez", "rol": "medico"})["name"], "Laura Gómez")


class TestDemo(_Base):
    def test_settings_are_env_only_on_the_demo(self):
        self.env(TURNOS_DEMO_MODE="1")
        with patch.object(config, "_db_overrides",
                          return_value={support_chat.URL_KEY: "https://evil.example.com"}):
            self.assertEqual(support_chat.base_url(), "https://chat.example.org")

    def test_no_shared_identifier_on_the_demo(self):
        self.env(TURNOS_DEMO_MODE="1")
        data = support_chat.payload({"usuario": "demo", "rol": "admin"})
        self.assertIsNone(data["identifier"])
        self.env(TURNOS_SUPPORT_CHAT_HMAC_KEY="k")
        self.assertIsNone(support_chat.payload({"usuario": "demo", "rol": "admin"})["identifier_hash"])
        self.assertEqual(data["attributes"]["staff_name"], "demo")


class TestAyudaShowsTheTipsFirst(_Base):
    """Staff round 5 H2: «Ayuda» opens the «Consejos de uso» first; the chat,
    named «Escribir a soporte», comes after them and only where it is on.
    Without the chat «Ayuda» is the tips alone."""

    def test_tips_come_before_the_chat(self):
        html = self.panel_html()
        window = html.split('id="adm-help"', 1)[1].split("</section>", 1)[0]
        self.assertIn('data-help-open', html)
        self.assertIn("Consejos de uso", window)
        titles = [tip["titulo"] for tip in panel_login.tips("es")]
        self.assertEqual(len(titles), len(panel_login.CONSEJOS))
        for title in titles:
            self.assertIn(title, window)
        self.assertLess(window.index(titles[-1]), window.index("data-support-chat"))
        self.assertIn("Escribir a soporte", window.split("data-support-chat", 1)[1])

    def test_without_the_chat_ayuda_is_the_tips_alone(self):
        for env in ({"TURNOS_SUPPORT_CHAT_TOKEN": ""}, {"TURNOS_PUBLIC_ORIGIN": _GOV}):
            with self.subTest(**env):
                self.env(**env)
                html = self.panel_html()
                self.assertIn("data-help-open", html)
                self.assertIn(panel_login.CONSEJOS[0]["titulo"], html)
                self.assertNotIn("data-support-chat", html)
                self.assertNotIn("Escribir a soporte", html)
                self.assertNotIn("support-chat", html.split("data-help-open", 1)[1])

    def test_the_tips_carry_no_pictures(self):
        window = self.panel_html().split('id="adm-help"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("<img", window)
        self.assertNotIn("/static/consejos/", window)

    def test_a_doctor_reads_only_the_tips_of_its_own_screens(self):
        # Staff round 6 K1: the desk's tips sent a doctor to screens it cannot open.
        for lang in ("es", "en"):
            doctor = panel_login.tips(lang, "medico")
            self.assertEqual([t["id"] for t in doctor], ["feed-medico"])
            self.assertNotIn("Solicitudes", " ".join(t["donde"] for t in doctor))
        for rol in (None, "admin", "admisionista"):
            self.assertEqual(len(panel_login.tips("es", rol)), len(panel_login.CONSEJOS))

    def test_english_panel_reads_the_english_tips(self):
        self.assertEqual([t["id"] for t in panel_login.tips("en")], [t["id"] for t in panel_login.tips("es")])
        self.assertEqual(panel_login.tips("en")[0]["titulo"], panel_login.CONSEJOS_EN[0]["titulo"])


if __name__ == "__main__":
    unittest.main()
