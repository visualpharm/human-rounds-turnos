"""Chat con IA y lector de órdenes sin clave de IA, y detrás de una IP compartida.

salud.pinamar.gob.ar (2026-10-28, informe de la contraparte técnica): sin OPENROUTER_API_KEY el chat
abría y contestaba «El asistente no está disponible», y «Subí tu orden» terminaba
en «Hiciste varias consultas seguidas» aunque nada llamara a la IA — el límite
contaba cada intento SIN clave, y por IP, y toda la población del hospital llega
por la misma IP (la puerta municipal). Acá se fija:

  - sin clave (o TURNOS_AI_DISABLED=1) la IA no está configurada: no hay lanzador
    del chat, /api/ai-status dice que no, y el lector NO cuenta intentos — la orden
    se guarda («pendiente_ia») y el paciente sigue;
  - con clave, los límites cuentan por NAVEGADOR (`ip|X-Turnos-Client`), con un
    techo por IP contra quien rota ids; sin encabezado vale el cupo estricto por IP;
  - lo mismo para el límite horario del chat.
"""
import base64
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _env  # noqa: E402

_env.process_defaults(TURNOS_SKIP_HSI="1")

from app.ai import abuse_guard, ai_client, ai_cooldown, ai_costs, ai_health  # noqa: E402
from app.core import jinja_env, rate_window  # noqa: E402
from app.cuentas import portal_identity  # noqa: E402
from app.modules.chat import chat_api  # noqa: E402
from app.modules.turnos import booking_referrals  # noqa: E402
from app.modules.turnos import booking_requests  # noqa: E402

_PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
            "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
_BROWSER_A = "A" * 22
_BROWSER_B = "B" * 22


def _clear_counters():
    abuse_guard._HITS.clear()
    abuse_guard._IP_HITS.clear()
    ai_costs._WINDOW.clear()
    ai_cooldown._reset_para_tests()
    chat_api._HITS.clear()


