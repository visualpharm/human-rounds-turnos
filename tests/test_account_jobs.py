"""The verification code on WhatsApp and the password recovery as background jobs `otp.send` and
`account.recover` (owner, 2026-11-30: heavy work never in the web process; spec stage 3, C4).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1): `POST /api/account/otp/send` checks what it
always checked (the number, the purpose, the cooldown, the per-address limit) and asks the job, which
creates the code and sends it — the plaintext code exists only inside the job, as before only inside the
request; a second ask while the first waits is the same job. `POST /api/account/recover` asks the job for
any identifier, known or not (the same work in the request either way, as the thread before it); the job
writes the reset link and the code. The rows keep no number nor DNI once they end. Without a worker
everything is as before (the send in the request, the recovery on a thread of the web).

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_account_jobs.py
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

from app.core import db, db_accounts, jobs  # noqa: E402
from app.cuentas import accounts  # noqa: E402
from app.notifications import otp_send  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_account_jobs",
                          seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_PHONE = "+54 9 2255 123456"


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
            cur.execute("DELETE FROM otp_codes")
            cur.execute("DELETE FROM reset_tokens")
            cur.execute("DELETE FROM sessions")
            cur.execute("DELETE FROM users")
            conn.commit()
        accounts.drain_detached()
        accounts._DETACHED.clear()
        self.codes = []
        self.enterContext(patch.object(otp_send, "enviar_otp",
                                       side_effect=lambda contacto, code: self.codes.append((contacto, code)) or True))
        self.mails = []
        self.enterContext(patch.object(accounts, "_send_email",
                                       side_effect=lambda to, subject, body: self.mails.append(to) or True))
        self.deferred = []

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))

    def _rows(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, subject, state, result_json FROM job_results ORDER BY id")
            return cur.fetchall()

    def _account(self):
        db_accounts.create_user("30777444", "Ana", "Paz", "1980-01-01", "F", accounts._norm_phone(_PHONE),
                                "Clave-123456", email="ana@example.invalid")


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_code_is_created_and_sent_by_the_job(self):
        out = accounts._otp_send_core({"contacto": _PHONE, "proposito": "registro"}, ip="203.0.113.5")
        self.assertEqual((out.status, out.json_body), (200, {"ok": True}))
        self.assertEqual(self.codes, [], "nothing created nor sent in the request")
        self.assertEqual(len(self.deferred), 1)
        row, = self._rows()
        self.assertNotIn("2255123456", row["subject"], "the job is named by an HMAC, not the number")
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        (contacto, code), = self.codes
        self.assertTrue(db_accounts.verify_otp(contacto, "registro", code))
        row, = self._rows()
        self.assertNotIn("2255123456", repr(row["result_json"]))
        self.assertNotIn(code, repr(row["result_json"]))

    def test_a_second_ask_while_the_first_waits_is_the_same_job(self):
        for _ in range(2):
            accounts._otp_send_core({"contacto": _PHONE, "proposito": "registro"}, ip="203.0.113.5")
        self.assertEqual(len(self.deferred), 1)

    def test_the_recovery_is_a_job_for_a_known_and_an_unknown_identifier(self):
        self._account()
        known = accounts._recover_core({"dni": "30777444"})
        unknown = accounts._recover_core({"dni": "30777999"})
        self.assertEqual((known.json_body, unknown.json_body), ({"ok": True}, {"ok": True}))
        self.assertEqual(accounts._DETACHED, [], "no thread of the web")
        self.assertEqual(len(self.deferred), 2, "the same work in the request either way")
        for job_result_id in self.deferred:
            self.assertEqual(jobs.run(job_result_id), "done")
        self.assertEqual(self.mails, ["ana@example.invalid"])
        self.assertEqual(len(self.codes), 1)
        for row in self._rows():
            self.assertNotIn("30777444", repr(row["result_json"]) + row["subject"])


class InlineTest(_Base):
    def test_without_the_worker_as_before(self):
        accounts._otp_send_core({"contacto": _PHONE, "proposito": "registro"}, ip="203.0.113.5")
        self.assertEqual(len(self.codes), 1)
        self._account()
        accounts._recover_core({"dni": "30777444"})
        accounts.drain_detached()
        self.assertEqual(self.mails, ["ana@example.invalid"])
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
