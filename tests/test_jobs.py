"""core/jobs.py: on-demand background jobs and their state in `job_results` (revision 0068).

What the owner's «by the book» asks and what Postgres must guarantee (the spec, §6):
- inline where no worker runs, the same answer as through the queue;
- one live job per kind and subject (a second ask gets the first);
- the row and the procrastinate job written in ONE transaction: a rollback leaves neither;
- the worker claims by compare-and-set, a finished job is never run again, a transient error goes back
  to the queue for procrastinate's retry;
- the worker task itself, on procrastinate's InMemoryConnector.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_jobs.py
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

from app.core import db, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_jobs")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


_CALLS = []


@jobs.body("summary.generate")
def _fixture_body(subject, value=None, fail=None, transient=False):
    _CALLS.append((subject, value))
    if transient:
        raise jobs.Transient("the provider timed out")
    if fail:
        raise jobs.Failed(fail)
    return {"read": value, "of": subject}


def _rows(where=""):
    with db._connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT kind, subject, state, attempts, result_json, error_code FROM job_results " + where
                    + " ORDER BY id")
        return [dict(r) for r in cur.fetchall()]


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM procrastinate_jobs WHERE task_name = %s", (jobs.TASK,))
        _CALLS.clear()


class InlineTest(_Base):
    """No worker (TURNOS_QUEUE_WORKER unset): the body runs in the request, the row is written finished."""

    def setUp(self):
        super().setUp()
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER=None))

    def test_done_with_its_result(self):
        out = jobs.submit("summary.generate", "41", {"value": 7})
        self.assertEqual((out["state"], out["result"], out["error"]), ("done", {"read": 7, "of": "41"}, None))
        self.assertEqual(jobs.status(out["public_id"]), out)

    def test_a_failure_keeps_its_code_only(self):
        out = jobs.submit("summary.generate", "42", {"fail": "ilegible"})
        self.assertEqual((out["state"], out["result"], out["error"]), ("failed", None, "ilegible"))

    def test_an_unknown_kind_is_refused_and_an_unknown_id_is_none(self):
        with self.assertRaises(ValueError):
            jobs.submit("not.a.kind", "1")
        self.assertIsNone(jobs.status("no-such-id"))


class _Queued(_Base):
    def setUp(self):
        super().setUp()
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        self.deferred = []

    def _defer(self, job_result_id, conn):
        self.deferred.append(job_result_id)
        return 900 + len(self.deferred)


class QueueTest(_Queued):
    def test_queued_then_a_second_ask_gets_the_same_job(self):
        first = jobs.submit("summary.generate", "51", {"value": 1}, defer=self._defer)
        again = jobs.submit("summary.generate", "51", {"value": 2}, defer=self._defer)
        self.assertEqual(first["state"], "queued")
        self.assertIsNone(first["result"])
        self.assertEqual(again["public_id"], first["public_id"])
        self.assertEqual(len(self.deferred), 1, "one job deferred")
        self.assertEqual(_CALLS, [], "nothing ran in the request")

    def test_the_worker_runs_it_once_and_a_finished_job_is_left_alone(self):
        out = jobs.submit("summary.generate", "52", {"value": 3}, defer=self._defer)
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual(jobs.status(out["public_id"])["result"], {"read": 3, "of": "52"})
        self.assertIsNone(jobs.run(self.deferred[0]), "a retry after the end runs nothing")
        self.assertEqual(len(_CALLS), 1)
        # once finished, a new ask is a new job
        self.assertNotEqual(jobs.submit("summary.generate", "52", defer=self._defer)["public_id"], out["public_id"])

    def test_a_transient_error_goes_back_to_the_queue_for_the_retry(self):
        jobs.submit("summary.generate", "53", {"transient": True}, defer=self._defer)
        with self.assertRaises(jobs.Transient):
            jobs.run(self.deferred[0])
        [row] = _rows("WHERE subject = '53'")
        self.assertEqual((row["state"], row["attempts"]), ("queued", 1))

    def test_the_row_and_the_procrastinate_job_share_one_transaction(self):
        # The real defer (procrastinate's sync connector, `configure(connection=...)`) on the caller's
        # connection: a rollback leaves neither the row nor the job, a commit leaves both.
        jobs._APP.clear()
        self.addCleanup(jobs._APP.clear)
        with db._connect() as conn:
            jobs.submit("summary.generate", "54", conn=conn)
            conn.rollback()
        self.assertEqual(_rows("WHERE subject = '54'"), [])
        with db._connect() as conn:
            out = jobs.submit("summary.generate", "55", conn=conn)
            conn.commit()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM procrastinate_jobs WHERE task_name = %s AND queue_name = %s",
                        (jobs.TASK, jobs.QUEUE))
            self.assertEqual(cur.fetchone()["n"], 1)
            cur.execute("SELECT procrastinate_job_id FROM job_results WHERE public_id = %s", (out["public_id"],))
            self.assertIsNotNone(cur.fetchone()["procrastinate_job_id"])
        if "app" in jobs._APP:
            jobs._APP["app"].close()

    def test_the_worker_task_on_the_in_memory_connector(self):
        import procrastinate
        from procrastinate import testing
        app = procrastinate.App(connector=testing.InMemoryConnector())
        jobs.register(app)
        with app.open():
            out = jobs.submit("summary.generate", "56", {"value": 9},
                              defer=lambda rid, conn: app.configure_task(name=jobs.TASK, queue=jobs.QUEUE).defer(
                                  job_result_id=int(rid)))
            app.run_worker(queues=[jobs.QUEUE], wait=False, install_signal_handlers=False)
        self.assertEqual(jobs.status(out["public_id"])["result"], {"read": 9, "of": "56"})

    def test_expired_finished_rows_are_purged_and_live_ones_kept(self):
        done = jobs.submit("summary.generate", "57", defer=self._defer)
        jobs.run(self.deferred[0])
        live = jobs.submit("summary.generate", "58", defer=self._defer)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE job_results SET expires_at = now() - interval '1 hour'")
        self.assertEqual(jobs.purge_expired(), 1)
        self.assertIsNone(jobs.status(done["public_id"]))
        self.assertIsNotNone(jobs.status(live["public_id"]), "a queued job is never purged")


class WorkerSideTest(_Queued):
    """The heavy process's side of a job (step 1.2): a job requeued after its worker died, the ceiling, the
    limit of the queue."""

    def _set(self, subject, **values):
        sets = ", ".join(f"{k} = {v}" for k, v in values.items())
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute(f"UPDATE job_results SET {sets} WHERE subject = %s", (subject,))

    def test_a_job_whose_worker_died_runs_again_when_recovered(self):
        out = jobs.submit("summary.generate", "61", {"value": 4}, defer=self._defer)
        self._set("61", state="'running'", attempts="1", started_at="now() - interval '5 minutes'")
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual(jobs.status(out["public_id"])["result"], {"read": 4, "of": "61"})
        self.assertEqual(_rows("WHERE subject = '61'")[0]["attempts"], 2)

    def test_a_job_past_its_ceiling_is_failed_and_its_late_result_never_written(self):
        out = jobs.submit("summary.generate", "62", {"value": 5}, defer=self._defer)
        jobs.submit("lab.analyze", "hmac-of-a-dni", defer=self._defer)
        jobs.submit("summary.generate", "63", defer=self._defer)
        self._set("62", state="'running'", started_at="now() - interval '200 seconds'")
        self._set("hmac-of-a-dni", state="'running'", started_at="now() - interval '200 seconds'")
        self._set("63", state="'running'", started_at="now() - interval '10 seconds'")
        self.assertEqual(jobs.expire_overdue(), [901], "only the order past 180 s; the analysis has 600 s")
        self.assertEqual((jobs.status(out["public_id"])["state"], jobs.status(out["public_id"])["error"]),
                         ("failed", "timeout"))
        self.assertEqual([r["state"] for r in _rows("WHERE subject <> '62'")], ["running", "running"])
        # the body ends after the ceiling: its result is not written over the timeout
        self.assertIsNone(jobs.run(self.deferred[0]))
        self.assertEqual(jobs.status(out["public_id"])["error"], "timeout")

    def test_above_the_limit_a_job_is_not_queued_but_answered_later(self):
        self.enterContext(_env.patched_env(TURNOS_HEAVY_MAX_QUEUED="2"))
        first = jobs.submit("summary.generate", "64", defer=self._defer)
        jobs.submit("summary.generate", "65", defer=self._defer)
        refused = jobs.submit("summary.generate", "66", defer=self._defer)
        self.assertEqual((refused["state"], refused["error"]), ("failed", "cola_llena"))
        self.assertEqual(len(self.deferred), 2, "nothing deferred for the third")
        self.assertEqual(_CALLS, [], "and nothing run in the request")
        self.assertEqual(jobs.submit("summary.generate", "64", defer=self._defer)["public_id"], first["public_id"],
                         "a job already waiting is still found")


if __name__ == "__main__":
    unittest.main()
