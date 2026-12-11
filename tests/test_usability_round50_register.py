"""Usability round 50, J5/J6 — one way of addressing the patient per language.

The generated French catalog said «tu» on one line of a card and «vous» on
the next; German, Russian and Ukrainian had the same split. The register of
each language is ONE choice (`i18n.address_form`), the majority its catalog
already used, read by the catalog generator's prompt and by the chat's
language rule. «Il ne reste plus qu'à confirmer ton rendez-vous» told the
patient to confirm; the Spanish says the centre still has to.

No network, no database: the catalogs are read from disk."""

import importlib.util
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_language  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "translate_locales_r50", os.path.join(ROOT, "scripts", "translate_locales.py"))
translate_locales = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(translate_locales)

# The reader's pronouns of the register each catalog does NOT use: one hit
# is a string that speaks to the patient the other way. «rendez-vous» is a
# noun, not an address.
_IGNORE = re.compile(r"(?i:rendez-vous)|\{\{[^}]+\}\}|\{[a-zA-Z0-9_]+\}|<[^>]+>")
_OTHER = {
    "fr": re.compile(r"\b(vous|votre|vos)\b", re.I),
    "de": re.compile(r"\b(Ihnen|Ihr|Ihre|Ihren|Ihrem|Ihrer|Ihres)\b"),
    "ru": re.compile("(?<![\u0430-\u044f\u0451])(\u0432\u044b|\u0432\u0430\u0441|\u0432\u0430\u043c|"
                     "\u0432\u0430\u0448[\u0430-\u044f\u0451]*)(?![\u0430-\u044f\u0451])", re.I),
    "uk": re.compile("(?<![\u0430-\u044f\u0456\u0457\u0454\u0491'])(\u0432\u0438|\u0432\u0430\u0441|\u0432\u0430\u043c|"
                     "\u0432\u0430\u0448[\u0430-\u044f\u0456\u0457\u0454\u0491]*)(?![\u0430-\u044f\u0456\u0457\u0454\u0491])", re.I),
}


def _catalog(lang):
    d = os.path.join(ROOT, "locales", lang)
    out = {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json") and not fn.startswith("_"):
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                out.update({k: v for k, v in json.load(fh).items() if k != "_comment" and isinstance(v, str)})
    return out


class TestOneRegisterPerLanguage(unittest.TestCase):
    def test_every_generated_language_names_its_register(self):
        for lang in ("pt", "fr", "it", "de", "ru", "uk"):
            with self.subTest(lang=lang):
                self.assertTrue(i18n.address_form(lang))
        self.assertIn("tu", i18n.address_form("fr"))
        self.assertIn("du", i18n.address_form("de"))
        self.assertEqual(i18n.address_form("xx"), "")

    def test_the_generator_prompt_states_it(self):
        for lang in ("fr", "de", "ru"):
            with self.subTest(lang=lang):
                self.assertIn(i18n.address_form(lang), translate_locales._system_prompt(lang, 3))

    def test_the_chat_language_rule_states_it(self):
        self.assertIn(i18n.address_form("fr"), chat_language.rule("Bonjour, j'ai besoin d'un rendez-vous", codigo="fr"))
        self.assertIn(i18n.address_form("de"), chat_language.rule("Hallo", pedido="de"))
        self.assertNotIn(i18n.address_form("fr"), chat_language.rule("Hola, necesito un turno", codigo="es"))

    def test_no_catalog_speaks_to_the_patient_the_other_way(self):
        for lang, other in _OTHER.items():
            with self.subTest(lang=lang):
                bad = [k for k, v in _catalog(lang).items() if other.search(_IGNORE.sub(" ", v))]
                self.assertEqual(bad, [], f"{lang}: {len(bad)} strings in the other register")


class TestTheCentreConfirms(unittest.TestCase):
    def test_the_note_says_who_confirms(self):
        self.assertIn("service.success.pending_title_turno", translate_locales.NOTES)

    def test_french_does_not_hand_the_confirmation_to_the_patient(self):
        fr = _catalog("fr")["service.success.pending_title_turno"]
        self.assertNotIn("Il ne reste plus", fr)
        self.assertIn("centre", fr.lower())


if __name__ == "__main__":
    unittest.main()
