"""Dictation as the background job `voice.transcribe` (owner, 2026-11-30: heavy work never in the web
process; spec stage 2, B5).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) the recording goes to the file store for
seconds, the upload answers at once «transcribiendo» with a token, the job cleans the audio (ffmpeg),
sends it to the transcription service and removes it, and `GET /api/chat/transcribe/<token>` answers what
the request answered before (the text, «no speech», «could not transcribe»). The row lives minutes.
Without a worker everything is as before.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_voice_job.py
"""
import base64
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import db, jobs  # noqa: E402
from app.modules.chat import voice, voice_router  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_voice_job")
_AUDIO = {"audio": {"mime": "audio/webm", "data_b64": base64.b64encode(b"a recorded phrase").decode()}}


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
        voice._HITS.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kept_dir = Path(self.tmp.name) / "voz"
        self.enterContext(patch.object(voice, "VOICE_DIR", str(self.kept_dir)))
        self.enterContext(patch.object(voice, "_fake", return_value=False))
        self.enterContext(patch.object(voice.ai_policy, "voice_enabled", return_value=True))
        self.enterContext(_env.patched_env(FAL_KEY="fal-test-key"))
        self.enterContext(patch.object(voice, "_prepare_audio", side_effect=lambda data, mime: (data, mime)))
        self.fal = self.enterContext(patch.object(voice, "_fal_transcribe", return_value="me duele la cabeza"))
        app = FastAPI()
        app.include_router(voice_router.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.deferred = []

    def _defer(self, job_result_id, conn):
        self.deferred.append(job_result_id)
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))

    def _kept(self):
        return sorted(os.listdir(self.kept_dir)) if self.kept_dir.is_dir() else []

    def _rows(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, state, extract(epoch FROM expires_at - created_at)::int AS life, "
                        "result_json FROM job_results ORDER BY id")
            return cur.fetchall()


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_upload_answers_at_once_and_the_poll_gets_the_text(self):
        j = self.client.post("/api/chat/transcribe", json=_AUDIO).json()
        self.assertEqual(j["estado"], "transcribiendo")
        token = j["lectura"]
        self.fal.assert_not_called()
        self.assertEqual(len(self._kept()), 1, "the recording waits in the store")
        waiting = self.client.get(f"/api/chat/transcribe/{token}")
        self.assertEqual((waiting.status_code, waiting.json()["estado"], waiting.headers.get("retry-after")),
                         (200, "transcribiendo", "1"))
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.fal.assert_called_once()
        ready = self.client.get(f"/api/chat/transcribe/{token}")
        self.assertEqual((ready.status_code, ready.json()), (200, {"texto": "me duele la cabeza"}))
        self.assertEqual(self._kept(), [], "the recording is gone once transcribed")
        row, = self._rows()
        self.assertLessEqual(int(row["life"]), 15 * 60)
        self.assertNotIn("args", row["result_json"])

    def test_no_speech_and_a_service_failure_answer_as_before(self):
        self.fal.return_value = ""
        token = self.client.post("/api/chat/transcribe", json=_AUDIO).json()["lectura"]
        jobs.run(self.deferred[-1])
        answer = self.client.get(f"/api/chat/transcribe/{token}")
        self.assertEqual((answer.status_code, answer.json()["error"]), (422, "sin_voz"))
        self.fal.side_effect = OSError("down")
        token = self.client.post("/api/chat/transcribe", json=_AUDIO).json()["lectura"]
        jobs.run(self.deferred[-1])
        answer = self.client.get(f"/api/chat/transcribe/{token}")
        self.assertEqual((answer.status_code, answer.json()["error"]), (502, "transcripcion"))

    def test_without_a_key_nothing_is_queued(self):
        with _env.patched_env(FAL_KEY=None):
            answer = self.client.post("/api/chat/transcribe", json=_AUDIO)
        self.assertEqual((answer.status_code, answer.json()["error"]), (503, "voz_no_configurada"))
        self.assertEqual((self._rows(), self._kept()), ([], []))

    def test_a_full_queue_or_a_job_that_ran_out_of_time_could_not_transcribe(self):
        with _env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"):
            jobs.submit("referral.read", "tok-of-an-order-1234")
            answer = self.client.post("/api/chat/transcribe", json=_AUDIO)
        self.assertEqual((answer.status_code, answer.json()["error"]), (502, "transcripcion"))
        self.assertEqual(self._kept(), [])
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
        token = self.client.post("/api/chat/transcribe", json=_AUDIO).json()["lectura"]
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE job_results SET state='failed', error_code='timeout'")
        answer = self.client.get(f"/api/chat/transcribe/{token}")
        self.assertEqual((answer.status_code, answer.json()["error"]), (502, "transcripcion"))

    def test_an_unknown_token_or_another_kind_of_job_is_404(self):
        self.assertEqual(self.client.get("/api/chat/transcribe/" + "x" * 22).status_code, 404)
        jobs.submit("referral.read", "tok-of-an-order-1234")
        self.assertEqual(self.client.get("/api/chat/transcribe/tok-of-an-order-1234").status_code, 404)

    def test_a_recording_left_behind_is_swept(self):
        self.kept_dir.mkdir(parents=True)
        old, fresh = self.kept_dir / "old-token-0000000000", self.kept_dir / "new-token-0000000000"
        old.write_bytes(b"x")
        fresh.write_bytes(b"x")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(voice.purge_leftovers(), 1)
        self.assertEqual(self._kept(), ["new-token-0000000000"])


class InlineTest(_Base):
    def test_without_the_worker_the_text_comes_in_the_answer_and_nothing_is_kept(self):
        answer = self.client.post("/api/chat/transcribe", json=_AUDIO)
        self.assertEqual((answer.status_code, answer.json()), (200, {"texto": "me duele la cabeza"}))
        self.assertEqual((self._rows(), self._kept()), ([], []))


if __name__ == "__main__":
    unittest.main()
