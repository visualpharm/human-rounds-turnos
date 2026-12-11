"""test_ai_health_job.py — the AI backlog pass (`ai_health.reprocess_pending`) is the queue worker's job.

A pass analyses up to 25 saved referrals with three provider calls each. Where a queue worker runs
(TURNOS_QUEUE_WORKER=1) that belongs to the worker's periodic task (`ai_health_queue.py`), not to a
thread of the web process; without a worker (salud) the `ai-health` thread keeps doing the whole pass
as before. The web process keeps the probe either way: it owns the in-memory up/down state the patient
pages read. None of this needs a database.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app import worker  # noqa: E402
from app.ai import ai_health, ai_health_queue, ai_referral  # noqa: E402
from app.core import db_booking  # noqa: E402


class _Slept(Exception):
    pass


class TestStartPicksTheTopology(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_AI_FORCE=None, TURNOS_AI_HEALTH_OFF=None, TURNOS_IA_SALUD_OFF=None,
                     TURNOS_QUEUE_WORKER=None)

    def test_without_a_worker_the_thread_runs_the_whole_pass(self):
        with patch.object(ai_health.threading, "Thread") as thread:
            ai_health.start()
        thread.assert_called_once()
        self.assertIs(thread.call_args.kwargs["target"], ai_health._loop)
        self.assertEqual(thread.call_args.kwargs["args"], (True,))

    def test_with_a_worker_the_thread_keeps_only_the_probe(self):
        for modo in ("1", "1 "):
            _env.set_env(self, TURNOS_QUEUE_WORKER=modo)
            with patch.object(ai_health.threading, "Thread") as thread:
                ai_health.start()
            thread.assert_called_once()
            self.assertEqual(thread.call_args.kwargs["args"], (False,))

    def test_the_off_switch_wins_over_both(self):
        for modo in (None, "1"):
            _env.set_env(self, TURNOS_AI_HEALTH_OFF="1", TURNOS_QUEUE_WORKER=modo)
            with patch.object(ai_health.threading, "Thread") as thread:
                ai_health.start()
            thread.assert_not_called()

    def test_the_loop_without_backlog_never_reprocesses(self):
        with patch.object(ai_health, "recover") as recover, \
                patch.object(ai_health, "reprocess_pending") as reprocess, \
                patch.object(ai_health.time, "sleep", side_effect=_Slept):
            with self.assertRaises(_Slept):
                ai_health._loop(False)
        recover.assert_called_once_with()
        reprocess.assert_not_called()

    def test_the_loop_with_backlog_runs_the_whole_tick(self):
        with patch.object(ai_health, "tick") as tick, \
                patch.object(ai_health.time, "sleep", side_effect=_Slept):
            with self.assertRaises(_Slept):
                ai_health._loop(True)
        tick.assert_called_once_with()


class TestTick(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_AI_FORCE=None)
        ai_health.mark_ok()

    def tearDown(self):
        ai_health.mark_ok()

    def test_with_the_ai_up_it_reprocesses_and_hands_over_the_stop(self):
        stop = lambda: False  # noqa: E731
        with patch.object(ai_health, "reprocess_pending", return_value=3) as reprocess:
            self.assertEqual(ai_health.tick(stop=stop), 3)
        reprocess.assert_called_once_with(stop=stop)

    def test_with_the_ai_down_it_probes_first_and_reprocesses_once_back(self):
        ai_health.mark_down("test")
        with patch.object(ai_health, "probe", return_value=True) as probe, \
                patch.object(ai_health, "reprocess_pending", return_value=2) as reprocess:
            self.assertEqual(ai_health.tick(), 2)
        probe.assert_called_once_with()
        reprocess.assert_called_once()

    def test_with_the_ai_still_down_it_does_nothing_else(self):
        ai_health.mark_down("test")
        with patch.object(ai_health, "probe", return_value=False), \
                patch.object(ai_health, "reprocess_pending") as reprocess:
            self.assertEqual(ai_health.tick(), 0)
        reprocess.assert_not_called()


class TestReprocessStops(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_AI_FORCE=None)
        ai_health.mark_ok()
        self.paths = []
        for _ in range(3):
            handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            handle.close()
            self.paths.append(handle.name)
            self.addCleanup(os.unlink, handle.name)
        self.rows = [{"id": n, "orden_path": path, "orden_mime": "image/png", "dni": "1", "nombre": "A",
                      "apellido": "B", "servicio_id": "s"} for n, path in enumerate(self.paths)]

    def _run(self, stop):
        saved = []
        with patch.object(db_booking, "booking_requests_pending_ai", return_value=self.rows), \
                patch.object(ai_referral, "analyze_referral_3pass", return_value={"verdict": "ok"}), \
                patch.object(db_booking, "save_ai", side_effect=lambda sid, _ai: saved.append(sid)):
            done = ai_health.reprocess_pending(stop=stop)
        return done, saved

    def test_without_a_stop_it_takes_every_request(self):
        self.assertEqual(self._run(None), (3, [0, 1, 2]))

    def test_a_requested_stop_ends_the_pass_before_the_next_request(self):
        asked = []

        def stop():
            asked.append(1)
            return len(asked) > 1  # the first request goes through, the stop lands before the second

        self.assertEqual(self._run(stop), (1, [0]))


class TestCadence(unittest.TestCase):
    def test_the_default_is_the_threads_three_minutes(self):
        with _env.patched_env(TURNOS_AI_PROBE_MIN=None, TURNOS_IA_PROBE_MIN=None):
            self.assertEqual(ai_health._interval_min(), 3)

    def test_a_value_the_cron_expresses_exactly_is_kept(self):
        for raw, expected in (("1", 1), ("5", 5), ("30", 30), ("120", 120)):
            with self.subTest(raw=raw), _env.patched_env(TURNOS_AI_PROBE_MIN=raw):
                self.assertEqual(ai_health._interval_min(), expected)

    def test_a_value_it_cannot_is_the_default_never_a_worker_that_refuses_to_start(self):
        for raw in ("7", "45", "90", "abc"):
            with self.subTest(raw=raw), _env.patched_env(TURNOS_AI_PROBE_MIN=raw):
                self.assertEqual(ai_health._interval_min(), 3)


class TestRegistry(unittest.TestCase):
    def test_the_job_is_in_the_registry_with_its_queue_and_task_name(self):
        spec = next(job for job in worker._JOBS if job.id == "ai_health")
        self.assertEqual((spec.queue, spec.task_name), ("ai_health", "ai.health.reprocess_pending"))
        self.assertEqual((spec.queue, spec.task_name), (ai_health_queue._QUEUE, ai_health_queue._TASK_NAME))
        self.assertTrue(spec.outbound and spec.filesystem and spec.exclusive)
        self.assertTrue(spec.rerun.strip())

    def test_the_off_switch_is_the_threads(self):
        spec = next(job for job in worker._JOBS if job.id == "ai_health")
        with _env.patched_env(TURNOS_AI_HEALTH_OFF=None, TURNOS_IA_SALUD_OFF=None):
            self.assertTrue(spec.enabled())
        with _env.patched_env(TURNOS_AI_HEALTH_OFF="1"):
            self.assertFalse(spec.enabled())


if __name__ == "__main__":
    unittest.main()