class _NoKey(unittest.TestCase):
    """An installation with no AI key at all (salud before 2026-10-28)."""

    def setUp(self):
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED=None, TURNOS_AI_FORCE=None,
                     TURNOS_AI_PER_HOUR="3", TURNOS_AI_PER_DAY="30", TURNOS_IMG_BURST="50")
        patcher = mock.patch.object(ai_client, "available", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        _clear_counters()
        self.addCleanup(_clear_counters)


class _WithKey(unittest.TestCase):
    """An installation with a key (the deterministic stand-in answers)."""

    def setUp(self):
        _env.set_env(self, TURNOS_FAKE_AI="1", TURNOS_AI_DISABLED=None, TURNOS_AI_FORCE=None,
                     TURNOS_AI_PER_HOUR="2", TURNOS_AI_PER_DAY="30", TURNOS_IMG_BURST="50",
                     TURNOS_AI_IP_CEILING_PER_HOUR="5")
        _clear_counters()
        self.addCleanup(_clear_counters)


class _Analyze:
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for patcher in (mock.patch.object(booking_requests, "REFERRALS_DIR", tmp.name),
                        mock.patch.object(abuse_guard, "turnstile_ok", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def analyze(self, ip="10.0.0.1", browser=None, dni=None):
        headers = {abuse_guard.CLIENT_HEADER: browser} if browser else {}
        body = {"servicio_id": "cardiologia", "especialidad": "Cardiología",
                "orden": {"filename": "orden.png", "mime": "image/png", "data_b64": _PNG_B64}}
        return booking_referrals._analyze_referral_core(headers, ip, ip, lambda: body, dni=dni)


class TestHealthWithoutKey(_NoKey):
    def test_not_configured_without_key(self):
        self.assertFalse(ai_health.configured())
        self.assertFalse(ai_health.available())
        status = ai_health.status()
        self.assertFalse(status["disponible"])
        self.assertEqual(status["motivo"], "sin_clave")

    def test_disabled_with_a_key_is_not_configured(self):
        _env.set_env(self, TURNOS_AI_DISABLED="1")
        with mock.patch.object(ai_client, "available", return_value=False):
            self.assertFalse(ai_health.configured())

    def test_fake_ai_needs_no_key(self):
        _env.set_env(self, TURNOS_FAKE_AI="1")
        self.assertTrue(ai_health.configured())
        self.assertTrue(ai_health.available())

    def test_force_up_still_wins(self):
        _env.set_env(self, TURNOS_AI_FORCE="up")
        self.assertTrue(ai_health.available())

    def test_a_key_makes_it_configured(self):
        with mock.patch.object(ai_client, "available", return_value=True):
            self.assertTrue(ai_health.configured())


class TestReaderWithoutKey(_Analyze, _NoKey):
    def test_attempts_without_a_key_are_never_limited(self):
        # 3 per hour is the limit set above: 12 attempts from one IP, all saved.
        for _ in range(12):
            status, out = self.analyze()
            self.assertEqual(status, 200, out)
            self.assertFalse(out["ia_disponible"])
            self.assertEqual(out["ai"]["verdict"], "pendiente_ia")
            self.assertTrue(out["token"])

    def test_the_ip_ceiling_still_bounds_a_script(self):
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="4")
        codes = [self.analyze(browser=f"{n:02d}" + "x" * 20)[0] for n in range(6)]
        self.assertEqual(codes, [200, 200, 200, 200, 429, 429])

    def test_provider_down_with_a_key_counts_nothing_either(self):
        # a key exists, the breaker is open: nothing is spent, nobody is told to wait.
        with mock.patch.object(ai_client, "available", return_value=True), \
                mock.patch.object(ai_health, "available", return_value=False):
            for _ in range(8):
                status, out = self.analyze()
                self.assertEqual(status, 200, out)


class TestReaderWithKeyPerBrowser(_Analyze, _WithKey):
    def test_two_browsers_behind_one_ip_have_their_own_quota(self):
        a = [self.analyze(browser=_BROWSER_A)[0] for _ in range(3)]
        self.assertEqual(a, [200, 200, 429])  # 2 per hour per browser
        b = [self.analyze(browser=_BROWSER_B)[0] for _ in range(2)]
        self.assertEqual(b, [200, 200])       # B is not locked out by A

    def test_the_limit_answer_carries_the_next_step_not_a_dead_end(self):
        # remedies rule: a refusal says what to do next (29.10, the reference-deployment counterpart on salud).
        for _ in range(2):
            self.analyze(browser=_BROWSER_A)
        status, out = self.analyze(browser=_BROWSER_A)
        self.assertEqual((status, out["error"]), (429, "limite"))
        self.assertIn("Servicios y Centros", out["mensaje"])
        self.assertIn("centro de salud", out["mensaje"])
        self.assertNotIn("Esperá un rato", out["mensaje"])

    def test_without_the_header_the_strict_per_ip_bucket_stays(self):
        self.assertEqual([self.analyze()[0] for _ in range(3)], [200, 200, 429])

    def test_rotating_ids_hits_the_ip_ceiling(self):
        codes = [self.analyze(browser=f"{n:02d}" + "z" * 20)[0] for n in range(7)]
        self.assertEqual(codes, [200] * 5 + [429] * 2)

    def test_a_zero_ceiling_is_off_not_everything_refused(self):
        # 0 = no limit, like every other limit of the installation (29.10, the maintainer's agent).
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="0", TURNOS_AI_IP_CEILING_PER_DAY="0",
                     TURNOS_AI_PER_HOUR="50")
        self.assertEqual(abuse_guard._ceiling_per_hour(), 0)
        codes = [self.analyze(browser=f"{n:02d}" + "o" * 20)[0] for n in range(8)]
        self.assertEqual(codes, [200] * 8)
        self.assertEqual(abuse_guard._IP_HITS, {})  # nothing is recorded when both are off

    def test_one_ceiling_off_keeps_the_other(self):
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="0", TURNOS_AI_IP_CEILING_PER_DAY="3",
                     TURNOS_AI_PER_HOUR="50")
        self.assertEqual([abuse_guard.ceiling_ok("10.9.9.9") for _ in range(5)],
                         [True, True, True, False, False])
        _clear_counters()
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="2", TURNOS_AI_IP_CEILING_PER_DAY="0")
        self.assertEqual([abuse_guard.ceiling_ok("10.9.9.9") for _ in range(4)],
                         [True, True, False, False])

    def test_malformed_id_falls_back_to_the_ip(self):
        self.assertEqual(abuse_guard.identity("1.2.3.4", {abuse_guard.CLIENT_HEADER: "short"}), "1.2.3.4")
        self.assertEqual(abuse_guard.identity("1.2.3.4", {abuse_guard.CLIENT_HEADER: "a b" * 8}), "1.2.3.4")
        self.assertEqual(abuse_guard.identity("1.2.3.4", {abuse_guard.CLIENT_HEADER: _BROWSER_A}),
                         "1.2.3.4|" + _BROWSER_A)

    def test_junk_from_one_browser_does_not_block_another(self):
        for _ in range(12):
            ai_costs._WINDOW.setdefault("10.0.0.1|" + _BROWSER_A, []).append((time.time(), False))
        self.assertTrue(ai_costs.blocked("10.0.0.1|" + _BROWSER_A))
        self.assertFalse(ai_costs.blocked("10.0.0.1|" + _BROWSER_B))
        self.assertEqual(self.analyze(browser=_BROWSER_A)[0], 429)
        self.assertEqual(self.analyze(browser=_BROWSER_B)[0], 200)

    def test_cooldown_is_per_browser(self):
        _env.set_env(self, TURNOS_IMG_BURST="1", TURNOS_AI_PER_HOUR="20")
        self.assertEqual(self.analyze(browser=_BROWSER_A)[0], 200)
        status, out = self.analyze(browser=_BROWSER_A)
        self.assertEqual((status, out["error"]), (429, "enfriamiento"))
        self.assertEqual(self.analyze(browser=_BROWSER_B)[0], 200)


