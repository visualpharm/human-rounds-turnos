"""test_subprocess_slots.py — pdftoppm and ffmpeg run at most one process per CPU.

A referral PDF is rendered by `pdftoppm` and a dictation is cut by `ffmpeg`, both from request threads
(up to 40 at once, `TURNOS_THREADPOOL_SIZE`): a burst of uploads started that many processes on a few
cores and starved the rest of the site. Each now takes a slot of a process-wide `BoundedSemaphore`, sized
like tesseract's (one per CPU, `scan_mask._OCR_SLOTS`) and overridable by `TURNOS_PDF_SLOTS` /
`TURNOS_AV_SLOTS`; a call over the limit waits for a slot, it is not refused. None of this needs a database.
"""

import os
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.ai import ai_referral  # noqa: E402
from app.core import concurrency  # noqa: E402
from app.modules.chat import voice  # noqa: E402

_SLOTS = 2
_CALLERS = 8


class _Probe:
    """A stand-in for `subprocess.run` that records how many calls overlap."""

    def __init__(self):
        self.lock = threading.Lock()
        self.now = 0
        self.peak = 0
        self.full = threading.Event()

    def __call__(self, command, *args, **kwargs):
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
            if self.now > _SLOTS:
                self.full.set()
        # Hold the call until one caller too many gets in (an event wait, not a blind pause): an uncapped
        # burst trips it at once and shows in `peak`; a capped one just times out the short wait.
        self.full.wait(timeout=0.2)
        with self.lock:
            self.now -= 1
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")


def _burst(call):
    threads = [threading.Thread(target=call) for _ in range(_CALLERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


class TestSlotsSize(unittest.TestCase):
    def test_default_is_one_per_cpu(self):
        with _env.patched_env(TURNOS_X_SLOTS=None), patch.object(os, "cpu_count", return_value=6):
            self.assertEqual(concurrency.subprocess_slots("TURNOS_X_SLOTS")._initial_value, 6)

    def test_unknown_cpu_count_is_one(self):
        with _env.patched_env(TURNOS_X_SLOTS=None), patch.object(os, "cpu_count", return_value=None):
            self.assertEqual(concurrency.subprocess_slots("TURNOS_X_SLOTS")._initial_value, 1)

    def test_the_variable_overrides_it(self):
        for raw, expected in (("3", 3), (" 12 ", 12)):
            with self.subTest(raw=raw), _env.patched_env(TURNOS_X_SLOTS=raw):
                self.assertEqual(concurrency.subprocess_slots("TURNOS_X_SLOTS")._initial_value, expected)

    def test_an_unusable_value_is_the_default_never_zero(self):
        with patch.object(os, "cpu_count", return_value=4):
            for raw in ("", "abc", "0", "-2", "1.5"):
                with self.subTest(raw=raw), _env.patched_env(TURNOS_X_SLOTS=raw):
                    self.assertEqual(concurrency.subprocess_slots("TURNOS_X_SLOTS")._initial_value, 4)


class TestPdftoppmIsCapped(unittest.TestCase):
    def _convert(self, probe):
        with patch.object(ai_referral, "_PDF_SLOTS", threading.BoundedSemaphore(_SLOTS), create=True), \
                patch("shutil.which", return_value="/usr/bin/pdftoppm"), \
                patch("subprocess.run", probe), \
                patch("os.path.exists", return_value=False):
            _burst(lambda: ai_referral._pdf_pages("/tmp/does-not-matter.pdf", "/tmp"))

    def test_a_burst_of_pdfs_never_runs_more_than_the_slots(self):
        probe = _Probe()
        self._convert(probe)
        self.assertGreater(probe.peak, 0)
        self.assertLessEqual(probe.peak, _SLOTS)


class TestFfmpegIsCapped(unittest.TestCase):
    def test_a_burst_of_audio_calls_never_runs_more_than_the_slots(self):
        probe = _Probe()
        with patch.object(voice, "_AV_SLOTS", threading.BoundedSemaphore(_SLOTS), create=True), \
                patch("subprocess.run", probe):
            _burst(lambda: voice._run_av("ffmpeg", ["-version"]))
        self.assertGreater(probe.peak, 0)
        self.assertLessEqual(probe.peak, _SLOTS)

    def test_a_failing_process_gives_its_slot_back(self):
        slots = threading.BoundedSemaphore(1)
        with patch.object(voice, "_AV_SLOTS", slots, create=True), \
                patch("subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 1)):
            with self.assertRaises(subprocess.TimeoutExpired):
                voice._run_av("ffmpeg", ["-version"])
        self.assertTrue(slots.acquire(blocking=False))


if __name__ == "__main__":
    unittest.main()
