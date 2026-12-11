"""scripts/clean_referral_pages.py removes the page images older versions left beside the
stored referrals — and only those (Ley 25.326: they are copies of the patient's document)."""
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")


def _load():
    spec = importlib.util.spec_from_file_location("clean_referral_pages", os.path.join(ROOT, "scripts", "clean_referral_pages.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = _load()


class TestCleanReferralPages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="orden-clean-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "pending"))
        self.pages = ["12.pdf.page1.png", "12.pdf.hoja-1.jpg", "12.pdf.hoja-2.jpg", "pending/tok_A-b.pdf.hoja-1.jpg"]
        self.keep = ["12.pdf", "13.jpg", "pending/tok_A-b.pdf",
                     "14.pdf.page1.png",          # no order beside it: not ours
                     "15.pdf", "15.pdf.hoja-x.jpg", "15.pdf.page2.png", "15.pdf.page1.png.bak", "notas.txt"]
        for rel in self.pages + self.keep:
            with open(os.path.join(self.dir, rel), "wb") as f:
                f.write(b"x" * 10)
        self.out = []

    def left(self):
        return sorted(os.path.relpath(os.path.join(d, n), self.dir) for d, _s, fs in os.walk(self.dir) for n in fs)

    def test_finds_only_pages_beside_an_existing_order(self):
        found = sorted(os.path.relpath(p, self.dir) for p, _s in cli.find_pages(self.dir))
        self.assertEqual(found, sorted(self.pages))

    def test_the_dry_run_removes_nothing(self):
        before = self.left()
        self.assertEqual(cli.run(self.dir, out=self.out.append), (4, 0, 0))
        self.assertEqual(self.left(), before)
        self.assertIn("dry-run", self.out[-1])

    def test_apply_removes_the_pages_and_journals_each_one_first(self):
        with mock.patch("app.core.db_backup.purged_file_record") as rec:
            self.assertEqual(cli.run(self.dir, apply=True, out=self.out.append), (4, 4, 0))
        self.assertEqual(self.left(), sorted(self.keep))
        self.assertEqual(sorted(c.args[0] for c in rec.call_args_list),
                         sorted("ordenes/" + p for p in self.pages))

    def test_no_journal_no_removal(self):
        with mock.patch("app.core.db_backup.purged_file_record", side_effect=RuntimeError("sin base")):
            found, removed, failed = cli.run(self.dir, apply=True, out=self.out.append)
        self.assertEqual((found, removed, failed), (4, 0, 4))
        self.assertEqual(self.left(), sorted(self.keep + self.pages))

    def test_no_journal_flag_removes_without_the_database(self):
        self.assertEqual(cli.run(self.dir, apply=True, journal=False, out=self.out.append), (4, 4, 0))
        self.assertEqual(self.left(), sorted(self.keep))

    def test_a_second_run_finds_nothing(self):
        cli.run(self.dir, apply=True, journal=False, out=self.out.append)
        self.assertEqual(cli.run(self.dir, apply=True, journal=False, out=self.out.append)[0], 0)

    def test_main_exit_codes(self):
        self.assertEqual(cli.main(["--dir", os.path.join(self.dir, "no-existe")]), 1)
        self.assertEqual(cli.main(["--dir", self.dir, "--apply", "--no-journal"]), 0)


if __name__ == "__main__":
    unittest.main()
