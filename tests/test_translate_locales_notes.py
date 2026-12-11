"""A key's note travels with it (2026-11-18): scripts/translate_locales.py
hands the model `NOTES[key]` beside the Spanish and the English, and the note
is part of the key's source hash, so a new or changed note re-translates that
key in every generated language. «Más horarios» has one: the Ukrainian «More
time options» pushed the date inside the time button beside it onto a second
line of a 390px phone.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_translate_locales_notes.py
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import translate_locales as tl  # noqa: E402
from app.core import i18n  # noqa: E402

GENERATED = [c for c in i18n.LANGUAGE_NAMES if c not in ("es", "en")]


def _catalog(lang, name):
    with open(os.path.join(ROOT, "locales", lang, name), encoding="utf-8") as f:
        return json.load(f)


class TestNotes(unittest.TestCase):
    def test_the_note_goes_with_its_key_only(self):
        es = {"listing": {"listing.more_times": "Más horarios", "listing.other": "Otro"}}
        en = {"listing": {"listing.more_times": "More times", "listing.other": "Other"}}
        items = tl._sources("de", es, en)["listing"]
        self.assertEqual(items["listing.more_times"]["note"], tl.NOTES["listing.more_times"])
        self.assertNotIn("note", items["listing.other"])

    def test_a_note_changes_the_source_hash(self):
        bare = {"es": "Más horarios", "en": "More times"}
        noted = dict(bare, note="two short words")
        self.assertNotEqual(tl._source_hash(bare), tl._source_hash(noted))
        self.assertNotEqual(tl._source_hash(noted), tl._source_hash(dict(bare, note="three words")))
        # a key without a note keeps the hash it had before notes existed
        self.assertEqual(tl._source_hash(bare), tl._hash("Más horarios"))

    def test_an_echoed_note_is_never_taken_for_the_translation(self):
        items = {"k": {"es": "Más horarios", "en": "More times", "note": "Two short words."}}
        echoed = {"k": {"es": "Más horarios", "en": "More times", "note": "Two short words.", "uk": "Other hours"}}
        self.assertEqual(tl._validate(items, echoed), ({"k": "Other hours"}, []))
        only_echo = {"k": {"es": "Más horarios", "note": "Two short words."}}
        self.assertEqual(tl._validate(items, only_echo), ({}, ["k"]))

    def test_every_generated_catalog_was_translated_with_the_note(self):
        names = sorted(n for n in os.listdir(os.path.join(ROOT, "locales", "es")) if n.endswith(".json") and not n.startswith("_"))
        for key, note in tl.NOTES.items():
            # the namespace file that holds the key («account.form.json» too)
            ns = next(n[:-5] for n in names if key in _catalog("es", n))
            es = _catalog("es", f"{ns}.json")[key]
            want = tl._source_hash({"es": es, "note": note})
            for lang in GENERATED:
                with self.subTest(lang=lang, key=key):
                    self.assertEqual(_catalog(lang, "_source_hash.json").get(key), want)
                    self.assertTrue(_catalog(lang, f"{ns}.json").get(key))

    def test_a_fixed_translation_is_in_its_catalog_while_the_spanish_holds(self):
        # 2026-11-19: the model kept writing «ab am Fr.», «Complet», «turno»;
        # the hand-written text lives in FIXED, so a re-run keeps it
        names = sorted(n for n in os.listdir(os.path.join(ROOT, "locales", "es")) if n.endswith(".json") and not n.startswith("_"))
        for (lang, key), (es_text, text) in tl.FIXED.items():
            with self.subTest(lang=lang, key=key):
                # a derived «_few»/«_many» key translates the Spanish plural
                src = key
                for form in tl.PLURAL_FORMS.get(lang, ()):
                    if key.endswith("_" + form):
                        src = key[:-len(form) - 1]
                ns = next(n[:-5] for n in names if src in _catalog("es", n))
                self.assertEqual(_catalog("es", f"{ns}.json")[src], es_text)
                self.assertEqual(_catalog(lang, f"{ns}.json")[key], text)
                self.assertEqual(tl._placeholders(text), tl._placeholders(es_text))


if __name__ == "__main__":
    unittest.main()
