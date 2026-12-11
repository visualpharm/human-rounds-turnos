"""test_translate_pack_static.py — a pack's own `l10n.<lang>.json` is a
translation layer under the database cache: a cold cache still reads in the
pack's English, a stale pack row is a miss, and the database wins."""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import config  # noqa: E402
config.ENV_PATH = ""

from app.core import data_packs  # noqa: E402
from app.core import db_catalog  # noqa: E402
from app.core import translate  # noqa: E402

KEY = "servicios.demo.nombre"
TEXT = "Papanicolaou (PAP)"


class PackStaticLayerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "l10n.en.json")
        self._write({KEY: [translate._hash(TEXT), "Pap smear"]})
        translate._static_memo.clear()
        translate._rows_memo.clear()
        self.addCleanup(translate._rows_memo.clear)
        self.addCleanup(translate._static_memo.clear)
        p = patch.object(data_packs, "resolve_path", lambda name: self.path)
        p.start()
        self.addCleanup(p.stop)
        q = patch.object(translate, "pack_language", lambda: "es")
        q.start()
        self.addCleanup(q.stop)

    def _write(self, raw):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(raw, f)

    def test_cold_cache_reads_the_pack_translation(self):
        with patch.object(db_catalog, "translations_all", return_value={}):
            self.assertEqual(translate.cached_text(KEY, TEXT, "en"), "Pap smear")

    def test_database_down_still_reads_the_pack_translation(self):
        with patch.object(db_catalog, "translations_all", side_effect=OSError("down")):
            self.assertEqual(translate.cached_text(KEY, TEXT, "en"), "Pap smear")

    def test_stale_pack_row_is_a_miss(self):
        with patch.object(db_catalog, "translations_all", return_value={}):
            self.assertEqual(translate.cached_text(KEY, TEXT + " nuevo", "en"), TEXT + " nuevo")

    def test_database_row_wins_over_the_pack(self):
        row = {"source_hash": translate._hash(TEXT), "content": "Cervical smear",
               "override": False, "model": "x"}
        with patch.object(db_catalog, "translations_all", return_value={KEY: row}):
            self.assertEqual(translate.cached_text(KEY, TEXT, "en"), "Cervical smear")

    def test_stale_database_row_falls_back_to_the_current_pack_row(self):
        row = {"source_hash": translate._hash("otro"), "content": "Other",
               "override": False, "model": "x"}
        with patch.object(db_catalog, "translations_all", return_value={KEY: row}):
            self.assertEqual(translate.cached_text(KEY, TEXT, "en"), "Pap smear")

    def test_no_file_means_no_static_layer(self):
        os.remove(self.path)
        translate._static_memo.clear()
        with patch.object(db_catalog, "translations_all", return_value={}):
            self.assertEqual(translate.cached_text(KEY, TEXT, "en"), TEXT)


class LinkLabelsAndScheduleTests(unittest.TestCase):
    def setUp(self):
        from app.core import pack_l10n
        self.pack_l10n = pack_l10n
        self.row = {"id": "zoonosis", "nombre": "Zoonosis", "pagina": {"enlaces_oficiales": [
            {"texto": "Vacunación antirrábica", "href": "https://example.org/v"}]}}

    def test_official_link_labels_are_entries_and_the_href_is_not(self):
        got = dict(self.pack_l10n.entries("enlaces", [self.row]))
        key = "enlaces.zoonosis.pagina.enlaces_oficiales.0.texto"
        self.assertEqual(got[key], "Vacunación antirrábica")
        self.assertFalse([v for v in got.values() if v.startswith("http")])

    def test_localize_swaps_the_label_and_keeps_the_href(self):
        key = "enlaces.zoonosis.pagina.enlaces_oficiales.0.texto"
        self.pack_l10n._memo.clear()
        self.addCleanup(self.pack_l10n._memo.clear)
        with patch.object(translate, "pack_language", lambda: "es"), \
                patch.object(translate, "cached_text",
                             lambda k, text, lang, pack_lang=None: "Rabies vaccine" if k == key else text):
            out = self.pack_l10n.localize("enlaces", [self.row], lang="en")
        link = out[0]["pagina"]["enlaces_oficiales"][0]
        self.assertEqual(link, {"texto": "Rabies vaccine", "href": "https://example.org/v"})
        self.assertEqual(self.row["pagina"]["enlaces_oficiales"][0]["texto"], "Vacunación antirrábica")

    def test_round_the_clock_schedule_reads_in_the_visitors_language(self):
        from app.core import i18n
        from app.patient_web import site_schedule
        lang, token = i18n.bind_lang("en")
        self.addCleanup(i18n.unbind, token)
        self.assertEqual(site_schedule._horario_display("Las 24 horas, todos los días"),
                         "24 hours a day, every day")


if __name__ == "__main__":
    unittest.main()
