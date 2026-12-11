"""«Probar» in the settings as the staff job `settings.probe` (owner, 2026-11-30: heavy work never in the
web process; spec stage 4, B13). A probe dials out — the AI 20 s, mail 6–8 s, the EMR bridge 15 s, S3 up
to 120 s × 3 — so where the heavy-queue worker runs the request asks the job and answers «trabajando»;
`GET /api/admin/trabajos/<id>` answers the probe's result exactly as the request did.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_settings_probe_job.py
"""
import os
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.admin_panel import settings_admin  # noqa: E402
from app.core import admin_jobs, db, db_accounts, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_settings_probe_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin"}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class ProbeJobTest(unittest.TestCase):
    def _probes(self, ia):
        """Swap the table for a copy with `ia` replaced; the real table is put back after the test."""
        self.enterContext(patch.object(settings_admin, "_PROBES", {**settings_admin._PROBES, "ia": ia}))

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        self._probes(lambda: {"ok": True, "detalle": "Responde."})
        self.deferred = []

    def test_with_the_worker_the_probe_is_a_job(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))
        probe = Mock(return_value={"ok": True, "detalle": "Responde."})
        self._probes(probe)
        status, out = settings_admin.probe_request("ia", _ANA)
        probe.assert_not_called()
        self.assertEqual((status, out["estado"]), (200, "trabajando"))
        jobs.run(self.deferred[0])
        probe.assert_called_once()
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA), (200, {"ok": True, "detalle": "Responde."}))

    def test_without_the_worker_the_probe_answers_in_the_request(self):
        self.assertEqual(settings_admin.probe_request("ia", _ANA), (200, {"ok": True, "detalle": "Responde."}))


if __name__ == "__main__":
    unittest.main()
