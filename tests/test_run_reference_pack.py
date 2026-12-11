"""`scripts/run_reference_pack.py` — the gate for the tests on the private reference pack.

The managed executor scrubs the environment, so the tests that read the reference
deployment's real data skipped in every gate (TASK-83, 2026-11-16). The runner finds the
private pack beside the checkout and runs those files with it; a machine without it gets
one line and exit 0. Proven here with a synthetic pack directory and a stand-in for the
per-file runner: nothing of the private data is read.
"""
import contextlib
import io
import os
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import _env  # noqa: E402
import run_reference_pack as runner  # noqa: E402


def _run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = runner.main(argv)
    return code, out.getvalue()


class TestReferenceFiles(unittest.TestCase):
    def test_finds_the_files_that_select_the_reference_pack(self):
        files = runner.reference_files()
        for name in ("test_remedies.py", "test_servicio_info.py", "test_medico_page.py"):
            self.assertIn(name, files)
        self.assertNotIn("test_run_reference_pack.py", files)
        self.assertNotIn("_packtest.py", files)
        self.assertEqual(files, sorted(files))


class TestPrivatePackRoot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.packs = Path(self.tmp.name) / runner.PRIVATE_REPO_NAME / "packs"

    def _candidates(self, *paths):
        return mock.patch.object(runner, "candidates", return_value=list(paths))

    def test_a_directory_without_the_manifest_is_not_the_pack(self):
        (self.packs / runner.REFERENCE_PACK).mkdir(parents=True)
        with self._candidates(self.packs):
            self.assertIsNone(runner.private_packs_root())

    def test_the_manifest_makes_it_the_pack(self):
        (self.packs / runner.REFERENCE_PACK).mkdir(parents=True)
        (self.packs / runner.REFERENCE_PACK / "pack.json").write_text("{}", encoding="utf-8")
        with self._candidates(Path(self.tmp.name) / "missing", self.packs):
            self.assertEqual(runner.private_packs_root(), self.packs)

    def test_a_symlinked_packs_directory_is_refused(self):
        (self.packs / runner.REFERENCE_PACK).mkdir(parents=True)
        (self.packs / runner.REFERENCE_PACK / "pack.json").write_text("{}", encoding="utf-8")
        link = Path(self.tmp.name) / "linked"
        os.symlink(self.packs, link)
        with self._candidates(link):
            self.assertIsNone(runner.private_packs_root())

    def test_a_symlinked_root_beside_the_checkout_is_refused_too(self):
        # candidates() must hand the link itself on, not what it points to
        target = Path(self.tmp.name) / "elsewhere"
        (target / runner.REFERENCE_PACK).mkdir(parents=True)
        (target / runner.REFERENCE_PACK / "pack.json").write_text("{}", encoding="utf-8")
        self.packs.parent.mkdir(parents=True)
        os.symlink(target, self.packs)
        checkout = Path(self.tmp.name) / "turnos"
        checkout.mkdir()
        with mock.patch.object(runner, "REPO", checkout), \
                mock.patch.object(runner, "_main_checkout", return_value=None):
            self.assertEqual(runner.candidates(), [self.packs])
            self.assertIsNone(runner.private_packs_root())

    def test_candidates_sit_beside_the_checkout(self):
        for path in runner.candidates():
            self.assertEqual(path.name, "packs")
            self.assertEqual(path.parent.name, runner.PRIVATE_REPO_NAME)


class TestMain(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_PRIVATE_PACKS_DIR=None)

    def test_without_the_pack_one_line_and_exit_zero(self):
        with mock.patch.object(runner, "private_packs_root", return_value=None):
            code, out = _run([])
        self.assertEqual(code, 0)
        n = len(runner.reference_files())
        self.assertEqual(out.strip(), f"reference pack: not on this machine, {n} files skipped")
        self.assertNotIn("TURNOS_PRIVATE_PACKS_DIR", os.environ)

    def test_one_selected_file_without_the_pack(self):
        with mock.patch.object(runner, "private_packs_root", return_value=None):
            code, out = _run(["test_remedies.py"])
        self.assertEqual((code, out.strip()), (0, "reference pack: not on this machine, 1 files skipped"))

    def test_a_file_that_does_not_use_the_pack_is_refused(self):
        for argv in (["test_run_reference_pack.py"], ["../.env"], ["test_remedies.py", "test_medico_page.py"]):
            with self.subTest(argv=argv):
                self.assertEqual(_run(argv)[0], 2)

    def test_with_the_pack_every_file_runs_and_a_red_one_makes_the_run_red(self):
        seen = []

        def run_file(name):
            seen.append((name, os.environ.get("TURNOS_PRIVATE_PACKS_DIR")))
            return 1 if name == "test_remedies.py" else 0

        root = Path(tempfile.gettempdir()) / "reference-packs-stand-in"
        with mock.patch.object(runner, "private_packs_root", return_value=root), \
                mock.patch.object(runner, "_run_file", side_effect=run_file):
            code, out = _run([])
        files = runner.reference_files()
        self.assertEqual(code, 1)
        self.assertEqual([name for name, _ in seen], files)
        self.assertEqual({value for _, value in seen}, {str(root)})
        self.assertIn(f"reference pack: RED, 1 of {len(files)} files failed (test_remedies.py)", out)

    def test_a_stopped_file_stops_the_whole_run(self):
        seen = []

        def run_file(name):
            seen.append(name)
            return -signal.SIGTERM

        root = Path(tempfile.gettempdir()) / "reference-packs-stand-in"
        with mock.patch.object(runner, "private_packs_root", return_value=root), \
                mock.patch.object(runner, "_run_file", side_effect=run_file):
            code, out = _run([])
        self.assertEqual(code, 1)
        self.assertEqual(len(seen), 1)
        self.assertIn(f"reference pack: interrupted in {seen[0]}", out)

    def test_with_the_pack_all_green_says_how_many_passed(self):
        root = Path(tempfile.gettempdir()) / "reference-packs-stand-in"
        with mock.patch.object(runner, "private_packs_root", return_value=root), \
                mock.patch.object(runner, "_run_file", return_value=0) as run_file:
            code, out = _run(["test_remedies.py"])
        run_file.assert_called_once_with("test_remedies.py")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"reference pack: 1 files passed \(\d+s\)")


if __name__ == "__main__":
    unittest.main()
