"""test_meta_wa_limits.py — Meta WhatsApp: the pause after a rate limit, the cause of an error in words, and the
verification code as the approved Authentication template (otp_send.py, 2026-11-16).

1. A rate limit (codes 4, 80007, 130429, 131048, 131056, HTTP 429, any Retry-After) pauses EVERY Meta send for
   Retry-After seconds — 60 s without the header, never more than 15 min — and nothing reaches the network
   while it lasts. The pause lives in Postgres (core/shared_state, 2026-11-30: the queue worker is a service of
   its own with no shared disk), so another process sees it too.
2. An error code becomes its cause in words in the log (never Meta's own message) and in «Sistema».
3. OTP_PROVIDER=meta sends the code as the template named by META_WA_OTP_TEMPLATE, with the copy-code button;
   without the variable it stays a logged no-op; a refused template is a False, never a raise.
4. What became of the last code (Meta's webhook `statuses` for its message id: sent, delivered, read, failed
   with the error code) is kept, only forward, without the phone, and shown in «Sistema» as «Último código».
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr
from email.message import Message
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _clock  # noqa: E402
import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import config  # noqa: E402
config.ENV_PATH = ""  # never read the checkout's .env

from app.core import db, shared_state  # noqa: E402
from app.notifications import otp_send  # noqa: E402
from app.ops import demo_installation  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_meta_wa_limits")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _guardado():
    """The state as another process reads it: the row, not this process's memory."""
    return shared_state.read("meta_wa")


def _guardar_crudo(estado):
    """Writes the row as is (a damaged or foreign value), past every check of ours."""
    with db._connect() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO shared_state (key, value) VALUES ('meta_wa', %s::jsonb) "
                    "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (json.dumps(estado),))

_DESTINO = "5492255111222"
_TEL_LOCAL = "2255111222"
_ECO = "Message failed: recipient 5492255111222 said Juan Perez"


def _http_error(status, code=None, retry_after=None, subcode=None):
    body = {"error": {"message": _ECO}}
    if code is not None:
        body["error"]["code"] = code
    if subcode is not None:
        body["error"]["error_subcode"] = subcode
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return urllib.error.HTTPError("https://graph.example/x", status, "err", headers,
                                  io.BytesIO(json.dumps(body).encode()))


class _Ok:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"messages": [{"id": "wamid.1"}]}'


class _Ok2(_Ok):
    def read(self):
        return b'{"messages": [{"id": "wamid.2"}]}'


class _SinId(_Ok):
    def read(self):
        return b'{"messages": []}'


class _Base(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM shared_state")
        self.datos = tempfile.mkdtemp(prefix="meta_wa_")
        self.addCleanup(shutil.rmtree, self.datos, ignore_errors=True)
        _env.set_env(self, TURNOS_DATA_DIR=self.datos, META_WA_TOKEN="tok", META_WA_PHONE_NUMBER_ID="123",
                     META_WA_GRAPH_VERSION="v25.0", TURNOS_WA_PROVIDER="meta", OTP_PROVIDER=None,
                     META_WA_OTP_TEMPLATE=None, TURNOS_WA_NOTIFY=None, TURNOS_WA_TEST_RECIPIENTS=None)
        otp_send._estado_memoria.clear()
        self.addCleanup(otp_send._estado_memoria.clear)
        self.clock = _clock.freeze(self, "2026-11-16T04:00:00Z")
        patcher = mock.patch.object(demo_installation, "enabled", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _send_failing(self, error, sender=None):
        """One send that Meta answers with `error`; returns (result, log)."""
        self.addCleanup(error.close)
        salida = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=error), redirect_stderr(salida):
            ok = (sender or (lambda: otp_send._enviar_meta(_DESTINO, "hola")))()
        return ok, salida.getvalue()

    def _assert_blocked(self):
        """While paused, a send never reaches urlopen."""
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("urlopen during a pause")), \
                redirect_stderr(io.StringIO()):
            self.assertFalse(otp_send._enviar_meta(_DESTINO, "hola"))
            self.assertFalse(otp_send._enviar_meta_plantilla(_DESTINO, "turnos_recordatorio", "es_AR", ["x"]))


