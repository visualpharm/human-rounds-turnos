"""core/referral_storage.py: the order file through core/file_store — by key, or by the path of a row
from before the store; with the local store a key is the very file the path named. And the S3 store's
objects inside the encrypted full backup (ops/files_backup.py), and back after a restore."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _env  # noqa: E402
from app.core import file_store, paths, referral_storage
from app.ops import files_backup


class _Dir:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordenes = Path(self.tmp.name) / "ordenes"
        self.ordenes.mkdir()
        previous = referral_storage._ordenes_dir
        referral_storage.set_local_dir(lambda: str(self.ordenes))
        self.addCleanup(referral_storage.set_local_dir, previous)


class LocalBackendTest(_Dir, unittest.TestCase):
    def test_a_key_is_the_file_under_the_order_directory(self):
        key = referral_storage.final_key(41, "jpg")
        referral_storage.put(key, b"order", "image/jpeg")
        self.assertEqual((self.ordenes / "41.jpg").read_bytes(), b"order")
        self.assertEqual(referral_storage.local_path(key), str(self.ordenes / "41.jpg"))

    def test_read_present_copy_delete_by_key(self):
        key = referral_storage.final_key(7, "pdf")
        referral_storage.put(key, b"%PDF-1.4 x")
        row = {"orden_key": key}
        self.assertTrue(referral_storage.present(row))
        self.assertEqual(referral_storage.read(row), b"%PDF-1.4 x")
        with referral_storage.local_copy(row) as path:
            self.assertEqual(Path(path).read_bytes(), b"%PDF-1.4 x")
        referral_storage.delete(row)
        self.assertIsNone(referral_storage.read(row))

    def test_a_row_from_before_the_store_is_read_by_its_path(self):
        old = Path(self.tmp.name) / "elsewhere.png"
        old.write_bytes(b"old")
        row = {"orden_path": str(old)}
        self.assertTrue(referral_storage.present(row))
        self.assertEqual(referral_storage.read(row), b"old")
        with referral_storage.local_copy(row) as path:
            self.assertEqual(path, str(old))
        self.assertEqual(referral_storage.journal_key(row, lambda p: "ordenes/" + Path(p).name),
                         "ordenes/elsewhere.png")
        referral_storage.delete(row)
        self.assertFalse(old.exists())

    def test_a_sample_of_the_packs_tree_is_never_deleted_nor_journaled(self):
        """The demo's rows point at the sample images baked into `packs/` (seed_demo_all._adjuntar_orden), one
        file for many rows: the retention or an erasure of one row must not remove the file under the others."""
        root = Path(self.tmp.name) / "project"
        sample = root / "packs" / "example-town" / "ordenes-demo" / "sample.jpg"
        sample.parent.mkdir(parents=True)
        sample.write_bytes(b"sample")
        row = {"id": 5, "orden_path": str(sample)}
        with patch.object(paths, "PROJECT_ROOT", str(root)):
            self.assertTrue(referral_storage.present(row), "it is still read and shown")
            self.assertIsNone(referral_storage.journal_key(row, lambda p: "ordenes/" + Path(p).name))
            referral_storage.delete(row)
        self.assertEqual(sample.read_bytes(), b"sample")

    def test_a_gone_file_is_none_not_an_error(self):
        self.assertIsNone(referral_storage.read({"orden_key": "ordenes/99.jpg"}))
        self.assertFalse(referral_storage.present({"orden_path": "/nowhere/1.jpg"}))
        with referral_storage.local_copy({"orden_key": "ordenes/99.jpg"}) as path:
            self.assertIsNone(path)
        referral_storage.delete({"orden_key": "ordenes/99.jpg"})

    def test_pending_metadata_round_trip(self):
        referral_storage.save_meta("-tok_1", {"orden_key": "ordenes/pending/-tok_1.jpg", "ai": {"v": 1}})
        self.assertEqual(referral_storage.load_meta("-tok_1")["ai"], {"v": 1})
        self.assertTrue((self.ordenes / "pending" / "-tok_1.json").is_file())
        referral_storage.discard_meta("-tok_1")
        self.assertIsNone(referral_storage.load_meta("-tok_1"))
        self.assertIsNone(referral_storage.load_meta("../x"))

    def test_keys_lists_order_keys(self):
        for sid in (1, 2):
            referral_storage.put(referral_storage.final_key(sid, "jpg"), b"x")
        referral_storage.put(referral_storage.pending_key("p", "jpg"), b"x")
        self.assertEqual(sorted(referral_storage.keys("ordenes/pending/")), ["ordenes/pending/p.jpg"])
        self.assertIn("ordenes/1.jpg", list(referral_storage.keys("ordenes/")))

    def test_only_order_keys(self):
        with self.assertRaises(ValueError):
            referral_storage.put("lab/1.pdf", b"x")
        with self.assertRaises(ValueError):
            referral_storage.pending_key("../x", "jpg")


class S3BackendTest(_Dir, unittest.TestCase):
    """With TURNOS_FILES_BACKEND=s3 nothing is written under the order directory and rows carry no path."""

    def setUp(self):
        super().setUp()
        self.objects = file_store.LocalStore(Path(self.tmp.name) / "bucket")
        fake = _FakeS3(self.objects)
        self.enterContext(patch.object(file_store, "store", lambda: fake))

    def test_keys_go_to_the_store_and_rows_carry_no_path(self):
        key = referral_storage.final_key(5, "jpg")
        referral_storage.put(key, b"s3 order")
        self.assertIsNone(referral_storage.local_path(key))
        self.assertEqual(list(self.ordenes.iterdir()), [])
        self.assertEqual(self.objects.get(key), b"s3 order")
        self.assertEqual(referral_storage.read({"orden_key": key}), b"s3 order")


class _FakeS3(file_store.S3Store):
    """An S3Store whose objects live in a LocalStore (the wire is pinned by tests/test_file_store.py)."""

    def __init__(self, inner):
        self.inner, self.sse = inner, True

    def put(self, key, data, mime=None):
        self.inner.put(key, data, mime)

    def get(self, key):
        return self.inner.get(key)

    def exists(self, key):
        return self.inner.exists(key)

    def delete(self, key):
        self.inner.delete(key)

    def keys(self, prefix=""):
        return self.inner.keys(prefix)

    def entries(self, prefix=""):
        return self.inner.entries(prefix)

    def local_copy(self, key):
        return self.inner.local_copy(key)

    def download(self, key, target):
        self.inner.download(key, target)


class FilesBackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = _FakeS3(file_store.LocalStore(self.root / "bucket"))
        for key in ("ordenes/1.jpg", "ordenes/2.pdf", "ordenes/pending/t.jpg"):
            self.store.put(key, key.encode())

    def test_stage_downloads_every_object_by_key(self):
        self.assertEqual(files_backup.stage(self.store, self.root / "staged"), 3)
        self.assertEqual((self.root / "staged" / "ordenes" / "2.pdf").read_bytes(), b"ordenes/2.pdf")

    def test_push_counts_without_apply_and_skips_what_was_deleted_on_purpose(self):
        files_backup.stage(self.store, self.root / "staged")
        empty = _FakeS3(file_store.LocalStore(self.root / "fresh"))
        dry = files_backup.push(self.root / "staged", st=empty, purged={"ordenes/1.jpg"})
        self.assertEqual(dry, {"files": 3, "purged": 1, "put": 0})
        self.assertFalse(empty.exists("ordenes/2.pdf"))
        done = files_backup.push(self.root / "staged", apply=True, st=empty, purged={"ordenes/1.jpg"})
        self.assertEqual(done, {"files": 3, "purged": 1, "put": 2})
        self.assertEqual(empty.get("ordenes/2.pdf"), b"ordenes/2.pdf")
        self.assertFalse(empty.exists("ordenes/1.jpg"))

    def test_the_local_store_is_not_staged(self):
        with _env.patched_env(TURNOS_FILES_BACKEND=None):
            self.assertIsNone(files_backup.s3_store())


class FullBackupWithAStoreTest(unittest.TestCase):
    """backup_full with an S3 store: its objects go into the encrypted archive as store/<key>, the keys the
    database names are reference-checked like files on disk, and the restored store/ goes back by push."""

    def setUp(self):
        import contextlib
        from app.core import backup_crypto as crypto, backup_settings as settings
        from app.ops import backup_full
        from test_backup_full import FakeCloud, MemoryStore
        self.b, self.crypto = backup_full, crypto
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "data").mkdir()
        self.env = self.root / "turnos.env"
        self.env.write_text("FIXTURE=1\n")
        self.cfg = dict(settings.DEFAULTS, TURNOS_BACKUP_ENABLED="1", TURNOS_BACKUP_S3_ENDPOINT="https://fixture.example",
                        TURNOS_BACKUP_S3_BUCKET="fixture", TURNOS_BACKUP_S3_KEY_ID="synthetic",
                        TURNOS_BACKUP_S3_SECRET="synthetic")
        self.cfg.pop(settings.KEY)
        self.cfg.pop(settings.OLD_KEYS)
        self.key = b"k" * 32
        self.cloud, self.rows = FakeCloud(), MemoryStore()
        for p in (patch.object(settings, "keys", return_value={crypto.key_id(self.key): self.key}),
                  patch.object(settings, "key_status",
                               return_value={"configured": True, "fingerprint": crypto.key_id(self.key)})):
            p.start()
            self.addCleanup(p.stop)
        self.enterContext(_env.patched_env(TURNOS_OUTBOUND_KILL="0",
                                           SOURCE_COMMIT="0123456789abcdef0123456789abcdef01234567"))
        self.files = _FakeS3(file_store.LocalStore(self.root / "bucket"))
        self.files.put("ordenes/41.jpg", b"order 41")
        self.files.put("ordenes/pending/t.jpg", b"pending")

    def _dump(self, keys):
        def dump(path, _url):
            Path(path).write_bytes(b"PGDMP-synthetic")
            return {"snapshot_at": self.b.timestamp(), "references": [], "counts": {}, "alembic_head": "fixture",
                    "tools": {"pg_dump": "fixture"}, "store_keys": keys}
        return dump

    def _run(self, keys):
        return self.b.run(cfg=self.cfg, cloud=self.cloud, store=self.rows, dump_fn=self._dump(keys),
                          roots={"data": self.root / "data"}, private_packs=None, env_file=self.env, files=self.files)

    def test_objects_are_inside_the_encrypted_archive_and_come_back_by_push(self):
        result = self._run(["ordenes/41.jpg"])
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["integrity_verified"])
        blob = next(iter(self.cloud.objects.values()))
        self.assertNotIn(b"order 41", blob, "the archive is encrypted")
        row = self.rows.list()[0]
        (self.root / "verify").mkdir()
        manifest, restored = self.b.verify_remote(row, self.cloud, {self.crypto.key_id(self.key): self.key},
                                                  self.root / "verify")
        self.assertIn("store/ordenes/41.jpg", {f["path"] for f in manifest["files"]})
        fresh = _FakeS3(file_store.LocalStore(self.root / "fresh"))
        done = files_backup.push(Path(restored) / "store", apply=True, st=fresh, purged=set())
        self.assertEqual(done["put"], 2)
        self.assertEqual(fresh.get("ordenes/41.jpg"), b"order 41")

    def test_a_key_the_database_names_but_the_store_lacks_is_reported_like_a_lost_file(self):
        # The same rule as a file gone from disk: reported in reference_check.absent_at_source (lost
        # before this run, no archive could hold it), without making every later archive partial.
        self._run(["ordenes/41.jpg", "ordenes/99.jpg"])
        row = self.rows.list()[0]
        (self.root / "verify").mkdir()
        manifest, _ = self.b.verify_remote(row, self.cloud, {self.crypto.key_id(self.key): self.key},
                                           self.root / "verify")
        self.assertEqual(manifest["reference_check"]["absent_at_source"], ["store/ordenes/99.jpg"])
        self.assertEqual(manifest["reference_check"]["missing"], [])


class S3PathsTest(_Dir, unittest.TestCase):
    """The pending preview, the AI reprocess and the chat discard reach a file by its key."""

    def setUp(self):
        super().setUp()
        self.objects = file_store.LocalStore(Path(self.tmp.name) / "bucket")
        fake = _FakeS3(self.objects)
        self.enterContext(patch.object(file_store, "store", lambda: fake))

    def test_the_preview_of_a_pending_order_reads_the_store(self):
        from app.modules.turnos import booking_referrals
        key = referral_storage.pending_key("tok1", "jpg")
        referral_storage.put(key, b"\xff\xd8\xff pending")
        referral_storage.save_meta("tok1", {"orden_key": key, "orden_mime": "image/jpeg"})
        status, _is_json, body, _mime, _headers = booking_referrals._orden_preview_core("tok1")
        self.assertEqual((status, body), (200, b"\xff\xd8\xff pending"))

    def test_the_reprocess_reads_through_a_local_copy(self):
        from app.ai import ai_health, ai_referral
        from app.core import db_booking
        referral_storage.put("ordenes/3.jpg", b"\xff\xd8\xff three")
        seen = []

        def analyze(path, mime, ctx):
            seen.append(Path(path).read_bytes())
            return {"verdict": "parece_correcta"}

        rows = [{"id": 3, "orden_key": "ordenes/3.jpg", "orden_path": None, "orden_mime": "image/jpeg"}]
        with patch.object(ai_health, "available", return_value=True), \
                patch.object(db_booking, "booking_requests_pending_ai", return_value=rows), \
                patch.object(db_booking, "save_ai") as saved, \
                patch.object(ai_referral, "analyze_referral_3pass", side_effect=analyze):
            self.assertEqual(ai_health.reprocess_pending(), 1)
        self.assertEqual(seen, [b"\xff\xd8\xff three"])
        saved.assert_called_once()

    def test_the_chat_discards_only_a_pending_key(self):
        from app.modules.chat import chat_tools
        key = referral_storage.pending_key("tok2", "jpg")
        referral_storage.put(key, b"x")
        referral_storage.put("ordenes/7.jpg", b"kept")
        referral_storage.save_meta("tok2", {"orden_key": key})
        chat_tools._descartar_pending("tok2")
        self.assertFalse(self.objects.exists(key))
        self.assertIsNone(referral_storage.load_meta("tok2"))
        referral_storage.save_meta("tok3", {"orden_key": "ordenes/7.jpg"})
        chat_tools._descartar_pending("tok3")
        self.assertTrue(self.objects.exists("ordenes/7.jpg"), "a key outside pending/ is never discarded")


class FilesPushCommandTest(unittest.TestCase):
    def test_dry_run_counts_and_says_so(self):
        import contextlib
        import io as _io
        from app import manage
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "ordenes").mkdir()
            (Path(root) / "ordenes" / "1.jpg").write_bytes(b"x")
            out = _io.StringIO()
            with patch.object(files_backup, "push", wraps=lambda src, apply: {"files": 1, "purged": 0, "put": 0}), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(manage.main(["files", "push", "--from", root]), 0)
        self.assertIn("files: 1", out.getvalue())
        self.assertIn("dry run", out.getvalue())


if __name__ == "__main__":
    unittest.main()
