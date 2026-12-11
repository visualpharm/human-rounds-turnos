"""test_admin_appointments_router.py — native ASGI contract for
`admin_panel/admin_appointments_router.py` (native-migration campaign,
family F3, docs/roadmap/native-migration-campaign-20260826.md).

Offline only: no Postgres, no network — same fixture strategy as
`tests/test_admin_users_router.py`.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="")
_env.process_defaults(TURNOS_FAKE_AI="1")
_env.process_defaults(TURNOS_SKIP_HSI="1")
_env.process_defaults(TURNOS_ADMIN_USER="admin")
_env.process_defaults(TURNOS_ADMIN_PASS="test-pass-123")
_env.process_defaults(TURNOS_ADMIN_TOTP_SECRET="")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import admin_auth  # noqa: E402
from app.admin_panel import admin_appointments_router  # noqa: E402
from app.core import config  # noqa: E402
from app.patient_web import catalog  # noqa: E402

config.ENV_PATH = ""
config._reset_cache_para_tests()


def setUpModule():
    # Only for this file's tests, put back when they are done: set at import it stayed in the process and
    # switched modules off for every file run after it in the one-process run.
    _env.set_env_for_module(ENABLED_MODULES="turnos")
    config._reset_cache_para_tests()


def tearDownModule():
    config._reset_cache_para_tests()

_FIXTURE_TOKEN = "fixture-admin"
_FIXTURE_IDENTITY = {"usuario": "admin", "rol": "admin"}
_SERVICIO = {"id": "svc-1", "nombre": "Clinica general", "centro": "sede-1", "cluster": "clinica"}


def _verify_token_fixture(token):
    if token == _FIXTURE_TOKEN:
        return dict(_FIXTURE_IDENTITY)
    return None


class TestNativeAdminAppointmentsRouter(unittest.TestCase):
    def setUp(self):
        self._verify_patch = patch.object(admin_auth, "_verify_token", side_effect=_verify_token_fixture)
        self._verify_patch.start()
        self.addCleanup(self._verify_patch.stop)
        self._security_patch = patch.object(
            admin_auth, "account_security",
            return_value={"tiene_2fa": True, "2fa_deadline": None, "2fa_vencido": False},
        )
        self._security_patch.start()
        self.addCleanup(self._security_patch.stop)
        self._centros_patch = patch.object(admin_auth, "centros_permitidos", return_value=None)
        self._centros_patch.start()
        self.addCleanup(self._centros_patch.stop)

        app = FastAPI()
        app.include_router(admin_appointments_router.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.cookies = {"st_admin": _FIXTURE_TOKEN}

    def test_slots_invalid_service(self):
        with patch.object(catalog, "services", return_value=[]):
            native = self.client.get(
                "/api/admin/appointment-slots?servicio_id=missing", cookies=self.cookies,
            )
        self.assertEqual(native.status_code, 400)
        self.assertEqual(native.json(), {"error": "servicio_id inválido"})

    def test_slots_no_appointments_offered(self):
        from app.patient_web import site_availability
        with patch.object(catalog, "services", return_value=[_SERVICIO]), \
             patch.object(site_availability, "_books_by_mode", return_value=False):
            native = self.client.get(
                "/api/admin/appointment-slots?servicio_id=svc-1", cookies=self.cookies,
            )
        self.assertEqual(native.json(), {"libres": [], "sobreturnos": []})

    def test_create_invalid_service(self):
        body = {"dni": "20123456", "servicio_id": "missing", "dia": "2026-09-01", "hora": "10:00"}
        from app.core import db_accounts
        with patch.object(catalog, "services", return_value=[]), \
             patch.object(db_accounts, "get_user", return_value={
                 "dni": "20123456", "activo": True, "nombre": "Ana", "apellido": "Gomez",
             }):
            native = self.client.post("/api/admin/appointments", json=body, cookies=self.cookies)
        self.assertEqual(native.status_code, 400)
        self.assertEqual(native.json(), {"error": "servicio_id inválido"})

    def test_create_patient_not_found(self):
        body = {"dni": "20123456", "servicio_id": "svc-1", "dia": "2026-09-01", "hora": "10:00"}
        from app.core import db_accounts
        with patch.object(db_accounts, "get_user", return_value=None):
            native = self.client.post("/api/admin/appointments", json=body, cookies=self.cookies)
        self.assertEqual(native.status_code, 404)
        self.assertEqual(native.json(), {"error": "paciente_no_encontrado"})

    def test_module_disabled_is_404(self):
        from app.core import app_modules
        with patch.object(app_modules, "is_enabled", return_value=False):
            native = self.client.get("/api/admin/appointment-slots", cookies=self.cookies)
        self.assertEqual(native.status_code, 404)


if __name__ == "__main__":
    unittest.main()
