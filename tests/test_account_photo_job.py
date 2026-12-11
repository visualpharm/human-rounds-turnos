"""The patient's own photo and its Gravatar as jobs of the heavy queue (owner, 2026-11-30: heavy work never in
the web process; spec stage 4, D1).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) an upload waits in the file store for minutes, the
POST answers at once «procesando» with a token, the job `photo.normalize` decodes and re-encodes it
(core/photo_guard) into the account's photo and removes the upload, and `GET /api/account/photo?lectura=<token>`
answers what the POST answered before — only to the same account. The Gravatar of the account's email is
fetched by the job `gravatar.fetch`, kept ten minutes in its row; until it is there the photo is «none»
and not cached. Without a worker everything is as before: decoded and fetched in the request.

Run:  python3 -W error::ResourceWarning -m unittest discover -s tests -p test_account_photo_job.py
"""
import base64
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.core import db, db_accounts, jobs, photo_guard  # noqa: E402
from app.cuentas import account_photo, account_photo_router  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_account_photo_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))
_DNI, _OTHER = "30888777", "30888778"


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), (12, 128, 240)).save(buf, format="PNG")
    return buf.getvalue()


def _jpg():
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), (200, 20, 20)).save(buf, format="JPEG")
    return buf.getvalue()


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base(unittest.TestCase):
    queued = True

    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        self.uid = self._account(_DNI)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.uploads = Path(self.tmp.name) / "fotos-subidas"
        self.enterContext(patch.object(account_photo, "PHOTOS_DIR", str(Path(self.tmp.name) / "cuenta-fotos")))
        self.enterContext(patch.object(account_photo, "UPLOADS_DIR", str(self.uploads)))
        self.gravatars = Path(self.tmp.name) / "gravatar"
        self.enterContext(patch.object(account_photo, "GRAVATARS_DIR", str(self.gravatars)))
        self.enterContext(patch("app.core.db_backup.purged_file_record", lambda key, reason, conn=None: None))
        self.enterContext(patch.object(account_photo, "_GRAVATAR_OFF", False))
        self.enterContext(patch.object(account_photo, "_grav_cache", {}))
        self.me = {"dni": _DNI, "id": self.uid, "email": ""}
        self.enterContext(patch.object(account_photo, "_user", lambda request: self.me))
        self.deferred = []
        if self.queued:
            self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
            real = jobs.submit
            self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
                *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))
        else:
            self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER=None))
        app = FastAPI()
        app.include_router(account_photo_router.router)
        from app.core import deps
        deps.install_early_response(app)
        self.client = self.enterContext(TestClient(app))

    @staticmethod
    def _account(dni):
        found = db_accounts.get_user(dni)
        if not found:
            db_accounts.create_user(dni, "Ana", "Paz", "1980-01-01", "F", "1155550000", "Clave-123456")
            found = db_accounts.get_user(dni)
        return int(found["id"])

    def _post(self, raw):
        return self.client.post("/api/account/photo", json={"data_b64": base64.b64encode(raw).decode("ascii")})

    def _poll(self, lectura):
        return self.client.get("/api/account/photo", params={"lectura": lectura})

    def _waiting(self):
        return sorted(os.listdir(self.uploads)) if self.uploads.is_dir() else []


