"""Usability round 56, J4 (server half): an autosave error of «Mis datos» names its field.

In c3 the phone failed to save on leaving the WhatsApp field and the sentence
appeared only beside «Guardar cambios», a screen and a half below. The editor
now writes the error under the field itself (static/platform/account-form.mjs,
tests/usability-round56-account.test.mjs); for that, every refusal of
POST /api/account/update that is about one field says which one in `campo`:
`dni`, `sexo`, `nacimiento`, `contacto`, `email`. A refusal that is about no
field (the coverage changed on another screen) carries none.
"""
import unittest
from unittest import mock

from app.core import site_identity
from app.cuentas import accounts
from app.cuentas import portal_identity

USER = {"dni": "30111222", "contacto": "+542254550000", "email": None, "cobertura": None}


def update(body):
    with mock.patch.object(site_identity, "phone_hint", return_value="2254 550000"), \
            mock.patch.object(portal_identity, "enabled", return_value=False):
        return accounts._update_core(dict(USER), body)


class FieldOfTheError(unittest.TestCase):
    def check(self, body, campo):
        res = update(body)
        self.assertEqual(res.status, 400 if campo != "dni_taken" else 409, res.json_body)
        self.assertTrue(res.json_body.get("error"), res.json_body)
        self.assertEqual(res.json_body.get("campo"), "dni" if campo == "dni_taken" else campo, res.json_body)

    def test_phone(self):
        self.check({"contacto": "2254"}, "contacto")

    def test_neither_phone_nor_email(self):
        self.check({"contacto": "", "email": ""}, "contacto")

    def test_email(self):
        self.check({"contacto": "+542254550000", "email": "ana@"}, "email")

    def test_birth_date(self):
        self.check({"contacto": "+542254550000", "nacimiento": "31/02"}, "nacimiento")

    def test_sex(self):
        self.check({"contacto": "+542254550000", "sexo": "Q"}, "sexo")

    def test_dni_length(self):
        self.check({"contacto": "+542254550000", "dni": "123"}, "dni")

    def test_dni_taken(self):
        with mock.patch.object(accounts.store, "change_dni", return_value=False):
            self.check({"contacto": "+542254550000", "dni": "30111333"}, "dni_taken")


class AccountShellPublishesThePhoneShape(unittest.TestCase):
    """J9: «Mis datos» shows the saved phone grouped by platform/format.mjs,
    which needs the pack's phone shape (window.SANA_COUNTRY_PHONE) on the page
    before it loads; without it the form quietly keeps the bare digits. The
    rendered page itself is pinned by tests/snapshots.json (section pages)."""

    def test_account_template_emits_the_phone_shape_before_the_form(self):
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "templates", "account.html"), encoding="utf8") as f:
            html = f.read()
        tag = "window.SANA_COUNTRY_PHONE={{ country_phone_json() }};"
        self.assertIn(tag, html)
        self.assertLess(html.index(tag), html.index("platform/account.mjs"))


if __name__ == "__main__":
    unittest.main()
