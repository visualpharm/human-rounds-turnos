"""The queue worker by process groups (TURNOS_WORKER_GROUPS): `periodic` runs the sweeps and the maintenance,
`heavy` runs the on-demand jobs of core/jobs.py, each its own process with its own concurrency (owner,
2026-11-30: heavy work in processes of its own; procrastinate sets the concurrency per worker, not per queue).

What must hold:
- the one parse: unset = `periodic:1,heavy:2`; a value that does not parse = `periodic:1` alone, said once;
- the web queues a heavy job only where a heavy process is configured, else it runs it inline as before;
- the periodic process registers no on-demand task, and its janitor and stalled-job recovery also sweep
  the queue `heavy`; the heavy process registers `jobs.run` alone and defers no startup sweep;
- both listen for NOTIFY, each with its own concurrency and health port;
- the supervisor runs one child per group, restarts each on its own, and stops them all;
- a real heavy process takes a job deferred by the web and records it.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_worker_groups.py
"""
import asyncio
import contextlib
import io
import os
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app import worker  # noqa: E402
from app.core import db, jobs, queue_infra  # noqa: E402

import _dbtest  # noqa: E402
import _wait  # noqa: E402
import _workerproc  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_worker_groups")
HAVE_DB, DB_SKIP_REASON, _TEST_URL = False, "", ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON, _TEST_URL
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON, _TEST_URL = _db.have_db, _db.skip_reason, _db.test_url


def tearDownModule():
    _db.tear_down()
    leaked = _workerproc.leaked_worker_pids()
    if leaked:
        raise AssertionError(f"worker.py left running: {leaked}")


class _Groups(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER=None, TURNOS_WORKER_GROUPS=None, TURNOS_WORKER_HEALTH_PORT=None)
        saved = dict(worker._STATE)
        self.addCleanup(lambda: (worker._STATE.clear(), worker._STATE.update(saved)))


class ParseTest(_Groups):
    def test_unset_is_the_three_groups(self):
        self.assertEqual(queue_infra.worker_groups(), (("periodic", 1), ("heavy", 2), ("bulk", 1)))
        self.assertEqual(queue_infra.heavy_group(), 2)
        self.assertEqual(queue_infra.bulk_group(), 1)

    def test_a_written_value_in_the_groups_order(self):
        _env.set_env(self, TURNOS_WORKER_GROUPS=" heavy:3 , periodic:1 ")
        self.assertEqual(queue_infra.worker_groups(), (("periodic", 1), ("heavy", 3)))
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1")
        self.assertEqual(queue_infra.worker_groups(), (("periodic", 1),))
        self.assertEqual(queue_infra.heavy_group(), 0)

    def test_a_value_that_does_not_parse_is_periodic_alone_said_once(self):
        for raw in ("heavy:2", "periodic:0", "periodic:9", "periodic:x", "periodic:1,periodic:2", "otro:1",
                    "periodic:1,heavy:"):
            with self.subTest(raw=raw):
                self.assertIsNone(queue_infra.parse_worker_groups(raw))
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1,heavy:99")
        queue_infra._BAD_GROUPS_SAID.discard("periodic:1,heavy:99")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(queue_infra.worker_groups(), (("periodic", 1),))
            queue_infra.worker_groups()
        self.assertEqual(err.getvalue().count("TURNOS_WORKER_GROUPS"), 1)

    def test_each_group_has_its_health_port(self):
        _env.set_env(self, TURNOS_WORKER_HEALTH_PORT="7710")
        self.assertEqual((queue_infra.group_health_port("periodic"), queue_infra.group_health_port("heavy"),
                          queue_infra.group_health_port("bulk")), (7710, 7711, 7712))
        _env.set_env(self, TURNOS_WORKER_HEALTH_PORT="0")
        self.assertEqual(queue_infra.group_health_port("heavy"), 0)


class QueuedModeTest(_Groups):
    def test_queued_only_where_a_heavy_process_runs(self):
        self.assertFalse(jobs.queued_mode(), "no worker: inline")
        _env.set_env(self, TURNOS_QUEUE_WORKER="1")
        self.assertTrue(jobs.queued_mode())
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1")
        self.assertFalse(jobs.queued_mode(), "the rollback of the heavy process: inline again")
        _env.set_env(self, TURNOS_WORKER_GROUPS="nonsense")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(jobs.queued_mode())


class _InMemory(_Groups):
    def _app(self):
        import procrastinate
        import procrastinate.testing
        return procrastinate.App(connector=procrastinate.testing.InMemoryConnector())

    def _register(self, group):
        worker._STATE["group"] = group
        swept = {}
        real_janitor, real_recovery = worker._register_janitor, worker._register_recovery

        def janitor(app, colas):
            swept["janitor"] = list(colas)
            return real_janitor(app, colas)

        def recovery(app, colas):
            swept["recovery"] = list(colas)
            return real_recovery(app, colas)

        app = self._app()
        with patch.object(worker, "_register_janitor", janitor), patch.object(worker, "_register_recovery", recovery), \
                contextlib.redirect_stderr(io.StringIO()):
            colas = worker._register_jobs(app)
        return app, colas, swept


