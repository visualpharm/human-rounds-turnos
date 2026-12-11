"""test_legal_translation_warm.py — the translated legal pages never call a model inside a request.

`/terms.html?lang=en` used to translate the whole document on demand: up to 60 s of AI call per
visitor, repeated on every request while the provider was down (a failure was never cached). The
page now reads the translation cache only, like every other pack string (`translate.cached_text`),
and the cache is filled ahead of time by the translation warm-up (`ops/translate_warmup.py`, a thread
or the queue worker's periodic task): until the warm-up has translated a document, or after an edit
made it stale, the visitor reads the Spanish original — the same fallback as a missing pack string.
None of this needs a database.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import translate  # noqa: E402
from app.ops import translate_warmup  # noqa: E402
from app.patient_web import legal  # noqa: E402

_CUERPO = "Hola {{sitio.brand}}."


def _row(text, content, override=False):
    return {"source_hash": translate._hash(text), "content": content, "override": override}


class TestPageReadsTheCacheOnly(unittest.TestCase):
    def setUp(self):
        translate.invalidate_rows()
        self.addCleanup(translate.invalidate_rows)

    def test_a_cold_cache_serves_the_original_without_calling_a_model(self):
        with patch.object(translate, "_rows", return_value={}), \
                patch.object(translate, "_machine_translate", return_value="[en] x") as model:
            self.assertEqual(legal._traducido("terminos", _CUERPO, "en"), _CUERPO)
        model.assert_not_called()

    def test_an_unreadable_cache_serves_the_original_without_calling_a_model(self):
        with patch.object(translate, "_rows", return_value=None), \
                patch.object(translate, "_machine_translate", return_value="[en] x") as model:
            self.assertEqual(legal._traducido("privacidad", _CUERPO, "en"), _CUERPO)
        model.assert_not_called()

    def test_a_warm_cache_serves_the_translation(self):
        rows = {"legal.terminos": _row(_CUERPO, "Hello {{sitio.brand}}.")}
        with patch.object(translate, "_rows", return_value=rows), \
                patch.object(translate, "_machine_translate", return_value="[en] x") as model:
            self.assertEqual(legal._traducido("terminos", _CUERPO, "en"), "Hello {{sitio.brand}}.")
        model.assert_not_called()

    def test_a_translation_of_an_older_text_is_not_served(self):
        rows = {"legal.terminos": _row("Texto anterior {{sitio.brand}}.", "Old text {{sitio.brand}}.")}
        with patch.object(translate, "_rows", return_value=rows):
            self.assertEqual(legal._traducido("terminos", _CUERPO, "en"), _CUERPO)

    def test_a_translation_that_loses_the_institution_name_is_still_discarded(self):
        rows = {"legal.terminos": _row(_CUERPO, "Hello the hospital.")}
        with patch.object(translate, "_rows", return_value=rows):
            self.assertEqual(legal._traducido("terminos", _CUERPO, "en"), _CUERPO)

    def test_the_pack_language_is_never_looked_up(self):
        with patch.object(translate, "_rows") as rows:
            self.assertEqual(legal._traducido("terminos", _CUERPO, "es"), _CUERPO)
        rows.assert_not_called()


class TestWhatTheWarmupTranslatesIsWhatThePageReads(unittest.TestCase):
    def test_the_warm_entries_are_the_exact_key_and_text_the_page_looks_up(self):
        asked = []

        def spy(source_key, text, lang, pack_lang=None):
            asked.append((source_key, text))
            return text

        with patch.object(translate, "cached_text", spy):
            for doc in legal.DOCS:
                legal.body_html(doc, "en")
        self.assertEqual(sorted(asked), sorted(legal.warm_entries()))
        self.assertEqual(sorted(key for key, _text in asked), ["legal.privacidad", "legal.terminos"])


class TestWarmup(unittest.TestCase):
    def setUp(self):
        self.entries = [("legal.terminos", "Uno"), ("legal.privacidad", "Dos")]

    def _warm(self, **kwargs):
        with patch.object(legal, "warm_entries", return_value=self.entries):
            return translate_warmup._warm_legal("en", **kwargs)

    def test_it_translates_each_stale_document_through_the_cache(self):
        with patch.object(translate, "needs_translation", return_value=True), \
                patch.object(translate, "translate", return_value="x") as model:
            self.assertEqual(self._warm(), (2, 2))
        self.assertEqual([call.args for call in model.call_args_list],
                         [("legal.terminos", "Uno", "en"), ("legal.privacidad", "Dos", "en")])

    def test_a_fresh_translation_is_not_asked_again(self):
        with patch.object(translate, "needs_translation", return_value=False), \
                patch.object(translate, "translate") as model:
            self.assertEqual(self._warm(), (2, 0))
        model.assert_not_called()

    def test_a_provider_failure_is_skipped_and_never_raises(self):
        with patch.object(translate, "needs_translation", return_value=True), \
                patch.object(translate, "translate", side_effect=translate.TranslationUnavailable("down")) as model:
            self.assertEqual(self._warm(), (2, 0))
        # one try per document per pass: the pass ends, nothing retries in a loop
        self.assertEqual(model.call_count, 2)

    def test_a_requested_stop_ends_the_pass_before_the_next_document(self):
        asked = []

        def stop():
            asked.append(1)
            return len(asked) > 1

        with patch.object(translate, "needs_translation", return_value=True), \
                patch.object(translate, "translate", return_value="x") as model:
            self.assertEqual(self._warm(stop=stop), (2, 1))
        self.assertEqual(model.call_count, 1)


if __name__ == "__main__":
    unittest.main()
