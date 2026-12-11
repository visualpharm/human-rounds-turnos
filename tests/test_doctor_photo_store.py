"""Doctor and center photos in core/file_store (owner, 2026-11-30: no file on one process's disk; F7).

A doctor's portrait is a version `medico-fotos/<id>/<version>/` (original, portrait.webp, metadata.json
and, last, `done`); a center's photo `centro-fotos/<slug>/<version>.jpg`. What must hold:
- only a version with `done` is shown (the marker is the commit the symlink used to be);
- a new version removes the ones before it (the bundles under `.originals/` were never pruned);
- a photo from before (a flat file, a symlink into `.originals/`) is served until an upload adopts it,
  and then it is gone; a symlink that leads out of the folder is not a photo;
- on an S3 store the URL names the version and the sprite gets a real file to open;
- nothing the store keeps is a symlink (the full backup skips symlinks, so a portrait never came back).

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_doctor_photo_store.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from PIL import Image  # noqa: E402

from app.core import file_store  # noqa: E402
from app.patient_web import doctor_photos  # noqa: E402

import _dbtest  # noqa: E402
from test_referral_storage import _FakeS3  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_doctor_photo_store")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _jpeg(color=(120, 80, 40), size=(60, 80)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


class _Base(unittest.TestCase):
    s3 = False

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        tmp = tempfile.mkdtemp(prefix="photo-store-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.doctors = os.path.join(tmp, "medico-fotos")
        self.centers = os.path.join(tmp, "centro-fotos")
        self.enterContext(mock.patch.object(doctor_photos, "PHOTOS_DIR", self.doctors))
        self.enterContext(mock.patch.object(doctor_photos, "CENTER_PHOTOS_DIR", self.centers))
        self.enterContext(mock.patch.object(doctor_photos, "_CACHE_DIR", os.path.join(tmp, "cache")))
        self.enterContext(mock.patch.object(doctor_photos, "_invalidar_sprite", lambda: None))
        if self.s3:
            self.bucket = file_store.LocalStore(Path(tmp) / "bucket")
            fake = _FakeS3(self.bucket)
            self.enterContext(mock.patch.object(file_store, "store", lambda: fake))
        doctor_photos._index.clear()
        self.addCleanup(doctor_photos._index.clear)

    def _upload(self, mid="dra-uno", raw=None, **body):
        return doctor_photos._save_portrait(mid, dict(action="upload", **body), raw or _jpeg())

    def _all_files(self, root):
        return sorted(str(p.relative_to(root)) for p in Path(root).rglob("*") if p.is_file() or p.is_symlink())


class LocalStoreTest(_Base):
    def test_a_portrait_is_one_complete_version_and_its_url_names_it(self):
        out = self._upload()
        [ver] = doctor_photos._versions("doctors").values()
        self.assertTrue(out["foto_url"].endswith("?v=" + ver))
        self.assertEqual(self._all_files(self.doctors), [f"dra-uno/{ver}/{n}" for n in
                                                         ("done", "metadata.json", "original", "portrait.webp")])
        self.assertFalse(any(p.is_symlink() for p in Path(self.doctors).rglob("*")),
                         "nothing the full backup would skip")
        data, mime = doctor_photos.photo_bytes("dra-uno")
        self.assertEqual(mime, "image/webp")
        self.assertEqual(doctor_photos.original_bytes("dra-uno"), _jpeg())

    def test_a_new_version_removes_the_ones_before(self):
        self._upload(raw=_jpeg((1, 2, 3)))
        self._upload(raw=_jpeg((4, 5, 6)))
        self.assertEqual(len({f.split("/")[1] for f in self._all_files(self.doctors)}), 1)
        self.assertEqual(doctor_photos.original_bytes("dra-uno"), _jpeg((4, 5, 6)))

    def test_a_folder_removed_by_another_process_shows_at_once(self):
        # Local backend: the listing is kept a few seconds, but an id's folder that goes (another
        # process, an e2e cleanup) changes the folder's mtime and the listing is read again.
        self._upload()
        self.assertIsNotNone(doctor_photos.photo_url("dra-uno"))
        shutil.rmtree(os.path.join(self.doctors, "dra-uno"))
        self.assertIsNone(doctor_photos.photo_url("dra-uno"))

    def test_a_version_without_done_is_never_shown(self):
        self._upload(raw=_jpeg((1, 2, 3)))
        url = doctor_photos.photo_url("dra-uno")
        area = doctor_photos._area("doctors")
        area.put("dra-uno/ffffffffffffffff/portrait.webp", b"half written")
        doctor_photos._forget_index("doctors")
        self.assertEqual(doctor_photos.photo_url("dra-uno"), url)
        self.assertEqual(doctor_photos.original_bytes("dra-uno"), _jpeg((1, 2, 3)))

    def test_a_portrait_from_before_is_served_then_adopted_and_gone(self):
        # The layout before the store: `<id>.webp` a symlink into `.originals/<id>/portrait-x/`.
        bundle = Path(self.doctors) / ".originals" / "dr-viejo" / "portrait-x"
        bundle.mkdir(parents=True)
        (bundle / "original").write_bytes(_jpeg((9, 9, 9)))
        (bundle / "portrait.webp").write_bytes(b"old portrait")
        (bundle / "metadata.json").write_text(json.dumps({"status": "procesada", "rotation": 90}))
        os.symlink(os.path.relpath(bundle / "portrait.webp", self.doctors), Path(self.doctors) / "dr-viejo.webp")
        self.assertIsNotNone(doctor_photos.photo_url("dr-viejo"))
        self.assertEqual(doctor_photos.photo_bytes("dr-viejo")[0], b"old portrait")
        self.assertEqual(doctor_photos._portrait_status("dr-viejo")["rotation"], 90)
        # a rotation adopts the original from before, without changing a byte of it
        doctor_photos._save_portrait("dr-viejo", {"action": "rotate", "rotation": 0})
        self.assertEqual(doctor_photos.original_bytes("dr-viejo"), _jpeg((9, 9, 9)))
        self.assertFalse(os.path.lexists(Path(self.doctors) / "dr-viejo.webp"))
        self.assertFalse((Path(self.doctors) / ".originals" / "dr-viejo").exists())

    def test_the_migration_moves_the_photos_from_before_as_they_are(self):
        from app.ops import files_migrate
        bundle = Path(self.doctors) / ".originals" / "dr-viejo" / "portrait-x"
        bundle.mkdir(parents=True)
        (bundle / "original").write_bytes(_jpeg((9, 9, 9)))
        (bundle / "portrait.webp").write_bytes(b"old portrait")
        (bundle / "metadata.json").write_text(json.dumps({"status": "procesada", "rotation": 90}))
        os.symlink(os.path.relpath(bundle / "portrait.webp", self.doctors), Path(self.doctors) / "dr-viejo.webp")
        Path(self.doctors, "dra-plana.jpg").write_bytes(_jpeg((5, 5, 5)))  # the demo seed's flat files
        os.makedirs(self.centers)
        Path(self.centers, "caps-sur.jpg").write_bytes(_jpeg((7, 7, 7)))
        self.assertEqual(files_migrate.migrate()["catalog_photos"], 3, "the dry run counts")
        self.assertEqual(files_migrate.migrate(apply=True)["catalog_photos_moved"], 3)
        self.assertEqual(doctor_photos.photo_bytes("dr-viejo")[0], b"old portrait", "nothing re-processed")
        self.assertEqual(doctor_photos.original_bytes("dr-viejo"), _jpeg((9, 9, 9)))
        self.assertEqual(doctor_photos._portrait_status("dr-viejo")["rotation"], 90)
        self.assertEqual(doctor_photos.original_bytes("dra-plana"), _jpeg((5, 5, 5)))
        self.assertEqual(doctor_photos.photo_bytes("dra-plana")[1], "image/webp")
        self.assertEqual(doctor_photos.photo_bytes("caps-sur", "centers")[0], _jpeg((7, 7, 7)))
        self.assertEqual(doctor_photos.legacy_ids("doctors") | doctor_photos.legacy_ids("centers"), set())
        self.assertEqual(files_migrate.migrate(apply=True)["catalog_photos"], 0, "a second run finds nothing")

    def test_the_demo_seed_publishes_a_face_as_it_is(self):
        doctor_photos.publish_plain("dr-demo", _jpeg((3, 3, 3)))
        self.assertEqual(doctor_photos.original_bytes("dr-demo"), _jpeg((3, 3, 3)))
        self.assertEqual(doctor_photos.photo_bytes("dr-demo")[1], "image/webp")
        self.assertIn("dr-demo", doctor_photos.stored_ids("doctors"))

    def test_a_symlink_out_of_the_folder_is_not_a_photo(self):
        outside = Path(self.doctors).parent / "secret.webp"
        outside.write_bytes(b"not ours")
        os.makedirs(self.doctors)
        os.symlink(outside, Path(self.doctors) / "dr-fuera.webp")
        self.assertIsNone(doctor_photos.photo_url("dr-fuera"))
        with self.assertRaises(doctor_photos.DoctorPhotoError):
            doctor_photos.photo_bytes("dr-fuera")

    def test_an_erasure_takes_every_version_and_the_photo_from_before(self):
        self._upload()
        os.makedirs(os.path.join(self.doctors, ".originals", "dra-uno"))
        self.assertEqual(doctor_photos.erase("dra-uno"), 2)
        self.assertEqual(self._all_files(self.doctors), [])
        self.assertIsNone(doctor_photos.photo_url("dra-uno"))

    def test_a_center_photo_is_a_version_too(self):
        area = doctor_photos._area("centers")
        with doctor_photos._portrait_lock("caps-norte", "centers"):
            doctor_photos._publish("caps-norte", "centers", {"jpg": (_jpeg(), "image/jpeg")})
        [name] = area.names()
        self.assertRegex(name, r"^caps-norte/[0-9a-f]{16}\.jpg$")
        self.assertEqual(doctor_photos.photo_bytes("caps-norte", "centers"), (_jpeg(), "image/jpeg"))
        self.assertTrue(doctor_photos._existing("caps-norte", "centers")[0].endswith(".jpg"))


class S3StoreTest(_Base):
    s3 = True

    def test_the_url_names_the_version_and_the_sprite_gets_a_real_file(self):
        out = self._upload()
        [ver] = doctor_photos._versions("doctors").values()
        self.assertTrue(out["foto_url"].endswith("?v=" + ver))
        self.assertTrue(self.bucket.exists(f"medico-fotos/dra-uno/{ver}/done"))
        self.assertFalse(os.path.exists(self.doctors), "nothing on the local volume")
        path, _mtime = doctor_photos._existing("dra-uno")
        self.assertTrue(path.startswith(doctor_photos._CACHE_DIR))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), doctor_photos.photo_bytes("dra-uno")[0])

    def test_a_store_that_does_not_answer_never_breaks_a_page(self):
        self._upload()
        url = doctor_photos.photo_url("dra-uno")
        doctor_photos._index.clear()
        with mock.patch.object(_FakeS3, "keys", side_effect=OSError("down")):
            self.assertIsNone(doctor_photos.photo_url("dra-uno"), "no listing: the initials, not a 500")
        self.assertEqual(doctor_photos.photo_url("dra-uno"), url)


if __name__ == "__main__":
    unittest.main()
