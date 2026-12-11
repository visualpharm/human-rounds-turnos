"""A patient's lab file goes to the file store, never into Postgres (owner, 2026-11-30), and — in the same
change, as the product owner's hub asked — its removal (the patient's delete, the retention, an erasure) journals
and deletes it, the export carries it, the encrypted full backup holds it, and the per-file B2 copy leaves it
out. Both backends: the local data volume (`lab_storage.local_dir`, here a temporary one) and S3.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_lab_store_flow.py
"""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.ai import lab_results  # noqa: E402
from app.core import db, db_accounts, db_backup, file_store, lab_storage, personal_data  # noqa: E402
from app.core import subject_erase, subject_export  # noqa: E402
from app.ops import data_backups, files_backup, housekeeping  # noqa: E402
from test_referral_storage import _FakeS3  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_lab_store_flow")
_PDF = b"%PDF-1.4 synthetic lab result " * 4


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base:
    s3 = False

    def d(self, base):
        """A DNI of this class: the two backends share the module's database."""
        return base + ("9" if self.s3 else "1")

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name) / "lab"
        self.enterContext(patch.object(lab_storage, "local_dir", lambda: str(self.local)))
        if self.s3:
            self.bucket = file_store.LocalStore(Path(self.tmp.name) / "bucket")
            fake = _FakeS3(self.bucket)
            self.enterContext(patch.object(file_store, "store", lambda: fake))

    def _user(self, dni):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM users WHERE dni = %s", (dni,))
            known = cur.fetchone()
        if not known:
            db_accounts.create_user(dni, "Lab", "Prueba", "1980-01-01", "F", "2254550099", "clave-prueba-1")
        return {"dni": dni}

    def _upload(self, dni):
        status, body = lab_results.subir_resultado(self._user(dni), _PDF, "application/pdf", "res.pdf")
        self.assertEqual(status, 200, body)
        return body["id"]

    def _row(self, upload_id):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT archivo, archivo_key, deleted FROM patient_lab_uploads WHERE id = %s", (upload_id,))
            return cur.fetchone()

    def _has(self, key):
        return lab_storage._resolve(key)[0].exists(lab_storage._resolve(key)[1])

    def test_the_upload_keeps_the_file_in_the_store_not_in_the_row(self):
        upload_id = self._upload(self.d("20555001"))
        row = self._row(upload_id)
        self.assertIsNone(row["archivo"])
        self.assertEqual(row["archivo_key"], f"lab/{upload_id}.pdf")
        self.assertEqual(lab_storage.get(row["archivo_key"]), _PDF)
        if not self.s3:
            self.assertEqual((self.local / f"{upload_id}.pdf").read_bytes(), _PDF)

    def test_a_store_that_refuses_the_file_answers_503_and_keeps_no_row_alive(self):
        with patch.object(lab_storage, "put", side_effect=OSError("down")):
            status, body = lab_results.subir_resultado(self._user(self.d("20555002")), _PDF, "application/pdf", "r.pdf")
        self.assertEqual((status, body), (503, {"error": "no_se_pudo_guardar"}))

    def test_the_patients_delete_journals_and_removes_the_file(self):
        upload_id = self._upload(self.d("20555003"))
        key = self._row(upload_id)["archivo_key"]
        self.assertEqual(lab_results.borrar_resultado({"dni": self.d("20555003")}, upload_id), (200, {"ok": True}))
        self.assertFalse(self._has(key))
        self.assertIsNone(self._row(upload_id)["archivo_key"])
        self.assertIn(key, set(db_backup.purged_file_paths()))

    def test_the_retention_removes_old_files_and_clears_the_key(self):
        upload_id = self._upload(self.d("20555004"))
        key = self._row(upload_id)["archivo_key"]
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE patient_lab_uploads SET created = now() - interval '400 days' WHERE id = %s",
                        (upload_id,))
        self.assertGreaterEqual(housekeeping._purge_lab_store_files(180), 1)
        self.assertFalse(self._has(key))
        self.assertIsNone(self._row(upload_id)["archivo_key"])
        self.assertIn(key, set(db_backup.purged_file_paths()))

    def test_an_erasure_removes_the_file(self):
        dni = self.d("20555005")
        upload_id = self._upload(dni)
        key = self._row(upload_id)["archivo_key"]
        with db._connect() as conn, conn.cursor() as cur:
            refs = subject_erase._lab_keys(cur, personal_data.Subject(dni=dni))
        self.assertEqual(refs, [{"lab_key": key}])
        self.assertEqual(subject_erase.remove_files(dni, refs)["failed"], [])
        self.assertFalse(self._has(key))
        self.assertIn(key, set(db_backup.purged_file_paths()))

    def test_the_export_carries_the_file(self):
        dni = self.d("20555006")
        upload_id = self._upload(dni)
        buf = io.BytesIO()
        with db._connect() as conn, conn.cursor() as cur, zipfile.ZipFile(buf, "w") as z:
            subject_export._add_files(cur, z, personal_data.Subject(dni=dni), [])
        with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
            self.assertEqual(z.read(f"files/lab/{upload_id}-res.pdf"), _PDF)


class LocalLabStoreTest(_Base, unittest.TestCase):
    s3 = False

    def test_the_per_file_b2_copy_leaves_the_lab_files_out_once_the_full_backup_is_tested(self):
        data = Path(self.tmp.name) / "data"
        (data / "lab").mkdir(parents=True)
        (data / "lab" / "1.pdf").write_bytes(b"x")
        (data / "ordenes").mkdir()
        (data / "ordenes" / "1.jpg").write_bytes(b"y")
        def rels(ready):
            # the sweep decides it on its lock's connection (a one-slot pool must not self-deadlock)
            with patch.object(data_backups, "_data_dir", lambda: str(data)):
                skipped = data_backups._NOT_MIRRORED if ready else ()
                return sorted(rel.replace(os.sep, "/") for rel, _p, _s in data_backups._candidate_paths(skipped))
        self.assertEqual(rels(True), [], "lab/ and ordenes/ are patient files: not copied one by one")
        # Without a restore-tested full backup the per-file copy is the only off-box one: kept.
        self.assertEqual(rels(False), ["lab/1.pdf", "ordenes/1.jpg"])


class S3LabStoreTest(_Base, unittest.TestCase):
    s3 = True

    def test_the_backup_stages_the_lab_objects_too(self):
        upload_id = self._upload(self.d("20555007"))
        staged = Path(self.tmp.name) / "staged"
        files_backup.stage(file_store.store(), staged)
        self.assertEqual((staged / "lab" / f"{upload_id}.pdf").read_bytes(), _PDF)


if __name__ == "__main__":
    unittest.main()
