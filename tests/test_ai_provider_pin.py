"""The AI legal fixes of 2026-11-19: OpenRouter pinned to Google Vertex with zero retention
(TURNOS_AI_PROVIDER_PIN), Fal told not to store the request (X-Fal-Store-IO: 0), the referral
reading switch (TURNOS_AI_REFERRAL_READING) and an AI register that says what really runs.

Run:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_ai_provider_pin.py
"""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402

from app.ai import ai_client, ai_referral  # noqa: E402
from app.core import ai_policy, ai_register, settings  # noqa: E402
from app.modules.chat import voice  # noqa: E402

_PIN = {"only": ["google-vertex"], "allow_fallbacks": False, "zdr": True, "data_collection": "deny"}
_PIN_GLM = dict(_PIN, order=["fireworks", "together", "deepinfra"], only=["fireworks", "together", "deepinfra"],
                allow_fallbacks=True)
# What the municipal installation runs with: no AI keys, patients through the portal gateway.
_SALUD = dict(OPENROUTER_API_KEY=None, OPENROUTER_API_KEY_BACKUP=None, FAL_KEY=None, TURNOS_FAKE_AI=None,
              TURNOS_AI_DISABLED=None, AI_INFERENCE_PROFILE=None, TURNOS_AI_PROVIDER_PIN=None,
              TURNOS_AI_REFERRAL_READING=None, TURNOS_VOICE_ENABLED=None,
              TURNOS_PORTAL_IDENTITY_MODE="private-gateway-v1", TURNOS_PATIENT_PORTAL_LOGIN="1")


def _states(**env):
    with _env.patched_env(**env):
        return {row["id"]: row for row in ai_register.inventory()}


class TestAiSettings(unittest.TestCase):
    def test_both_switches_are_on_unless_zero(self):
        for raw, expected in ((None, True), ("", True), ("1", True), ("0", False), (" 0 ", False),
                              ("off", False), ("False", False), ("no", False)):
            with self.subTest(raw=raw), _env.patched_env(TURNOS_AI_PROVIDER_PIN=raw, TURNOS_AI_REFERRAL_READING=raw):
                current = settings.AiSettings.current()
                self.assertIs(current.provider_pin, expected)
                self.assertIs(current.referral_reading, expected)


class TestProviderPin(unittest.TestCase):
    def setUp(self):
        self.addCleanup(ai_client.reset_sticky_for_tests)
        _env.set_env(self, OPENROUTER_API_KEY="sk-primary", OPENROUTER_API_KEY_BACKUP="sk-backup",
                     AI_INFERENCE_PROFILE=None, TURNOS_AI_PROVIDER_PIN=None, TURNOS_AI_DISABLED=None)
        ai_client.reset_sticky_for_tests()

    def _bodies(self, fail_primary=False):
        import io
        import urllib.error
        bodies = []

        def fake_post(body, api_key, timeout, headers_extra=None, base_url=None):
            bodies.append((api_key, body))
            if fail_primary and api_key == "sk-primary":
                raise urllib.error.HTTPError("http://x", 402, "msg", {}, io.BytesIO(b""))
            return {"ok": True}

        with patch.object(ai_client, "_post", side_effect=fake_post):
            ai_client.call({"model": "google/gemini-3-flash-preview", "messages": []})
        return bodies

    def test_both_keys_carry_the_same_pin(self):
        bodies = self._bodies(fail_primary=True)
        self.assertEqual([key for key, _ in bodies], ["sk-primary", "sk-backup"])
        for _, body in bodies:
            self.assertEqual(body["provider"], _PIN)

    def test_the_caller_body_is_not_mutated(self):
        body = {"model": "x"}
        with patch.object(ai_client, "_post", return_value={"ok": True}):
            ai_client.call(body)
        self.assertNotIn("provider", body)

    def test_off_switch_sends_no_provider(self):
        _env.set_env(self, TURNOS_AI_PROVIDER_PIN="0")
        self.assertNotIn("provider", self._bodies()[0][1])

    def test_other_profiles_are_their_own_provider(self):
        for profile in ("self_hosted_vllm", "hosted_compatible"):
            with self.subTest(profile=profile):
                self.assertIsNone(ai_client.provider_pin(profile))
        self.assertEqual(ai_client.provider_pin("cloud_shared"), _PIN)
        self.assertEqual(ai_client.provider_pin("cloud_shared", "google/gemini-3-flash-preview"), _PIN)
        self.assertEqual(ai_client.provider_pin("cloud_shared", "z-ai/glm-5.3-flash"), _PIN_GLM)
        self.assertEqual(ai_client.provider_pin("cloud_shared", "Z-AI/GLM-5.3-Flash:nitro"), _PIN_GLM)

    def test_the_glm_call_goes_to_fireworks_first_and_only_to_zdr_fallbacks(self):
        sent = []
        with patch.object(ai_client, "_post", side_effect=lambda body, key, *a, **k: sent.append(body) or {"ok": True}):
            ai_client.call({"model": "z-ai/glm-5.3-flash", "messages": []})
        self.assertEqual(sent[0]["provider"], _PIN_GLM)

    def test_free_fallback_is_dropped_under_the_pin(self):
        _env.set_env(self, TURNOS_AI_MODEL_FALLBACK=None)
        self.assertEqual(ai_policy.fallback_model(), "")
        _env.set_env(self, TURNOS_AI_MODEL_FALLBACK="google/gemini-3.5-flash")
        self.assertEqual(ai_policy.fallback_model(), "google/gemini-3.5-flash")
        # a model OpenRouter serves only on Google AI Studio has no endpoint under the pin either
        _env.set_env(self, TURNOS_AI_MODEL_FALLBACK="google/gemini-2.5-flash")
        self.assertEqual(ai_policy.fallback_model(), "")
        _env.set_env(self, TURNOS_AI_MODEL_FALLBACK=None, TURNOS_AI_PROVIDER_PIN="0")
        self.assertEqual(ai_policy.fallback_model(), ai_policy.DEFAULT_FALLBACK_MODEL)


