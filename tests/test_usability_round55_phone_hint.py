"""Usability round 55, leftover of round 54 (2026-12-08): the phone example is
the installation's own.

Round 54 moved the sign-up's phone hint to the installation's area code
(`site_identity.phone_hint()`, `/api/account/config` → `telefono_pista`), but
six other places still wrote Pinamar's «2254…» for every installation, the
demo included: the account's «Revisá el teléfono» error (accounts.py + its
catalog entry), the booking wizard's phone field, and the panel's «Esto no es
un teléfono» in Pacientes (server and screen) and in the new-appointment
patient form. Now every one takes the hint as an `{example}` variable and,
where the installation has none, says the sentence without an example.
Pinamar's hint still starts with 2254.
"""
import json
import pathlib
import re
import unittest
from unittest import mock

from app.admin_panel import admin_patients
from app.core import i18n
from app.core import jinja_env
from app.core import site_identity
from app.cuentas import accounts

ROOT = pathlib.Path(__file__).resolve().parent.parent
PINAMAR = "2254 550000"
OTHER = "011 55000000"


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def hint(value):
    return mock.patch.object(site_identity, "phone_hint", return_value=value)


class ServerSentences(unittest.TestCase):
    def test_account_error_names_the_installations_example_or_none(self):
        for lang in ("es", "en"):
            with hint(PINAMAR):
                self.assertIn(PINAMAR, accounts._phone_error("ana@x.com", lang))
            with hint(OTHER):
                text = accounts._phone_error("ana@x.com", lang)
                self.assertIn(OTHER, text)
                self.assertNotIn("2254", text)
            with hint(""):
                text = accounts._phone_error("ana@x.com", lang)
                self.assertTrue(text)
                self.assertIsNone(re.search(r"\d", text), text)
                self.assertNotIn("{example}", text)
        with hint(PINAMAR):
            self.assertIsNone(accounts._phone_error("2254 40-2237", "es"))

    def test_panel_patient_error_names_the_installations_example_or_none(self):
        with hint(OTHER):
            campos, error = admin_patients._body_fields({"contacto": "ana@x.com"})
        self.assertIsNone(campos)
        self.assertIn(OTHER, error)
        self.assertNotIn("2254", error)
        with hint(""):
            _, error = admin_patients._body_fields({"contacto": "ana@x.com"})
        self.assertTrue(error)
        self.assertIsNone(re.search(r"\d", error), error)


class PagesCarryTheHint(unittest.TestCase):
    def test_the_booking_wizards_boot_publishes_it(self):
        from app.patient_web import site_listing
        with hint(OTHER):
            html = site_listing._turnos_controller_scripts("service.mjs", host_id="svc-form-host")
        self.assertIn("window.SANA_PHONE_HINT=" + json.dumps(OTHER) + ";", html)
        with hint(""):
            html = site_listing._turnos_controller_scripts("service.mjs", host_id="svc-form-host")
        self.assertIn('window.SANA_PHONE_HINT="";', html)

    def test_the_panel_publishes_it(self):
        self.assertIn("window.SANA_PHONE_HINT={{ phone_hint_json() }};", read("templates/admin/base.html"))
        with hint('<x> "2254"'):
            value = str(jinja_env.ENV.globals["phone_hint_json"]())
        self.assertEqual(json.loads(value), '<x> "2254"')
        self.assertNotIn("<", value, "safe inside a <script>")


