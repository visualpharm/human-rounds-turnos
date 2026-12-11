"""The order file end to end with an S3 file store (TURNOS_FILES_BACKEND=s3, core/file_store.py): uploaded
as a pending object, taken over by the request under `ordenes/<id>.<ext>`, served by key, and — in the
same change, as the product owner's hub asked — removed by the retention and by an erasure, journaled
in `purged_files`, and carried by the export. Nothing lands under data/ordenes, and the row names the
file by its key only.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_referral_store_flow.py
"""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, db_backup, db_booking, file_store, personal_data, subject_erase, subject_export  # noqa: E402
from app.modules.turnos import booking_create, booking_referrals, booking_requests  # noqa: E402
from test_referral_storage import _FakeS3  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_referral_store_flow")
_JPEG = b"\xff\xd8\xff\xe0" + b"synthetic order" * 8


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class FlowTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordenes = Path(self.tmp.name) / "ordenes"
        self.enterContext(patch.object(booking_requests, "REFERRALS_DIR", str(self.ordenes)))
        self.bucket = file_store.LocalStore(Path(self.tmp.name) / "bucket")
        fake = _FakeS3(self.bucket)
        self.enterContext(patch.object(file_store, "store", lambda: fake))

    def _request(self, dni, token):
        sid = db_booking.create_booking_request(dni, "Orden", "Prueba", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", "image/jpeg")
        b = SimpleNamespace(sid=sid, body={"orden_token": token}, dni=dni)
        self.assertIsNone(booking_create._step_referral(b))
        self.assertIsNone(booking_create._step_referral_file(b))
        return sid

    def _upload(self):
        token, _ai, _ok = booking_referrals.analyze_referral_bytes(_JPEG, "image/jpeg", "orden.jpg", "cardiologia")
        return token

    def test_upload_then_request_keep_the_file_in_the_store_only(self):
        token = self._upload()
        pending = [k for k in self.bucket.keys("ordenes/pending/")]
        self.assertIn(f"ordenes/pending/{token}.json", pending)
        self.assertEqual(len(pending), 2, pending)
        self.assertFalse(self.ordenes.exists() and any(self.ordenes.rglob("*")), "nothing under data/ordenes")
        sid = self._request("20333001", token)
        row = db_booking.get_booking_request(sid)
        self.assertEqual(row["orden_key"], f"ordenes/{sid}.jpg")
        self.assertIsNone(row["orden_path"])
        self.assertEqual(self.bucket.get(row["orden_key"]), _JPEG)
        self.assertEqual(list(self.bucket.keys("ordenes/pending/")), [], "the request took the pending file over")
        status, is_json, body, mime, _headers = booking_referrals._referral_stream_response(row)
        self.assertEqual((status, is_json, body, mime), (200, False, _JPEG, "image/jpeg"))

    def test_retention_deletes_the_object_clears_the_key_and_journals_it(self):
        sid = self._request("20333002", self._upload())
        db_booking.reject(sid, "no corresponde")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE booking_requests SET resolved_at = now() - interval '200 days' WHERE id=%s", (sid,))
        self.assertGreaterEqual(booking_referrals.sweep_referrals(retention_days=180, limit=50), 1)
        self.assertFalse(self.bucket.exists(f"ordenes/{sid}.jpg"))
        row = db_booking.get_booking_request(sid)
        self.assertIsNone(row["orden_key"])
        self.assertIn(f"ordenes/{sid}.jpg", set(db_backup.purged_file_paths()))

    def test_erasure_deletes_the_object_and_journals_it(self):
        dni = "20333003"
        sid = self._request(dni, self._upload())
        with db._connect() as conn, conn.cursor() as cur:
            refs = subject_erase._referral_paths(cur, personal_data.Subject(dni=dni))
        self.assertEqual(refs, [{"orden_path": None, "orden_key": f"ordenes/{sid}.jpg", "orden_mime": "image/jpeg",
                                 "servicio_id": "cardiologia"}])
        result = subject_erase.remove_files(dni, refs)
        self.assertEqual(result["failed"], [])
        self.assertFalse(self.bucket.exists(f"ordenes/{sid}.jpg"))
        self.assertIn(f"ordenes/{sid}.jpg", set(db_backup.purged_file_paths()))

    def test_the_export_carries_the_file_from_the_store(self):
        dni = "20333004"
        sid = self._request(dni, self._upload())
        buf = io.BytesIO()
        with db._connect() as conn, conn.cursor() as cur, zipfile.ZipFile(buf, "w") as z:
            subject_export._add_files(cur, z, personal_data.Subject(dni=dni), [])
        with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
            self.assertEqual(z.read(f"files/referrals/{sid}.jpg"), _JPEG)


if __name__ == "__main__":
    unittest.main()
