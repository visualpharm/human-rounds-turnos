"""The owner's backup rule (2026-11-30): «encrypt + retention, but never lose the encryption key».

- Off-box, patient files exist only inside the encrypted full backup: once it has a restore-tested archive,
  the per-file B2 copy stops taking them and deletes the copies already there — never on the municipal
  installation (`core/backup_lock`, Ivan 26.10).
- The second copy of the recovery key is checked (`manage.py backup key-check`, read from stdin, never
  echoed) and «Sistema» says when it last matched.
The B2 transport is injected; nothing leaves the box.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_backup_key_copy_and_mirror.py
"""
import contextlib
import datetime as dt
import hashlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")

import _dbtest  # noqa: E402
from app.core import backup_crypto as crypto, backup_settings, config, db, db_backup  # noqa: E402
from app.ops import data_backups  # noqa: E402

config.ENV_PATH = ""
_db = _dbtest.PerModuleDb("sana_turnos_test_backup_key_copy")
HAVE_DB, DB_SKIP_REASON = False, ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


_KEY = b"k" * 32


def _live():
    return mock.patch.object(backup_settings, "key_status",
                             return_value={"configured": True, "fingerprint": crypto.key_id(_KEY)})


class SavedCopyTest(unittest.TestCase):
    def test_the_saved_copy_matches_by_fingerprint_only(self):
        with _live():
            self.assertTrue(backup_settings.saved_copy_matches(crypto.encode_key(_KEY) + "\n"))
            self.assertFalse(backup_settings.saved_copy_matches(crypto.encode_key(b"x" * 32)))
            self.assertFalse(backup_settings.saved_copy_matches("not a key"))
        with mock.patch.object(backup_settings, "key_status", return_value={"configured": False, "fingerprint": None}):
            self.assertFalse(backup_settings.saved_copy_matches(crypto.encode_key(_KEY)))


class _Db(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            for table in ("purged_files", "backup_journal", "backup_versions", "backup_version_tombstones",
                          "backup_purge_state"):
                cur.execute(f"DELETE FROM {table}")


class KeyCheckCommandTest(_Db):
    def _run(self, text):
        from app import manage
        out = io.StringIO()
        with _live(), mock.patch.object(sys, "stdin", io.StringIO(text)), contextlib.redirect_stdout(out):
            code = manage.main(["backup", "key-check"])
        return code, out.getvalue()

    def test_a_match_is_recorded_and_the_key_is_never_printed(self):
        encoded = crypto.encode_key(_KEY)
        self.assertIsNone(db_backup.recovery_key_checked_at())
        code, out = self._run(encoded)
        self.assertEqual(code, 0)
        self.assertNotIn(encoded, out)
        self.assertIsNotNone(db_backup.recovery_key_checked_at())

    def test_a_wrong_copy_is_refused_and_not_recorded(self):
        code, out = self._run(crypto.encode_key(b"z" * 32))
        self.assertEqual(code, 1)
        self.assertIn("NOT match", out)
        self.assertIsNone(db_backup.recovery_key_checked_at())

    def test_sistema_warns_until_checked_then_says_how_long_ago(self):
        from app.admin_panel import system_status
        tr = lambda key, fallback: fallback  # noqa: E731
        with _live():
            [never] = system_status._key_copy_item(tr)
            self.assertEqual((never["estado"], never["valor"]), ("warn", "Sin verificar"))
            db_backup.recovery_key_check_save()
            [fresh] = system_status._key_copy_item(tr)
            self.assertEqual((fresh["estado"], fresh["valor"]), ("ok", "Verificada hace 0 días"))
            old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=120)
            with mock.patch.object(db_backup, "recovery_key_checked_at", return_value=old):
                [stale] = system_status._key_copy_item(tr)
            self.assertEqual(stale["estado"], "warn")
        with mock.patch.object(backup_settings, "key_status", return_value={"configured": False}):
            self.assertEqual(system_status._key_copy_item(tr), [])


def _version(file_id, name, payload=b"x"):
    return {"fileId": file_id, "fileName": name, "action": "upload", "contentLength": len(payload),
            "contentSha1": hashlib.sha1(payload).hexdigest(), "uploadTimestamp": 1}


class PerFileCopiesTest(_Db):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = self.tmp.name
        for sub in ("ordenes/pending", "cuenta-fotos", "marca"):
            os.makedirs(os.path.join(self.data, sub))
        self.enterContext(mock.patch.object(data_backups, "DATA_DIR", self.data))
        self.uploads = []

    def _write(self, rel, payload=b"x"):
        with open(os.path.join(self.data, rel), "wb") as f:
            f.write(payload)

    def _upload(self, remote, data, sha256):
        self.uploads.append(remote)
        return {"fileId": "up-" + hashlib.sha1(remote.encode()).hexdigest()[:8], "fileName": remote,
                "contentLength": len(data), "contentSha1": hashlib.sha1(data).hexdigest(), "action": "upload"}

    def _ops(self, versions, calls):
        return (lambda prefix: [v for v in versions if v["fileName"].startswith(prefix)],
                lambda remote_name, file_id: calls.append((remote_name, file_id)))

    def test_once_the_full_backup_is_tested_patient_files_leave_b2(self):
        for rel in ("ordenes/7.jpg", "cuenta-fotos/20111222.jpg", "marca/logo.png"):
            self._write(rel)
        with mock.patch.object(data_backups, "_full_backup_ready", return_value=False):
            data_backups.tick(subir_fn=self._upload)
        self.assertEqual(set(db_backup.backup_journal_map()),
                         {"ordenes/7.jpg", "cuenta-fotos/20111222.jpg", "marca/logo.png"})
        versions = [_version("v1", "data/ordenes/7.jpg"), _version("v2", "data/cuenta-fotos/20111222.jpg"),
                    _version("v3", "data/marca/logo.png")]
        calls = []
        with mock.patch.object(data_backups, "_full_backup_ready", return_value=True):
            data_backups.tick(subir_fn=self._upload, purge_ops=self._ops(versions, calls))
        self.assertEqual(sorted(calls), [("data/cuenta-fotos/20111222.jpg", "v2"), ("data/ordenes/7.jpg", "v1")])
        self.assertEqual(set(db_backup.backup_journal_map()), {"marca/logo.png"})

    def test_without_a_tested_full_backup_nothing_is_deleted(self):
        self._write("ordenes/8.jpg")
        with mock.patch.object(data_backups, "_full_backup_ready", return_value=False):
            data_backups.tick(subir_fn=self._upload)
            calls = []
            data_backups.tick(subir_fn=self._upload,
                              purge_ops=self._ops([_version("v1", "data/ordenes/8.jpg")], calls))
        self.assertEqual(calls, [])

    def test_the_municipal_installation_deletes_nothing(self):
        self._write("ordenes/9.jpg")
        with mock.patch.object(data_backups, "_full_backup_ready", return_value=False):
            data_backups.tick(subir_fn=self._upload)
        calls = []
        with _env.patched_env(TURNOS_PUBLIC_ORIGIN="https://salud.example.gob.ar"), \
                mock.patch.object(data_backups, "_full_backup_ready", return_value=True):
            self.assertEqual(data_backups._purge_remote(None, "data/", self._ops(
                [_version("v1", "data/ordenes/9.jpg")], calls)), 0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
