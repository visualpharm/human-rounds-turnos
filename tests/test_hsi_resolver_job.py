"""The HSI conflict resolver and the resolution of flagged conflicts as the staff job `hsi.resolve` (owner,
2026-11-30: heavy work never in the web process; spec stage 4, C6): tens of HSI calls × 30 s in the request.
Where the heavy-queue worker runs the request asks the job and answers «trabajando»; the job answers what
the request did (its 409 included).

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_hsi_resolver_job.py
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
from app.modules.turnos import booking_emr  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_hsi_resolver_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin"}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class HsiResolverJobTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        self.deferred = []
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def test_the_resolver_pass_is_a_job(self):
        with patch.object(booking_emr, "_hsi_resolver_run_core", return_value=(200, {"ok": True, "resumen": {"resueltos": 3}})) as core:
            out = booking_emr.resolver_request(_ANA)[1]
            core.assert_not_called()
            jobs.run(self.deferred[0])
            core.assert_called_once()
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA)[1]["resumen"], {"resueltos": 3})

    def test_the_resolution_keeps_its_409(self):
        with patch.object(booking_emr, "_hsi_conflicts_apply_core", return_value=(409, {"error": "resolucion_no_disponible", "resultados": []})) as core:
            out = booking_emr.conflicts_request(_ANA, {"accion": "rechazar", "conflictos": [4]})[1]
            jobs.run(self.deferred[0])
            core.assert_called_once()
            self.assertEqual(core.call_args.args[1], {"accion": "rechazar", "conflictos": [4]})
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA)[0], 409)


if __name__ == "__main__":
    unittest.main()