class NoFixedExample(unittest.TestCase):
    SOURCES = (
        "app/cuentas/accounts.py",
        "app/admin_panel/admin_patients.py",
        "app/modules/turnos/service.mjs",
        "static/platform/admin-create-appointment.mjs",
        "static/platform/admin-patients.mjs",
    )

    def test_no_screen_or_sentence_writes_pinamars_number(self):
        # In code (a sentence or a placeholder); a comment line that tells the
        # history is fine.
        examples = re.compile(r"2254 ?(?:55|44)[- ]?\d")
        for rel in self.SOURCES:
            code = [line for line in read(rel).splitlines()
                    if not line.lstrip().startswith(("#", "//", "*", "/*"))]
            self.assertEqual([line for line in code if examples.search(line)], [], rel)
        for rel in ("app/modules/turnos/service.mjs", "static/platform/admin-create-appointment.mjs",
                    "static/platform/admin-patients.mjs"):
            self.assertIn("SANA_PHONE_HINT", read(rel), rel)

    def test_catalogs_take_the_example_as_a_variable_and_have_a_sentence_without(self):
        for lang in ("es", "en"):
            account = json.loads(read(f"locales/{lang}/account.form.json"))
            queue = json.loads(read(f"locales/{lang}/admin.queue.json"))
            for catalog, key in ((account, "account.form.error.phone_invalid"),
                                 (queue, "admin.queue.patient_form.phone_invalid")):
                self.assertIn("{example}", catalog[key], (lang, key))
                self.assertNotIn("2254", catalog[key], (lang, key))
                bare = catalog[key + "_no_example"]
                self.assertIsNone(re.search(r"\d|\{", bare), (lang, key, bare))

    def test_pinamar_keeps_2254(self):
        # The pack chain the tests run with is Pinamar's or the demo's; when it
        # is Pinamar's the hint is its own area code.
        value = site_identity.phone_hint()
        if "pinamar" in str(site_identity.get("hospital", "")).lower():
            self.assertTrue(value.startswith("2254 "), value)
        self.assertNotIn("{", i18n.t_or("account.form.error.phone_invalid", "x {example}", "es", example=value))


class HintIsCheapPerRender(unittest.TestCase):
    """Review of round 55, R4: every panel render (the login too) and every
    booking page asks for the hint, and the main center behind it merges the
    whole centers catalog with the panel overlay. The help line answers first
    without touching the catalog; the center fallback is kept a few seconds,
    per main center and data pack, like the overlay rows themselves."""

    def setUp(self):
        site_identity._PHONE_HINT_CACHE.clear()
        self.addCleanup(site_identity._PHONE_HINT_CACHE.clear)
        self.now = [1000.0]
        clock = mock.patch.object(site_identity, "_hint_clock", side_effect=lambda: self.now[0])
        clock.start()
        self.addCleanup(clock.stop)

    def sitio(self, values):
        real = site_identity.get
        return mock.patch.object(site_identity, "get", side_effect=lambda k, d=None: values.get(k, "") if k in values else real(k, d))

    def test_a_help_line_never_merges_the_centers_catalog(self):
        place = mock.Mock(side_effect=AssertionError("the center is not needed"))
        with self.sitio({"help_whatsapp": "2254 60-2222"}), mock.patch.object(site_identity, "main_center_place", place):
            self.assertEqual(site_identity.phone_hint(), PINAMAR)
            self.assertEqual(site_identity.phone_hint_json(), json.dumps(PINAMAR))
        place.assert_not_called()

    def test_the_center_fallback_is_kept_a_few_seconds_per_main_center(self):
        place = mock.Mock(return_value={"telefono": "+54 11 4000-0001"})
        values = {"help_whatsapp": "", "main_center": "hospital"}
        with self.sitio(values), mock.patch.object(site_identity, "main_center_place", place):
            for _ in range(5):
                self.assertEqual(site_identity.phone_hint(), "11 55000000")
            self.assertEqual(place.call_count, 1, "five renders, one catalog merge")
            # Another main center is another answer at once.
            values["main_center"] = "caps-1"
            place.return_value = {"telefono": "+54 2255 40-0001"}
            self.assertEqual(site_identity.phone_hint(), "2255 550000")
            self.assertEqual(place.call_count, 2)
            # A center's number edited in the panel shows within seconds.
            place.return_value = {"telefono": "+54 2267 40-0001"}
            self.now[0] += site_identity._PHONE_HINT_TTL + 0.1
            self.assertEqual(site_identity.phone_hint(), "2267 550000")
            self.assertEqual(place.call_count, 3)


if __name__ == "__main__":
    unittest.main()
