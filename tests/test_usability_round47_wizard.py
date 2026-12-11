"""Usability round 47, J7 (demo, c5): a new visitor arriving at the booking
with a time already chosen read «Autorizá» as the page title — a word that
says nothing about what to do there. Rule: the account step is titled by its
action, «Creá tu cuenta o ingresá», on the first paint (server) and on the
client (`service.mjs` STEP_TITLE), from the one catalog key."""

import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.patient_web import site_page_service  # noqa: E402

TITLE = "Creá tu cuenta o ingresá"


def _catalog(lang):
    with open(os.path.join(ROOT, "locales", lang, "page.json"), encoding="utf-8") as fh:
        return json.load(fh)


class AccountStepTitleTest(unittest.TestCase):
    def test_first_paint_without_a_session_says_the_action(self):
        i18n.bind("es")
        self.assertEqual(site_page_service._h1_wizard("solicitud", "slot=2026-12-09T09:30"), TITLE)

    def test_the_catalogs_say_the_action(self):
        self.assertEqual(_catalog("es")["page.wizard.authorize"], TITLE)
        self.assertNotIn("uthoriz", _catalog("en")["page.wizard.authorize"])

    def test_the_client_falls_back_to_the_same_words(self):
        with open(os.path.join(ROOT, "app", "modules", "turnos", "service.mjs"), encoding="utf-8") as fh:
            src = fh.read()
        pat = r'cuenta: T\("page\.wizard\.authorize", null, "' + re.escape(TITLE) + r'"\)'
        self.assertTrue(re.search(pat, src), "service.mjs STEP_TITLE.cuenta falls back to " + TITLE)
        self.assertFalse('"Autorizá"' in src, "no «Autorizá» fallback left in service.mjs")


if __name__ == "__main__":
    unittest.main()
