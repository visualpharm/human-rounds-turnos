"""The first attempt to send a change to HSI as the background job `hsi.attempt`, and «Reintentar HSI» as
the staff job `hsi.retry` (owner, 2026-11-30: heavy work never in the web process; spec stage 4, C3-HSI).

Every change of an appointment that reaches the EMR is written to the durable journal (`hsi_outbox`,
«pendiente») before any network call; the request then made the first attempt itself — up to six HSI calls
× 30 s for an approval. Where the heavy-queue worker runs, `hsi_journal.first_attempt` asks the job instead
and the request answers with the change «pendiente» (the journal's own retry and the panel's sync status
take it from there). «Reintentar HSI» answers the same as before through `GET /api/admin/trabajos/<id>`.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_hsi_first_attempt_job.py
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
from app.modules.turnos import booking_emr, hsi_journal  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_hsi_first_attempt_job",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_ANA = {"usuario": "ana", "rol": "admin"}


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
            conn.commit()
        self.replay_item = self.enterContext(patch.object(hsi_journal, "replay_item", return_value={"state": "confirmed"}))
        self.replay = self.enterContext(patch.object(hsi_journal, "replay", return_value=0))
        self.moves = self.enterContext(patch.object(hsi_journal, "replay_unlinked_move"))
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

    def test_the_first_attempt_of_an_item_is_a_job(self):
        self.assertIsNone(hsi_journal.first_attempt(41))
        self.replay_item.assert_not_called()
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.replay_item.assert_called_once_with(41)

    def test_the_next_due_item_and_an_unlinked_move_are_jobs_too(self):
        hsi_journal.first_attempt()
        hsi_journal.first_attempt()  # the same job while it waits
        with patch("app.modules.turnos.booking_requests_store.get_booking_request", return_value={"id": 7}):
            hsi_journal.first_attempt(move_row={"id": 7})
            self.assertEqual(len(self.deferred), 2)
            self.replay.assert_not_called()
            self.moves.assert_not_called()
            for job_result_id in self.deferred:
                jobs.run(job_result_id)
        self.replay.assert_called_once_with(limit=1)
        self.moves.assert_called_once_with({"id": 7})

    def test_the_retry_is_a_staff_job_with_its_own_answer(self):
        with patch.object(booking_emr, "_retry_hsi_core", return_value=(502, {"error": "hsi_no_confirmo"})) as core:
            status, out = booking_emr.retry_request(55, _ANA)
            core.assert_not_called()
            self.assertEqual(out["estado"], "trabajando")
            jobs.run(self.deferred[0])
            core.assert_called_once_with(55)
        self.assertEqual(admin_jobs.state(out["lectura"], _ANA), (502, {"error": "hsi_no_confirmo"}))


class InlineTest(_Base):
    def test_without_the_worker_the_attempt_is_made_in_the_request(self):
        self.assertEqual(hsi_journal.first_attempt(41), {"state": "confirmed"})
        hsi_journal.first_attempt()
        hsi_journal.first_attempt(move_row={"id": 7})
        self.replay_item.assert_called_once_with(41)
        self.replay.assert_called_once_with(limit=1)
        self.moves.assert_called_once_with({"id": 7})
        with patch.object(booking_emr, "_retry_hsi_core", return_value=(200, {"ok": True})):
            self.assertEqual(booking_emr.retry_request(55, _ANA), (200, {"ok": True}))


if __name__ == "__main__":
    unittest.main()
