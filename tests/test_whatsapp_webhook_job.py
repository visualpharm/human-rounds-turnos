"""The WhatsApp webhook answers at once and the message is the background job `whatsapp.message` (owner,
2026-11-30: heavy work never in the web process; spec stage 2, B3).

Meta waits for the HTTP 200 of the webhook; before, the whole chain ran first (media download, the order
reading, the chat turn, the reply: minutes). Now the request checks the signature, records the message
ids (`whatsapp_seen`: a message Meta delivers twice is processed once — with or without the worker), reads
the statuses of our own messages, and — where the heavy-queue worker runs — puts each sender's part of the
envelope in the file store and queues one job per sender, in order (procrastinate's `lock`, named by an
HMAC of the number). The job processes it exactly as the request did. A store that does not answer is a
503 and the ids are released, so Meta delivers again; a full queue never drops a patient's message.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_whatsapp_webhook_job.py
"""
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

from app.core import config, db, file_store, jobs  # noqa: E402
from app.modules.chat import whatsapp_chat, whatsapp_chat_router  # noqa: E402
from app.notifications import otp_send  # noqa: E402

import _dbtest  # noqa: E402

config.ENV_PATH = ""
_db = _dbtest.PerModuleDb("sana_turnos_test_whatsapp_webhook_job")
_SECRET = {"X-Webhook-Secret": "fixture-secret"}


def _meta(*messages, statuses=()):
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp",
        "messages": [{"from": tel, "id": mid, "type": "text", "text": {"body": text}} for tel, mid, text in messages],
        "statuses": list(statuses)}}]}]}