# salud 2026-11-18 (the portal's maintainer): a patient got «Hiciste varias
# consultas seguidas» on her FIRST upload. Every request there comes through
# the portal gateway, one socket peer for the whole town, and with no AI key
# the only limit left was the ceiling on that one IP — everybody's uploads of
# the day counted against her. The gateway already says who the patient is
# (the session DNI), so a known patient counts on her own.
_GATEWAY = "10.20.30.40"


class _Portal:
    """Accounts come from a portal (salud: the municipal one; pinamar.humanrounds.org:
    the in-process test portal) — one account is one verified person."""

    def setUp(self):
        super().setUp()
        _env.set_env(self, TURNOS_PORTAL_IDENTITY_MODE="private-gateway-v1", TURNOS_PATIENT_PORTAL_LOGIN="1")


class _PhotoAccounts:
    """Accounts anyone opens with a DNI photo (the demo, the default)."""

    def setUp(self):
        super().setUp()
        _env.set_env(self, TURNOS_PORTAL_IDENTITY_MODE=None, TURNOS_PATIENT_PORTAL_LOGIN=None)


class TestWhoseAccountsCountOnTheirOwn(unittest.TestCase):
    def test_portal_logins_and_the_test_portal_do_photo_accounts_do_not(self):
        for env, expected in (({"TURNOS_PORTAL_IDENTITY_MODE": "private-gateway-v1",
                                "TURNOS_PATIENT_PORTAL_LOGIN": "1"}, True),
                              ({"TURNOS_PORTAL_IDENTITY_MODE": "test-portal-v1",
                                "TURNOS_PATIENT_PORTAL_LOGIN": None}, True),
                              ({"TURNOS_PORTAL_IDENTITY_MODE": "private-gateway-v1",
                                "TURNOS_PATIENT_PORTAL_LOGIN": None}, False),
                              ({"TURNOS_PORTAL_IDENTITY_MODE": None,
                                "TURNOS_PATIENT_PORTAL_LOGIN": None}, False)):
            with self.subTest(env=env):
                _env.set_env(self, **env)
                self.assertIs(portal_identity.accounts_from_portal(), expected)


