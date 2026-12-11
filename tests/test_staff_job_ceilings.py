"""A staff job may run as long as its action's work takes (owner, 2026-11-30: heavy work never in the web
process; the heavy-jobs plan, stage 4).

The worker's maintenance fails `timeout` a running job past its kind's ceiling (`jobs.MAX_RUNTIME_S`, else
`MAX_RUNTIME_DEFAULT_S`, 180 s) and its result is never written. A staff action whose work takes minutes —
in the request it held the connection that long — must keep a ceiling above its own bound, or the job is
failed while it works and the screen says it could not finish. `LONG` names each such kind and the time its
work may take; a job of that kind running that long is not failed, one past its ceiling is.

Run:  python3 -W error::ResourceWarning -m unittest discover -s tests -p test_staff_job_ceilings.py
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, db_accounts, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_staff_job_ceilings", seed=lambda: db_accounts.get_user("__forzar_esquema__"))

# kind -> seconds its work may take (the action's own bound, from its code or its decision).
LONG = {
    "prompt.translate": 600,  # a long instruction translated paragraph by paragraph, one model call each
    "prompt.save": 600,  # the save translates the changed languages the same way
    "resched.apply": 900,  # a closure's group move: a hundred turnos took minutes, each with its notices
    "invites.send": 200 * 8,  # up to 200 doctors, one email apiece, 8 s each
    "doctors.import": 3000,  # up to 500 rows, each a doctor created and its access email sent: up to an hour
    "hsi.resolve": 1200,  # «Revisar»: tens of HSI calls of up to 30 s each
    "export.zip": 600,  # every record and file of one person read and zipped (a long history, many files)
}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class StaffJobCeilingsTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()

    def _running(self, kind, seconds_ago):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO job_results (public_id, kind, subject, state, started_at) "
                        "VALUES (%s, %s, %s, 'running', now() - make_interval(secs => %s)) RETURNING public_id",
                        (f"p-{kind}-{seconds_ago}", kind, f"s-{seconds_ago}", seconds_ago))
            public_id = cur.fetchone()["public_id"]
            conn.commit()
        return public_id

    def test_a_long_staff_job_is_not_failed_while_its_work_runs(self):
        ids = {kind: self._running(kind, seconds) for kind, seconds in LONG.items()}
        jobs.expire_overdue()
        for kind, public_id in ids.items():
            self.assertEqual(jobs.status(public_id)["state"], "running", kind)

    def test_past_its_ceiling_it_is_failed_as_any_job(self):
        ids = {kind: self._running(kind, jobs.MAX_RUNTIME_S.get(kind, jobs.MAX_RUNTIME_DEFAULT_S) + 60)
               for kind in LONG}
        jobs.expire_overdue()
        for kind, public_id in ids.items():
            self.assertEqual((jobs.status(public_id)["state"], jobs.status(public_id)["error"]),
                             ("failed", "timeout"), kind)


if __name__ == "__main__":
    unittest.main()
