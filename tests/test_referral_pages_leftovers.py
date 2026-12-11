"""The page images made from a PDF referral never stay on disk (Ley 25.326).

Before: `_pdf_to_png` / `_pdf_pages` wrote `<order>.pdf.page1.png` and
`<order>.pdf.hoja-N.jpg` NEXT TO the stored order in `data/ordenes/` and nothing
deleted them: neither the retention sweep nor the erasure knew them (both remove
the one path the request row points at), and the backup carried them to B2.
Now the pages go to a throwaway directory that the caller removes in a `finally`,
and the directory of the order holds the order and nothing else.

`pdftoppm` is a stub that writes the files the real one would: the test pins
WHERE the pages go, not how poppler renders them (`test_referral_pages.py` runs
the real converter)."""

import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")

from app.ai import ai_referral, lab_upload  # noqa: E402
from app.core import scan_mask, subject_erase  # noqa: E402

_STUB = """#!/bin/sh
for a; do :; done
case "$*" in
  *-singlefile*) printf 'PNG' > "$a.png" ;;
  *) printf 'JPG' > "$a-1.jpg"; printf 'JPG' > "$a-2.jpg" ;;
esac
"""

_ANSWER = {"choices": [{"message": {"content":
    '{"es_orden_medica": true, "tipo_documento": "orden", "legible": true, '
    '"estudios_solicitados": ["Glucemia"], "texto": "Glucosa 90", "fecha": "2026-11-01"}'}}]}


class _Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="orden-leftovers-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.ordenes = os.path.join(self.root, "ordenes")
        self.tmp = os.path.join(self.root, "tmp")
        self.bin = os.path.join(self.root, "bin")
        for d in (self.ordenes, self.tmp, self.bin):
            os.makedirs(d)
        stub = os.path.join(self.bin, "pdftoppm")
        with open(stub, "w") as f:
            f.write(_STUB)
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
        self.pdf = os.path.join(self.ordenes, "123.pdf")
        with open(self.pdf, "wb") as f:
            f.write(b"%PDF-1.4 orden de prueba")
        stack = [
            _env.patched_env({"TURNOS_FAKE_AI": "", "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")}),
            mock.patch.object(ai_referral, "_any_api_key", return_value=True),
            mock.patch.object(ai_referral, "reading_enabled", return_value=True),
            mock.patch.object(scan_mask, "enabled", return_value=False),
            mock.patch.object(ai_referral, "_call_openrouter", return_value=_ANSWER),
            mock.patch.object(tempfile, "tempdir", self.tmp),
        ]
        for cm in stack:
            cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)

    def listing(self, d=None):
        return sorted(os.listdir(d or self.ordenes))


class TestNothingLeftBesideTheOrder(_Base):
    def test_read_studies_leaves_only_the_order(self):
        res = ai_referral.read_studies(self.pdf, "application/pdf", {})
        self.assertEqual(res["estudios_solicitados"], ["Glucemia"])
        self.assertEqual(self.listing(), ["123.pdf"])
        self.assertEqual(self.listing(self.tmp), [])

    def test_the_three_reading_pass_leaves_only_the_order(self):
        res = ai_referral.analyze_referral_3pass(self.pdf, "application/pdf", {})
        self.assertIsInstance(res, dict)
        self.assertEqual(self.listing(), ["123.pdf"])
        self.assertEqual(self.listing(self.tmp), [])

    def test_a_pdf_without_pdftoppm_png_fallback_leaves_nothing(self):
        """Two pages are asked and the converter fails: the one-page fallback must not leave its PNG either."""
        with mock.patch("subprocess.run", side_effect=OSError("sin poppler")):
            ai_referral.read_studies(self.pdf, "application/pdf", {})
            ai_referral.analyze_referral_3pass(self.pdf, "application/pdf", {})
        self.assertEqual(self.listing(), ["123.pdf"])
        self.assertEqual(self.listing(self.tmp), [])

    def test_the_patients_lab_pdf_leaves_nothing_in_the_temp_dir(self):
        lectura = lab_upload.leer_resultado(b"%PDF-1.4 resultado", "application/pdf", "analisis.pdf")
        self.assertFalse(lectura["sin_lectura"])
        self.assertEqual(self.listing(self.tmp), [])

    def test_the_pages_are_gone_even_if_the_reading_raises(self):
        with mock.patch.object(ai_referral, "_image_for_model", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                ai_referral.read_studies(self.pdf, "application/pdf", {})
        self.assertEqual(self.listing(), ["123.pdf"])
        self.assertEqual(self.listing(self.tmp), [])


class TestErasureTakesEverythingOfTheRequest(_Base):
    def test_erasing_the_request_after_reading_leaves_the_directory_empty(self):
        ai_referral.read_studies(self.pdf, "application/pdf", {})
        ai_referral.analyze_referral_3pass(self.pdf, "application/pdf", {})
        files = subject_erase.remove_files("30111222", [self.pdf])
        self.assertEqual(files["removed"], 1)
        self.assertEqual(files["failed"], [])
        self.assertEqual(self.listing(), [])


if __name__ == "__main__":
    unittest.main()
