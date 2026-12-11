"""The avatar atlas and the doctor-page thumbnails are built by the job `avatar.assets` of the heavy queue
(owner, 2026-11-30: heavy work never in the web process; spec stage 4, D3 and D4).

Where the heavy-queue worker runs, a request never builds them: the web reads what the job published in
the file store — `avatar-sprite/current.json` (the atlas's URL and every face's crop) and
`avatar-sprite/thumbs.json` (each doctor's thumbnail) — and, until the job published, falls back as it
always did when they could not be built (per-photo URLs, the page's own style). A photo uploaded or
removed, and the web's start, ask the job again. Without the worker everything is built in the request,
as before.

Run:  python3 -W error::ResourceWarning -m unittest discover -s tests -p test_avatar_assets_job.py
"""
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from PIL import Image  # noqa: E402

from app.core import db, db_accounts, jobs  # noqa: E402
from app.patient_web import avatar_sprite, avatar_thumb  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_avatar_assets_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_COLORS = {"uno": (255, 0, 0), "dos": (0, 255, 0), "tres": (0, 0, 255)}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _reset():
    avatar_sprite._cache = None
    avatar_sprite._deadline = 0.0
    avatar_sprite._man_cache = None
    avatar_sprite._manifests.clear()
    avatar_thumb._cache.clear()


class _Base(unittest.TestCase):
    queued = True

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.photos = {}
        for mid, color in _COLORS.items():
            path = os.path.join(tmp.name, f"{mid}.png")
            Image.new("RGB", (400, 600), color).save(path)
            self.photos[mid] = path
        self.enterContext(patch.object(avatar_sprite, "SPRITE_DIR", os.path.join(tmp.name, "avatar-sprite")))
        self.enterContext(patch.object(avatar_sprite, "_inputs", return_value=(list(_COLORS), [])))
        self.enterContext(patch("app.patient_web.doctor_photos._existing",
                                side_effect=lambda mid, ent="doctors": (self.photos[mid], 1) if mid in self.photos else None))
        self.enterContext(patch("app.core.sitedata.path", side_effect=lambda *parts: os.path.join(tmp.name, "no-pack", *parts)))
        _reset()
        self.addCleanup(_reset)
        self.deferred = []
        if self.queued:
            self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
            real = jobs.submit
            self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
                *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))
        else:
            self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER=None))


class AtlasJobTest(_Base):
    def test_a_request_never_builds_the_atlas_and_falls_back_until_the_job_published(self):
        with patch.object(avatar_sprite, "_build", side_effect=AssertionError("built in the request")):
            self.assertEqual(avatar_sprite.styles(list(_COLORS)), {})
            self.assertEqual(avatar_sprite.styles(list(_COLORS)), {})
        self.assertEqual(len(self.deferred), 1, "one job for both looks")
        jobs.run(self.deferred[0])
        _reset()  # another web process: what the job published, not this one's memory
        with patch.object(avatar_sprite, "_build", side_effect=AssertionError("built in the request")):
            styles = avatar_sprite.styles(list(_COLORS))
        self.assertEqual(set(styles), set(_COLORS))
        url = re.search(r"url\('/avatar-sprite/([0-9a-f]{16})\.webp'\)", styles["uno"]).group(1)
        self.assertTrue(avatar_sprite.atlas_bytes(url).startswith(b"RIFF"))

    def test_a_photo_changed_asks_the_job_again(self):
        avatar_sprite.styles(list(_COLORS))
        jobs.run(self.deferred[0])
        avatar_sprite.invalidate()
        self.assertEqual(len(self.deferred), 2)

    def test_the_warm_up_every_two_seconds_never_asks_a_rebuild_only_the_start_does(self):
        from app.patient_web import site_doctors
        avatar_sprite.styles(list(_COLORS))
        jobs.run(self.deferred[0])
        _reset()
        site_doctors._sprite_memo = None
        for _ in range(3):  # cache_warmup.py calls it every INTERVALO
            site_doctors.warm_avatar_sprite()
        self.assertEqual(len(self.deferred), 1)
        site_doctors.boot_avatar_sprite()
        self.assertEqual(len(self.deferred), 2)

    def test_the_thumbnails_are_published_by_the_same_job(self):
        with patch.object(avatar_thumb, "_draw", side_effect=AssertionError("drawn in the request")):
            self.assertIsNone(avatar_thumb.url("uno"))
        jobs.run(self.deferred[0])
        _reset()
        with patch.object(avatar_thumb, "_draw", side_effect=AssertionError("drawn in the request")):
            url = avatar_thumb.url("uno")
            self.assertRegex(url, r"^/doctor-thumb/uno\.[0-9a-f]{16}\.webp$")
            data, current = avatar_thumb.thumb_bytes(url[len("/doctor-thumb/"):-len(".webp")])
            self.assertTrue(current)
            self.assertTrue(data.startswith(b"RIFF"))
            stale = avatar_thumb.thumb_bytes("uno.0000000000000000")
            self.assertEqual((stale[0], stale[1]), (data, False))


class WithoutWorkerTest(_Base):
    queued = False

    def test_the_atlas_and_thumbnails_are_built_in_the_request_as_before(self):
        self.assertEqual(set(avatar_sprite.styles(list(_COLORS))), set(_COLORS))
        self.assertRegex(avatar_thumb.url("uno"), r"^/doctor-thumb/uno\.[0-9a-f]{16}\.webp$")


if __name__ == "__main__":
    unittest.main()
