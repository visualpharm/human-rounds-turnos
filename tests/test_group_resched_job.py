"""The desk's group reschedule as the staff job `resched.apply`, with its progress (owner, 2026-11-30: heavy
work never in the web process; spec stage 4, C5). A closure moves, cancels or keeps every affected turno one
by one — each a reschedule with its notices and its EMR intent — so a hundred turnos held the request for
minutes. Where the heavy-queue worker runs the request asks the job and answers «trabajando»; while it runs
`GET /api/admin/trabajos/<id>` says how far it got (`hecho`, `total`), then answers what the request did.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_group_resched_job.py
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

from app.core import admin_jobs, db, db_accounts, jobs  # noqa: E402
from app.modules.turnos import group_resched  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_group_resched_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin"}
_MOVES = [{"id": 1, "accion": "cancelar"}, {"id": 2, "accion": "dejar"}]


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class GroupReschedJobTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        self.deferred = []

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def test_with_the_worker_the_group_move_is_a_job_that_tells_its_progress(self):
        self._queued()
        seen = []

        def apply(identity, moves, handler=None):
            for n, _mv in enumerate(moves, 1):
                admin_jobs.progress(n, len(moves))
                seen.append(admin_jobs.state(lectura, _ANA))
            return 200, {"ok": True, "movidos": 0, "cancelados": 1, "dejados": 1, "resultados": []}

        with patch.object(group_resched, "apply", side_effect=apply) as applied:
            status, out = group_resched.apply_request(_ANA, _MOVES, None)
            lectura = out["lectura"]
            applied.assert_not_called()
            self.assertEqual((status, out["estado"]), (200, "trabajando"))
            jobs.run(self.deferred[0])
            applied.assert_called_once()
        self.assertEqual(seen, [(200, {"estado": "trabajando", "hecho": 1, "total": 2}),
                                (200, {"estado": "trabajando", "hecho": 2, "total": 2})])
        status, body = admin_jobs.state(lectura, _ANA)
        self.assertEqual((status, body["cancelados"], body["dejados"]), (200, 1, 1))

    def test_without_the_worker_the_answer_is_the_group_move_and_progress_is_a_no_op(self):
        with patch.object(group_resched, "apply", return_value=(200, {"ok": True})) as applied:
            self.assertEqual(group_resched.apply_request(_ANA, _MOVES, None), (200, {"ok": True}))
            applied.assert_called_once_with(_ANA, _MOVES, None)
        admin_jobs.progress(1, 2)  # outside a job: nothing to say, nothing raised


if __name__ == "__main__":
    unittest.main()
