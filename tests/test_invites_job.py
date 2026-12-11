"""The invitation by email of a selection of doctors as the staff job `invites.send` (owner, 2026-11-30:
heavy work never in the web process; spec stage 4, C5): up to 200 doctors, one email each (8 s apiece),
held the request for up to half an hour. Where the heavy-queue worker runs the request asks the job and
answers «trabajando»; the job tells its progress and answers what the request did, in the request's
language. The other actions on a selection stay in the request.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_invites_job.py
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

from app.admin_panel import admin_users  # noqa: E402
from app.admin_panel.native_json import ApiError  # noqa: E402
from app.core import admin_jobs, db, db_accounts, i18n, jobs  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_invites_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin", "permisos": {"usuarios"}}
_BODY = {"medico_ids": ["m1", "m2"]}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class InvitesJobTest(unittest.TestCase):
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

    def test_the_invitation_is_a_job_in_the_language_of_the_request(self):
        self._queued()
        seen = {}

        def bulk(action, body, identity=None):
            seen.update(action=action, lang=i18n.active(), identity=identity)
            return {"ok": True, "resultados": [], "completados": 2, "errores": 0}

        lang, token = i18n.bind_lang("en")
        try:
            with patch.object(admin_users, "bulk_action", side_effect=bulk) as action:
                status, out = admin_users.bulk_action_request("invite", _BODY, _ANA)
                action.assert_not_called()
        finally:
            i18n.unbind(token)
        self.assertEqual((status, out["estado"]), (200, "trabajando"))
        with patch.object(admin_users, "bulk_action", side_effect=bulk):
            jobs.run(self.deferred[0])
        self.assertEqual((seen["action"], seen["lang"]), ("invite", "en"))
        self.assertEqual(seen["identity"]["permisos"], ["usuarios"], "a set travels as a sorted list")
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA)[1]["completados"], 2)

    def test_a_refused_invitation_answers_its_status_through_the_job(self):
        self._queued()
        with patch.object(admin_users, "bulk_action", side_effect=ApiError({"error": "Seleccioná al menos un médico."}, status=400)):
            out = admin_users.bulk_action_request("invite", {"medico_ids": []}, _ANA)[1]
            jobs.run(self.deferred[0])
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA), (400, {"error": "Seleccioná al menos un médico."}))

    def test_the_other_actions_and_no_worker_answer_in_the_request(self):
        self._queued()
        with patch.object(admin_users, "bulk_action", return_value={"ok": True}) as action:
            self.assertEqual(admin_users.bulk_action_request("reset-2fa", _BODY, _ANA), (200, {"ok": True}))
            action.assert_called_once()
        self.assertEqual(self.deferred, [])


if __name__ == "__main__":
    unittest.main()
