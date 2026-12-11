"""manage.py files migrate (ops/files_migrate.py): the files that predate the store move into it — an old
referral on disk and a lab file still in Postgres — one row at a time, compare-and-set, safe to stop and
run again; a row the retention changed meanwhile keeps what the retention did.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_files_migrate.py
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

from app.core import db, db_accounts, db_booking, db_clinical, file_store, lab_storage, referral_storage  # noqa: E402
from app.modules.turnos import booking_referrals, booking_requests  # noqa: E402,F401  (registers the order dir)
from app.ops import files_migrate  # noqa: E402
from app.cuentas import account_photo  # noqa: E402
from test_referral_storage import _FakeS3  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_files_migrate")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base:
    s3 = False

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM patient_lab_uploads")
            cur.execute("UPDATE booking_requests SET referral_path = NULL, referral_key = NULL")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordenes = Path(self.tmp.name) / "ordenes"
        self.ordenes.mkdir()
        self.enterContext(patch.object(booking_requests, "REFERRALS_DIR", str(self.ordenes)))
        self.enterContext(patch.object(lab_storage, "local_dir", lambda: str(Path(self.tmp.name) / "lab")))
        self.fotos = Path(self.tmp.name) / "cuenta-fotos"
        self.fotos.mkdir()
        self.enterContext(patch.object(account_photo, "PHOTOS_DIR", str(self.fotos)))
        from app.patient_web import doctor_photos  # the catalog photos too: never the tree's data/
        self.enterContext(patch.object(doctor_photos, "PHOTOS_DIR", str(Path(self.tmp.name) / "medico-fotos")))
        self.enterContext(patch.object(doctor_photos, "CENTER_PHOTOS_DIR", str(Path(self.tmp.name) / "centro-fotos")))
        if self.s3:
            self.bucket = file_store.LocalStore(Path(self.tmp.name) / "bucket")
            fake = _FakeS3(self.bucket)
            self.enterContext(patch.object(file_store, "store", lambda: fake))

    def _old_referral(self, dni, data=b"\xff\xd8\xff old order"):
        sid = db_booking.create_booking_request(dni, "Vieja", "Orden", "1980-01-01", None,
                                                "cardiologia", "hospital-pinamar", "image/jpeg")
        path = self.ordenes / f"{sid}.jpg"
        path.write_bytes(data)
        db_booking.set_referral(sid, str(path), "image/jpeg")
        return sid, path

    def _old_lab(self, dni, data=b"%PDF-1.4 old lab"):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM users WHERE dni = %s", (dni,))
            known = cur.fetchone()
        if not known:
            db_accounts.create_user(dni, "Lab", "Vieja", "1980-01-01", "F", "2254550098", "clave-prueba-2")
        return db_clinical.patient_lab_upload_insert(dni, dni, filename="viejo.pdf", mime="application/pdf",
                                                     archivo=data, texto="t")

    def _row(self, sid):
        return db_booking.get_booking_request(sid)

    def _lab(self, upload_id):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT archivo, archivo_key FROM patient_lab_uploads WHERE id = %s", (upload_id,))
            return cur.fetchone()

    def _jpeg(self):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="JPEG")
        return buf.getvalue()

    def test_an_account_photo_named_by_dni_moves_under_the_account(self):
        dni = self.d("30111009")
        db_accounts.create_user(dni, "Foto", "Vieja", "1980-01-01", "F", "2254550099", "clave-prueba-2")
        [uid] = account_photo.user_ids(dni)
        (self.fotos / f"{dni}.jpg").write_bytes(self._jpeg())
        orphan = self.fotos / f"{self.d('30111010')}.png"
        orphan.write_bytes(b"no account")
        self.assertEqual(files_migrate.migrate()["photos"], 2, "the dry run counts")
        self.assertTrue((self.fotos / f"{dni}.jpg").exists(), "and moves nothing")
        c = files_migrate.migrate(apply=True)
        self.assertEqual((c["photos_moved"], c["photos_orphan"]), (1, 1))
        self.assertFalse((self.fotos / f"{dni}.jpg").exists())
        self.assertTrue(orphan.exists(), "a photo with no account is left")
        [key] = account_photo.keys_of(uid)
        self.assertNotIn(dni, key)
        self.assertEqual(account_photo.photo_bytes(dni)[1], "jpg")

    def test_a_dry_run_counts_and_writes_nothing(self):
        sid, _path = self._old_referral(self.d("30111001"))
        lab = self._old_lab(self.d("30111002"))
        c = files_migrate.migrate()
        self.assertEqual((c["referrals"], c["lab"], c["referrals_moved"], c["lab_moved"]), (1, 1, 0, 0))
        self.assertGreater(c["referral_bytes"], 0)
        self.assertGreater(c["lab_bytes"], 0)
        self.assertIsNone(self._row(sid)["orden_key"])
        self.assertIsNotNone(self._lab(lab)["archivo"])

    def test_the_lab_bytes_leave_the_database(self):
        lab = self._old_lab(self.d("30111003"))
        c = files_migrate.migrate(apply=True)
        self.assertEqual(c["lab_moved"], 1)
        row = self._lab(lab)
        self.assertIsNone(row["archivo"])
        self.assertEqual(lab_storage.get(row["archivo_key"]), b"%PDF-1.4 old lab")
        self.assertEqual(files_migrate.migrate(apply=True)["lab"], 0, "a second run finds nothing")

    def test_a_file_gone_from_disk_is_counted_and_left(self):
        sid, path = self._old_referral(self.d("30111004"))
        path.unlink()
        c = files_migrate.migrate(apply=True)
        self.assertEqual((c["referrals_missing"], c["referrals_moved"]), (1, 0))
        self.assertIsNone(self._row(sid)["orden_key"])


class LocalMigrateTest(_Base, unittest.TestCase):
    s3 = False

    def d(self, base):
        return base + "1"

    def test_with_the_local_store_only_the_key_is_written(self):
        sid, path = self._old_referral(self.d("30111005"))
        c = files_migrate.migrate(apply=True)
        self.assertEqual(c["referrals_moved"], 1)
        row = self._row(sid)
        self.assertEqual(row["orden_key"], f"ordenes/{sid}.jpg")
        self.assertEqual(row["orden_path"], str(path), "the same file: the path stays")
        self.assertEqual(referral_storage.read(row), b"\xff\xd8\xff old order")

    def test_a_sample_of_the_packs_tree_is_counted_apart_and_never_moved(self):
        """The demo's rows name the sample images baked into `packs/`, shared by many rows: copying one under
        `ordenes/<name>` would give them all one key, and the retention of one row would delete it for the rest."""
        from app.core import paths
        root = Path(self.tmp.name) / "project"
        sample = root / "packs" / "example-town" / "ordenes-demo" / "muestra.jpg"
        sample.parent.mkdir(parents=True)
        sample.write_bytes(b"muestra")
        sids = []
        for dni in ("30111011", "30111012"):
            sid = db_booking.create_booking_request(self.d(dni), "Demo", "Muestra", "1980-01-01", None,
                                                    "cardiologia", "hospital-pinamar", "image/jpeg")
            db_booking.set_referral(sid, str(sample), "image/jpeg")
            sids.append(sid)
        _own, own_path = self._old_referral(self.d("30111013"))
        own_path.unlink()
        with patch.object(paths, "PROJECT_ROOT", str(root)):
            dry = files_migrate.migrate()
            applied = files_migrate.migrate(apply=True)
        for c in (dry, applied):
            self.assertEqual((c["referrals_sample"], c["referrals_missing"], c["referrals_moved"]), (2, 1, 0))
        self.assertEqual(dry["referral_bytes"], 0)
        self.assertTrue(sample.exists())
        for sid in sids:
            self.assertIsNone(self._row(sid)["orden_key"])



class S3MigrateTest(_Base, unittest.TestCase):
    s3 = True

    def d(self, base):
        return base + "9"

    def test_the_referral_becomes_an_object_and_the_path_goes(self):
        sid, path = self._old_referral(self.d("30111006"))
        c = files_migrate.migrate(apply=True)
        self.assertEqual(c["referrals_moved"], 1)
        row = self._row(sid)
        self.assertEqual(row["orden_key"], f"ordenes/{sid}.jpg")
        self.assertIsNone(row["orden_path"])
        self.assertEqual(self.bucket.get(f"ordenes/{sid}.jpg"), b"\xff\xd8\xff old order")
        self.assertTrue(path.exists(), "the disk copy stays until the old volume is removed")
        self.assertEqual(files_migrate.migrate(apply=True)["referrals"], 0, "a second run finds nothing")

    def test_a_row_the_retention_cleared_meanwhile_keeps_it_and_the_copy_goes(self):
        sid, _path = self._old_referral(self.d("30111007"))
        real_put = referral_storage.put

        def put_then_retention(key, data, mime=None):
            real_put(key, data, mime)
            with db._connect() as conn, conn.cursor() as cur:  # the retention sweep, at that very moment
                cur.execute("UPDATE booking_requests SET referral_path = NULL WHERE id = %s", (sid,))
        with patch.object(referral_storage, "put", side_effect=put_then_retention):
            c = files_migrate.migrate(apply=True)
        self.assertEqual((c["referrals_moved"], c["conflicts"]), (0, 1))
        row = self._row(sid)
        self.assertIsNone(row["orden_key"])
        self.assertFalse(self.bucket.exists(f"ordenes/{sid}.jpg"), "the copy that lost the race is removed")


class CommandTest(unittest.TestCase):
    def test_the_command_says_a_dry_run_is_one(self):
        import contextlib
        import io
        from app import manage
        counts = {"referrals": 2, "referral_bytes": 10, "referrals_missing": 0, "referrals_moved": 0,
                  "lab": 1, "lab_bytes": 5, "lab_moved": 0, "conflicts": 0,
                  "photos": 3, "photo_bytes": 7, "photos_moved": 0, "photos_orphan": 0, "photos_not_a_photo": 0}
        out = io.StringIO()
        with patch.object(files_migrate, "migrate", return_value=counts) as run, contextlib.redirect_stdout(out):
            self.assertEqual(manage.main(["files", "migrate"]), 0)
        run.assert_called_once_with(apply=False, limit=None)
        self.assertIn("dry run", out.getvalue())
        self.assertIn("referrals: 2", out.getvalue())
        self.assertIn("account photos named by DNI: 3", out.getvalue())


if __name__ == "__main__":
    unittest.main()
