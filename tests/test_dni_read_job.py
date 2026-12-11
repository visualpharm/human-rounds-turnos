"""The reading of a DNI photo as the background job `dni.read` (owner, 2026-11-30: heavy work never in the
web process; spec stage 2, A6).

Where the heavy-queue worker runs (TURNOS_QUEUE_WORKER=1) the photo goes to the file store for minutes,
the upload answers at once «leyendo» with a token, the job reads it and removes it, and
`GET /api/ocr-dni/<token>` (the desk: `GET /api/admin/dni-photo/<token>`) answers what was read — the
same body the upload answered before. The row of a reading lives minutes, not days. The fair-use gate
counts what the worker recorded. Without a worker everything is as before: read in the request, nothing
kept.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_dni_read_job.py
"""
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

from app.admin_panel import admin_patients  # noqa: E402
from app.ai import ai_costs  # noqa: E402
from app.auth import turnstile  # noqa: E402
from app.core import config, db, jobs  # noqa: E402
from app.cuentas import ocr_dni, ocr_dni_router  # noqa: E402

import _dbtest  # noqa: E402

turnstile.ENV_PATH = ""
config.ENV_PATH = ""

_db = _dbtest.PerModuleDb("sana_turnos_test_dni_read_job")
PNG_1x1 = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCA"
           "AAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
_DESK = {"usuario": "mesa1", "rol": "admin"}


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM job_results")
            cur.execute("DELETE FROM ai_costs")
        ocr_dni._HITS.clear()
        ai_costs._WINDOW.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.photos = Path(self.tmp.name) / "dni"
        self.enterContext(patch.object(ocr_dni, "DNI_DIR", str(self.photos)))
        self.enterContext(_env.patched_env(TURNOS_FAKE_AI="1", TURNOS_OCR_PER_HOUR=None))
        app = FastAPI()
        app.include_router(ocr_dni_router.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.deferred = []

    def _defer(self, job_result_id, conn):
        self.deferred.append(job_result_id)
        return None

    def _queued(self):
        self.enterContext(_env.patched_env(TURNOS_QUEUE_WORKER="1", TURNOS_WORKER_GROUPS=None))
        real = jobs.submit
        self.enterContext(patch.object(jobs, "submit", lambda *a, **k: real(*a, defer=self._defer, **k)))

    def _kept(self):
        return sorted(os.listdir(self.photos)) if self.photos.is_dir() else []

    def _rows(self):
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT kind, state, extract(epoch FROM expires_at - created_at)::int AS life "
                        "FROM job_results ORDER BY id")
            return cur.fetchall()


