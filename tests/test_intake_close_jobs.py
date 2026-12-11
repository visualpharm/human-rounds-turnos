"""The analysis that closes an interview and the summary of «Contanos tu caso» as the background jobs
`interview.close` and `case.finish` (owner, 2026-11-30: heavy work never in the web process; spec
stage 2, B6 close and B7).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) the patient's closing answer comes without
waiting for the analysis and the health profile (up to two model calls): the job writes them a moment
later; an urgent close keeps its red floor; with the queue full the deterministic analysis (no model)
is written at once, as when the model fails. «Contanos tu caso»: finish answers «preparando» and asks the
job; asked again it answers done once the summary is stored; a case already bound to its request is
left alone. Without a worker everything is as before.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_intake_close_jobs.py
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

from app.core import db, db_accounts, db_chat, db_clinical, jobs  # noqa: E402
from app.modules.intake import analysis, case_chat, interview_agent  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_intake_close_jobs",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
TOKEN = "C" * 32
CLAVE = "caso:" + TOKEN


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
        db_chat.chat_delete_conversation(interview_agent.CANAL_CASO, CLAVE)
        self.enterContext(_env.patched_env(TURNOS_FAKE_AI="1", INTAKE_MAX_TURNS=None))
        self.deferred = []

    def _defer(self, job_result_id, conn):
        self.deferred.append(job_result_id)
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))

    def _interview(self):
        return db_clinical.interview_create(entry_mode="post_booking", matched=True)

    def _to_the_end(self, interview):
        texto, result = "", None
        for _ in range(len(interview_agent._FAKE_PREGUNTAS) + 2):
            result = interview_agent.run_turn(interview, texto)
            texto = "me duele la rodilla desde ayer"
            if result["fin"]:
                break
        self.assertTrue(result["fin"])
        return result

    def _case_chat(self):
        db_chat.chat_save_message(interview_agent.CANAL_CASO, CLAVE, {"role": "assistant", "content": "¿Qué te pasa?"})
        db_chat.chat_save_message(interview_agent.CANAL_CASO, CLAVE, {"role": "user", "content": "Quiero un turno de traumatología, me duele la rodilla."})
        db_chat.chat_save_message(interview_agent.CANAL_CASO, CLAVE, {"role": "assistant", "content": "Listo, se lo paso a la mesa. [fin]"})

    def _summary(self):
        return db_chat.chat_metadata_get(interview_agent.CANAL_CASO, CLAVE, "case_summary")

    def _rows(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, subject, state, result_json FROM job_results ORDER BY id")
            return cur.fetchall()


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_closing_answer_does_not_wait_for_the_analysis(self):
        interview = self._interview()
        with patch.object(analysis, "analyze_interview", wraps=analysis.analyze_interview) as analyze:
            self._to_the_end(interview)
            analyze.assert_not_called()
            row = db_clinical.interview_get(interview["id"])
            self.assertEqual((row["status"], row["triage"]), ("done", None), "closed, analysis still to come")
            self.assertEqual([(r["kind"], r["subject"]) for r in self._rows()],
                             [("interview.close", str(interview["id"]))])
            self.assertEqual(jobs.run(self.deferred[0]), "done")
            analyze.assert_called_once()
        row = db_clinical.interview_get(interview["id"])
        self.assertIsNotNone(row["triage"])
        self.assertTrue(row["summary"])

    def test_an_urgent_close_keeps_its_red_floor_through_the_job(self):
        interview = self._interview()
        interview_agent.run_turn(interview, "")
        result = interview_agent.run_turn(interview, "Después del golpe tengo los dedos azules y no siento la mano.")
        self.assertTrue(result["fin"])
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual(db_clinical.interview_get(interview["id"])["triage"], "ROJO")

    def test_with_the_queue_full_the_deterministic_analysis_is_written_at_once(self):
        with _env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"):
            jobs.submit("referral.read", "tok-of-an-order-1234")  # the one place in the queue
            interview = self._interview()
            with patch.object(analysis, "_call_openrouter") as model:
                self._to_the_end(interview)
                model.assert_not_called()
        row = db_clinical.interview_get(interview["id"])
        self.assertIsNotNone(row["triage"])
        self.assertTrue(row["summary"])
        self.assertEqual(len(self.deferred), 1, "only the order was queued")

    def test_the_case_summary_is_a_job_and_finish_says_preparing(self):
        self._case_chat()
        self.assertEqual(case_chat.finish(TOKEN, {"dni": "20111222"}), {"ok": True, "estado": "preparando"})
        self.assertIsNone(self._summary())
        self.assertEqual(case_chat.finish(TOKEN, {"dni": "20111222"}), {"ok": True, "estado": "preparando"})
        self.assertEqual(len(self._rows()), 1, "asked again while preparing: the same job")
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertTrue(self._summary()["resumen"]["quiere"])
        self.assertEqual(case_chat.finish(TOKEN, {"dni": "20111222"}), {"ok": True})
        row, = self._rows()
        self.assertNotIn("20111222", repr(row["result_json"]), "the DNI does not outlive the wait")

    def test_a_case_bound_before_the_job_ran_is_left_alone(self):
        self._case_chat()
        case_chat.finish(TOKEN, None)
        db_chat.chat_delete_conversation(interview_agent.CANAL_CASO, CLAVE)  # bound to its request meanwhile
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual(db_chat.chat_history(interview_agent.CANAL_CASO, CLAVE, 10), [], "nothing written back")

    def test_an_unknown_case_is_still_404(self):
        with self.assertRaises(case_chat.CaseError) as caught:
            case_chat.finish("D" * 32, None)
        self.assertEqual(caught.exception.status, 404)
        self.assertEqual(self._rows(), [])


class InlineTest(_Base):
    def test_without_the_worker_close_and_finish_are_as_before(self):
        interview = self._interview()
        self._to_the_end(interview)
        self.assertIsNotNone(db_clinical.interview_get(interview["id"])["triage"])
        self._case_chat()
        self.assertEqual(case_chat.finish(TOKEN, None), {"ok": True})
        self.assertTrue(self._summary()["resumen"]["quiere"])
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
