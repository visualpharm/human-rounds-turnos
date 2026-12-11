"""test_feedback.py — «Tu opinión», the hospital staff's one-field form in the panel (2026-11-26).

A signed-in employee writes what the system lacks; the Human Rounds team gets it by mail, nobody in the
panel reads a list. Pinned here:

- every staff role may send; no session is a 401; the author, role and center come from the session;
- a short or empty message is refused with nothing stored; the limit is per login and answers 429;
- the mail leaves on every installation (the municipal one included) to the default team address, to a
  configured one, never when set to `off`, and a failing mail never loses the message;
- the retired patient surface is gone: no `/feedback` page, no footer link, no `/admin/feedback` or list API;
- the screen is a real `/admin/opinion` URL for every role; the table is in the personal-data registry.
"""

import os
import sys
import unittest
from unittest import mock

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1")
_env.process_defaults(TURNOS_SKIP_HSI="1")
_env.process_defaults(TURNOS_ADMIN_PASS="feedback-test-pass")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
config.ENV_PATH = ""

import _dbtest  # noqa: E402
from app.core import db_feedback, personal_data  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.modules.turnos import feedback  # noqa: E402
from app import main as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_feedback",
                          seed=lambda: db_feedback.rows())

HAVE_DB = False
DB_SKIP_REASON = ""
ROLES = ("admin", "medico", "admisionista", "reportes")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _cookies(rol="admin", usuario="ana.lopez"):
    return {"st_admin": admin_auth._mint_token(usuario, rol)}