class TestFalStoresNothing(unittest.TestCase):
    def test_the_submit_asks_fal_not_to_store_it(self):
        # The poll and the result fetch are plain queue reads of the same request.
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED=None, TURNOS_VOICE_ENABLED=None)
        response = MagicMock()
        response.read.return_value = b"{}"
        response.__enter__.return_value = response
        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            voice._json_request("https://queue.fal.run/fal-ai/wizper", "synthetic-key", method="POST", payload={})
            voice._json_request("https://queue.fal.run/fal-ai/wizper/requests/r1/status", "synthetic-key")
        submit, poll = (call.args[0] for call in urlopen.call_args_list)
        self.assertEqual(submit.get_header("X-fal-store-io"), "0")
        self.assertIsNone(poll.get_header("X-fal-store-io"))


class TestReferralReadingSwitch(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_FAKE_AI="1", TURNOS_AI_REFERRAL_READING="0")
        handle = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        handle.write(b"%PDF-1.4 synthetic")
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        self.path = handle.name

    def test_off_goes_to_manual_review_without_a_reading(self):
        solicitud = {"dni": "30000001", "servicio_id": "cardiologia", "filename": "orden.pdf"}
        with patch.object(ai_client, "call") as call:
            one = ai_referral.analyze_referral(self.path, "application/pdf", solicitud)
            three = ai_referral.analyze_referral_3pass(self.path, "application/pdf", solicitud)
            studies = ai_referral.read_studies(self.path, "application/pdf", {"filename": "orden.pdf"})
        call.assert_not_called()
        for result in (one, three):
            self.assertEqual(result["verdict"], "revision_manual")
            self.assertEqual(result["resumen"], ai_referral._READING_OFF)
        self.assertIsNone(studies["es_orden_medica"])
        self.assertEqual(studies["estudios_solicitados"], [])

    def test_on_by_default_reads_as_before(self):
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        result = ai_referral.analyze_referral(self.path, "application/pdf", {"filename": "orden.pdf"})
        self.assertNotEqual(result.get("resumen"), ai_referral._READING_OFF)