class TestRateLimitPause(_Base):
    def test_every_rate_limit_code_pauses_all_meta_sends(self):
        for code in (130429, 131048, 131056, 80007, 4):
            with self.subTest(code=code):
                otp_send.meta_pausa_reset()
                ok, log = self._send_failing(_http_error(400, code))
                self.assertFalse(ok)
                self.assertEqual(otp_send.meta_pausa_restante(), 60)
                self.assertEqual(otp_send.meta_estado()["pausa_codigo"], code)
                self.assertIn("pausa", log)
                self._assert_blocked()

    def test_http_429_without_a_code_pauses(self):
        ok, _log = self._send_failing(_http_error(429))
        self.assertFalse(ok)
        self.assertEqual(otp_send.meta_pausa_restante(), 60)
        self.assertEqual(otp_send.meta_estado()["pausa_codigo"], 429)
        self._assert_blocked()

    def test_retry_after_sets_the_length(self):
        self._send_failing(_http_error(429, 130429, retry_after=120))
        self.assertEqual(otp_send.meta_pausa_restante(), 120)

    def test_retry_after_as_an_http_date(self):
        self._send_failing(_http_error(429, retry_after="Mon, 16 Nov 2026 04:05:00 GMT"))
        self.assertEqual(otp_send.meta_pausa_restante(), 300)

    def test_retry_after_alone_pauses_even_without_a_rate_code(self):
        self._send_failing(_http_error(503, retry_after=30))
        self.assertEqual(otp_send.meta_pausa_restante(), 30)

    def test_no_retry_after_means_sixty_seconds(self):
        self._send_failing(_http_error(400, 130429))
        self.assertEqual(otp_send.meta_pausa_restante(), otp_send._PAUSA_SIN_RETRY_AFTER_S)
        self.assertEqual(otp_send._PAUSA_SIN_RETRY_AFTER_S, 60)

    def test_the_pause_is_capped_at_fifteen_minutes(self):
        self._send_failing(_http_error(429, 130429, retry_after=7200))
        self.assertEqual(otp_send.meta_pausa_restante(), 15 * 60)

    def test_the_pause_ends_and_sending_resumes(self):
        self._send_failing(_http_error(429, 130429, retry_after=90))
        self._assert_blocked()
        self.clock.advance(seconds=91)
        self.assertEqual(otp_send.meta_pausa_restante(), 0)
        salida = io.StringIO()
        with mock.patch("urllib.request.urlopen", return_value=_Ok()), redirect_stderr(salida):
            self.assertTrue(otp_send._enviar_meta(_DESTINO, "hola"))
        self.assertIn("terminó la pausa", salida.getvalue())
        self.assertTrue(otp_send.meta_estado()["pausa_fin_avisada"])

    def test_an_infinite_or_bogus_retry_after_falls_back_to_sixty(self):
        for valor in ("inf", "Infinity", "1e400", "nan", "-5", "soon"):
            with self.subTest(retry_after=valor):
                otp_send.meta_pausa_reset()
                ok, _log = self._send_failing(_http_error(429, 130429, retry_after=valor))
                self.assertFalse(ok)
                self.assertEqual(otp_send.meta_pausa_restante(), 60)

    def test_a_send_held_by_the_pause_is_not_a_transport_failure(self):
        # The launch digest counts what Meta answered for; a send we held back never reached Meta.
        self._send_failing(_http_error(429, 130429))
        with mock.patch.object(otp_send, "_signal_whatsapp") as senal:
            self._assert_blocked()
        senal.assert_not_called()

    def test_a_second_limit_never_shortens_a_running_pause(self):
        self._send_failing(_http_error(429, 130429, retry_after=600))
        otp_send._abrir_pausa(60, 131056)
        self.assertEqual(otp_send.meta_pausa_restante(), 600)

    def test_another_process_sees_the_pause(self):
        # The queue worker is another process: what it reads is the row, not this process's memory.
        self._send_failing(_http_error(429, 130429, retry_after=200))
        otp_send._estado_memoria.clear()
        self.assertGreater(_guardado()["pausa_hasta"], 0)
        self.assertEqual(otp_send.meta_pausa_restante(), 200)

    def test_the_state_holds_no_phone_and_no_meta_text(self):
        self._send_failing(_http_error(400, 131026))
        crudo = json.dumps(_guardado())
        self.assertNotIn(_TEL_LOCAL, crudo)
        self.assertNotIn("Juan", crudo)

    def test_an_ordinary_error_does_not_pause(self):
        self._send_failing(_http_error(400, 131047))
        self.assertEqual(otp_send.meta_pausa_restante(), 0)

    def test_an_error_code_in_non_ascii_digits_never_breaks_the_send(self):
        # str.isdigit() is true for these and int() refuses the first two: only 0-9 is a code.
        for code in ("²", "①", "١٣١"):
            with self.subTest(code=code.encode("unicode_escape")):
                otp_send.meta_pausa_reset()
                ok, _log = self._send_failing(_http_error(400, code))
                self.assertFalse(ok)
                self.assertIsNone(otp_send.meta_estado()["error_codigo"])
                self.assertEqual(otp_send.meta_pausa_restante(), 0)

    def test_a_wild_pause_in_the_state_never_breaks_nor_holds_the_send(self):
        # Our own pause is at most 15 minutes ahead: anything else in the row is not a pause (jsonb holds no
        # Infinity nor NaN, which the file could).
        for crudo in (1e30, "soon", [1]):
            with self.subTest(pausa_hasta=crudo):
                _guardar_crudo({"pausa_hasta": crudo, "pausa_codigo": 130429})
                self.assertEqual(otp_send.meta_pausa_restante(), 0)
                with mock.patch("urllib.request.urlopen", return_value=_Ok()), redirect_stderr(io.StringIO()):
                    self.assertTrue(otp_send._enviar_meta(_DESTINO, "hola"))
                # and a real limit still opens its pause over the wild value
                self._send_failing(_http_error(429, 130429, retry_after=120))
                self.assertEqual(otp_send.meta_pausa_restante(), 120)

    def test_a_database_that_does_not_answer_never_breaks_the_send(self):
        caida = OSError("the database is down")
        self.enterContext(mock.patch.object(shared_state, "update", side_effect=caida))
        self.enterContext(mock.patch.object(shared_state, "read", side_effect=caida))
        ok, _log = self._send_failing(_http_error(429, 130429))
        self.assertFalse(ok)
        # The pause still holds in this process's memory.
        self.assertEqual(otp_send.meta_pausa_restante(), 60)


