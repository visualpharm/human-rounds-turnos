"""Staff actions whose work is a model call as background jobs, answered by polling (owner, 2026-11-30:
heavy work never in the web process; spec stage 4, B10 and B11): the translation of an AI instruction,
its save (a merge that translates each changed paragraph) and the properties a knowledge article's text
proposes. `core/admin_jobs.py` is the one mechanism: the request asks the job and answers
`{"estado": "trabajando", "lectura": <id>}`; `GET /api/admin/trabajos/<id>` answers «trabajando» or exactly
what the request answered before (its status and body) — only to the staff account that asked.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_admin_jobs.py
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

from app.admin_panel import admin_content  # noqa: E402
from app.ai import prompts  # noqa: E402
from app.core import admin_jobs, db, db_accounts, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_admin_jobs", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA, _LUIS = {"usuario": "ana", "rol": "admin"}, {"usuario": "luis", "rol": "admin"}
_CLAVE = next(iter(prompts._BY_KEY))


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
            cur.execute("DELETE FROM ai_prompts")
            conn.commit()
        prompts.invalidate_cache()
        self.deferred = []

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_translation_is_a_job_and_only_its_owner_reads_it(self):
        with patch.object(prompts, "translate", return_value="Texto traducido.") as translate:
            status, out = prompts.translation_request(_CLAVE, _ANA)
            translate.assert_not_called()
            self.assertEqual((status, out["estado"]), (200, "trabajando"))
            self.assertEqual(admin_jobs.state(out["lectura"], _ANA), (200, {"estado": "trabajando"}))
            self.assertEqual(jobs.run(self.deferred[0]), "done")
            translate.assert_called_once()
        status, item = admin_jobs.state(out["lectura"], _ANA)
        self.assertEqual((status, item["texto_es"]), (200, "Texto traducido."))
        self.assertEqual(admin_jobs.state(out["lectura"], _LUIS)[0], 404, "another account's job")
        other = jobs.submit("referral.read", "tok-of-an-order-1234")
        self.assertEqual(admin_jobs.state(other["public_id"], _ANA)[0], 404, "not a staff job")

    def test_two_accounts_translating_the_same_prompt_each_get_their_job(self):
        a = prompts.translation_request(_CLAVE, _ANA)[1]
        b = prompts.translation_request(_CLAVE, _LUIS)[1]
        self.assertNotEqual(a["lectura"], b["lectura"])

    def test_a_save_that_is_refused_answers_its_status_through_the_job(self):
        status, out = prompts.save_request(_CLAVE, _ANA, texto_es="Algo nuevo.")
        self.assertEqual(out["estado"], "trabajando")
        jobs.run(self.deferred[0])
        status, body = admin_jobs.state(out["lectura"], _ANA)
        self.assertEqual(status, 409, "no aligned translation base: the same 409 as in the request")
        self.assertIn("error", body)

    def test_a_save_of_the_english_text_goes_through_the_job(self):
        texto = prompts.detail(_CLAVE)["texto_en"]
        out = prompts.save_request(_CLAVE, _ANA, texto_en=texto)[1]
        jobs.run(self.deferred[0])
        status, body = admin_jobs.state(out["lectura"], _ANA)
        self.assertEqual((status, body["ok"]), (200, True))

    def test_the_knowledge_properties_are_a_job(self):
        status, out = admin_content.knowledge_properties_request({"content": "Vacunación antigripal 2026."}, _ANA)
        self.assertEqual(out["estado"], "trabajando")
        jobs.run(self.deferred[0])
        status, body = admin_jobs.state(out["lectura"], _ANA)
        self.assertEqual(status, 200)
        self.assertTrue(body["properties"]["title"])

    def test_with_the_queue_full_the_staff_is_told_to_try_again(self):
        with _env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"):
            jobs.submit("referral.read", "tok-of-an-order-1234")
            status, body = prompts.translation_request(_CLAVE, _ANA)
        self.assertEqual((status, body["error"]), (503, "ocupado"))


class InlineTest(_Base):
    def test_without_the_worker_the_answer_is_the_work_itself(self):
        status, body = admin_content.knowledge_properties_request({"content": "Vacunación antigripal 2026."}, _ANA)
        self.assertEqual(status, 200)
        self.assertTrue(body["properties"]["title"])
        with patch.object(prompts, "translate", return_value="Texto traducido."):
            status, item = prompts.translation_request(_CLAVE, _ANA)
        self.assertEqual((status, item["texto_es"]), (200, "Texto traducido."))
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM job_results")
            self.assertEqual(cur.fetchone()["n"], 0)


if __name__ == "__main__":
    unittest.main()
