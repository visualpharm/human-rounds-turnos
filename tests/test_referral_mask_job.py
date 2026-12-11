"""The masked copy of a referral as the background job `referral.mask` (owner, 2026-11-30: heavy work
never in the web process; the OCR of a masked copy takes seconds).

The copy is kept in the file store under `masked/<request id>/<fingerprint>.jpg`, the fingerprint naming
the file and what the mask reads of the people known on the request. What must hold:
- inline (no heavy worker) the staff switch gets the copy at once, as before, and the second look reads
  the stored one instead of running the OCR again;
- a name added to the request makes a new copy (and the old one goes, journaled); a status change does not;
- with the heavy worker the switch waits for the job, then answers «preparando» (Retry-After), never an
  error; the job asked when the request was created leaves it ready;
- the copy goes with its referral (retention, erasure, removal).

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_referral_mask_job.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, db_booking, jobs, referral_storage, scan_mask  # noqa: E402
from app.modules.turnos import booking_referrals, booking_requests  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_referral_mask_job")
_JPEG = b"\xff\xd8\xff\xe0" + b"synthetic order to mask" * 8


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
        self.enterContext(patch.object(scan_mask, "view_offered", return_value=True))
        self.ocr = []

        def fake_mask(raw, people=None, local=None, extra=None):
            self.ocr.append([p.get("nombre") for p in people or []])
            return b"\xff\xd8\xff masked " + str(len(self.ocr)).encode(), "image/jpeg"
        self.enterContext(patch.object(scan_mask, "mask_bytes", side_effect=fake_mask))
        self.journal = []
        self.enterContext(patch("app.core.db_backup.purged_file_record",
                                side_effect=lambda k, r, conn=None: self.journal.append((k, r))))
        self.sid = db_booking.create_booking_request("20888001", "Ana", "Maskara", "1980-01-01", None,
                                                     "cardiologia", "hospital-pinamar", "image/jpeg")
        key = referral_storage.final_key(self.sid, "jpg")
        referral_storage.put(key, _JPEG, "image/jpeg")
        db_booking.set_referral(self.sid, referral_storage.local_path(key), "image/jpeg", orden_key=key)

    def _row(self):
        return db_booking.get_booking_request(self.sid)

    def _copies(self):
        return referral_storage._masked_area().names(f"{self.sid}/")


class InlineTest(_Base):
    def test_the_switch_gets_the_copy_and_a_second_look_reads_the_stored_one(self):
        status, _json, data, mime, _h = booking_referrals.referral_masked_response(self._row())
        self.assertEqual((status, mime), (200, "image/jpeg"))
        self.assertEqual(len(self._copies()), 1)
        again = booking_referrals.referral_masked_response(self._row())
        self.assertEqual(again[2], data)
        self.assertEqual(len(self.ocr), 1, "the OCR ran once")

    def test_a_name_added_makes_a_new_copy_and_a_status_change_does_not(self):
        booking_referrals.referral_masked_response(self._row())
        [first] = self._copies()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET status = 'cancelada' WHERE id = %s", (self.sid,))
        booking_referrals.referral_masked_response(self._row())
        self.assertEqual((self._copies(), len(self.ocr)), ([first], 1))
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET first_name = 'Ana Lia' WHERE id = %s", (self.sid,))
        booking_referrals.referral_masked_response(self._row())
        [second] = self._copies()
        self.assertNotEqual(second, first)
        self.assertEqual(self.journal, [(f"masked/{first}", "replaced")])

    def test_inline_a_request_asks_no_mask_while_it_is_booked(self):
        with patch.object(jobs, "submit") as submit:
            booking_referrals.ask_mask({"id": self.sid, "orden_mime": "image/jpeg"})
        submit.assert_not_called()

    def test_the_copy_goes_with_its_referral(self):
        booking_referrals.referral_masked_response(self._row())
        [name] = self._copies()
        referral_storage.delete(self._row())
        self.assertEqual(self._copies(), [])
        self.assertIn((f"masked/{name}", "with its referral"), self.journal)

    def test_an_image_the_mask_cannot_read_is_no_copy(self):
        with patch.object(scan_mask, "mask_bytes", side_effect=scan_mask.MaskUnavailable("ilegible")):
            self.assertEqual(booking_referrals.referral_masked_response(self._row())[0], 404)
        self.assertEqual(self._copies(), [])


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        self.deferred = []
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda rid, conn: self.deferred.append(rid), **k)))

    def test_the_switch_answers_preparando_then_the_copy(self):
        with patch.object(booking_referrals, "_MASK_WAIT_S", 0.2), patch.object(booking_referrals, "_POLL_S", 0.05):
            status, _json, body, _mime, headers = booking_referrals.referral_masked_response(self._row())
        self.assertEqual((status, body, headers.get("Retry-After")), (404, {"error": "preparando"}, "5"))
        self.assertEqual(self.ocr, [], "nothing ran in the request")
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        self.assertEqual(booking_referrals.referral_masked_response(self._row())[0], 200)

    def test_a_full_heavy_queue_is_preparando_too(self):
        self.enterContext(_env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"))
        jobs.submit("summary.generate", "another job waiting")
        status, _json, body, _mime, _headers = booking_referrals.referral_masked_response(self._row())
        self.assertEqual((status, body), (404, {"error": "preparando"}))
        self.assertEqual(self.ocr, [])

    def test_the_request_asks_for_it_when_it_is_created(self):
        booking_referrals.ask_mask({"id": self.sid, "orden_mime": "image/jpeg"})
        self.assertEqual(len(self.deferred), 1)
        jobs.run(self.deferred[0])
        self.assertEqual(len(self._copies()), 1)


if __name__ == "__main__":
    unittest.main()