class TestErrorReasons(_Base):
    def test_known_codes_read_as_words(self):
        self.assertIn("24 horas", otp_send.meta_error_reason(131047, "es"))
        self.assertIn("idioma", otp_send.meta_error_reason(132001, "es"))
        self.assertIn("token", otp_send.meta_error_reason(190, "es"))

    def test_an_unknown_code_gets_the_generic_cause(self):
        self.assertEqual(otp_send.meta_error_reason(999999, "es"), "Error de Meta sin causa conocida")
        self.assertEqual(otp_send.meta_error_reason(None, "es"), "Error de Meta sin causa conocida")
        self.assertEqual(otp_send.meta_error_reason("abc", "es"), "Error de Meta sin causa conocida")

    def test_english_comes_from_the_catalog(self):
        self.assertIn("24 hours", otp_send.meta_error_reason(131047, "en"))

    def test_every_listed_code_has_a_spanish_and_english_entry(self):
        catalogos = {}
        for lang in ("es", "en"):
            with open(os.path.join(ROOT, "locales", lang, "admin.system.status.json"), encoding="utf-8") as f:
                catalogos[lang] = json.load(f)
        for clave, es in list(otp_send._META_MOTIVOS.values()) + [otp_send._META_MOTIVO_DESCONOCIDO]:
            self.assertEqual(catalogos["es"].get(clave), es, clave)
            self.assertTrue(catalogos["en"].get(clave), clave)

    def test_the_log_carries_the_code_and_its_cause_never_metas_text(self):
        for code, palabra in ((131047, "24 horas"), (132001, "idioma"), (190, "token")):
            with self.subTest(code=code):
                ok, log = self._send_failing(_http_error(400, code))
                self.assertFalse(ok)
                self.assertIn(f"HTTPError (400) {code}", log)
                self.assertIn(palabra, log)
                self.assertNotIn(_ECO, log)
                self.assertNotIn(_TEL_LOCAL, log)

    def test_the_log_of_an_unknown_code_says_so(self):
        _ok, log = self._send_failing(_http_error(400, 999999))
        self.assertIn("999999", log)
        self.assertIn("sin causa conocida", log)

    def test_the_last_error_is_recorded(self):
        self._send_failing(_http_error(400, 131047, subcode=2494010))
        estado = otp_send.meta_estado()
        self.assertEqual((estado["error_codigo"], estado["error_http"]), (131047, 400))
        self.assertNotIn("2494010", json.dumps(estado))

    def test_a_text_code_is_never_kept(self):
        self._send_failing(_http_error(400, "2255111222"))
        self.assertIsNone(otp_send.meta_estado()["error_codigo"])


