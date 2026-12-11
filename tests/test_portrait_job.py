"""A doctor's or center's photo upload as the staff job `photo.portrait` (owner, 2026-11-30: heavy work never in
the web process; spec stage 4, D2).

Where the heavy-queue worker runs, `POST /api/admin/{entity}/{id}/photo` and `POST /api/mi/foto` keep their
checks in the request — the record's 404, a broken or oversized upload — and hand the decoding and the write
to the job: the upload waits in the file store (`retratos-subidos/`) until the job took it, the answer is
«trabajando» with the job's id, and `GET /api/admin/trabajos/<id>` answers exactly what the POST answered
before. A portrait action (rotate, process, restore) is the same job on the kept original.

Run:  python3 -W error::ResourceWarning -m unittest discover -s tests -p test_portrait_job.py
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

from app.core import admin_jobs, db, db_accounts, jobs, permissions  # noqa: E402
from app.patient_web import doctor_photos, portrait_processing  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_portrait_job", seed=lambda: db_accounts.get_user("__forzar_esquema__"))


def _picture(size=(900, 1200)):
    out = io.BytesIO()
    Image.new("RGB", size, (180, 130, 80)).save(out, format="JPEG")
    return out.getvalue()


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class PortraitJobTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            conn.commit()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.uploads = Path(tmp.name) / "retratos-subidos"
        for target, value in [
            ("app.core.app_modules.is_enabled", lambda module_id: module_id == "turnos"),
            ("app.auth.admin_auth._verify_token", lambda token: {"usuario": token, "rol": "medico" if token.startswith("medico") else token}
             if token in ("medico", "medico2", "admin") else None),
            ("app.auth.admin_auth.account_security", lambda *a, **k: {"tiene_2fa": True, "2fa_deadline": None, "2fa_vencido": False}),
            ("app.core.permissions.access_for", lambda user, role: {"slug": role, "state": "ok",
                                                                    "permissions": frozenset(permissions.BUILTIN_ROLES[role]["permissions"])}),
            ("app.core.db_operators.operator_doctor_id", lambda user: "doctor"),
            ("app.patient_web.doctor_photos._doc", lambda *a: {"id": "doctor", "nombre": "Professional fixture"}),
            ("app.patient_web.doctor_photos._invalidar_sprite", lambda: None),
        ]:
            self.enterContext(patch(target, side_effect=value))
        self.enterContext(patch.object(doctor_photos, "PHOTOS_DIR", tmp.name))
        self.enterContext(patch.object(doctor_photos, "UPLOADS_DIR", str(self.uploads)))
        self.deferred = []
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(
            *a, defer=lambda job_result_id, conn, lock=None: self.deferred.append(job_result_id), **k)))
        from app.patient_web.doctor_photos_router import router
        app = FastAPI()
        app.include_router(router)
        self.client = self.enterContext(TestClient(app))
        self.client.cookies.set("st_admin", "medico")

    def _waiting(self):
        return sorted(os.listdir(self.uploads)) if self.uploads.is_dir() else []

    def _post(self, url, payload):
        return self.client.post(url, json=payload)

    def test_the_upload_is_decoded_by_the_job_and_answers_as_before(self):
        raw = _picture()
        with patch.object(portrait_processing, "portrait", wraps=portrait_processing.portrait) as drawn:
            answer = self._post("/api/mi/foto", {"data_b64": base64.b64encode(raw).decode()})
            drawn.assert_not_called()
            self.assertEqual((answer.status_code, answer.json()["estado"]), (200, "trabajando"))
            self.assertEqual(len(self._waiting()), 1, "the upload waits in the file store")
            jobs.run(self.deferred[0])
            drawn.assert_called_once()
        status, body = admin_jobs.state(answer.json()["lectura"], {"usuario": "medico"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(body["foto_url"].startswith("/doctor-photo/doctor?"))
        self.assertEqual(body["status"], "procesada")
        self.assertEqual(doctor_photos.original_bytes("doctor"), raw)
        self.assertEqual(self._waiting(), [], "the job removed the upload")
        self.assertEqual(admin_jobs.state(answer.json()["lectura"], {"usuario": "admin"})[0], 404, "only its owner")

    def test_the_checks_before_the_decoding_still_answer_in_the_request(self):
        with patch.object(doctor_photos, "MAX_BYTES", 1024):
            too_big = self._post("/api/admin/doctors/doctor/photo",
                                 {"data_b64": base64.b64encode(b"x" * 2048).decode()})
        self.assertEqual(too_big.status_code, 413)
        broken = self._post("/api/admin/doctors/doctor/photo", {"data_b64": "%%%"})
        self.assertEqual(broken.status_code, 400)
        self.assertEqual(self.deferred, [])
        self.assertEqual(self._waiting(), [])

    def test_a_portrait_action_is_the_same_job_on_the_kept_original(self):
        self._post("/api/mi/foto", {"data_b64": base64.b64encode(_picture()).decode()})
        jobs.run(self.deferred[0])
        answer = self._post("/api/mi/foto", {"action": "rotate", "rotation": 90})
        self.assertEqual(answer.json()["estado"], "trabajando")
        jobs.run(self.deferred[1])
        status, body = admin_jobs.state(answer.json()["lectura"], {"usuario": "medico"})
        self.assertEqual((status, body["rotation"]), (200, 90))

    def test_a_photo_the_decoder_refuses_is_the_jobs_answer(self):
        answer = self._post("/api/mi/foto", {"data_b64": base64.b64encode(b"not an image at all").decode()})
        jobs.run(self.deferred[0])
        status, body = admin_jobs.state(answer.json()["lectura"], {"usuario": "medico"})
        self.assertEqual(status, 400)
        self.assertTrue(body.get("error"))
        self.assertEqual(self._waiting(), [])

    def test_an_upload_left_is_swept_after_the_hour(self):
        self.uploads.mkdir(parents=True)
        old = self.uploads / "old-token-000000000000"
        old.write_bytes(b"x")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(doctor_photos.purge_leftovers(), 1)
        self.assertEqual(self._waiting(), [])


if __name__ == "__main__":
    unittest.main()
