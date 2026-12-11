"""The file store's short-lived areas (a file kept only until a background job takes it, minutes) are never
backed up, and with the local store they stay on the data volume.

Both backups read the data volume whole: the encrypted full archive (ops/backup_archive.py) and the
per-file copy to B2 (ops/data_backups.py), whose remote copies are never removed. A DNI photo waiting a
minute for its reading must be in neither. It must stay on the volume all the same: a job asked before a
deploy runs in the next container, which mounts the same volume (a temporary directory would be gone).
With S3 the areas are prefixes the full backup does not stage (ops/files_backup.PREFIXES).

Run:  python3 -m unittest discover -s tests -p test_transient_areas.py
"""
import importlib
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.core import file_store, paths  # noqa: E402
from app.ops import backup_archive, data_backups, files_backup  # noqa: E402

# (module, its Area, the attribute naming the area's local directory): every short-lived area there is.
AREAS = [
    ("app.cuentas.ocr_dni", "_AREA", "DNI_DIR"),
    ("app.modules.chat.voice", "_AREA", "VOICE_DIR"),
    ("app.modules.chat.whatsapp_chat", "_AREA", "WHATSAPP_DIR"),
    ("app.admin_panel.doctor_import", "_AREA", "IMPORT_DIR"),
    ("app.core.admin_jobs", "_FILES", "FILES_DIR"),
    ("app.cuentas.account_photo", "_UPLOADS", "UPLOADS_DIR"),
    ("app.cuentas.account_photo", "_GRAVATARS", "GRAVATARS_DIR"),
    ("app.patient_web.doctor_photos", "_uploads", "UPLOADS_DIR"),  # a function returning the Area
]


class TransientAreasTest(unittest.TestCase):
    def test_every_short_lived_area_is_listed_and_stays_on_the_data_volume(self):
        data = os.path.realpath(paths.project_path("data")) + os.sep
        prefixes = []
        for module, area, attr in AREAS:
            mod = importlib.import_module(module)
            the_area = getattr(mod, area)
            the_area = the_area() if callable(the_area) else the_area
            prefixes.append(the_area.prefix)
            local = os.path.realpath(getattr(mod, attr)) + os.sep
            self.assertTrue(local.startswith(data), f"{module}.{attr} must stay on the data volume: {local}")
            self.assertEqual(os.path.basename(local.rstrip(os.sep)) + "/", the_area.prefix,
                             f"{module}: the local folder is the prefix the backups skip")
        self.assertEqual(sorted(prefixes), sorted(file_store.TRANSIENT))

    def test_no_short_lived_area_is_staged_from_s3(self):
        for prefix in file_store.TRANSIENT:
            self.assertFalse(any(p.startswith(prefix) or prefix.startswith(p) for p in files_backup.PREFIXES),
                             prefix)


class BackupsSkipThemTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.legacy = self.root / "legacy"
        for base in (self.data, self.legacy):
            for prefix in file_store.TRANSIENT:
                (base / prefix / "nested").mkdir(parents=True)
                (base / prefix / "token-0000000000000000.img").write_bytes(b"short-lived")
                (base / prefix / "nested" / "part").write_bytes(b"short-lived")
            (base / "ordenes").mkdir(parents=True)
            (base / "ordenes" / "1.pdf").write_bytes(b"kept")  # the positive control

    def test_the_per_file_copy_never_takes_them(self):
        with patch.object(data_backups, "_data_dir", return_value=str(self.data)):
            for skipped in ((), ("lab/",)):
                rels = sorted(rel.replace(os.sep, "/") for rel, _path, _st in data_backups._candidate_paths(skipped))
                self.assertEqual(rels, ["ordenes/1.pdf"], skipped)

    def test_the_full_archive_skips_them_and_stays_complete(self):
        _env.set_env(self, TURNOS_ENV_FILE=str(self.root / "effective.cfg"))
        env = self.root / "turnos.env"
        env.write_text("OTHER=synthetic\n")
        dump = self.root / "db.dump"
        dump.write_bytes(b"PGDMP-fixture")
        target = self.root / "archive.tar"
        manifest = backup_archive.build(target, dump, data_roots={"data": self.data, "legacy-data": self.legacy},
                                        private_packs=None, env_file=env,
                                        database={"snapshot_at": "S", "alembic_head": "h1", "counts": {}})
        with tarfile.open(target) as tar:
            names = [m.name for m in tar]
        self.assertIn("data/ordenes/1.pdf", names)
        self.assertIn("legacy-data/ordenes/1.pdf", names)
        for prefix in file_store.TRANSIENT:
            self.assertFalse([n for n in names if n.startswith(("data/" + prefix, "legacy-data/" + prefix))], prefix)
        skipped = {(r["path"], r["reason"], r["allowed"]) for r in manifest["skipped"]}
        for prefix in file_store.TRANSIENT:
            self.assertIn(("data/" + prefix.rstrip("/"), "transient_area", True), skipped)
            self.assertIn(("legacy-data/" + prefix.rstrip("/"), "transient_area", True), skipped)
        self.assertEqual(manifest["status"], "complete")


if __name__ == "__main__":
    unittest.main()
