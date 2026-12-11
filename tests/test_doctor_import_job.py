"""«Cargar lista» in Médicos as the staff job `doctors.import` (owner, 2026-11-30: heavy work never in the web
process; spec stage 4, C5): up to 500 doctors created, each with its access email, held the request for up
to an hour. Where the heavy-queue worker runs, the import (not the preview) puts the list in the file store
for minutes, asks the job and answers «trabajando»; the job imports exactly as the request did, removes the
list and answers the same report.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_doctor_import_job.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.admin_panel import doctor_import  # noqa: E402
from app.core import admin_jobs, db, db_accounts, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_doctor_import_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin"}
_CSV = "nombre,apellido,email\nLaura,Gomez,laura@example.invalid\n".encode()
_REPORT = {"dry_run": False, "rows": [], "validas": 0, "creadas": 1, "existentes": 0, "errores": 0}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class DoctorImportJobTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kept_dir = Path(self.tmp.name) / "imports"
        self.enterContext(patch.object(doctor_import, "IMPORT_DIR", str(self.kept_dir)))
        self.deferred = []

    def _kept(self):
        return sorted(os.listdir(self.kept_dir)) if self.kept_dir.is_dir() else []

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def test_the_import_is_a_job_and_the_list_waits_in_the_store(self):
        self._queued()
        with patch.object(doctor_import, "import_file", return_value=_REPORT) as imported:
            status, out = doctor_import.import_request(_CSV, "lista.csv", False, _ANA)
            imported.assert_not_called()
            self.assertEqual((status, out["estado"]), (200, "trabajando"))
            self.assertEqual(len(self._kept()), 1)
            jobs.run(self.deferred[0])
            imported.assert_called_once_with(_CSV, "lista.csv", False)
        self.assertEqual(self._kept(), [], "the list is gone once imported")
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA), (200, _REPORT))

    def test_the_preview_and_no_worker_answer_in_the_request(self):
        self._queued()
        with patch.object(doctor_import, "import_file", return_value=dict(_REPORT, dry_run=True)) as imported:
            self.assertEqual(doctor_import.import_request(_CSV, "lista.csv", True, _ANA)[0], 200)
            imported.assert_called_once_with(_CSV, "lista.csv", True)
        self.assertEqual((self.deferred, self._kept()), ([], []))


if __name__ == "__main__":
    unittest.main()
