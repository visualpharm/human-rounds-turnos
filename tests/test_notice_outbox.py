"""The patient's notices through an outbox: `notice_outbox` and the background job `notice.send` (owner,
2026-11-30: heavy work never in the web process; spec stage 3, C1).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) a notice (the email «we got your request», the
confirmation's email and WhatsApp) is built in the request as before and written to `notice_outbox`; the
job sends it. A provider failure is tried again later (the relay asks the notices due again every
minute) instead of being lost; a notice the configuration keeps from leaving (no provider, mail off) is
not retried; after the last attempt it is failed. The notices of one request leave in the order they were
written: one lock per request, and a later one waits while an earlier one is still to be sent. What was
sent is blanked. Without a worker everything is as before: sent in the request, nothing written.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_notice_outbox.py
"""
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, db_accounts, db_booking, jobs  # noqa: E402
from app.notifications import mail, otp_send, outbox  # noqa: E402
from app.notifications import send  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_notice_outbox",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_DNI = "30777111"


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason
    _env.set_env_for_module(TURNOS_PUBLIC_ORIGIN="https://example.health.invalid")


def tearDownModule():
    _db.tear_down()


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM notice_outbox")
            conn.commit()
        self.enterContext(patch.object(db_accounts, "get_user",
                                       side_effect=lambda dni: {"dni": dni, "email": "ana@example.invalid"}))
        self.deferred = []

    def _defer(self, job_result_id, conn, lock=None):
        self.deferred.append((job_result_id, lock))
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))

    def _request(self):
        sid = db_booking.create_booking_request(_DNI, "Ana", "Paz", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", None)
        return db_booking.get_booking_request(sid)

    def _outbox(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, request_id, seq, channel, state, attempts, payload, "
                        "next_at > now() AS later FROM notice_outbox ORDER BY id")
            return cur.fetchall()

    def _due_now(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE notice_outbox SET next_at = now() - interval '1 second'")
            conn.commit()


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_notice_is_written_in_the_request_and_the_job_sends_it(self):
        row = self._request()
        with patch.object(mail, "deliver", return_value=mail.SENT) as deliver:
            send.notify_received(row)
            deliver.assert_not_called()
            n, = self._outbox()
            self.assertEqual((n["request_id"], n["seq"], n["channel"], n["state"]), (row["id"], 1, "email", "queued"))
            self.assertEqual(self.deferred[0][1], f"notice:{row['id']}")
            self.assertEqual(jobs.run(self.deferred[0][0]), "done")
            deliver.assert_called_once()
            self.assertEqual(deliver.call_args.args[0], "ana@example.invalid")
        n, = self._outbox()
        self.assertEqual((n["state"], n["payload"]), ("sent", {}), "what was sent is blanked")

    def test_a_failure_is_tried_again_later_and_a_skip_is_not(self):
        row = self._request()
        send.notify_received(row)
        with patch.object(mail, "deliver", return_value=mail.FAILED):
            jobs.run(self.deferred[0][0])
        n, = self._outbox()
        self.assertEqual((n["state"], n["attempts"], n["later"]), ("queued", 1, True))
        self.assertEqual(outbox.relay(), 0, "not due yet")
        self._due_now()
        self.assertEqual(outbox.relay(), 1)
        self.assertEqual(outbox.relay(), 0, "already asked: one job per notice")
        with patch.object(mail, "deliver", return_value=mail.SENT):
            jobs.run(self.deferred[-1][0])
        self.assertEqual(self._outbox()[0]["state"], "sent")
        send.notify_received(row)
        with patch.object(mail, "deliver", return_value=mail.SKIPPED):
            jobs.run(self.deferred[-1][0])
        self.assertEqual((self._outbox()[1]["state"], self._outbox()[1]["payload"]), ("skipped", {}))

    def test_after_the_last_attempt_the_notice_is_failed(self):
        row = self._request()
        send.notify_received(row)
        with patch.object(mail, "deliver", return_value=mail.FAILED):
            for _ in range(outbox.MAX_ATTEMPTS):
                jobs.run(self.deferred[-1][0])
                self._due_now()
                outbox.relay()
        n, = self._outbox()
        self.assertEqual((n["state"], n["attempts"], n["payload"]), ("failed", outbox.MAX_ATTEMPTS, {}))

    def test_a_later_notice_waits_while_an_earlier_one_of_the_request_is_to_be_sent(self):
        row = self._request()
        send.notify_received(row)
        with patch.object(otp_send, "notificacion_permitida", return_value=False):
            send.notify_approved(row)
        first, second = self._outbox()
        self.assertEqual((first["seq"], second["seq"]), (1, 2))
        with patch.object(mail, "deliver", return_value=mail.FAILED):
            jobs.run(self.deferred[0][0])
        with patch.object(mail, "deliver", return_value=mail.SENT) as deliver:
            jobs.run(self.deferred[1][0])
            deliver.assert_not_called()
            self.assertEqual(self._outbox()[1]["state"], "queued", "held behind the first")
            self._due_now()
            outbox.relay()
            for job_result_id, _lock in self.deferred[2:]:
                jobs.run(job_result_id)
        self.assertEqual([n["state"] for n in self._outbox()], ["sent", "sent"])
        self.assertEqual([c.args[1].startswith("Recibimos") for c in deliver.call_args_list], [True, False],
                         "received before confirmed")

    def test_the_whatsapp_confirmation_goes_through_the_outbox_too(self):
        row = dict(self._request(), contacto="+5492255000111",
                   turno_dt=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc))
        with patch.object(otp_send, "notificacion_permitida", return_value=True), \
                patch.object(otp_send, "enviar_notificacion", return_value=True) as wa, \
                patch.object(mail, "deliver", return_value=mail.SENT):
            send.notify_approved(row)
            wa.assert_not_called()
            self.assertEqual([n["channel"] for n in self._outbox()], ["email", "whatsapp"])
            for job_result_id, _lock in list(self.deferred):
                jobs.run(job_result_id)
            wa.assert_called_once()
        self.assertEqual([n["state"] for n in self._outbox()], ["sent", "sent"])

    def test_old_rows_are_removed(self):
        send.notify_received(self._request())
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE notice_outbox SET created_at = now() - interval '31 days'")
            conn.commit()
        self.assertEqual(outbox.purge(), 1)
        self.assertEqual(self._outbox(), [])


class InlineTest(_Base):
    def test_without_the_worker_the_notice_is_sent_in_the_request_and_nothing_is_written(self):
        with patch.object(mail, "deliver", return_value=mail.SENT) as deliver:
            send.notify_received(self._request())
            deliver.assert_called_once()
        self.assertEqual(self._outbox(), [])


if __name__ == "__main__":
    unittest.main()