class _Case(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin DB de test")
        config._reset_cache_para_tests()
        self.addCleanup(config._reset_cache_para_tests)
        feedback._HOURLY.clear()
        feedback._DAILY.clear()
        self.addCleanup(feedback._HOURLY.clear)
        self.addCleanup(feedback._DAILY.clear)
        self.client = TestClient(app_module.app)

    def _send(self, body, rol="admin", usuario="ana.lopez", **kw):
        return self.client.post("/api/admin/opinion", json=body, cookies=_cookies(rol, usuario), **kw)


class TestSubmit(_Case):

    def test_no_session_is_a_401_and_stores_nothing(self):
        before = len(db_feedback.rows())
        r = self.client.post("/api/admin/opinion", json={"message": "Sin sesión"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(len(db_feedback.rows()), before)

    def test_every_staff_role_may_send(self):
        for rol in ROLES:
            r = self._send({"message": f"Idea de {rol}"}, rol=rol, usuario=f"user.{rol}")
            self.assertEqual(r.status_code, 200, (rol, r.text))
            self.assertEqual(r.json(), {"ok": True})

    def test_the_author_and_role_come_from_the_session_not_the_form(self):
        r = self._send({"message": "Me falta ver la agenda", "page": "/admin/cola",
                        "author": "otro", "role": "admin"}, rol="medico", usuario="dra.perez")
        self.assertEqual(r.status_code, 200, r.text)
        row = db_feedback.rows()[0]
        self.assertEqual((row["message"], row["author"], row["role"], row["page"], row["status"]),
                         ("Me falta ver la agenda", "dra.perez", "medico", "/admin/cola", "nuevo"))
        self.assertEqual((row["dni"], row["contact"]), (None, ""))

    def test_a_page_of_another_host_is_dropped_and_the_query_of_a_screen_is_kept(self):
        for page in ("https://evil.example/x", "/\\evil.example/x", "//evil.example/x", "/ok\\x", "/a\nb", "/a#b",
                     "/admin/cola?q=1#b", "/admin/cola?a\nb"):
            self.assertEqual(feedback._page(page), "", page)
        self.assertEqual(feedback._page("/admin/cola"), "/admin/cola")
        self.assertEqual(feedback._page("/admin/reportes?view=embudo&desde=2026-11-01"),
                         "/admin/reportes?view=embudo&desde=2026-11-01")
        self.assertEqual(len(feedback._page("/admin/cola?q=" + "x" * 900)), feedback.MAX_PAGE)

    def test_a_short_or_empty_message_is_refused_and_stores_nothing(self):
        before = len(db_feedback.rows())
        for body in ({"message": ""}, {"message": "  "}, {"message": "ab"}, {}):
            self.assertEqual(self._send(body).status_code, 400, body)
        self.assertEqual(len(db_feedback.rows()), before)

    def test_a_broken_body_is_a_400(self):
        r = self.client.post("/api/admin/opinion", content=b"{no es json",
                             headers={"Content-Type": "application/json"}, cookies=_cookies())
        self.assertEqual(r.status_code, 400)

    def test_an_unavailable_database_is_the_shared_503_and_any_other_failure_a_500(self):
        from app.core import db
        with mock.patch.object(db_feedback, "add", side_effect=db.DbUnavailable("down")):
            self.assertEqual(self._send({"message": "Sin base de datos"}).status_code, 503)
        with mock.patch.object(db_feedback, "add", side_effect=RuntimeError("boom")):
            r = self._send({"message": "Falla rara al guardar"})
        self.assertEqual((r.status_code, r.json()["error"]), (500, "no_guardado"))

    def test_the_message_is_capped(self):
        self._send({"message": "x" * 5000})
        self.assertEqual(len(db_feedback.rows()[0]["message"]), feedback.MAX_MESSAGE)


_JPEG = b"\xff\xd8\xff\xe0" + b"picture-of-the-screen" * 40
_PNG = b"\x89PNG\r\n\x1a\n" + b"picture-of-the-screen" * 40


def _data_url(data, kind="jpeg"):
    import base64
    return f"data:image/{kind};base64," + base64.b64encode(data).decode("ascii")


class TestScreenshot(_Case):
    """The floating «Tu opinión» of every screen: the screen with its query and a picture of it."""

    def setUp(self):
        super().setUp()
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "feedback")   # not there yet: the first picture makes it
        patcher = mock.patch.object(feedback, "SCREENSHOTS_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _files(self):
        return sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else []

    def test_the_message_keeps_its_screen_and_the_picture_of_it(self):
        page = "/admin/pacientes?q=perez&dia=2026-11-29"
        with mock.patch("app.notifications.mail.send", return_value=True) as send:
            r = self._send({"message": "Falta el filtro por centro", "page": page, "screenshot": _data_url(_JPEG)},
                           rol="admisionista", usuario="mesa.uno")
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}), r.text)
        row = db_feedback.rows()[0]
        self.assertEqual((row["page"], row["author"], row["role"]), (page, "mesa.uno", "admisionista"))
        self.assertRegex(row["screenshot"], rf"^{row['id']}-[0-9a-f]{{16}}\.jpg$")
        self.assertEqual(self._files(), [row["screenshot"]])
        self.assertEqual(feedback.screenshot_bytes(row["screenshot"]), _JPEG)
        # The mail says there is a picture and where, never the picture nor the query (a DNI may be there).
        text = send.call_args.args[2]
        self.assertIn("Pantalla: /admin/pacientes\n", text)
        self.assertIn("Captura: sí", text)
        self.assertNotIn("perez", text)
        self.assertEqual(send.call_args.kwargs, {})
        self.assertEqual(len(send.call_args.args), 3)

    def test_a_png_is_kept_as_a_png(self):
        self._send({"message": "Con captura png", "page": "/admin/cola", "screenshot": _data_url(_PNG, "png")})
        row = db_feedback.rows()[0]
        self.assertTrue(row["screenshot"].endswith(".png"))
        self.assertEqual(self._files(), [row["screenshot"]])

    def test_without_the_tick_there_is_no_picture(self):
        with mock.patch("app.notifications.mail.send", return_value=True) as send:
            for body in ({"message": "Sin captura", "page": "/admin/cola"},
                         {"message": "Sin captura", "page": "/admin/cola", "screenshot": None},
                         {"message": "Sin captura", "page": "/admin/cola", "screenshot": ""}):
                self.assertEqual(self._send(body).status_code, 200, body)
                row = db_feedback.rows()[0]
                self.assertEqual((row["screenshot"], row["page"]), ("", "/admin/cola"))
                self.assertIn("Captura: no", send.call_args.args[2])
        self.assertEqual(self._files(), [])

    def test_what_is_not_a_picture_is_dropped_and_the_message_is_kept(self):
        import base64
        text_as_jpeg = "data:image/jpeg;base64," + base64.b64encode(b"<script>alert(1)</script>").decode()
        too_big = _data_url(b"\xff\xd8\xff" + b"0" * feedback.MAX_SCREENSHOT)
        for bad in ("data:text/html;base64,PGI+", "data:image/svg+xml;base64,PHN2Zz4=", text_as_jpeg, too_big,
                    "data:image/jpeg;base64,***", "https://example.org/a.jpg", _data_url(_PNG)):
            before = len(db_feedback.rows())
            r = self._send({"message": "Con algo raro adjunto", "screenshot": bad}, usuario="otra.persona")
            self.assertEqual(r.status_code, 200, str(bad)[:40])
            self.assertEqual(len(db_feedback.rows()), before + 1)
            self.assertEqual(db_feedback.rows()[0]["screenshot"], "")
            feedback._HOURLY.clear()
            feedback._DAILY.clear()
        self.assertEqual(self._files(), [])

    def test_a_disk_that_refuses_the_picture_keeps_the_message(self):
        from app.core import file_store
        with mock.patch.object(file_store.LocalStore, "put", side_effect=OSError("disk full")):
            stored = feedback._store_image(1, (_JPEG, "jpg"))
        self.assertEqual(stored, "")
        r = None
        with mock.patch.object(feedback, "_store_image", return_value=""), \
                mock.patch("app.notifications.mail.send", return_value=True) as send:
            r = self._send({"message": "El disco está lleno", "screenshot": _data_url(_JPEG)})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Captura: no", send.call_args.args[2])

    def test_a_picture_the_row_cannot_name_is_not_kept(self):
        with mock.patch.object(db_feedback, "set_screenshot", side_effect=RuntimeError("db")):
            self.assertEqual(feedback._store_image(1, (_JPEG, "jpg")), "")
        self.assertEqual(self._files(), [])

    def test_a_picture_is_not_kept_past_its_days(self):
        # The housekeeping, daily, by the row's date (2026-11-30: the store has no file dates to scan, and a
        # picture went only when a new one arrived): the old one goes, journaled, and its row forgets it.
        from app.core import db
        self._send({"message": "Una vieja con captura", "page": "/admin/cola", "screenshot": _data_url(_JPEG)})
        old = db_feedback.rows()[0]
        feedback._HOURLY.clear()
        feedback._DAILY.clear()
        self._send({"message": "Una nueva con captura", "page": "/admin/cola", "screenshot": _data_url(_JPEG)})
        new = db_feedback.rows()[0]
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE feedback_messages SET created_at = now() - make_interval(days => %s) WHERE id = %s",
                        (feedback.SCREENSHOT_DAYS + 1, old["id"]))
        journal = []
        with mock.patch("app.core.db_backup.purged_file_record", side_effect=lambda k, r, conn=None: journal.append((k, r))):
            self.assertEqual(feedback.purge_old_screenshots(), 1)
        self.assertEqual(self._files(), [new["screenshot"]])
        self.assertEqual(journal, [("feedback/" + old["screenshot"], "retention")])
        self.assertEqual([r["screenshot"] for r in db_feedback.rows() if r["id"] == old["id"]], [""])
        self.assertEqual(feedback.purge_old_screenshots(), 0, "a second pass finds nothing")

    def test_a_body_declared_larger_than_a_picture_is_refused_unread(self):
        before = len(db_feedback.rows())
        r = self._send({"message": "x" * 10}, headers={"content-length": str(feedback.MAX_BODY + 1)})
        self.assertEqual(r.status_code, 413)
        self.assertEqual(len(db_feedback.rows()), before)

    def test_only_a_name_of_ours_is_a_picture(self):
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "12-0123456789abcdef.jpg"), "wb") as f:
            f.write(_JPEG)
        self.assertEqual(feedback.screenshot_bytes("12-0123456789abcdef.jpg"), _JPEG)
        for name in ("", None, "../12-0123456789abcdef.jpg", "12-0123456789abcdef.svg", "a.jpg",
                     "12-0123456789abcdef.jpg/..", "12-0123456789ABCDEF.jpg"):
            self.assertIsNone(feedback.screenshot_bytes(name), name)

    def test_a_read_only_demo_session_may_send(self):
        self.assertIn("/api/admin/opinion", admin_auth._DEMO_MUTATION_ALLOW)

    def test_every_screen_but_its_own_carries_the_button_and_the_window(self):
        html = self.client.get("/admin/cola", cookies=_cookies("admin", "user.admin")).text
        self.assertIn("data-feedback-open", html)
        window = html.split('id="adm-feedback"', 1)[1].split("</section>", 1)[0]
        self.assertRegex(window, r'data-form="/static/[^"]*admin-opinion[^"]*\.mjs"')
        self.assertRegex(window, r'data-shot="/static/[^"]*screen-shot[^"]*\.mjs"')
        self.assertIn("admin-help", html)
        own = self.client.get("/admin/opinion", cookies=_cookies("admin", "user.admin")).text
        self.assertNotIn("data-feedback-open", own)
        self.assertNotIn('id="adm-feedback"', own)


