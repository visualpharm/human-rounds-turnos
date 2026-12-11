"""Every tab of the demo keeps its own role (core/demo_tab_role_middleware.py);
pinamar and salud are left exactly as they were."""

import asyncio
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
from app.core import demo_tab_role_middleware as mw  # noqa: E402
from app.ops import demo_installation  # noqa: E402


def _run(path, cookie=None, role_header=None, set_cookies=()):
    """Drive the middleware once; return (cookie header the app saw, response headers)."""
    seen = {}

    async def app(scope, receive, send):
        seen["cookie"] = dict(scope["headers"]).get(b"cookie", b"").decode()
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"set-cookie", c.encode()) for c in set_cookies]})
        await send({"type": "http.response.body", "body": b""})

    sent = []

    async def send(message):
        sent.append(message)

    headers = []
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    if role_header:
        headers.append((b"x-demo-role", role_header.encode()))
    scope = {"type": "http", "path": path, "headers": headers}
    asyncio.run(mw.DemoTabRoleMiddleware(app)(scope, None, send))
    out = [v.decode() for k, v in sent[0]["headers"] if k == b"set-cookie"]
    return seen["cookie"], out


JAR = "lang=es; st_admin=LEGACY; st_admin__doctor=DOC; st_admin__admin=ADM; st_ses__patient=PAT; st_ses=LEGACYP"


class TestScopedCookies(unittest.TestCase):
    def test_a_tab_sees_only_its_roles_sessions_under_the_standard_names(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            doctor, _ = _run("/admin/solicitudes", cookie=JAR + "; demo_role=doctor")
            admin, _ = _run("/api/admin/whoami", cookie=JAR, role_header="admin")
            patient, _ = _run("/account", cookie=JAR + "; demo_role=patient")
        self.assertIn("st_admin=DOC", doctor)
        self.assertNotIn("ADM", doctor)
        self.assertNotIn("LEGACY", doctor)
        self.assertNotIn("PAT", doctor)
        self.assertIn("lang=es", doctor)
        self.assertIn("st_admin=ADM", admin)
        self.assertNotIn("DOC", admin)
        self.assertIn("st_ses=PAT", patient)
        self.assertNotIn("st_admin", patient)

    def test_the_header_beats_the_cookie_and_an_unknown_role_is_no_role(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            seen, _ = _run("/x", cookie=JAR + "; demo_role=doctor", role_header="admin")
            untouched, _ = _run("/x", cookie=JAR + "; demo_role=root")
        self.assertIn("st_admin=ADM", seen)
        self.assertEqual(untouched, JAR + "; demo_role=root")

    def test_a_role_with_no_session_is_signed_out_not_someone_elses(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            seen, _ = _run("/admin/x", cookie=JAR + "; demo_role=zoonosis")
        self.assertNotIn("st_admin", seen)
        self.assertNotIn("DOC", seen)


class TestSetCookies(unittest.TestCase):
    def test_a_session_cookie_is_stored_under_the_tabs_role(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            _, out = _run("/api/admin/whoami", role_header="doctor",
                          set_cookies=["st_admin=NEW; Max-Age=5; Path=/; HttpOnly", "lang=en; Path=/"])
        self.assertEqual(out, ["st_admin__doctor=NEW; Max-Age=5; Path=/; HttpOnly", "lang=en; Path=/"])

    def test_an_entry_names_its_role_sets_both_cookies_and_the_marker_for_the_new_tab(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            _, out = _run("/admin/demo-doctor-access", cookie="demo_role=admin",
                          set_cookies=["st_admin=TOK; Max-Age=5; Path=/; HttpOnly"])
        self.assertIn("st_admin=TOK; Max-Age=5; Path=/; HttpOnly", out)  # scripted clients keep working
        self.assertIn("st_admin__doctor=TOK; Max-Age=5; Path=/; HttpOnly", out)
        self.assertIn("demo_role=doctor; Path=/; SameSite=Lax", out)
        self.assertTrue(any(c.startswith("demo_entry=doctor; Max-Age=30") for c in out))

    def test_a_failed_entry_sets_no_role_cookies_and_a_sign_out_clears_both_names(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            seen = {}

            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 503, "headers": []})
                await send({"type": "http.response.body", "body": b""})

            sent = []

            async def send(m):
                sent.append(m)

            asyncio.run(mw.DemoTabRoleMiddleware(app)(
                {"type": "http", "path": "/admin/demo-doctor-access", "headers": []}, None, send))
            self.assertEqual(sent[0]["headers"], [])
            _, out = _run("/api/admin/logout", role_header="doctor",
                          set_cookies=["st_admin=; Max-Age=0; Path=/"])
        self.assertIn("st_admin=; Max-Age=0; Path=/", out)
        self.assertIn("st_admin__doctor=; Max-Age=0; Path=/", out)

    def test_the_patient_entry_is_the_patient_role(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            _, out = _run("/account/demo-access", set_cookies=["st_ses=T; Path=/"])
        self.assertIn("st_ses__patient=T; Path=/", out)


class TestNotTheDemo(unittest.TestCase):
    def test_pinamar_and_salud_are_untouched(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "0"}):
            self.assertFalse(demo_installation.enabled())
            seen, out = _run("/admin/demo-access", cookie=JAR + "; demo_role=doctor", role_header="admin",
                             set_cookies=["st_admin=T; Path=/"])
        self.assertEqual(seen, JAR + "; demo_role=doctor")
        self.assertEqual(out, ["st_admin=T; Path=/"])

    def test_the_banner_script_exists_only_on_the_demo(self):
        with _env.patched_env({"TURNOS_DEMO_MODE": "1"}):
            shown = demo_installation.inject_html("<body><p>x</p></body>")
        with _env.patched_env({"TURNOS_DEMO_MODE": "0"}):
            hidden = demo_installation.inject_html("<body><p>x</p></body>")
        self.assertIn('id="demo-tab-role"', shown)
        self.assertNotIn("demo-tab-role", hidden)
        self.assertNotIn("demo_role", hidden)


if __name__ == "__main__":
    unittest.main()