class TestOtpTemplate(_Base):
    def setUp(self):
        super().setUp()
        _env.set_env(self, OTP_PROVIDER="meta")

    def test_without_the_variable_nothing_leaves(self):
        salida = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")), \
                redirect_stderr(salida):
            self.assertFalse(otp_send.enviar_otp(_DESTINO, "123456"))
        self.assertIn("META_WA_OTP_TEMPLATE", salida.getvalue())

    def test_the_code_goes_as_the_template_with_the_copy_button(self):
        _env.set_env(self, META_WA_OTP_TEMPLATE="turnos_codigo")
        enviados = []

        def _urlopen(req, timeout=None):
            enviados.append(json.loads(req.data))
            return _Ok()

        salida = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=_urlopen), redirect_stderr(salida):
            self.assertTrue(otp_send.enviar_otp(_DESTINO, "123456"))
        self.assertEqual(len(enviados), 1)
        cuerpo = enviados[0]
        self.assertEqual(cuerpo["type"], "template")
        self.assertEqual(cuerpo["to"], _DESTINO)
        plantilla = cuerpo["template"]
        self.assertEqual(plantilla["name"], "turnos_codigo")
        self.assertEqual(plantilla["language"], {"code": "es_AR"})
        self.assertEqual(plantilla["components"], [
            {"type": "body", "parameters": [{"type": "text", "text": "123456"}]},
            {"type": "button", "sub_type": "url", "index": "0",
             "parameters": [{"type": "text", "text": "123456"}]},
        ])
        # The code never reaches the log.
        self.assertNotIn("123456", salida.getvalue())

    def test_a_refused_template_is_false_with_its_cause(self):
        _env.set_env(self, META_WA_OTP_TEMPLATE="turnos_codigo")
        ok, log = self._send_failing(_http_error(404, 132001),
                                     sender=lambda: otp_send.enviar_otp(_DESTINO, "123456"))
        self.assertFalse(ok)
        self.assertIn("132001", log)
        self.assertIn("idioma", log)
        self.assertNotIn("123456", log)
        self.assertEqual(otp_send.meta_pausa_restante(), 0)

    def test_the_code_waits_out_a_pause_too(self):
        _env.set_env(self, META_WA_OTP_TEMPLATE="turnos_codigo")
        with redirect_stderr(io.StringIO()):
            otp_send._abrir_pausa(60, 130429)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("urlopen during a pause")), \
                redirect_stderr(io.StringIO()):
            self.assertFalse(otp_send.enviar_otp(_DESTINO, "123456"))

    def test_the_demo_still_sends_no_code(self):
        _env.set_env(self, META_WA_OTP_TEMPLATE="turnos_codigo")
        with mock.patch.object(demo_installation, "enabled", return_value=True), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
            self.assertFalse(otp_send.enviar_otp(_DESTINO, "123456"))