class TestLimit(_Case):

    def test_the_hourly_limit_answers_429_and_stores_nothing_more(self):
        with _env.patched_env(TURNOS_FEEDBACK_PER_HOUR="2"):
            config._reset_cache_para_tests()
            codes = [self._send({"message": f"Idea número {i}"}).status_code for i in range(3)]
            n = len([m for m in db_feedback.rows() if m["message"].startswith("Idea número")])
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(n, 2)

    def test_another_login_is_not_held_by_the_limit(self):
        with _env.patched_env(TURNOS_FEEDBACK_PER_HOUR="1"):
            config._reset_cache_para_tests()
            a = self._send({"message": "Primera persona"}, usuario="una.persona")
            b = self._send({"message": "Segunda persona"}, usuario="otra.persona")
        self.assertEqual((a.status_code, b.status_code), (200, 200))

    def test_a_shared_demo_login_gets_the_demo_allowance(self):
        from app.ops import demo_installation
        demo = demo_installation.demo_user()
        with _env.patched_env(TURNOS_FEEDBACK_PER_HOUR="1"):
            config._reset_cache_para_tests()
            self.assertEqual(feedback._per_hour(demo), 1)  # not a demo installation: the usual cap
            with _env.patched_env(TURNOS_DEMO_MODE="1"):
                self.assertEqual(feedback._per_hour(demo), feedback.DEMO_PER_HOUR)
                self.assertEqual(feedback._per_hour("una.persona"), 1)
                keys = ["opinion|" + demo] * 3
                self.assertEqual([feedback.allowed(k, demo) for k in keys], [True, True, True])
                self.assertFalse(feedback.allowed("opinion|una.persona", "una.persona")
                                 and feedback.allowed("opinion|una.persona", "una.persona"))