class RegistrationTest(_InMemory):
    def test_the_periodic_process_sweeps_the_heavy_queue_but_never_runs_it(self):
        app, colas, swept = self._register("periodic")
        self.assertNotIn("heavy", colas)
        self.assertNotIn(jobs.TASK, app.tasks)
        self.assertEqual(swept["janitor"], colas + ["heavy", "bulk"])
        self.assertEqual(swept["recovery"], colas + ["heavy", "bulk"])
        self.assertIn(worker._HEAVY_CEILING_TASK, app.tasks)

    def test_without_a_heavy_process_nothing_of_it_is_registered(self):
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1")
        app, colas, swept = self._register("periodic")
        self.assertEqual(swept["recovery"], colas)
        self.assertNotIn(worker._HEAVY_CEILING_TASK, app.tasks)

    def test_the_heavy_process_registers_jobs_run_alone(self):
        app, colas, swept = self._register("heavy")
        self.assertEqual(colas, ["heavy"])
        ours = {name for name in app.tasks if not name.startswith(("procrastinate.", "builtin:"))}
        self.assertEqual(ours, {jobs.TASK})
        self.assertEqual(swept, {}, "no janitor, no recovery task: the periodic process owns them")
        self.assertIn("lab.read", jobs._BODIES, "the bodies are loaded before a job runs")

    def test_the_bulk_process_consumes_the_bulk_queue_alone(self):
        app, colas, swept = self._register("bulk")
        self.assertEqual(colas, ["bulk"])
        ours = {name for name in app.tasks if not name.startswith(("procrastinate.", "builtin:"))}
        self.assertEqual(ours, {jobs.TASK})
        self.assertEqual(swept, {})

    def test_the_periodic_process_sweeps_the_bulk_queue_too(self):
        _app, colas, swept = self._register("periodic")
        self.assertEqual(swept["recovery"], colas + ["heavy", "bulk"])


class GroupStepTest(_Groups):
    def _step(self, *argv):
        with patch.object(worker, "_log"):
            return worker._step_group(list(argv), queue_infra, worker._SignalState())

    def test_the_arguments(self):
        self.assertIsNone(self._step())
        self.assertEqual((worker._STATE["group"], worker._STATE["concurrency"]), ("periodic", 1))
        self.assertIsNone(self._step("--group", "heavy"))
        self.assertEqual((worker._STATE["group"], worker._STATE["concurrency"]), ("heavy", 2))
        self.assertIsNone(self._step("--group", "heavy", "--concurrency", "3"))
        self.assertEqual(worker._STATE["concurrency"], 3)

    def test_a_wrong_argument_or_a_group_not_configured_is_exit_2(self):
        for argv in (("--queues", "heavy"), ("--group",), ("--concurrency", "x"), ("--concurrency", "0"),
                     ("--group", "otro")):
            with self.subTest(argv=argv):
                self.assertEqual(self._step(*argv), worker.EXIT_CONFIG)
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1")
        self.assertEqual(self._step("--group", "heavy"), worker.EXIT_CONFIG)


class _FakeWorker:
    async def run(self):
        return None


class _FakeApp:
    def __init__(self):
        self.kwargs = None

    def perform_import_paths(self):
        pass

    def _worker(self, **kwargs):
        self.kwargs = kwargs
        return _FakeWorker()


class RunLoopTest(_Groups):
    def _run(self, group, concurrency):
        worker._STATE.update(group=group, concurrency=concurrency)
        app, startup = _FakeApp(), []

        async def no_recovery(app, colas):
            return 0

        async def startup_sweeps(app):
            startup.append(app)
            return 0

        with patch.object(worker, "_recover_stalled_jobs", no_recovery), \
                patch.object(worker, "_defer_startup_jobs", startup_sweeps), patch.object(worker, "_log"), \
                patch.object(worker, "_guard_periodic_deferrer_cancellation"), \
                patch.object(worker, "_guard_heartbeat_update_cancellation"):
            asyncio.run(worker._run_opened_pool(app, ["heavy"], "w", 3.0, worker._SignalState(), {}))
        return app.kwargs, startup

    def test_the_heavy_process_listens_with_its_concurrency_and_defers_no_sweep(self):
        kwargs, startup = self._run("heavy", 2)
        self.assertEqual((kwargs["listen_notify"], kwargs["concurrency"], kwargs["queues"]), (True, 2, ["heavy"]))
        self.assertEqual(startup, [])

    def test_the_periodic_process_listens_too_and_defers_its_startup_sweeps(self):
        kwargs, startup = self._run("periodic", 1)
        self.assertEqual((kwargs["listen_notify"], kwargs["concurrency"]), (True, 1))
        self.assertEqual(len(startup), 1)


