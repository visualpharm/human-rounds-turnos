"""The web's own background threads that do heavy work become periodic tasks of the queue worker (owner,
2026-11-30: heavy work never in the web process; spec stage 4, §1E).

- `demo-refresh` (the demo's daily reseed: tens of seconds of inserts, the pack portraits) and
  `analytics-stream` (the daily public-schedule snapshot: every doctor's agenda for 60 days, and the
  pruning): with TURNOS_QUEUE_WORKER set the web starts no thread and the worker registers the task, on
  the thread's own cadence, with a first run at its start (the thread's first pass at boot).
- Without the worker everything is as before: the threads.

Run:  python3 -m unittest discover -s tests -p test_web_threads_to_worker.py
"""
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.modules.turnos import analytics_export  # noqa: E402
from app.ops import demo_refresh  # noqa: E402

_FLAGS = ("TURNOS_QUEUE_WORKER", "TURNOS_WORKER_GROUPS", "TURNOS_DEMO_MODE", "TURNOS_DEMO_REFRESH_OFF",
          "TURNOS_ANALYTICS")


def _app():
    import procrastinate
    import procrastinate.testing
    return procrastinate.App(connector=procrastinate.testing.InMemoryConnector())


class WebStartsNoThreadTest(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, {k: None for k in _FLAGS})
        demo_refresh._started = False
        self.addCleanup(setattr, demo_refresh, "_started", False)

    def test_with_the_worker_the_demo_refresh_is_its_task(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="1", TURNOS_DEMO_MODE="1")
        with patch.object(demo_refresh.threading, "Thread") as thread:
            self.assertFalse(demo_refresh.start())
        thread.assert_not_called()

    def test_with_the_worker_the_analytics_stream_is_its_task(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="1", TURNOS_ANALYTICS="1")
        with patch.object(analytics_export.threading, "Thread") as thread:
            self.assertFalse(analytics_export.start())
        thread.assert_not_called()

    def test_without_the_worker_both_are_threads_as_before(self):
        _env.set_env(self, TURNOS_DEMO_MODE="1", TURNOS_ANALYTICS="1")
        with patch.object(demo_refresh.threading, "Thread") as thread:
            self.assertTrue(demo_refresh.start())
        thread.assert_called_once()
        analytics_export._STATE["thread"] = None
        with patch.object(analytics_export.threading, "Thread") as thread:
            self.assertTrue(analytics_export.start())
        thread.assert_called_once()
        analytics_export._STATE["thread"] = None


class WorkerRegistersThemTest(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, {k: None for k in _FLAGS})

    def test_registered_only_where_they_apply_with_a_first_run_at_start(self):
        from app import worker
        self.assertNotIn("demo_refresh", worker._register_jobs(_app()))
        self.assertNotIn("analytics", worker._register_jobs(_app()))
        _env.set_env(self, TURNOS_DEMO_MODE="1", TURNOS_ANALYTICS="1")
        app = _app()
        queues = worker._register_jobs(app)
        self.assertIn("demo_refresh", queues)
        self.assertIn("analytics", queues)
        specs = {s.id: s for s in worker._JOBS}
        for job_id in ("demo_refresh", "analytics"):
            self.assertTrue(specs[job_id].startup, job_id)
            self.assertTrue(specs[job_id].exclusive, job_id)
            self.assertIn(specs[job_id].task_name, app.tasks)
        _env.set_env(self, TURNOS_DEMO_REFRESH_OFF="1")
        self.assertNotIn("demo_refresh", worker._register_jobs(_app()))

    def test_the_tasks_run_the_same_pass_as_the_threads(self):
        from app import worker
        _env.set_env(self, TURNOS_DEMO_MODE="1", TURNOS_ANALYTICS="1")
        app = _app()
        worker._register_jobs(app)
        specs = {s.id: s for s in worker._JOBS}
        with patch.object(demo_refresh, "tick") as tick:
            app.tasks[specs["demo_refresh"].task_name](timestamp=0)
        tick.assert_called_once()
        with patch.object(analytics_export, "sweep_once") as sweep:
            app.tasks[specs["analytics"].task_name](timestamp=0)
        sweep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
