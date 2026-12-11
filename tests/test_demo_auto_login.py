"""The public demo never shows a password form: the sign-in gates open the demo
accounts by themselves, and the session key outlives a restart."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _lifespan  # noqa: E402
import _env  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.admin_panel import admin_login_screen  # noqa: E402
from app.cuentas import accounts_router  # noqa: E402
from app.ops import demo_installation, demo_installation_router  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def setUpModule():
    _lifespan.no_background_services()


def _env_demo(**extra):
    return _env.patched_env({"TURNOS_DEMO_MODE": "1", "TURNOS_DEMO_REFRESH_OFF": "1",
                             "TURNOS_ADMIN_SECRET": "test-demo-secret", **extra})


def _request(cookie=None):
    headers = {"cookie": "st_admin=" + cookie} if cookie else {}
    return SimpleNamespace(headers=headers)


class TestAdminLoginEntry(unittest.TestCase):
    def test_not_the_demo_means_no_entry(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "0", "TURNOS_ADMIN_SECRET": "x"}, clear=False):
            self.assertEqual(
                demo_installation_router.admin_login_entry(_request(), "/admin/solicitudes"), "")

    def test_a_visitor_with_no_session_enters_as_the_demo_admin_and_returns_to_the_screen(self):
        with _env_demo():
            entry = demo_installation_router.admin_login_entry(_request(), "/admin/solicitudes")
            bare = demo_installation_router.admin_login_entry(_request(), "/admin")
        self.assertEqual(entry, "/admin/demo-access?next=%2Fadmin%2Fsolicitudes")
        self.assertEqual(bare, "/admin/demo-access")

    def test_an_expired_doctor_session_reopens_as_the_doctor(self):
        with _env_demo():
            with mock.patch.object(admin_auth, "_password_stamp", return_value=None), \
                    mock.patch.object(admin_auth, "_totp_stamp", return_value=None):
                token = admin_auth._mint_token(demo_installation.demo_doctor_user(), "medico")
            entry = demo_installation_router.admin_login_entry(_request(token), "/admin/cola")
        self.assertTrue(entry.startswith("/admin/demo-doctor-access"), entry)

    def test_the_entry_lands_on_next_only_when_it_is_a_screen_of_that_role(self):
        with _env_demo(), _client() as client, \
                mock.patch.object(admin_auth, "_mint_token", return_value="t"), \
                mock.patch.object(admin_auth, "_set_cookie_from", return_value="st_admin=t"):
            ok = client.get("/admin/demo-access?next=/admin/reportes", follow_redirects=False)
            evil = client.get("/admin/demo-access?next=https://evil.example/x", follow_redirects=False)
            bare = client.get("/admin/demo-access", follow_redirects=False)
        self.assertEqual(ok.headers["location"], "/admin/reportes")
        self.assertEqual(evil.headers["location"], "/admin/solicitudes")
        self.assertEqual(bare.headers["location"], "/admin/solicitudes")


def _client():
    app = FastAPI()
    app.include_router(demo_installation_router.router)
    app.include_router(admin_login_screen.router)
    return TestClient(app, client=("127.0.0.1", 12345))


class TestAdminLoginGate(unittest.TestCase):
    def test_the_gate_redirects_to_the_demo_entry_and_keeps_the_screen(self):
        with _env_demo(), _client() as client:
            r = client.get("/admin/login?next=/admin/solicitudes", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "/admin/demo-access?next=%2Fadmin%2Fsolicitudes")

    def test_password_one_keeps_the_form_on_the_demo(self):
        with _env_demo(), _client() as client, \
                mock.patch.object(admin_login_screen, "_db_is_down", return_value=False):
            r = client.get("/admin/login?password=1", follow_redirects=False)
        self.assertEqual(r.status_code, 200)
        self.assertIn("<form", r.text)

    def test_a_non_demo_installation_keeps_the_password_form(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "0", "TURNOS_ADMIN_SECRET": "x"}, clear=False), \
                _client() as client, \
                mock.patch.object(admin_login_screen, "_db_is_down", return_value=False):
            r = client.get("/admin/login?next=/admin/solicitudes", follow_redirects=False)
        self.assertEqual(r.status_code, 200)


class TestPatientSignIn(unittest.TestCase):
    def _q(self, **q):
        return SimpleNamespace(query_params=q)

    def test_the_demo_sign_in_page_opens_the_demo_patient(self):
        with _env_demo(), mock.patch.object(demo_installation, "patient_seeded", return_value=False):
            # a demo whose patient is not seeded keeps the form (no raw 503)
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q()))
        with _env_demo(), mock.patch.object(demo_installation, "patient_seeded", return_value=True):
            self.assertTrue(accounts_router._demo_opens_by_itself(self._q(mode="login")))
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q(mode="login", password="1")))
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q(mode="register")))
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q(modo="registro")))
            # The bare address (and so `/account#mcp`: the server never sees
            # the hash) opens the demo patient too, never the password form.
            self.assertTrue(accounts_router._demo_opens_by_itself(self._q()))
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q(password="1")))

    def test_the_demo_entry_carries_a_safe_next(self):
        self.assertEqual(accounts_router._demo_entry(self._q()), "/account/demo-access")
        self.assertEqual(accounts_router._demo_entry(self._q(next="/service/x?a=1")),
                         "/account/demo-access?next=%2Fservice%2Fx%3Fa%3D1")
        for bad in ("//evil.example", "https://evil.example", "/a\\b", "/a b"):
            self.assertEqual(accounts_router._demo_entry(self._q(next=bad)), "/account/demo-access")

    def test_another_installation_keeps_its_sign_in_page(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "0"}, clear=False):
            self.assertFalse(accounts_router._demo_opens_by_itself(self._q(mode="login")))


class TestSessionKeySurvivesARestart(unittest.TestCase):
    def test_a_session_opened_before_the_restart_still_opens_after_it(self):
        with _env_demo(), mock.patch.object(admin_auth, "_password_stamp", return_value=None), \
                mock.patch.object(admin_auth, "_totp_stamp", return_value=None), \
                mock.patch.object(admin_auth, "_is_revoked", return_value=False):
            token = admin_auth._mint_token(demo_installation.demo_user(), "admin")
        # a new process: nothing in memory, the same environment of the app
        with _env_demo(), mock.patch.object(admin_auth, "_password_stamp", return_value=None), \
                mock.patch.object(admin_auth, "_totp_stamp", return_value=None), \
                mock.patch.object(admin_auth, "_is_revoked", return_value=False):
            self.assertEqual(admin_auth._verify_token(token),
                             {"usuario": demo_installation.demo_user(), "rol": "admin"})
        # a different key (a restart that lost the setting) closes it: the reason the demo pins it
        with _env_demo(TURNOS_ADMIN_SECRET="another"), \
                mock.patch.object(admin_auth, "_is_revoked", return_value=False):
            self.assertIsNone(admin_auth._verify_token(token))


if __name__ == "__main__":
    unittest.main()