class SupervisorTest(_Groups):
    """asgi_main's supervisor with one child per group; subprocess.Popen mocked."""

    def _proc(self, code=None):
        ev = threading.Event()

        class _P:
            pid = 4343

            def wait(self, timeout=None):
                if code is not None:
                    return code
                ev.wait(timeout if timeout is not None else 30)
                return 0

            def poll(self):
                return code if code is not None else (0 if ev.is_set() else None)

            def terminate(self):
                ev.set()

            def kill(self):
                ev.set()
        return _P()

    def test_one_child_per_group_and_the_shutdown_stops_them_all(self):
        from app import asgi_main
        _env.set_env(self, TURNOS_QUEUE_WORKER="1")
        procs, cmds = [], []

        def popen(cmd, *a, **k):
            cmds.append(cmd)
            procs.append(self._proc())
            return procs[-1]

        with patch("subprocess.Popen", side_effect=popen), contextlib.redirect_stderr(io.StringIO()):
            apagar = asgi_main._start_queue_worker_supervisor()
            _wait.until(lambda: len(cmds) == 3, "the three groups spawned", timeout=5)
            apagar()
        self.assertEqual(sorted(tuple(c[2:]) for c in cmds),
                         [("--group", "bulk", "--concurrency", "1"), ("--group", "heavy", "--concurrency", "2"),
                          ("--group", "periodic", "--concurrency", "1")])
        self.assertTrue(all(c[1].endswith("worker.py") for c in cmds))
        self.assertEqual([p.poll() for p in procs], [0, 0, 0])

    def test_a_group_that_exits_2_stops_alone(self):
        from app import asgi_main
        _env.set_env(self, TURNOS_QUEUE_WORKER="1")
        calls = []

        def popen(cmd, *a, **k):
            calls.append(cmd[3])
            return self._proc(code=2) if cmd[3] == "heavy" else self._proc(code=1)

        with patch("subprocess.Popen", side_effect=popen), contextlib.redirect_stderr(io.StringIO()):
            apagar = asgi_main._start_queue_worker_supervisor()
            _wait.until(lambda: calls.count("periodic") >= 2, "the periodic child restarted", timeout=8)
            apagar()
        self.assertEqual(calls.count("heavy"), 1, "exit 2 is never retried")


class RealHeavyProcessTest(unittest.TestCase):
    """A real `worker.py --group heavy` takes a job the web deferred and records it."""

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        _env.set_env(self, TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM procrastinate_jobs")
            conn.commit()
        self.addCleanup(lambda: jobs._APP.pop("app").close() if "app" in jobs._APP else None)

    def test_a_deferred_job_is_run_by_the_heavy_process(self):
        # lab.read of an upload that does not exist: the body fails it `archivo_ausente` at once, no AI call.
        asked = jobs.submit("lab.read", "987654")
        self.assertEqual(asked["state"], "queued")
        proc = _workerproc.WorkerProc(_workerproc.worker_env(_TEST_URL), args=("--group", "heavy"))
        self.addCleanup(proc.cleanup)
        proc.wait_line("corriendo", timeout=60)
        _wait.until(lambda: jobs.status(asked["public_id"])["state"] == "failed",
                    "the heavy process ran the job", timeout=30, scale_with_load=True)
        self.assertTrue(any("colas: heavy" in line for line in proc.lines), proc.lines[-5:])
        proc.stop()


class BulkQueueTest(unittest.TestCase):
    """A long staff job (a translation, a group move, the invitations, an import, the HSI resolver, a
    patient's zip) never takes a slot of the heavy process: two hour-long imports must not hold back an order's
    reading or a DNI's for an hour. With a `bulk` process (the default) it is queued on `bulk`; without one
    it goes to `heavy`, as before — which is also the rollback."""

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        _env.set_env(self, TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM procrastinate_jobs")
            conn.commit()
        self.addCleanup(lambda: jobs._APP.pop("app").close() if "app" in jobs._APP else None)

    def _queue_of(self, kind, subject):
        asked = jobs.submit(kind, subject, {})
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT j.queue_name FROM procrastinate_jobs j JOIN job_results r "
                        "ON r.procrastinate_job_id = j.id WHERE r.public_id = %s", (asked["public_id"],))
            return cur.fetchone()["queue_name"]

    def test_a_long_staff_job_is_queued_on_bulk_never_on_heavy(self):
        for kind in jobs.BULK_KINDS:
            self.assertEqual(self._queue_of(kind, f"s-{kind}"), "bulk", kind)
        self.assertEqual(self._queue_of("lab.read", "987654"), "heavy", "a patient's job stays on heavy")

    def test_without_a_bulk_process_they_go_to_heavy_as_before(self):
        _env.set_env(self, TURNOS_WORKER_GROUPS="periodic:1,heavy:2")
        self.assertEqual(self._queue_of("invites.send", "s-1"), "heavy")


if __name__ == "__main__":
    unittest.main()
