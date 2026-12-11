"""Every notice about a request leaves through the outbox (spec stage 3, C2 and C3 letters): the
cancellation (email and WhatsApp), the move (the confirmation email and the move's WhatsApp), the rejection
(email and, with a remedy, WhatsApp) and the waitlist's offer of a sooner appointment (email). Where the
heavy-queue worker runs none of them waits for a provider in the request; the job sends each.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_notice_outbox_paths.py
"""
import os
import sys
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, db_accounts, db_booking, jobs  # noqa: E402
from app.notifications import mail, otp_send  # noqa: E402
from app.notifications import send  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_notice_outbox_paths",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_DNI = "30777222"


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason
    _env.set_env_for_module(TURNOS_PUBLIC_ORIGIN="https://example.health.invalid")


def tearDownModule():
    _db.tear_down()


class QueuedPathsTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM notice_outbox")
            conn.commit()
        self.enterContext(patch.object(db_accounts, "get_user",
                                       side_effect=lambda dni: {"dni": dni, "email": "ana@example.invalid"}))
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        self.deferred = []
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))
        self.enterContext(patch.object(otp_send, "notificacion_permitida", return_value=True))
        self.mail = self.enterContext(patch.object(mail, "deliver", return_value=mail.SENT))
        self.wa = self.enterContext(patch.object(otp_send, "enviar_notificacion", return_value=True))

    def _row(self):
        sid = db_booking.create_booking_request(_DNI, "Ana", "Paz", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", None)
        return dict(db_booking.get_booking_request(sid), contacto="+5492255000222",
                    turno_dt=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc))

    def _channels(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT channel, request_id FROM notice_outbox ORDER BY id")
            return [(r["channel"], r["request_id"]) for r in cur.fetchall()]

    def _nothing_sent_yet_then_all(self, expected_mail, expected_wa):
        self.mail.assert_not_called()
        self.wa.assert_not_called()
        for job_result_id in list(self.deferred):
            jobs.run(job_result_id)
        self.assertEqual((self.mail.call_count, self.wa.call_count), (expected_mail, expected_wa))

    def test_the_cancellation(self):
        row = self._row()
        send.notify_cancelled(row)
        self.assertEqual(self._channels(), [("email", row["id"]), ("whatsapp", row["id"])])
        self._nothing_sent_yet_then_all(1, 1)

    def test_the_move(self):
        row = self._row()
        send.notify_rescheduled(row)
        self.assertEqual(self._channels(), [("email", row["id"]), ("whatsapp", row["id"])])
        self._nothing_sent_yet_then_all(1, 1)

    def test_the_rejection_and_its_remedy(self):
        row = self._row()
        with patch.object(send, "_turnos_remedies", None):
            send.notify_rejected(row)
        remedies = SimpleNamespace(whatsapp_text=lambda *a, **k: "Te ofrecemos otro turno.")
        with patch.object(send, "_turnos_remedies", remedies):
            send._whatsapp_rejection(row, {"titulo": "Otro turno"}, "Ana", "Cardiología", "es")
        self.assertEqual(self._channels(), [("email", row["id"]), ("whatsapp", row["id"])])
        self._nothing_sent_yet_then_all(1, 1)

    def test_the_offer_of_a_sooner_appointment(self):
        cand = {"id": 991, "email": "luis@example.invalid", "servicio_id": "cardiologia",
                "centro_slug": "hospital-pinamar", "dni": "30777333"}
        send.notify_offer(cand, datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc), "tok-offer-1")
        self.assertEqual(self._channels(), [("email", None)], "a waitlist entry is not a request")
        self._nothing_sent_yet_then_all(1, 0)


if __name__ == "__main__":
    unittest.main()