class QueuedTest(_Base):
    def setUp(self):
        super().setUp()
        self._queued()

    def test_the_upload_answers_at_once_and_the_poll_gets_the_reading(self):
        with patch.object(ocr_dni, "leer_frente", wraps=ocr_dni.leer_frente) as read:
            j = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()
            self.assertEqual((j["ok"], j["estado"]), (True, "leyendo"))
            token = j["lectura"]
            read.assert_not_called()
            self.assertEqual(len(self._kept()), 2, "the photo and its note wait in the store")
            waiting = self.client.get(f"/api/ocr-dni/{token}")
            self.assertEqual((waiting.status_code, waiting.json(), waiting.headers.get("retry-after")),
                             (200, {"ok": True, "estado": "leyendo", "lectura": token}, "2"))
            self.assertEqual(jobs.run(self.deferred[0]), "done")
            read.assert_called_once()
        ready = self.client.get(f"/api/ocr-dni/{token}").json()
        self.assertEqual((ready["ok"], ready["estado"], ready["patient"]["dni"]), (True, "listo", "30123456"))
        self.assertIn("bbox", ready)
        self.assertEqual(self._kept(), [], "the photo is gone once read")

    def test_the_back_and_the_portrait_box_through_the_same_job(self):
        for lado, field in (("dorso", "domicilio"), ("foto", "bbox")):
            token = self.client.post("/api/ocr-dni", json={"lado": lado, "imageDataUrl": PNG_1x1}).json()["lectura"]
            self.assertEqual(jobs.run(self.deferred[-1]), "done")
            ready = self.client.get(f"/api/ocr-dni/{token}").json()
            self.assertEqual((ready["ok"], ready["estado"]), (True, "listo"))
            self.assertIn(field, ready)

    def test_an_unknown_reading_or_another_kind_of_job_is_404(self):
        self.assertEqual(self.client.get("/api/ocr-dni/" + "x" * 22).status_code, 404)
        self.assertEqual(self.client.get("/api/ocr-dni/../../etc").status_code, 404)
        foreign = jobs.submit("referral.read", "tok-of-an-order-1234")
        self.assertEqual(foreign["state"], "queued")
        self.assertEqual(self.client.get("/api/ocr-dni/tok-of-an-order-1234").status_code, 404)

    def test_a_full_queue_reads_as_the_reader_being_unavailable(self):
        with _env.patched_env(TURNOS_HEAVY_MAX_QUEUED="1"):
            jobs.submit("referral.read", "tok-of-an-order-1234")  # the one place in the queue
            j = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()
        self.assertEqual(j, {"ok": False, "motivo": "ia_no_disponible"})
        self.assertEqual(self._kept(), [], "a photo nobody will read is not kept")

    def test_a_reading_that_timed_out_is_the_reader_being_unavailable(self):
        token = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()["lectura"]
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE job_results SET state='failed', error_code='timeout'")
        self.assertEqual(self.client.get(f"/api/ocr-dni/{token}").json(),
                         {"ok": False, "estado": "listo", "motivo": "ia_no_disponible"})

    def test_a_photo_gone_before_the_worker_took_it(self):
        token = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()["lectura"]
        for name in self._kept():
            os.remove(self.photos / name)
        self.assertEqual(jobs.run(self.deferred[0]), "failed")
        self.assertEqual(self.client.get(f"/api/ocr-dni/{token}").json(), {"ok": False, "estado": "listo"})

    def test_the_row_of_a_reading_lives_minutes_and_an_expired_one_is_gone(self):
        token = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()["lectura"]
        jobs.run(self.deferred[0])
        row, = self._rows()
        self.assertLessEqual(int(row["life"]), 15 * 60)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE job_results SET expires_at = now() - interval '1 second'")
        self.assertEqual(self.client.get(f"/api/ocr-dni/{token}").status_code, 404, "what was read is not served")
        self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1})
        self.assertEqual([r["state"] for r in self._rows()], ["queued"], "the next upload sweeps the expired one")

    def test_a_photo_left_behind_is_swept(self):
        self.photos.mkdir(parents=True)
        old, fresh = self.photos / "old-token-0000000000.img", self.photos / "new-token-0000000000.img"
        old.write_bytes(b"x")
        fresh.write_bytes(b"x")
        then = time.time() - 2 * 3600
        os.utime(old, (then, then))
        self.assertEqual(ocr_dni.purge_leftovers(), 1)
        self.assertEqual(self._kept(), ["new-token-0000000000.img"])

    def test_the_desk_reads_through_the_same_job_without_the_portrait_box(self):
        out = admin_patients.read_dni_photo(_DESK, {"imageDataUrl": PNG_1x1})
        self.assertEqual((out["ok"], out["estado"]), (True, "leyendo"))
        self.assertEqual(admin_patients.dni_photo_state(out["lectura"]),
                         (200, {"ok": True, "estado": "leyendo", "lectura": out["lectura"]}))
        self.assertEqual(jobs.run(self.deferred[0]), "done")
        status, body = admin_patients.dni_photo_state(out["lectura"])
        self.assertEqual((status, body["estado"], body["patient"]["dni"]), (200, "listo", "30123456"))
        self.assertNotIn("bbox", body)
        self.assertEqual(admin_patients.dni_photo_state("y" * 22)[0], 404)

    def test_fair_use_counts_what_the_worker_recorded(self):
        _env.set_env(self, TURNOS_AI_ABUSE_MIN="2", TURNOS_AI_ABUSE_FAILS="2")
        for _ in range(2):
            ai_costs.record("ocr_frente", ip="testclient", recognized=False)
        ai_costs._WINDOW.clear()  # recorded by the worker: this process never saw it
        response = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"], "abuso")


class InlineTest(_Base):
    def test_without_the_worker_the_reading_is_in_the_request_and_nothing_is_kept(self):
        j = self.client.post("/api/ocr-dni", json={"lado": "frente", "imageDataUrl": PNG_1x1}).json()
        self.assertEqual((j["ok"], j["patient"]["dni"]), (True, "30123456"))
        self.assertNotIn("estado", j)
        self.assertEqual(self._kept(), [])
        self.assertEqual(self._rows(), [])
        desk = admin_patients.read_dni_photo(_DESK, {"imageDataUrl": PNG_1x1})
        self.assertEqual((desk["ok"], desk["patient"]["dni"]), (True, "30123456"))
        self.assertNotIn("bbox", desk)


if __name__ == "__main__":
    unittest.main()
