"""The patient-data zip (Ley 25.326 art. 14) as the staff job `export.zip` (owner, 2026-11-30: heavy work never
in the web process; spec stage 4, C8-ZIP): every record and file of one person read and zipped in the
request. Where the heavy-queue worker runs, the request checks and logs the access as before, then asks the
job; the job builds the zip and keeps it in the file store until its owner downloads it once
(`GET /api/admin/trabajos/<id>/archivo`) or an hour passes.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_subject_export_job.py
"""
import io
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import admin_jobs, db, db_accounts, file_store, jobs, subject_export  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_subject_export_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA, _LUIS = {"usuario": "ana", "rol": "admin"}, {"usuario": "luis", "rol": "admin"}
_DNI = "30777666"


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class SubjectExportJobTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        if not db_accounts.get_user(_DNI):
            db_accounts.create_user(_DNI, "Ana", "Paz", "1980-01-01", "F", "1155550000", "Clave-123456")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kept_dir = Path(self.tmp.name) / "exports"
        self.enterContext(patch.object(admin_jobs, "FILES_DIR", str(self.kept_dir)))
        self.deferred = []
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def _kept(self):
        return sorted(os.listdir(self.kept_dir)) if self.kept_dir.is_dir() else []

    def test_the_zip_is_built_by_the_job_and_downloaded_once_by_its_owner(self):
        with patch.object(subject_export, "export_to_tempfile", wraps=subject_export.export_to_tempfile) as built:
            status, out = subject_export.export_job_request(_DNI, None, None, False, _ANA)
            built.assert_not_called()
            self.assertEqual((status, out["estado"]), (200, "trabajando"))
            jobs.run(self.deferred[0])
            built.assert_called_once()
        status, body = admin_jobs.state(out["lectura"], _ANA)
        self.assertEqual((status, body["ok"]), (200, True))
        self.assertEqual(self._kept(), [body["archivo"]])
        self.assertEqual(admin_jobs.state(out["lectura"], _LUIS)[0], 404, "only its owner")
        self.assertEqual(body["tipo"], "application/zip")
        data, remove = admin_jobs.take_file(body["archivo"])
        self.assertTrue(zipfile.ZipFile(io.BytesIO(data)).namelist())
        remove()
        self.assertEqual(self._kept(), [], "gone once downloaded")
        with self.assertRaises(file_store.Missing):
            admin_jobs.take_file(body["archivo"])

    def test_a_zip_nobody_downloads_is_swept_after_the_hour(self):
        self.kept_dir.mkdir(parents=True)
        old = self.kept_dir / "old-token-0000000000.zip"
        old.write_bytes(b"x")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(admin_jobs.purge_files(), 1)
        self.assertEqual(self._kept(), [])


if __name__ == "__main__":
    unittest.main()