class TestRegisterTellsWhatRuns(unittest.TestCase):
    def test_salud_without_keys(self):
        rows = _states(**_SALUD)
        for function_id, row in rows.items():
            with self.subTest(function=function_id):
                self.assertFalse(row["enabled"])
        self.assertEqual(rows["referral"]["runtime_state"], ai_register._STATE_NO_KEY)
        self.assertEqual(rows["voice_transcription"]["runtime_state"], ai_register._STATE_NO_KEY)
        self.assertEqual(rows["dni_reading"]["runtime_state"], ai_register._STATE_DNI_UNUSED)
        self.assertEqual(rows["mcp_assistant"]["runtime_state"], ai_register._STATE_MCP_CLOSED)
        self.assertEqual(rows["referral"]["retention_risk"], ai_register._RETENTION_PINNED)
        self.assertEqual(rows["referral"]["provider"]["routing"], _PIN_GLM)

    def test_switches_win_over_keys(self):
        keys = dict(_SALUD, OPENROUTER_API_KEY="sk-x", FAL_KEY="fal-x", TURNOS_PATIENT_PORTAL_LOGIN=None,
                    TURNOS_PORTAL_IDENTITY_MODE=None)
        rows = _states(**keys)
        self.assertEqual(rows["referral"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(rows["voice_transcription"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(rows["dni_reading"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(rows["mcp_assistant"]["runtime_state"], "herramientas habilitadas; IA externa no verificada")
        off = _states(**dict(keys, TURNOS_AI_DISABLED="1"))
        self.assertEqual(off["referral"]["runtime_state"], ai_register._STATE_OFF)
        self.assertEqual(off["voice_transcription"]["runtime_state"], ai_register._STATE_OFF)
        no_voice = _states(**dict(keys, TURNOS_VOICE_ENABLED="0"))
        self.assertEqual(no_voice["voice_transcription"]["runtime_state"], ai_register._STATE_OFF)
        no_reading = _states(**dict(keys, TURNOS_AI_REFERRAL_READING="0"))
        self.assertEqual(no_reading["referral"]["runtime_state"], ai_register._STATE_OFF)
        self.assertIn("TURNOS_AI_REFERRAL_READING=0", no_reading["referral"]["kill_switch"])
        self.assertEqual(no_reading["triage"]["runtime_state"], "habilitada; disponibilidad no verificada")
        unpinned = _states(**dict(keys, TURNOS_AI_PROVIDER_PIN="0"))
        self.assertNotIn("routing", unpinned["referral"]["provider"])
        self.assertNotEqual(unpinned["referral"]["retention_risk"], ai_register._RETENTION_PINNED)

    def test_new_texts_print_in_spanish_and_translate(self):
        with open(os.path.join(ROOT, "locales", "es", "ai.json"), encoding="utf-8") as handle:
            es = json.load(handle)
        with open(os.path.join(ROOT, "locales", "en", "ai.json"), encoding="utf-8") as handle:
            en = json.load(handle)
        for text in (ai_register._STATE_OFF, ai_register._STATE_NO_KEY, ai_register._STATE_DNI_UNUSED,
                     ai_register._STATE_MCP_CLOSED, ai_register._STATE_PIN_UNSERVED,
                     ai_register._RETENTION_PINNED, ai_register._RETENTION_VOICE):
            key = ai_register.TEXT_KEYS[text]
            with self.subTest(key=key):
                self.assertEqual(es[key], text)
                self.assertTrue(en[key])
                self.assertNotEqual(en[key], text)

    def test_assistant_connection_keeps_its_own_retention(self):
        # The pin binds the product's readers, not the client the patient connects.
        keys = dict(_SALUD, OPENROUTER_API_KEY="sk-x", TURNOS_PATIENT_PORTAL_LOGIN=None,
                    TURNOS_PORTAL_IDENTITY_MODE=None)
        rows = _states(**keys)
        self.assertEqual(rows["mcp_assistant"]["retention_risk"], ai_register._RETENTION_UNVERIFIED)
        self.assertEqual(rows["referral"]["retention_risk"], ai_register._RETENTION_PINNED)

    def test_free_primary_under_the_pin_keeps_nothing(self):
        keys = dict(_SALUD, OPENROUTER_API_KEY="sk-x", TURNOS_AI_MODEL="google/gemma-4-31b-it:free")
        self.assertEqual(_states(**keys)["referral"]["retention_risk"], ai_register._RETENTION_PINNED)
        unpinned = _states(**dict(keys, TURNOS_AI_PROVIDER_PIN="0"))
        self.assertTrue(unpinned["referral"]["retention_risk"].startswith(ai_register._RETENTION_FREE))

    def _no_keys_anywhere(self):
        from app.core import config
        _env.set_env(self, OPENROUTER_API_KEY=None, OPENROUTER_API_KEY_BACKUP=None, AI_INFERENCE_API_KEY=None,
                     AI_INFERENCE_API_KEY_BACKUP=None, FAL_KEY=None, AI_INFERENCE_PROFILE=None,
                     TURNOS_ENV_FILE=os.devnull)
        config._reset_cache_para_tests()
        self.addCleanup(config._reset_cache_para_tests)

    def test_a_key_saved_in_the_panel_is_a_change_of_the_register(self):
        # Pasting or removing a key turns functions on or off: the save records it — only
        # that a key is there, never anything derived from the secret itself.
        self._no_keys_anywhere()
        secret = "sk-" + "synthetic-value"
        events = ai_register.setting_events({}, {"OPENROUTER_API_KEY": secret, "FAL_KEY": secret})
        by_field = {}
        for event in events:
            by_field.setdefault(event["details"]["field"], set()).add(event["function_id"])
        self.assertEqual(by_field["FAL_KEY"], {"voice_transcription"})
        self.assertIn("referral", by_field["OPENROUTER_API_KEY"])
        self.assertNotIn("mcp_assistant", by_field["OPENROUTER_API_KEY"])
        self.assertNotIn("voice_transcription", by_field["OPENROUTER_API_KEY"])
        self.assertNotIn(ai_register.fingerprint(secret), [e["details"]["after"] for e in events])
        self.assertEqual(events[0]["details"]["after"], ai_register.fingerprint("configured"))
        # a rotation (another value, still a key) changes nothing the register shows
        self.assertEqual(ai_register.setting_events({"OPENROUTER_API_KEY": secret},
                                                    {"OPENROUTER_API_KEY": secret + "-2"}), [])

    def test_a_panel_key_next_to_the_process_key_changes_nothing(self):
        # A panel key saved next to one in the environment takes its place, removing it falls
        # back to the environment one: the functions have a key either way, so nothing turns
        # on or off and the register records no change.
        self._no_keys_anywhere()
        secret = "sk-" + "synthetic-value"
        _env.set_env(self, OPENROUTER_API_KEY="sk-" + "process-value", FAL_KEY="fal-" + "process-value")
        self.assertEqual(ai_register.setting_events({}, {"OPENROUTER_API_KEY": secret, "FAL_KEY": secret}), [])
        self.assertEqual(ai_register.setting_events({"OPENROUTER_API_KEY": secret, "FAL_KEY": secret}, {}), [])

    def test_the_backup_key_alone_also_counts_once(self):
        self._no_keys_anywhere()
        secret = "sk-" + "synthetic-value"
        events = ai_register.setting_events({}, {"OPENROUTER_API_KEY": secret, "OPENROUTER_API_KEY_BACKUP": secret})
        referral = [e for e in events if e["function_id"] == "referral"]
        self.assertEqual(len(referral), 1)


class TestRegisterFollowsEachFake(unittest.TestCase):
    """Each function's simulated mode is read the way its own caller reads it."""

    _KEYS = dict(_SALUD, OPENROUTER_API_KEY="sk-x", TURNOS_PATIENT_PORTAL_LOGIN=None,
                 TURNOS_PORTAL_IDENTITY_MODE=None, TURNOS_FAKE_CHAT_AI=None, TURNOS_FAKE_TRANSLATE=None)

    def test_the_chat_by_its_own_switch(self):
        rows = _states(**dict(self._KEYS, TURNOS_FAKE_AI="1", TURNOS_FAKE_CHAT_AI="0"))
        self.assertEqual(rows["booking_chat"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(rows["referral"]["runtime_state"], "simulada")
        rows = _states(**dict(self._KEYS, TURNOS_FAKE_CHAT_AI="1"))
        self.assertEqual(rows["booking_chat"]["runtime_state"], "simulada")
        self.assertEqual(rows["referral"]["runtime_state"], "habilitada; disponibilidad no verificada")

    def test_translation_by_its_own_switch(self):
        rows = _states(**dict(self._KEYS, TURNOS_FAKE_AI="1", TURNOS_FAKE_TRANSLATE="0"))
        self.assertEqual(rows["translation"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(rows["triage"]["runtime_state"], "simulada")

    def _changed(self, before, after):
        by_field = {}
        for event in ai_register.setting_events(before, after):
            by_field.setdefault(event["details"]["field"], set()).add(event["function_id"])
        return by_field

    def test_a_saved_switch_records_only_the_functions_it_really_changes(self):
        _env.set_env(self, **self._KEYS)
        on = self._changed({}, {"TURNOS_FAKE_AI": "1"})
        self.assertIn("referral", on["TURNOS_FAKE_AI"])
        self.assertIn("booking_chat", on["TURNOS_FAKE_AI"])
        # these two read the simulated mode from the process environment only
        self.assertNotIn("chart_summary", on["TURNOS_FAKE_AI"])
        self.assertNotIn("lab_reading", on["TURNOS_FAKE_AI"])
        self.assertNotIn("mcp_assistant", on["TURNOS_FAKE_AI"])
        # the chat kept off by its own switch does not move with TURNOS_FAKE_AI
        held = self._changed({"TURNOS_FAKE_CHAT_AI": "0"}, {"TURNOS_FAKE_CHAT_AI": "0", "TURNOS_FAKE_AI": "1"})
        self.assertNotIn("booking_chat", held["TURNOS_FAKE_AI"])
        self.assertNotIn("chat_memory", held["TURNOS_FAKE_AI"])
        # its own switch, saved together with the general one, is the one recorded for it
        both = self._changed({}, {"TURNOS_FAKE_CHAT_AI": "1", "TURNOS_FAKE_AI": "1"})
        self.assertEqual(both["TURNOS_FAKE_CHAT_AI"], {"booking_chat", "chat_memory"})
        self.assertNotIn("booking_chat", both["TURNOS_FAKE_AI"])
        # the environment already simulates: the panel copy changes nothing
        _env.set_env(self, TURNOS_FAKE_AI="1")
        self.assertEqual(self._changed({}, {"TURNOS_FAKE_AI": "1"}), {})


class TestRegisterShowsModelsThePinCannotServe(unittest.TestCase):
    _KEYS = dict(_SALUD, OPENROUTER_API_KEY="sk-x", TURNOS_PATIENT_PORTAL_LOGIN=None,
                 TURNOS_PORTAL_IDENTITY_MODE=None, TURNOS_AI_MODEL=None, INTAKE_INTERVIEW_MODEL=None)

    def test_the_default_model_is_served(self):
        self.assertEqual(ai_policy.DEFAULT_MODEL, "z-ai/glm-5.3-flash")
        self.assertTrue(ai_client.pin_serves(ai_policy.DEFAULT_MODEL))
        rows = _states(**self._KEYS)
        self.assertEqual(rows["referral"]["runtime_state"], "habilitada; disponibilidad no verificada")
        self.assertEqual(ai_register.pin_unserved(list(rows.values())), [])

    def test_a_free_or_non_vertex_main_model_fails_every_call(self):
        for model in ("google/gemma-4-31b-it:free", "meta-llama/llama-4-maverick", "google/gemini-2.5-flash"):
            with self.subTest(model=model):
                rows = _states(**dict(self._KEYS, TURNOS_AI_MODEL=model))
                self.assertEqual(rows["referral"]["runtime_state"], ai_register._STATE_PIN_UNSERVED)
                self.assertFalse(rows["referral"]["enabled"])
                self.assertIn(("referral", model), ai_register.pin_unserved(list(rows.values())))
                unpinned = _states(**dict(self._KEYS, TURNOS_AI_MODEL=model, TURNOS_AI_PROVIDER_PIN="0"))
                self.assertEqual(unpinned["referral"]["runtime_state"], "habilitada; disponibilidad no verificada")

    def test_routing_suffixes_and_case_name_the_same_model(self):
        self.assertTrue(ai_client.vertex_serves("Google/Gemini-3-Flash-Preview"))
        self.assertTrue(ai_client.vertex_serves("google/gemini-3-flash-preview:nitro"))
        self.assertFalse(ai_client.vertex_serves("google/gemini-3-flash-preview:free"))
        self.assertFalse(ai_client.vertex_serves(""))
        self.assertTrue(ai_client.pin_serves("Z-AI/GLM-5.3-Flash:nitro"))
        self.assertFalse(ai_client.pin_serves("z-ai/glm-5.3-flash:free"))
        self.assertFalse(ai_client.pin_serves("z-ai/glm-4.5-air"))

    def test_reasoning_flash_models_get_low_effort_and_room_for_the_answer(self):
        for model in ("google/gemini-3.8-flash", "Google/Gemini-3.8-Flash:nitro"):
            with self.subTest(model=model):
                body = {"model": model, "max_tokens": 1200, "messages": []}
                tuned = ai_client.reasoning_tuned(body)
                self.assertEqual(tuned["reasoning"], {"effort": "low", "exclude": True})
                self.assertEqual(tuned["max_tokens"], 1200 + ai_client.REASONING_HEADROOM_TOKENS)
                self.assertNotIn("reasoning", body)
        # No max_tokens given: nothing to enlarge.
        self.assertNotIn("max_tokens", ai_client.reasoning_tuned({"model": "google/gemini-3.8-flash"}))

    def test_other_models_and_callers_with_their_own_reasoning_are_left_alone(self):
        plain = {"model": "google/gemini-3-flash-preview", "max_tokens": 500}
        self.assertIs(ai_client.reasoning_tuned(plain), plain)
        own = {"model": "google/gemini-3.8-flash", "max_tokens": 500, "reasoning": {"effort": "high"}}
        self.assertIs(ai_client.reasoning_tuned(own), own)

    def test_a_configured_fallback_the_pin_drops_is_named(self):
        import contextlib
        import io
        from app.ops import web_runtime
        out = io.StringIO()
        with _env.patched_env(**dict(self._KEYS, TURNOS_AI_MODEL_FALLBACK="google/gemini-2.5-flash")), \
             contextlib.redirect_stdout(out):
            self.assertEqual(ai_register.pin_dropped_fallback(), "google/gemini-2.5-flash")
            web_runtime._warn_pin_unserved()
        self.assertIn("respaldo google/gemini-2.5-flash", out.getvalue())
        for value in (None, "off", "google/gemini-3.5-flash"):
            with self.subTest(value=value), _env.patched_env(**dict(self._KEYS, TURNOS_AI_MODEL_FALLBACK=value)):
                self.assertEqual(ai_register.pin_dropped_fallback(), "")
        with _env.patched_env(**dict(self._KEYS, TURNOS_AI_MODEL_FALLBACK="google/gemini-2.5-flash",
                                     TURNOS_AI_PROVIDER_PIN="0")):
            self.assertEqual(ai_register.pin_dropped_fallback(), "")

    def test_a_function_model_affects_only_that_function(self):
        rows = _states(**dict(self._KEYS, INTAKE_INTERVIEW_MODEL="openai/gpt-4o-mini"))
        self.assertEqual(rows["interview"]["runtime_state"], ai_register._STATE_PIN_UNSERVED)
        self.assertEqual(rows["referral"]["runtime_state"], "habilitada; disponibilidad no verificada")

    def test_the_startup_log_names_each_one(self):
        import contextlib
        import io
        from app.ops import web_runtime
        out = io.StringIO()
        with _env.patched_env(**dict(self._KEYS, TURNOS_AI_MODEL="google/gemma-4-31b-it:free")), \
             contextlib.redirect_stdout(out):
            web_runtime._warn_pin_unserved()
        self.assertIn("referral", out.getvalue())
        self.assertIn("google/gemma-4-31b-it:free", out.getvalue())
        out = io.StringIO()
        with _env.patched_env(**self._KEYS), contextlib.redirect_stdout(out):
            web_runtime._warn_pin_unserved()
        self.assertEqual(out.getvalue(), "")


class TestReadingOffReachesNoAi(unittest.TestCase):
    """TURNOS_AI_REFERRAL_READING=0 everywhere a referral meets the AI: no cached reading, no
    fair-use count, no «la inteligencia artificial lee tu orden» line, as with no key."""

    def setUp(self):
        _env.set_env(self, TURNOS_FAKE_AI="1", TURNOS_AI_REFERRAL_READING="0", TURNOS_AI_FORCE=None,
                     TURNOS_AI_DISABLED=None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_upload_is_only_saved_for_the_desk(self):
        from app.ai import ai_health, orden_analysis_cache
        from app.modules.turnos import booking_referrals, booking_requests
        original_orders = booking_requests.REFERRALS_DIR
        booking_requests.REFERRALS_DIR = os.path.join(self.tmp.name, "orders")
        self.addCleanup(setattr, booking_requests, "REFERRALS_DIR", original_orders)
        with patch.object(ai_health, "available", return_value=True), \
             patch.object(orden_analysis_cache, "get") as cached, \
             patch.object(ai_referral, "analyze_referral_3pass") as reads, \
             patch("app.ai.ai_costs.record") as counted:
            token, result, read = booking_referrals.analyze_referral_bytes(
                b"%PDF-1.4 synthetic", "application/pdf", "orden.pdf", "cardio", "Cardiología")
        cached.assert_not_called()
        reads.assert_not_called()
        counted.assert_not_called()
        self.assertFalse(read)
        # straight to manual review: «pendiente_ia» would wait for a reprocess that never comes
        self.assertEqual(result, ai_referral.reading_off_3pass())
        self.assertEqual(result["verdict"], "revision_manual")
        self.assertTrue(os.path.exists(booking_referrals._load_pending(token)["orden_path"]))

    def test_chat_order_photo_does_not_count_for_the_cooldown(self):
        from app.modules.chat import chat_tools
        from app.modules.turnos import booking_referrals
        with patch.object(chat_tools.ai_cooldown, "attempt") as attempt, \
             patch.object(booking_referrals, "analyze_referral_bytes",
                          return_value=("t1", ai_referral.reading_off_3pass(), False)):
            out = chat_tools.analizar_orden_para("ip:synthetic", b"synthetic", "image/png", "orden.png")
        attempt.assert_not_called()
        self.assertTrue(out["ok"])
        self.assertEqual(out["veredicto"], "revision_manual")

    def test_chat_order_photo_with_the_ai_down_does_not_count_either(self):
        # one rule with the web upload: only an order that reaches the AI now spends the attempt
        from app.ai import ai_health
        from app.modules.chat import chat_tools
        from app.modules.turnos import booking_referrals
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        with patch.object(ai_health, "available", return_value=False), \
             patch.object(chat_tools.ai_cooldown, "attempt") as attempt, \
             patch.object(booking_referrals, "analyze_referral_bytes",
                          return_value=("t1", ai_referral.reading_off_3pass(), False)):
            out = chat_tools.analizar_orden_para("ip:synthetic", b"synthetic", "image/png", "orden.png")
        attempt.assert_not_called()
        self.assertTrue(out["ok"])
        with patch.object(ai_health, "available", return_value=True), \
             patch.object(chat_tools.ai_cooldown, "attempt", return_value=(True, 0)) as attempt, \
             patch.object(booking_referrals, "analyze_referral_bytes",
                          return_value=("t1", ai_referral.reading_off_3pass(), True)):
            chat_tools.analizar_orden_para("ip:synthetic", b"synthetic", "image/png", "orden.png")
        attempt.assert_called_once()

    def test_the_status_tells_the_menu_there_is_no_order_reader(self):
        from app.ai import ai_health
        with patch.object(ai_health, "available", return_value=True):
            self.assertEqual(ai_health.public_status(), {"disponible": True, "lectura_ordenes": False})
            _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
            self.assertEqual(ai_health.public_status(), {"disponible": True, "lectura_ordenes": True})

    def test_no_surface_leads_to_the_order_reader(self):
        from app.modules.chat import chat_tools
        from app.modules.turnos import remedies
        from app.patient_web import site_base, site_centers, site_preparation

        def links():
            with patch.object(site_base, "_load", return_value={"enlaces": []}), \
                 patch.object(site_base, "_with_overlay", side_effect=lambda _k, base: list(base)):
                return [row["href"] for row in site_centers._links()]

        def sections():
            return [href for _label, href in chat_tools._secciones_localizadas("es")]

        study = {"id": "eco", "categoria": "estudios"}
        off = (site_preparation._prep_teaser_html(study), links(), sections(),
               remedies.referral_link("https://x.ar", "eco"))
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        on = (site_preparation._prep_teaser_html(study), links(), sections(),
              remedies.referral_link("https://x.ar", "eco"))
        self.assertEqual(off[0], "")
        self.assertIn("/upload-order", on[0])
        self.assertNotIn("/upload-order", off[1])
        self.assertIn("/upload-order", on[1])
        self.assertNotIn("/upload-order", off[2])
        self.assertIn("/upload-order", on[2])
        self.assertNotIn("/upload-order", off[3])
        self.assertEqual(on[3], "https://x.ar/upload-order?service=eco")

    def test_the_llms_file_and_the_chat_drop_the_order_reader(self):
        from app.core import site_identity
        from app.modules.chat import chat_agent
        text = ("# Sitio\n- [Subí tu orden](https://x.ar/upload-order): lee la foto.\n"
                "- [Centros](https://x.ar/centers)\n")
        note = "does not read orders automatically"
        with patch.object(chat_agent.prompts, "text", return_value="base"):
            off = (site_identity._llms_without_order_reader(text), chat_agent._system_prompt(None, "es"))
            _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
            on = (site_identity._llms_without_order_reader(text), chat_agent._system_prompt(None, "es"))
        self.assertEqual(off[0], "# Sitio\n- [Centros](https://x.ar/centers)\n")
        self.assertEqual(on[0], text)
        self.assertIn(note, off[1])
        self.assertNotIn(note, on[1])

    def test_the_reupload_remedy_sends_to_the_booking_step(self):
        # «subila acá — no tenés que empezar de nuevo» would be false: the link is the booking wizard
        from app.modules.turnos import remedies
        actual = {"id": "eco", "nombre": "Ecografía"}
        off = remedies._remedy_reupload(remedies.UNREADABLE, "https://x.ar", "es", actual, "eco")
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        on = remedies._remedy_reupload(remedies.UNREADABLE, "https://x.ar", "es", actual, "eco")
        self.assertNotIn("empezar de nuevo", off["detalle"])
        self.assertIn("Pedí el turno de nuevo", off["detalle"])
        self.assertEqual(off["acciones"][0]["url"], remedies.appointment_link("https://x.ar", "eco"))
        self.assertIn("empezar de nuevo", on["detalle"])
        self.assertEqual(on["acciones"][0]["url"], "https://x.ar/upload-order?service=eco")
        english = remedies._remedy_reupload(remedies.UNREADABLE, "https://x.ar", "en", actual, "eco")
        self.assertIn("you don't have to start over", english["detalle"])

    def test_the_upload_page_says_the_staff_reviews_it(self):
        from app.ai import ai_health
        from app.modules.turnos import preparation
        with patch.object(ai_health, "available", return_value=True):
            off = preparation._upload_order_page({}).decode("utf-8")
        with patch.object(ai_health, "available", return_value=False):
            _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
            down = preparation._upload_order_page({}).decode("utf-8")
        self.assertIn("una persona revisa cada una", off)
        self.assertNotIn("en este momento", off)
        self.assertIn("en este momento", down)

    def test_the_reading_off_note_is_translated(self):
        from app.core import i18n
        with open(os.path.join(ROOT, "locales", "es", "ai.json"), encoding="utf-8") as handle:
            es = json.load(handle)
        self.assertEqual(es["ai.referral.reading_off"], ai_referral._READING_OFF)
        with patch.object(i18n, "active", return_value="en"):
            english = ai_referral.reading_off_text()
            result = ai_referral.reading_off_3pass()
        self.assertTrue(english)
        self.assertNotEqual(english, ai_referral._READING_OFF)
        self.assertEqual(result["resumen"], english)

    def test_reader_state_follows_the_switch(self):
        from app.ai import ai_health
        self.assertFalse(ai_health.referral_reading_configured())
        self.assertFalse(ai_health.referral_reading_available())
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        self.assertTrue(ai_health.referral_reading_configured())

    def test_patient_is_not_told_the_ai_reads_the_order(self):
        from app.patient_web import site_listing
        marker = 'data-ai-order-reading="off"'
        off_zone = site_listing._upload_zone_html(notice=True)
        off_boot = site_listing._turnos_controller_scripts("service.mjs", host_id="svc-form-host")
        _env.set_env(self, TURNOS_AI_REFERRAL_READING=None)
        on_zone = site_listing._upload_zone_html(notice=True)
        on_boot = site_listing._turnos_controller_scripts("service.mjs", host_id="svc-form-host")
        self.assertNotIn("data-ai-notice", off_zone)
        self.assertIn(marker, off_boot)
        self.assertIn('data-ai-notice="order"', on_zone)
        self.assertNotIn(marker, on_boot)


class TestDniPhotoClosedUnderPortalLogin(unittest.TestCase):
    def test_no_dni_photo_goes_to_the_ai_where_patients_enter_through_the_portal(self):
        from app.cuentas import ocr_dni
        _env.set_env(self, TURNOS_FAKE_AI="1", TURNOS_AI_FORCE=None, TURNOS_PORTAL_IDENTITY_MODE="private-gateway-v1",
                     TURNOS_PATIENT_PORTAL_LOGIN="1")
        image = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        with patch.object(ocr_dni, "leer_frente") as reads:
            result = ocr_dni._process_core({}, "127.0.0.1", {"imageDataUrl": image, "lado": "frente"})
        reads.assert_not_called()
        self.assertEqual(result.json_body, {"ok": False, "motivo": "ia_no_disponible"})


if __name__ == "__main__":
    unittest.main()