class TestForward(_Case):

    def test_by_default_each_message_goes_to_the_team_with_who_and_where(self):
        with mock.patch("app.notifications.mail.send", return_value=True) as send:
            r = self._send({"message": "Con reenvío", "page": "/admin/cola"}, rol="medico", usuario="dra.perez")
        self.assertEqual(r.status_code, 200, r.text)
        send.assert_called_once()
        to, subject, text = send.call_args.args[:3]
        self.assertEqual(to, feedback.DEFAULT_TO)
        self.assertTrue(subject.startswith(feedback.SUBJECT_TAG))
        self.assertIn("#", subject)
        for part in ("Con reenvío", "Usuario: dra.perez", "Rol: medico", "Pantalla: /admin/cola",
                     "Centro:", "Instalación:"):
            self.assertIn(part, text)
        self.assertTrue(db_feedback.rows()[0]["forwarded"])

    def test_the_municipal_installation_mails_it_too(self):
        with mock.patch.object(config, "government_installation", return_value=True):
            self.assertEqual(feedback.forward_to(), feedback.DEFAULT_TO)
            with mock.patch("app.notifications.mail.send", return_value=True) as send:
                self.assertEqual(self._send({"message": "Desde salud"}).status_code, 200)
        send.assert_called_once()

    def test_another_address_replaces_the_default(self):
        with _env.patched_env(TURNOS_FEEDBACK_FORWARD_TO="opiniones@example.org"):
            config._reset_cache_para_tests()
            with mock.patch("app.notifications.mail.send", return_value=True) as send:
                self._send({"message": "Otra dirección"})
        self.assertEqual(send.call_args.args[0], "opiniones@example.org")

    def test_off_stops_the_mail_but_keeps_the_message(self):
        with _env.patched_env(TURNOS_FEEDBACK_FORWARD_TO="off"):
            config._reset_cache_para_tests()
            with mock.patch("app.notifications.mail.send", return_value=True) as send:
                self.assertEqual(self._send({"message": "Sin correo"}).status_code, 200)
        send.assert_not_called()
        self.assertFalse(db_feedback.rows()[0]["forwarded"])

    def test_a_failing_mail_never_loses_the_message(self):
        with mock.patch("app.notifications.mail.send", side_effect=RuntimeError("smtp down")):
            r = self._send({"message": "Aunque falle el mail"})
        self.assertEqual(r.status_code, 200, r.text)
        row = db_feedback.rows()[0]
        self.assertEqual(row["message"], "Aunque falle el mail")
        self.assertFalse(row["forwarded"])

    def test_a_malformed_address_switches_the_mail_off_never_to_the_team(self):
        for bad in ("no-es-un-mail", "a@b", "a@b.c, d@e.f", "off", "no"):
            with _env.patched_env(TURNOS_FEEDBACK_FORWARD_TO=bad):
                config._reset_cache_para_tests()
                self.assertEqual(feedback.forward_to(), "", bad)
        with _env.patched_env(TURNOS_FEEDBACK_FORWARD_TO=" "):
            config._reset_cache_para_tests()
            self.assertEqual(feedback.forward_to(), feedback.DEFAULT_TO)


