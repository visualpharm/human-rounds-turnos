"""«Resumen del paciente» on request as the background job `summary.generate` (owner, 2026-11-30: heavy
work never in the web process; spec stage 4, B8).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) the doctor's request does not poll the clinical
archives nor call the model: it asks the job (one per patient and doctor — a second ask while it runs is
the same job, the single-flight the request never had) and answers «generando» with the job's opaque id.
The screen asks `GET /api/admin/patient-summary/estado/<id>` — the state only, no patient data, so no
access-log row per poll — and reads the summary again when it is «listo»: the stored one, fresh for ten
minutes. «Actualizar» asks a forced job. Without a worker everything is as before.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_summary_job.py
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

from app.ai import chart_summary  # noqa: E402
from app.core import db, db_accounts, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_summary_job",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_DNI, _MEDICO = "30777555", "medico-sum-1"


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM patient_summaries")
            conn.commit()
        self.deferred = []

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def _rows(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, subject, result_json FROM job_results ORDER BY id")
            return cur.fetchall()


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_request_asks_the_job_and_the_screen_polls_its_state(self):
        with patch.object(chart_summary, "generate", wraps=chart_summary.generate) as generate:
            out = chart_summary.ask(_DNI, _MEDICO)
            generate.assert_not_called()
            self.assertEqual(out["estado"], "generando")
            self.assertNotIn("resumen", out)
            self.assertEqual(chart_summary.job_state(out["lectura"]), (200, {"estado": "generando"}))
            self.assertEqual(jobs.run(self.deferred[0]), "done")
            generate.assert_called_once_with(_DNI, _MEDICO, False)
        self.assertEqual(chart_summary.job_state(out["lectura"]), (200, {"estado": "listo"}))
        ready = chart_summary.ask(_DNI, _MEDICO)
        self.assertEqual(ready["estado"], "listo")
        self.assertIsInstance(ready["resumen"], dict)
        self.assertEqual(len(self.deferred), 1, "fresh: no second job")
        row, = self._rows()
        self.assertNotIn(_DNI, row["subject"] + repr(row["result_json"]))

    def test_one_job_per_patient_and_doctor_while_it_runs(self):
        first = chart_summary.ask(_DNI, _MEDICO)
        second = chart_summary.ask(_DNI, _MEDICO)
        self.assertEqual(first["lectura"], second["lectura"])
        self.assertEqual(len(self.deferred), 1)

    def test_refresh_asks_a_forced_job(self):
        chart_summary.ask(_DNI, _MEDICO)
        jobs.run(self.deferred[0])
        with patch.object(chart_summary, "generate", wraps=chart_summary.generate) as generate:
            out = chart_summary.ask(_DNI, _MEDICO, force=True)
            self.assertEqual(out["estado"], "generando")
            jobs.run(self.deferred[1])
            generate.assert_called_once_with(_DNI, _MEDICO, True)

    def test_the_poll_knows_only_its_own_kind(self):
        other = jobs.submit("referral.read", "tok-of-an-order-1234")
        self.assertEqual(chart_summary.job_state(other["public_id"])[0], 404)
        self.assertEqual(chart_summary.job_state("x" * 22)[0], 404)


class InlineTest(_Base):
    def test_without_the_worker_the_summary_comes_in_the_answer(self):
        with patch.object(chart_summary, "generate", wraps=chart_summary.generate) as generate:
            out = chart_summary.ask(_DNI, _MEDICO)
            generate.assert_called_once()
        self.assertIsInstance(out["resumen"], dict)
        self.assertNotIn("estado", out)
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
