"""test_event_loop_handlers.py — the handlers that did synchronous work on the event loop.

uvicorn runs one process, so a blocking call inside an `async def` route stops EVERY other route
until it returns. Three handlers did that: the translated legal pages (`/terms.html`, `/privacy.html`;
an AI translation takes up to 60 s), the settings probes (`POST /api/admin/settings/probar`; 6-120 s)
and the doctor thumbnail (`GET /doctor-thumb/<name>.webp`; Pillow decode + WEBP). Each must run its
blocking part in the threadpool like the other routes do.

The probe is `asyncio.get_running_loop()`: it succeeds only on the event loop's own thread and raises
in a threadpool worker, so a stub that calls it tells where the real function would have run.
"""

import asyncio
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app import main as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.admin_panel import settings_admin  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.core import i18n, site_identity  # noqa: E402
from app.patient_web import avatar_thumb  # noqa: E402


def _on_the_loop():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class _Where:
    """A stub that records whether it ran on the event loop."""

    def __init__(self, result):
        self.result = result
        self.on_loop = []

    def __call__(self, *args, **kwargs):
        self.on_loop.append(_on_the_loop())
        return self.result


class TestHandlersLeaveTheEventLoop(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(i18n, "enabled_languages", return_value=["es", "en"])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app_module.app)
        self.addCleanup(self.client.close)

    def test_legal_pages_render_off_the_loop(self):
        for path in ("/terms.html", "/privacy.html"):
            with self.subTest(path=path):
                where = _Where((b"<html></html>", "text/html"))
                with patch.object(site_identity, "render_page", where):
                    r = self.client.get(path)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(where.on_loop, [False])

    def test_legal_pages_keep_the_visitors_language(self):
        seen = []

        def render(template, lang=None):
            seen.append(lang)
            return b"<html></html>", "text/html"

        with patch.object(site_identity, "render_page", render):
            self.client.get("/terms.html", cookies={"lang": "en"})
        self.assertEqual(seen, ["en"])

    def test_settings_probe_runs_off_the_loop(self):
        where = _Where({"ok": True, "detalle": "x"})
        identity = {"usuario": "admin", "rol": "admin"}
        with patch.object(admin_auth, "_verify_token",
                          side_effect=lambda t: dict(identity) if t == "fixture-admin" else None), \
                patch.object(admin_auth, "account_security",
                             return_value={"tiene_2fa": True, "2fa_deadline": None, "2fa_vencido": False}), \
                patch.object(settings_admin, "resolve_probe", where):
            r = self.client.post("/api/admin/settings/probar", json={"integracion": "openrouter"},
                                 cookies={"st_admin": "fixture-admin"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(where.on_loop, [False])

    def test_doctor_thumb_renders_off_the_loop(self):
        where = _Where((b"RIFFxxxxWEBP", True))
        with patch.object(avatar_thumb, "thumb_bytes", where):
            r = self.client.get("/doctor-thumb/dr-x.0123456789abcdef.webp")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(where.on_loop, [False])


if __name__ == "__main__":
    unittest.main()