class UploadJobTest(_Base):
    def test_the_upload_is_decoded_by_the_job_not_the_request(self):
        with patch.object(photo_guard, "normalize", wraps=photo_guard.normalize) as decoded:
            answer = self._post(_png())
            decoded.assert_not_called()
            self.assertEqual(answer.status_code, 200)
            body = answer.json()
            self.assertEqual(body["estado"], "procesando")
            self.assertEqual(len(self._waiting()), 1, "the upload waits in the file store")
            self.assertEqual(account_photo.keys_of(self.uid), [], "no photo until the job ran")
            self.assertEqual(self._poll(body["lectura"]).json()["estado"], "procesando")
            jobs.run(self.deferred[0])
            decoded.assert_called_once()
        done = self._poll(body["lectura"])
        self.assertEqual((done.status_code, done.json()), (200, {"ok": True, "estado": "listo"}))
        self.assertEqual(len(account_photo.keys_of(self.uid)), 1)
        self.assertEqual(self._waiting(), [], "the job removed the upload")
        served = self.client.get("/api/account/photo")
        self.assertEqual((served.status_code, served.headers["content-type"]), (200, "image/jpeg"))

    def test_a_photo_the_guard_rejects_is_the_poll_answer(self):
        body = self._post(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>").json()
        jobs.run(self.deferred[0])
        done = self._poll(body["lectura"])
        self.assertEqual(done.status_code, 400)
        self.assertTrue(done.json().get("error"))
        self.assertEqual(account_photo.keys_of(self.uid), [])
        self.assertEqual(self._waiting(), [])

    def test_another_account_never_reads_the_upload(self):
        body = self._post(_png()).json()
        self.me = {"dni": _OTHER, "id": self._account(_OTHER), "email": ""}
        self.assertEqual(self._poll(body["lectura"]).status_code, 404)
        self.assertEqual(self._poll("no-such-token").status_code, 404)

    def test_an_upload_left_is_swept_after_the_hour(self):
        self.uploads.mkdir(parents=True)
        old = self.uploads / "old-token-000000000000"
        old.write_bytes(b"x")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(account_photo.purge_leftovers(), 1)
        self.assertEqual(self._waiting(), [])


class GravatarJobTest(_Base):
    def setUp(self):
        super().setUp()
        self.me = dict(self.me, email="ana.paz@example.com")

    def test_the_gravatar_is_fetched_by_the_job(self):
        with patch.object(account_photo, "_fetch_gravatar", return_value=(_jpg(), "jpg", "image/jpeg")) as fetched:
            first = self.client.get("/api/account/photo")
            fetched.assert_not_called()
            self.assertEqual(first.status_code, 204)
            self.assertEqual(first.headers["cache-control"], "no-store", "a later look gets the gravatar")
            self.assertEqual(self.client.get("/api/account/photo", params={"probe": "1"}).json()["source"], "none")
            self.assertEqual(len(self.deferred), 1, "one job for both looks")
            jobs.run(self.deferred[0])
            fetched.assert_called_once()
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT result_json::text AS r FROM job_results WHERE kind = 'gravatar.fetch'")
            self.assertNotIn(base64.b64encode(_jpg()).decode("ascii")[:40], cur.fetchone()["r"],
                             "the picture is in the file store, never in the database")
        self.assertEqual(len(os.listdir(self.gravatars)), 1)
        account_photo._grav_cache.clear()  # another web process: the store and the row, not this one's memory
        served = self.client.get("/api/account/photo")
        self.assertEqual((served.status_code, served.content), (200, _jpg()))
        self.assertEqual(self.client.get("/api/account/photo", params={"probe": "1"}).json()["source"], "gravatar")
        self.assertEqual(len(self.deferred), 1)

    def test_a_gravatar_is_swept_after_its_ten_minutes(self):
        self.gravatars.mkdir(parents=True)
        old = self.gravatars / ("a" * 32)
        old.write_bytes(b"x")
        then = time.time() - 700
        os.utime(old, (then, then))
        self.assertEqual(account_photo.purge_gravatars(), 1)
        self.assertEqual(os.listdir(self.gravatars), [])

    def test_an_email_without_gravatar_is_none_after_the_job(self):
        with patch.object(account_photo, "_fetch_gravatar", return_value=None):
            self.client.get("/api/account/photo")
            jobs.run(self.deferred[0])
        account_photo._grav_cache.clear()
        answer = self.client.get("/api/account/photo")
        self.assertEqual(answer.status_code, 204)
        self.assertEqual(answer.headers["cache-control"], "private, max-age=600")
        self.assertEqual(len(self.deferred), 1)


class WithoutWorkerTest(_Base):
    queued = False

    def test_the_upload_is_stored_in_the_request_as_before(self):
        answer = self._post(_png())
        self.assertEqual((answer.status_code, answer.json()), (200, {"ok": True}))
        self.assertEqual(len(account_photo.keys_of(self.uid)), 1)
        self.assertEqual(self._waiting(), [])

    def test_the_gravatar_is_fetched_in_the_request_as_before(self):
        self.me = dict(self.me, email="ana.paz@example.com")
        with patch.object(account_photo, "_fetch_gravatar", return_value=(_jpg(), "jpg", "image/jpeg")) as fetched:
            served = self.client.get("/api/account/photo")
            fetched.assert_called_once()
        self.assertEqual((served.status_code, served.content), (200, _jpg()))


if __name__ == "__main__":
    unittest.main()
