"""The reading of an order as the background job `referral.read` (owner, 2026-11-30: heavy work never in
the web process; Ivan's hub: the wizard polls «Leyendo tu orden…» for up to a minute, then goes on).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) the upload answers at once «leyendo», the job
reads, `GET /api/analyze-order/<token>` answers the reading; a request created meanwhile enters the
queue «to be read» and is never read in the request; the reprocess takes the job's reading from the
content cache instead of paying for a second one. Without a worker everything is as before.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_referral_read_job.py
"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.ai import ai_health, ai_referral  # noqa: E402
from app.core import db, db_booking, jobs, referral_storage  # noqa: E402
from app.modules.turnos import booking_create, booking_referrals, booking_requests  # noqa: E402

import _dbtest  # noqa: E402
import _wait  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_referral_read_job")
_JPEG = b"\xff\xd8\xff\xe0" + b"synthetic order for the job" * 6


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
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(booking_requests, "REFERRALS_DIR", str(Path(self.tmp.name) / "ordenes")))
        # The content cache of readings: this test's own, never the tree's.
        self.enterContext(_env.patched_env(TURNOS_ORDEN_ANALYSIS_CACHE_DIR=str(Path(self.tmp.name) / "cache")))
        self.deferred = []

    def _defer(self, job_result_id, conn):
        self.deferred.append(job_result_id)
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_upload_answers_at_once_and_the_poll_gets_the_reading(self):
        with patch.object(ai_referral, "analyze_referral_3pass", wraps=ai_referral.analyze_referral_3pass) as read:
            token, ai_json, available = booking_referrals.analyze_referral_bytes(
                _JPEG, "image/jpeg", "o.jpg", "cardiologia", wait=False)
            self.assertEqual((ai_json, available), (None, None))
            read.assert_not_called()
            self.assertEqual(booking_referrals.reading_state(token),
                             (200, {"ok": True, "token": token, "estado": "leyendo"}))
            self.assertEqual(jobs.run(self.deferred[0]), "done")
            read.assert_called_once()
        status, body = booking_referrals.reading_state(token)
        self.assertEqual((status, body["estado"]), (200, "listo"))
        self.assertIsInstance(body["ai"], dict)
        self.assertEqual(booking_referrals._load_pending(token)["ai"], body["ai"])

    def test_a_reading_that_failed_is_never_an_error_for_the_patient(self):
        token, _ai, _ok = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg", wait=False)
        referral_storage.discard_meta(token)  # the token expired before the worker took it
        self.assertEqual(jobs.run(self.deferred[0]), "failed")
        status, body = booking_referrals.reading_state(token)
        self.assertEqual((status, body["estado"], body["ia_disponible"]), (200, "listo", False))
        self.assertEqual(body["ai"]["verdict"], "pendiente_ia")

    def test_chat_and_mcp_wait_for_the_job(self):
        def worker():
            _wait.until(lambda: self.deferred, "the reading deferred")  # the request is waiting by now or soon
            jobs.run(self.deferred[0])
        threading.Thread(target=worker, daemon=True).start()
        with patch.object(booking_referrals, "_POLL_S", 0.1):
            _token, ai_json, available = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg")
        self.assertTrue(available)
        self.assertNotEqual(ai_json["verdict"], "pendiente_ia")

    def test_chat_and_mcp_go_on_as_to_be_read_after_the_wait(self):
        with patch.object(booking_referrals, "_WAIT_S", 0.2), patch.object(booking_referrals, "_POLL_S", 0.05):
            _token, ai_json, available = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg")
        self.assertEqual((ai_json["verdict"], available), ("pendiente_ia", False))

    def test_a_request_created_while_reading_is_never_read_in_the_request(self):
        token, _ai, _ok = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg", wait=False)
        sid = db_booking.create_booking_request("20777001", "Lee", "Despues", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", "image/jpeg")
        b = SimpleNamespace(sid=sid, body={"orden_token": token}, dni="20777001", nombre="Lee", apellido="Despues",
                            servicio_id="cardiologia")
        with patch.object(ai_referral, "analyze_referral_3pass") as read:
            booking_create._step_referral(b)
            booking_create._step_referral_file(b)
            booking_create._step_analysis(b)
        read.assert_not_called()
        self.assertEqual(db_booking.get_booking_request(sid)["ai_json"]["verdict"], "pendiente_ia")

    def test_the_reprocess_takes_the_jobs_reading_from_the_cache(self):
        token, _ai, _ok = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg", "cardiologia",
                                                                    wait=False)
        real_reading = {"verdict": "parece_correcta", "pases": [{"n": 1}], "modelo": "provider/model",
                        "campos": {}, "documento": {"es_orden": True}}
        with patch.object(ai_referral, "analyze_referral_3pass", return_value=dict(real_reading)):
            jobs.run(self.deferred[0])  # the job read it (a real reading, so it is cached by content)
        sid = db_booking.create_booking_request("20777002", "Del", "Cache", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", "image/jpeg")
        key = referral_storage.final_key(sid, "jpg")
        referral_storage.put(key, _JPEG, "image/jpeg")
        db_booking.set_referral(sid, referral_storage.local_path(key), "image/jpeg", orden_key=key)
        db_booking.save_ai(sid, ai_referral.pending_ai_3pass())
        with patch.object(ai_health, "available", return_value=True), \
                patch.object(ai_referral, "analyze_referral_3pass") as read:
            self.assertGreaterEqual(ai_health.reprocess_pending(), 1)
        read.assert_not_called()
        self.assertNotEqual(db_booking.get_booking_request(sid)["ai_json"]["verdict"], "pendiente_ia")


class InlineTest(_Base):
    def test_without_a_worker_the_reading_is_in_the_request_and_no_job_is_written(self):
        with _env.patched_env(TURNOS_QUEUE_WORKER=None):
            token, ai_json, available = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg",
                                                                                wait=False)
        self.assertTrue(available)
        self.assertIsInstance(ai_json, dict)
        self.assertIsNone(jobs.status_of("referral.read", token))
        self.assertEqual(booking_referrals.reading_state(token)[1]["estado"], "listo")

    def test_a_worker_without_a_heavy_process_reads_in_the_request(self):
        # TURNOS_WORKER_GROUPS=periodic:1 (the rollback of the heavy process): the worker runs the sweeps only.
        with _env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS="periodic:1"):
            token, ai_json, available = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg",
                                                                                wait=False)
        self.assertTrue(available)
        self.assertIsNone(jobs.status_of("referral.read", token))

    def test_an_unknown_or_malformed_token_is_404(self):
        self.assertEqual(booking_referrals.reading_state("no-such-token")[0], 404)
        self.assertEqual(booking_referrals.reading_state("../x")[0], 404)


class RouteTest(_Base):
    def test_the_poll_route(self):
        from fastapi.testclient import TestClient
        from app import main
        client = TestClient(main.app)
        self.assertEqual(client.get("/api/analyze-order/no-such-token").status_code, 404)
        with _env.patched_env(TURNOS_QUEUE_WORKER=None):
            token, _ai, _ok = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "o.jpg", wait=False)
        r = client.get(f"/api/analyze-order/{token}")
        self.assertEqual((r.status_code, r.json()["estado"]), (200, "listo"))


if __name__ == "__main__":
    unittest.main()