class TestReaderBehindTheGatewayWithoutKey(_Portal, _Analyze, _NoKey):
    def setUp(self):
        super().setUp()
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="3")

    def test_a_patients_first_upload_is_not_refused_for_the_others(self):
        codes = [self.analyze(ip=_GATEWAY, browser=f"{n:02d}" + "p" * 20, dni=str(30100000 + n))[0]
                 for n in range(6)]
        self.assertEqual(codes, [200] * 6)

    def test_the_ceiling_follows_the_patient_not_the_gateway(self):
        one = [self.analyze(ip=_GATEWAY, dni="30100001")[0] for _ in range(5)]
        self.assertEqual(one, [200, 200, 200, 429, 429])
        self.assertEqual(self.analyze(ip=_GATEWAY, dni="30100002")[0], 200)

    def test_without_a_patient_the_ip_ceiling_stays(self):
        codes = [self.analyze(ip=_GATEWAY, browser=f"{n:02d}" + "q" * 20)[0] for n in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_a_patient_has_the_key_chat_and_mcp_give_her(self):
        # one person, one cooldown, whichever door: the web reader keys her as the chat does.
        from app.modules.chat import chat_tools
        key = abuse_guard.identity(_GATEWAY, {}, patient="30100001")
        self.assertEqual(key, chat_tools._identidad_ia({"dni": "30100001"}, _GATEWAY))
        self.assertEqual(key, abuse_guard.identity("10.9.9.9", {abuse_guard.CLIENT_HEADER: _BROWSER_A},
                                                   patient="30100001"))
        self.assertNotEqual(key, abuse_guard.identity(_GATEWAY, {}, patient="30100002"))


class TestPhotoAccountsKeepTheIpCeiling(_PhotoAccounts, _Analyze, _NoKey):
    """Where anyone opens an account with a DNI photo, a fresh account is as
    cheap as a fresh browser id: the IP's ceiling holds over accounts too."""

    def setUp(self):
        super().setUp()
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="3")

    def test_rotating_accounts_hits_the_ip_ceiling(self):
        codes = [self.analyze(ip=_GATEWAY, dni=str(30100000 + n))[0] for n in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_a_full_ceiling_answers_before_the_session_is_read(self):
        for _ in range(3):
            self.analyze(ip=_GATEWAY)
        session = mock.Mock(return_value="30100001")
        headers = {}
        body = {"servicio_id": "cardiologia",
                "orden": {"filename": "orden.png", "mime": "image/png", "data_b64": _PNG_B64}}
        status, _ = booking_referrals._analyze_referral_core(headers, _GATEWAY, _GATEWAY, lambda: body,
                                                             dni=session)
        self.assertEqual(status, 429)
        session.assert_not_called()


class TestARefusedBrowserLeavesTheCeilingAlone(_PhotoAccounts, _Analyze, _WithKey):
    """The cheap look at the ceiling records nothing: a browser its own window
    refuses (a retry loop behind a CAPS NAT) never uses up everybody's ceiling."""

    def test_retries_past_the_browser_window_do_not_fill_the_ip(self):
        a = [self.analyze(ip=_GATEWAY, browser=_BROWSER_A)[0] for _ in range(8)]
        self.assertEqual(a, [200, 200] + [429] * 6)
        b = [self.analyze(ip=_GATEWAY, browser=_BROWSER_B)[0] for _ in range(2)]
        self.assertEqual(b, [200, 200])  # 4 of the 5 the IP may take, not 8
        self.assertFalse(abuse_guard.ceiling_full(_GATEWAY))

    def test_the_look_says_full_once_the_ceiling_is(self):
        for _ in range(5):
            self.assertTrue(abuse_guard.ceiling_ok(_GATEWAY))
        self.assertTrue(abuse_guard.ceiling_full(_GATEWAY))
        self.assertFalse(abuse_guard.ceiling_full("10.9.9.9"))


class TestTheSpendNamesThePatient(_Portal, _Analyze, _WithKey):
    def test_the_reading_is_recorded_with_her_dni(self):
        with mock.patch.object(ai_costs, "record", wraps=ai_costs.record) as spy:
            self.assertEqual(self.analyze(ip=_GATEWAY, dni="30100001")[0], 200)
        self.assertEqual(spy.call_args.kwargs.get("user_dni"), "30100001")

    def test_a_chat_upload_records_the_dni_not_the_chat_key(self):
        # The web chat keys a conversation `dni:<dni>:chat:<session>`: the DNI
        # travels on its own, never cut out of that key.
        from app.modules.chat import chat_tools
        with mock.patch.object(ai_costs, "record", wraps=ai_costs.record) as spy:
            out = chat_tools.analizar_orden_para("dni:30100001:chat:s1", b"x", "image/png", "orden.png",
                                                 dni="30100001")
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(spy.call_args.kwargs.get("user_dni"), "30100001")
        with mock.patch.object(ai_costs, "record", wraps=ai_costs.record) as spy:
            chat_tools.analizar_orden_para("tel:5492254000000", b"x", "image/png", "orden.png")
        self.assertIsNone(spy.call_args.kwargs.get("user_dni"))


class TestReaderBehindTheGatewayWithKey(_Portal, _Analyze, _WithKey):
    def test_patients_without_the_browser_header_do_not_share_one_bucket(self):
        # a gateway may drop X-Turnos-Client: the bare IP was then one strict bucket for the town.
        a = [self.analyze(ip=_GATEWAY, dni="30100001")[0] for _ in range(3)]
        self.assertEqual(a, [200, 200, 429])  # 2 per hour per patient
        self.assertEqual(self.analyze(ip=_GATEWAY, dni="30100002")[0], 200)

    def test_a_patient_cannot_escape_her_quota_by_rotating_browser_ids(self):
        codes = [self.analyze(ip=_GATEWAY, browser=f"{n:02d}" + "r" * 20, dni="30100001")[0]
                 for n in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class _Route:
    def post_as(self, dnis):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.modules.turnos import booking_requests_router
        app = FastAPI()
        app.include_router(booking_requests_router.router)
        client = TestClient(app)
        body = {"servicio_id": "cardiologia",
                "orden": {"filename": "orden.png", "mime": "image/png", "data_b64": _PNG_B64}}
        codes = []
        for dni in dnis:
            self.patient["dni"] = dni
            res = client.post("/api/analyze-order", json=body)
            codes.append((res.status_code, res.json().get("mensaje")))
        return codes


class TestAnalyzeRouteCountsThePatient(_Route, _Portal, _Analyze, _NoKey):
    """Behind the portal the route takes the patient from the gateway's
    assertion, not the database: three patients behind one socket peer with a
    ceiling of 2 all get their order read — with Postgres down too."""

    def test_three_patients_behind_one_peer_without_the_database(self):
        from app.cuentas import accounts, portal_identity
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="2")
        self.patient = {"dni": None}
        with mock.patch.object(portal_identity, "authenticate",
                               side_effect=lambda request: mock.Mock(dni=self.patient["dni"])), \
                mock.patch.object(accounts, "current_user", side_effect=AssertionError("database read")):
            codes = self.post_as(("30100001", "30100002", "30100003"))
        self.assertEqual(codes, [(200, None)] * 3)


class TestAnalyzeRouteWithPhotoAccounts(_Route, _PhotoAccounts, _Analyze, _NoKey):
    def test_the_ip_ceiling_holds_over_signed_in_accounts(self):
        from app.cuentas import accounts
        _env.set_env(self, TURNOS_AI_IP_CEILING_PER_HOUR="2")
        self.patient = {"dni": None}
        with mock.patch.object(accounts, "current_user", side_effect=lambda request: dict(self.patient)):
            codes = [code for code, _ in self.post_as(("30100001", "30100002", "30100003"))]
        self.assertEqual(codes, [200, 200, 429])


class TestChatLimitPerBrowser(_WithKey):
    def setUp(self):
        super().setUp()
        _env.set_env(self, TURNOS_CHAT_PER_HOUR="2", TURNOS_CHAT_IP_CEILING_PER_HOUR="5")

    def test_two_browsers_behind_one_ip_do_not_share_the_hour(self):
        a = [chat_api._within_limits("10.0.0.2", {abuse_guard.CLIENT_HEADER: _BROWSER_A}) for _ in range(3)]
        self.assertEqual(a, [True, True, False])
        self.assertTrue(chat_api._within_limits("10.0.0.2", {abuse_guard.CLIENT_HEADER: _BROWSER_B}))

    def test_no_header_is_the_strict_per_ip_bucket(self):
        self.assertEqual([chat_api._within_limits("10.0.0.3", None) for _ in range(3)], [True, True, False])

    def test_rotating_ids_hits_the_ip_ceiling(self):
        ok = [chat_api._within_limits("10.0.0.4", {abuse_guard.CLIENT_HEADER: f"{n:02d}" + "c" * 20})
              for n in range(7)]
        self.assertEqual(ok, [True] * 5 + [False] * 2)

    def test_a_zero_chat_ceiling_is_off(self):
        _env.set_env(self, TURNOS_CHAT_PER_HOUR="50", TURNOS_CHAT_IP_CEILING_PER_HOUR="0")
        ok = [chat_api._within_limits("10.0.0.6", {abuse_guard.CLIENT_HEADER: f"{n:02d}" + "d" * 20})
              for n in range(8)]
        self.assertEqual(ok, [True] * 8)

    def test_signed_in_patients_behind_one_ip_do_not_meet_its_ceiling(self):
        # salud: every patient comes from the gateway's one address; 7 patients, ceiling 5.
        _env.set_env(self, TURNOS_PORTAL_IDENTITY_MODE="private-gateway-v1", TURNOS_PATIENT_PORTAL_LOGIN="1")
        ok = [chat_api._within_limits(_GATEWAY, {}, str(30100000 + n)) for n in range(7)]
        self.assertEqual(ok, [True] * 7)
        self.assertEqual([chat_api._within_limits(_GATEWAY, {}, "30100001") for _ in range(2)], [True, False])

    def test_photo_accounts_behind_one_ip_meet_its_ceiling(self):
        # the demo: anyone opens an account with a DNI photo, so accounts rotate like ids.
        _env.set_env(self, TURNOS_PORTAL_IDENTITY_MODE=None, TURNOS_PATIENT_PORTAL_LOGIN=None)
        ok = [chat_api._within_limits(_GATEWAY, {}, str(30100000 + n)) for n in range(7)]
        self.assertEqual(ok, [True] * 5 + [False] * 2)

    def test_compute_output_counts_the_signed_in_patient(self):
        with mock.patch.object(chat_api, "_within_limits", wraps=chat_api._within_limits) as spy, \
                mock.patch.object(rate_window, "allow", return_value=False):
            chat_api.compute_output(chat_api.ChatTurnInput({"dni": "30.100.009"}, _GATEWAY,
                                                           body={"mensaje": "hola"}, headers={}))
        self.assertEqual(spy.call_args.args[2], "30100009")

    def test_compute_output_answers_429_with_the_remedy_text(self):
        turn = chat_api.ChatTurnInput(None, "10.0.0.5", body={"mensaje": "hola"},
                                      headers={abuse_guard.CLIENT_HEADER: _BROWSER_A})
        with mock.patch.object(rate_window, "allow", return_value=False):
            status, out = chat_api.compute_output(turn)
        self.assertEqual((status, out["error"]), (429, "limite"))


class TestChatLauncher(unittest.TestCase):
    """The chat entrance is painted only when there is an AI to talk to."""

    def _bootstrap(self):
        return jinja_env.ENV.get_template("_chat_bootstrap.html").render()

    def test_no_launcher_without_a_key(self):
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED=None)
        with mock.patch.object(ai_client, "available", return_value=False):
            html = self._bootstrap()
        self.assertNotIn("stz-chat-launcher", html)
        self.assertNotIn("chat-boot-error", html)

    def test_no_launcher_when_disabled(self):
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED="1")
        self.assertNotIn("stz-chat-launcher", self._bootstrap())

    def test_launcher_with_a_key(self):
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED=None)
        with mock.patch.object(ai_client, "available", return_value=True):
            html = self._bootstrap()
        self.assertIn('id="stz-chat-launcher"', html)

    def test_launcher_with_the_stand_in(self):
        _env.set_env(self, TURNOS_FAKE_AI="1")
        self.assertIn('id="stz-chat-launcher"', self._bootstrap())


class TestOutageIsARemedy(unittest.TestCase):
    def test_text_names_both_destinations_and_no_dead_end(self):
        from app.modules.chat import chat_agent
        texto, enlaces, _ = chat_agent._outage("es", [], False)
        self.assertIn("Por ahora no podemos responderte por chat", texto)
        self.assertNotIn("no está disponible", texto)
        self.assertEqual({e["href"] for e in enlaces}, {"/", "/centers"})
        for e in enlaces:
            self.assertIn(e["label"], texto)

    def test_every_language_carries_both_links(self):
        import json
        for lang in ("es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"):
            with open(os.path.join(ROOT, "locales", lang, "assistant.json"), encoding="utf-8") as f:
                text = json.load(f)["assistant.unavailable"]
            with self.subTest(lang=lang):
                self.assertIn("{services}", text)
                self.assertIn("{centers}", text)


if __name__ == "__main__":
    unittest.main()