class TestScreenAndRetiredSurface(_Case):

    def test_the_screen_is_a_real_admin_url_for_every_role(self):
        self.assertNotEqual(self.client.get("/admin/opinion", follow_redirects=False).status_code, 200)
        for rol in ROLES:
            r = self.client.get("/admin/opinion", cookies=_cookies(rol, f"user.{rol}"))
            self.assertEqual(r.status_code, 200, (rol, r.text[:200]))
            self.assertIn("sec-opinion", r.text)

    def test_nothing_lists_the_opinions_back(self):
        for rol in ROLES:
            for method, path in (("get", "/api/admin/feedback"), ("get", "/admin/feedback"),
                                 ("post", "/api/admin/feedback/1")):
                r = getattr(self.client, method)(path, cookies=_cookies(rol, f"user.{rol}"),
                                                 follow_redirects=False)
                self.assertIn(r.status_code, (404, 405), (rol, path))

    def test_the_patient_surface_is_gone(self):
        self.assertEqual(self.client.get("/feedback").status_code, 404)
        self.assertEqual(self.client.post("/api/feedback", json={"message": "Hola mundo"}).status_code, 404)
        for path in ("/news", "/doctors"):
            self.assertNotIn('href="/feedback"', self.client.get(path).text, path)

    def test_the_table_is_in_the_personal_data_registry(self):
        entry = next(e for e in personal_data.REGISTRY if e.table == "feedback_messages")
        self.assertIn("author", entry.columns)


if __name__ == "__main__":
    unittest.main()