def _waha(mid, tel="5492255000001", text="hola"):
    return {"event": "message", "session": "s", "payload": {
        "id": mid, "from": f"{tel}@c.us", "fromMe": False, "body": text, "hasMedia": False}}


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
            cur.execute("DELETE FROM whatsapp_seen")
        self.addCleanup(config._reset_cache_para_tests)
        _env.set_env(self, TURNOS_WA_WEBHOOK_SECRET="fixture-secret", META_WA_APP_SECRET=None,
                     ENABLED_MODULES="turnos,chat", TURNOS_WA_FORWARD_URL=None, TURNOS_DEMO=None)
        config._reset_cache_para_tests()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kept_dir = Path(self.tmp.name) / "whatsapp"
        self.enterContext(patch.object(whatsapp_chat, "WHATSAPP_DIR", str(self.kept_dir)))
        self.processed = []
        self.enterContext(patch.object(whatsapp_chat, "_procesar_mensaje",
                                       side_effect=lambda msg: self.processed.append((msg["from"], msg["body"]))))
        app = FastAPI()
        app.include_router(whatsapp_chat_router.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.deferred = []

    def _defer(self, job_result_id, conn, lock=None):
        self.deferred.append((job_result_id, lock))
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))

    def _post(self, body):
        return self.client.post("/api/whatsapp/webhook", json=body, headers=_SECRET)

    def _kept(self):
        return sorted(os.listdir(self.kept_dir)) if self.kept_dir.is_dir() else []


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_webhook_answers_at_once_and_the_job_processes_the_message(self):
        answer = self._post(_meta(("5492255000001", "wamid.A1", "quiero un turno")))
        self.assertEqual((answer.status_code, answer.json()), (200, {"ok": True}))
        self.assertEqual(self.processed, [], "nothing processed in the request")
        self.assertEqual(len(self.deferred), 1)
        self.assertEqual(len(self._kept()), 1, "the sender's part of the envelope waits in the store")
        self.assertEqual(jobs.run(self.deferred[0][0]), "done")
        self.assertEqual(self.processed, [("5492255000001", "quiero un turno")])
        self.assertEqual(self._kept(), [])

    def test_a_message_delivered_twice_is_processed_once(self):
        for _ in range(2):
            self.assertEqual(self._post(_meta(("5492255000001", "wamid.A2", "hola"))).status_code, 200)
            self.assertEqual(self._post(_waha("waha-id-2")).status_code, 200)
        self.assertEqual(len(self.deferred), 2, "one job per message, the repeats dropped")
        for job_result_id, _lock in self.deferred:
            jobs.run(job_result_id)
        self.assertEqual(sorted(self.processed), [("5492255000001", "hola"), ("5492255000001", "hola")])

    def test_each_sender_is_its_own_job_and_one_sender_keeps_its_order(self):
        self._post(_meta(("5492255000001", "wamid.B1", "uno"), ("5492255000002", "wamid.B2", "otro")))
        self._post(_meta(("5492255000001", "wamid.B3", "dos")))
        locks = [lock for _id, lock in self.deferred]
        self.assertEqual(len(locks), 3)
        self.assertEqual(locks[0], locks[2], "the same sender: one lock, so procrastinate runs them in order")
        self.assertNotEqual(locks[0], locks[1])
        self.assertNotIn("5492255000001", locks[0], "the number is never the lock in clear")
        for job_result_id, _lock in self.deferred:
            jobs.run(job_result_id)
        self.assertEqual(self.processed, [("5492255000001", "uno"), ("5492255000002", "otro"),
                                          ("5492255000001", "dos")])

    def test_statuses_are_read_in_the_request_only(self):
        status = {"id": "wamid.OUT", "status": "delivered", "timestamp": "1700000000", "recipient_id": "1"}
        with patch.object(otp_send, "meta_registrar_estados", return_value=0) as estados:
            self._post(_meta(("5492255000001", "wamid.C1", "hola"), statuses=[status]))
            estados.assert_called_once()
            jobs.run(self.deferred[0][0])
            estados.assert_called_once()
        self.assertEqual(self.processed, [("5492255000001", "hola")])

    def test_with_the_store_down_meta_is_asked_to_deliver_again(self):
        with patch.object(file_store.Area, "put", side_effect=file_store.Unavailable("down")):
            answer = self._post(_meta(("5492255000001", "wamid.D1", "hola")))
        self.assertEqual(answer.status_code, 503)
        self.assertEqual(self.deferred, [])
        self.assertEqual(self._post(_meta(("5492255000001", "wamid.D1", "hola"))).status_code, 200)
        self.assertEqual(len(self.deferred), 1, "the id was released: the second delivery is queued")

    def test_a_full_queue_never_drops_a_patients_message(self):
        with _env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"):
            jobs.submit("referral.read", "tok-of-an-order-1234")
            self._post(_meta(("5492255000001", "wamid.E1", "hola")))
        self.assertEqual(len(self.deferred), 2)
        jobs.run(self.deferred[1][0])
        self.assertEqual(self.processed, [("5492255000001", "hola")])

    def test_an_envelope_left_behind_and_old_ids_are_swept(self):
        self.kept_dir.mkdir(parents=True)
        old, fresh = self.kept_dir / "old-token-0000000000.json", self.kept_dir / "new-token-0000000000.json"
        old.write_bytes(b"{}")
        fresh.write_bytes(b"{}")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(whatsapp_chat.purge_leftovers(), 1)
        self.assertEqual(self._kept(), ["new-token-0000000000.json"])
        self._post(_meta(("5492255000001", "wamid.F1", "hola")))
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE whatsapp_seen SET seen_at = now() - interval '8 days'")
            conn.commit()
        self.assertEqual(whatsapp_chat.purge_seen(), 1)


class InlineTest(_Base):
    def test_without_the_worker_the_message_is_processed_in_the_request_once(self):
        for _ in range(2):
            self.assertEqual(self._post(_meta(("5492255000001", "wamid.G1", "hola"))).status_code, 200)
        self.assertEqual(self.processed, [("5492255000001", "hola")])
        self.assertEqual(self._kept(), [])


if __name__ == "__main__":
    unittest.main()
