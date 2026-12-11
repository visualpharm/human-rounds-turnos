"""The reading of an uploaded lab file and the analysis of a person's lab reports as the background jobs
`lab.read` and `lab.analyze` (owner, 2026-11-30: heavy work never in the web process; the
`lab-analysis-<dni>` threads leave the web).

What must hold:
- without a heavy worker everything is as before: the upload reads in the request, the analysis is a
  thread, and no job is written;
- with the worker the upload keeps the file at once and answers `lectura: en_proceso`; the job reads it
  into its row and asks the analysis; `/api/account/lab-results/status` says whether a reading of the
  person is still under way;
- the analysis job is named by the HMAC of the DNI, never the DNI, and an erasure finds it by that;
- an upload left unread is asked again by the periodic re-read, only where the worker runs.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_lab_read_job.py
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

from app.ai import lab_analysis, lab_results, lab_upload  # noqa: E402
from app.core import access_log, db, db_accounts, jobs, lab_storage, personal_data  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_lab_read_job")
_PDF = b"%PDF-1.4 synthetic lab result"
_READ = {"texto": "Hemoglobina 13.5 g/dL", "fecha": "2026-11-20", "modelo": "provider/model", "sin_lectura": False}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base(unittest.TestCase):
    dni = "20666001"

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM patient_lab_uploads")
            cur.execute("SELECT 1 FROM users WHERE dni = %s", (self.dni,))
            known = cur.fetchone()
        if not known:
            db_accounts.create_user(self.dni, "Lab", "Cola", "1980-01-01", "F", "2254550077", "clave-prueba-7")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(lab_storage, "local_dir", lambda: str(Path(tmp.name) / "lab")))
        self.reads = []

        def fake_read(data, mime=None, filename=None):
            self.reads.append(filename)
            return dict(_READ)
        self.enterContext(patch.object(lab_upload, "leer_resultado", side_effect=fake_read))

    def _row(self, upload_id):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT texto, sin_lectura, archivo_key FROM patient_lab_uploads WHERE id = %s", (upload_id,))
            return cur.fetchone()

    def _jobs(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, subject, state, result_json FROM job_results ORDER BY id")
            return [dict(r) for r in cur.fetchall()]


class InlineTest(_Base):
    def test_without_a_worker_the_upload_reads_in_the_request_and_writes_no_job(self):
        with patch.object(lab_analysis, "_schedule_ia") as analysis:
            status, body = lab_results.subir_resultado({"dni": self.dni}, _PDF, "application/pdf", "r.pdf")
        self.assertEqual((status, body.get("lectura"), body["sin_lectura"]), (200, None, False))
        self.assertEqual(self.reads, ["r.pdf"])
        self.assertEqual(self._row(body["id"])["texto"], _READ["texto"])
        self.assertEqual(self._jobs(), [])
        analysis.assert_not_called()
        self.assertEqual(lab_results.reading_state(self.dni), {"leyendo": False, "cola": False})

    def test_without_a_worker_the_analysis_is_still_a_thread_and_the_reread_asks_nothing(self):
        with patch("threading.Thread") as thread:
            lab_analysis._schedule_ia(self.dni)
        thread.assert_called_once()
        self.assertEqual(lab_results.reread_unread(), 0)
        lab_analysis._INFLIGHT.discard(self.dni)


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        self.deferred = []
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda rid, conn: self.deferred.append(rid), **k)))

    def test_the_upload_answers_at_once_and_the_job_reads_it(self):
        status, body = lab_results.subir_resultado({"dni": self.dni}, _PDF, "application/pdf", "r.pdf")
        self.assertEqual((status, body["lectura"], body["sin_lectura"]), (200, "en_proceso", True))
        self.assertEqual(self.reads, [], "nothing read in the request")
        row = self._row(body["id"])
        self.assertTrue(row["sin_lectura"] and row["archivo_key"])
        self.assertEqual(lab_results.reading_state(self.dni), {"leyendo": True, "cola": True})
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual((self._row(body["id"])["texto"], self._row(body["id"])["sin_lectura"]),
                         (_READ["texto"], False))
        # the reading asked the person's analysis, named by the HMAC of the DNI — never the DNI
        [read, analyze] = self._jobs()
        self.assertEqual((read["kind"], read["result_json"]), ("lab.read", {"sin_lectura": False}))
        self.assertEqual((analyze["kind"], analyze["subject"]), ("lab.analyze", access_log.dni_hash(self.dni)))
        self.assertNotIn(self.dni, analyze["subject"])
        self.assertTrue(lab_results.reading_state(self.dni)["leyendo"], "the analysis is still under way")
        with patch.object(lab_analysis, "analizar", return_value=([], 0, {})):
            self.assertEqual(jobs.run(self.deferred[1]), "done")
        self.assertEqual(lab_results.reading_state(self.dni), {"leyendo": False, "cola": True})

    def test_an_erasure_finds_the_analysis_by_the_hmac_of_the_dni(self):
        # A queued analysis holds the DNI in its arguments: the registry's selector reaches it.
        import sqlalchemy as sa
        from app.core import sqlcore, subject_export
        from app.core import schema_model as sm
        lab_analysis._schedule_ia(self.dni)
        entry = next(e for e in personal_data.REGISTRY if e.table == "job_results")
        where = personal_data.where_clause(entry, subject_export.resolve_subject(self.dni))
        with db._connect() as conn, conn.cursor() as cur:
            rows = sqlcore.run(cur, sa.select(sm.job_results.c.kind).where(where)).fetchall()
        self.assertEqual([r["kind"] for r in rows], ["lab.analyze"])

    def test_an_upload_left_unread_is_asked_again(self):
        _status, body = lab_results.subir_resultado({"dni": self.dni}, _PDF, "application/pdf", "r.pdf")
        with patch.object(lab_upload, "leer_resultado", return_value={"texto": "", "fecha": None,
                                                                       "modelo": None, "sin_lectura": True}):
            jobs.run(self.deferred[0])
        self.assertEqual(lab_results.reread_unread(), 1)
        self.assertEqual(self._jobs()[-1]["kind"], "lab.read")

    def test_a_deleted_upload_fails_quietly(self):
        _status, body = lab_results.subir_resultado({"dni": self.dni}, _PDF, "application/pdf", "r.pdf")
        lab_results.borrar_resultado({"dni": self.dni}, body["id"])
        self.assertEqual(jobs.run(self.deferred[0]), "failed")
        self.assertEqual(self.reads, [])


class RouteTest(_Base):
    def test_the_status_route_needs_a_session(self):
        from fastapi.testclient import TestClient
        from app import main
        client = TestClient(main.app)
        self.addCleanup(client.close)
        self.assertEqual(client.get("/api/account/lab-results/status").status_code, 401)


if __name__ == "__main__":
    unittest.main()