class TestSistema(_Base):
    def _items(self):
        from app.admin_panel import system_status
        with mock.patch.object(system_status, "_wa_display_number", return_value=None):
            cluster = system_status._cluster_whatsapp()
        return {i["label"]: i for i in cluster["items"]}

    def test_a_running_pause_shows_until_when_and_why(self):
        self._send_failing(_http_error(429, 130429, retry_after=300))
        item = self._items()["Envíos por Meta"]
        self.assertEqual(item["estado"], "warn")
        self.assertEqual(item["valor"], "En pausa hasta 2026-11-16 01:05")
        self.assertIn("130429", item["detalle"])
        self.assertIn("mensajes por segundo", item["detalle"])

    def test_an_ended_pause_shows_when_it_ended(self):
        self._send_failing(_http_error(429, 130429, retry_after=300))
        self.clock.advance(seconds=600)
        item = self._items()["Envíos por Meta"]
        self.assertEqual(item["estado"], "ok")
        self.assertEqual(item["valor"], "La pausa terminó: 2026-11-16 01:05")

    def test_no_pause_no_row(self):
        self.assertNotIn("Envíos por Meta", self._items())

    def test_a_wild_state_never_breaks_sistema(self):
        for crudo in ({"pausa_hasta": 1e30, "pausa_codigo": 130429}, {"pausa_hasta": -1e30},
                      {"error_en": 1e30, "error_codigo": 131047}, {"error_en": [1]},
                      {"error_en": 1794801000, "error_codigo": [1]},
                      {"error_en": 1794801000, "error_codigo": {"a": 1}},
                      {"otp_estado": "failed", "otp_estado_en": 1e30},
                      {"otp_estado": "failed", "otp_estado_en": {"a": 1}}):
            with self.subTest(crudo):
                _guardar_crudo(crudo)
                items = self._items()
                for item in items.values():
                    self.assertNotIn("1e+30", str(item.get("valor")))

    def test_the_last_error_shows_its_cause(self):
        self._send_failing(_http_error(400, 131047))
        item = self._items()["Último error de Meta"]
        self.assertEqual(item["valor"], "2026-11-16 01:00")
        self.assertEqual(item["estado"], "na")
        self.assertIn("131047", item["detalle"])
        self.assertIn("24 horas", item["detalle"])

    def test_an_expired_token_is_red_until_a_send_succeeds(self):
        self._send_failing(_http_error(401, 190))
        self.assertEqual(self._items()["Último error de Meta"]["estado"], "error")
        self.clock.advance(seconds=5)
        with mock.patch("urllib.request.urlopen", return_value=_Ok()), redirect_stderr(io.StringIO()):
            self.assertTrue(otp_send._enviar_meta(_DESTINO, "hola"))
        self.assertEqual(self._items()["Último error de Meta"]["estado"], "na")

    def test_a_refused_code_template_is_red(self):
        # A misspelled META_WA_OTP_TEMPLATE refuses every code until someone fixes it.
        self._send_failing(_http_error(404, 132001))
        self.assertEqual(self._items()["Último error de Meta"]["estado"], "error")

    def test_an_old_error_leaves_the_card(self):
        self._send_failing(_http_error(400, 131047))
        self.clock.advance(hours=25)
        self.assertNotIn("Último error de Meta", self._items())

    def test_the_code_template_row(self):
        self.assertNotIn("Plantilla del código", self._items())
        _env.set_env(self, OTP_PROVIDER="meta")
        item = self._items()["Plantilla del código"]
        self.assertEqual((item["estado"], item["campo"]), ("error", "META_WA_OTP_TEMPLATE"))
        _env.set_env(self, META_WA_OTP_TEMPLATE="turnos_codigo")
        item = self._items()["Plantilla del código"]
        self.assertEqual((item["estado"], item["valor"]), ("ok", "turnos_codigo"))

    def test_the_panel_and_the_sender_read_the_provider_alike(self):
        _env.set_env(self, OTP_PROVIDER=" Meta ", META_WA_OTP_TEMPLATE="turnos_codigo")
        self.assertEqual(otp_send.otp_provider(), "meta")
        self.assertIn("Plantilla del código", self._items())
        with mock.patch("urllib.request.urlopen", return_value=_Ok()) as red, redirect_stderr(io.StringIO()):
            self.assertTrue(otp_send.enviar_otp(_DESTINO, "123456"))
        red.assert_called_once()



def _statuses(*items):
    """A Meta webhook envelope carrying only `statuses` (what became of messages we sent)."""
    return {"object": "whatsapp_business_account", "entry": [{"id": "waba", "changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp", "statuses": list(items)}}]}]}


def _status(status, msg_id="wamid.1", timestamp="1794801900", code=None):
    item = {"id": msg_id, "status": status, "timestamp": timestamp, "recipient_id": _DESTINO}
    if code is not None:
        item["errors"] = [{"code": code, "title": "Message failed: " + _ECO}]
    return item


class TestLastCode(_Base):
    """Meta answers the POST with a message id and later tells, through the webhook, what became of it."""

    def setUp(self):
        super().setUp()
        _env.set_env(self, OTP_PROVIDER="meta", META_WA_OTP_TEMPLATE="turnos_codigo")

    def _send_code(self):
        with mock.patch("urllib.request.urlopen", return_value=_Ok()), redirect_stderr(io.StringIO()):
            self.assertTrue(otp_send.enviar_otp(_DESTINO, "123456"))

    def _webhook(self, *items):
        from app.modules.chat import whatsapp_chat
        salida = io.StringIO()
        with mock.patch.object(whatsapp_chat, "_procesar_mensaje",
                               side_effect=AssertionError("a status is not a message")), redirect_stderr(salida):
            whatsapp_chat.process_webhook_payload(_statuses(*items))
        return salida.getvalue()

    def _row(self):
        from app.admin_panel import system_status
        with mock.patch.object(system_status, "_wa_display_number", return_value=None):
            cluster = system_status._cluster_whatsapp()
        return {i["label"]: i for i in cluster["items"]}.get("Último código")

    def test_no_code_yet_no_row(self):
        self.assertIsNone(self._row())

    def test_an_accepted_code_waits_for_its_status(self):
        self._send_code()
        estado = otp_send.meta_estado()
        self.assertEqual((estado["otp_msg_id"], estado["otp_estado"]), ("wamid.1", "accepted"))
        row = self._row()
        self.assertEqual((row["valor"], row["estado"]), ("Aceptado por Meta: 2026-11-16 01:00", "na"))

    def test_delivered_reaches_sistema_at_metas_time(self):
        self._send_code()
        self._webhook(_status("sent"), _status("delivered", timestamp="1794801960"))
        row = self._row()
        self.assertEqual((row["valor"], row["estado"]), ("Entregado: 2026-11-16 01:06", "ok"))

    def test_read(self):
        self._send_code()
        self._webhook(_status("read"))
        self.assertEqual(self._row()["valor"], "Leído: 2026-11-16 01:05")

    def test_failed_carries_its_cause_in_words(self):
        self._send_code()
        log = self._webhook(_status("sent"), _status("failed", code=131026))
        row = self._row()
        self.assertEqual((row["valor"], row["estado"]), ("No llegó: 2026-11-16 01:05", "error"))
        self.assertTrue(row["detalle"].startswith("131026: "), row["detalle"])
        self.assertEqual(row["detalle"], "131026: " + otp_send.meta_error_reason(131026))
        self.assertIn("131026", log)
        self.assertNotIn("Juan", log)
        self.assertNotIn(_TEL_LOCAL, log)

    def test_a_failure_leaves_red_after_a_day(self):
        self._send_code()
        self._webhook(_status("failed", code=131026, timestamp=""))
        self.clock.advance(hours=25)
        self.assertEqual(self._row()["estado"], "na")

    def test_statuses_of_other_messages_are_ignored(self):
        self._send_code()
        self._webhook(_status("failed", msg_id="wamid.reminder", code=131026))
        self.assertEqual(otp_send.meta_estado()["otp_estado"], "accepted")

    def test_before_any_code_no_status_is_kept(self):
        self._webhook(_status("delivered"))
        self.assertNotIn("otp_estado", otp_send.meta_estado())

    def test_a_late_status_never_moves_it_back(self):
        self._send_code()
        self._webhook(_status("read"), _status("delivered"), _status("sent"))
        self.assertEqual(otp_send.meta_estado()["otp_estado"], "read")
        self._webhook(_status("failed", code=131026))
        self.assertEqual(otp_send.meta_estado()["otp_estado"], "read")

    def test_a_new_code_starts_over(self):
        self._send_code()
        self._webhook(_status("delivered"))
        with mock.patch("urllib.request.urlopen", return_value=_Ok2()), redirect_stderr(io.StringIO()):
            self.assertTrue(otp_send.enviar_otp(_DESTINO, "654321"))
        self._webhook(_status("read", msg_id="wamid.1"))
        estado = otp_send.meta_estado()
        self.assertEqual((estado["otp_msg_id"], estado["otp_estado"]), ("wamid.2", "accepted"))

    def test_a_code_meta_refused_is_not_delivered(self):
        ok, _log = self._send_failing(_http_error(404, 132001),
                                      sender=lambda: otp_send.enviar_otp(_DESTINO, "123456"))
        self.assertFalse(ok)
        row = self._row()
        self.assertEqual(row["estado"], "error")
        self.assertTrue(row["detalle"].startswith("132001: "))
        self.assertNotIn("Último error de Meta", self._labels(), "one refusal, one row")

    def _labels(self):
        from app.admin_panel import system_status
        with mock.patch.object(system_status, "_wa_display_number", return_value=None):
            return [i["label"] for i in system_status._cluster_whatsapp()["items"]]

    def test_a_code_that_never_reached_meta_replaces_the_delivered_one(self):
        self._send_code()
        self._webhook(_status("delivered"))
        for respuesta, kwargs in ((None, {"side_effect": TimeoutError("timed out")}),
                                  ("sin id", {"return_value": _SinId()})):
            with self.subTest(respuesta or "timeout"):
                with mock.patch("urllib.request.urlopen", **kwargs), redirect_stderr(io.StringIO()):
                    self.assertFalse(otp_send.enviar_otp(_DESTINO, "123456"))
                row = self._row()
                self.assertEqual((row["valor"], row["estado"]), ("No llegó: 2026-11-16 01:00", "error"))
                self.assertIn("no confirmó", row["detalle"])
                self.assertIsNone(otp_send.meta_estado()["otp_msg_id"])

    def test_a_code_held_by_the_pause_is_not_delivered(self):
        self._send_code()
        self._webhook(_status("delivered"))
        otp_send._abrir_pausa(60, 130429)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("urlopen during a pause")), \
                redirect_stderr(io.StringIO()):
            self.assertFalse(otp_send.enviar_otp(_DESTINO, "123456"))
        row = self._row()
        self.assertEqual(row["estado"], "error")
        self.assertIn("pausa", row["detalle"])

    def test_one_write_when_meta_accepts_the_code(self):
        llamadas = []
        real = otp_send._actualizar_estado

        def contar(cambiar):
            llamadas.append(cambiar)
            return real(cambiar)
        with mock.patch.object(otp_send, "_actualizar_estado", side_effect=contar):
            self._send_code()
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(otp_send.meta_estado()["otp_estado"], "accepted")

    def test_a_status_about_another_message_takes_no_lock(self):
        self._send_code()
        with mock.patch.object(otp_send, "_actualizar_estado",
                               side_effect=AssertionError("locked for another message")):
            self.assertEqual(otp_send.meta_registrar_estados([_status("read", msg_id="wamid.reminder")]), 0)

    def test_a_wild_timestamp_is_read_as_now(self):
        for valor in ("nan", "inf", "1e20", "-5", "1700000000"):
            with self.subTest(valor):
                self._send_code()
                self._webhook(_status("delivered", timestamp=valor))
                estado = otp_send.meta_estado()
                self.assertEqual(estado["otp_estado_en"], self.clock().timestamp())
                self.assertEqual(self._row()["valor"], "Entregado: 2026-11-16 01:00")

    def test_other_messages_never_touch_the_last_code(self):
        self._send_code()
        with mock.patch("urllib.request.urlopen", return_value=_Ok2()), redirect_stderr(io.StringIO()):
            self.assertTrue(otp_send._enviar_meta(_DESTINO, "hola"))
        self.assertEqual(otp_send.meta_estado()["otp_msg_id"], "wamid.1")

    def test_the_state_keeps_no_phone(self):
        self._send_code()
        self._webhook(_status("failed", code=131026))
        crudo = json.dumps(_guardado())
        self.assertNotIn(_TEL_LOCAL, crudo)
        self.assertNotIn("Juan", crudo)

    def test_a_malformed_status_never_breaks_the_webhook(self):
        self._send_code()
        self._webhook("x", {"status": "delivered"}, {"id": "wamid.1", "status": "deleted"},
                      {"id": "wamid.1", "status": "failed", "errors": "x"})
        estado = otp_send.meta_estado()
        self.assertEqual(estado["otp_estado"], "failed")
        self.assertIsNone(estado["otp_error_codigo"])
        self.assertEqual(self._row()["detalle"], otp_send.meta_error_reason(None))

    def test_a_failure_code_in_non_ascii_digits_never_breaks_the_webhook(self):
        self._send_code()
        self.assertEqual(otp_send.meta_registrar_estados([_status("failed", code="²")]), 1)
        estado = otp_send.meta_estado()
        self.assertEqual(estado["otp_estado"], "failed")
        self.assertIsNone(estado["otp_error_codigo"])


if __name__ == "__main__":
    unittest.main()
