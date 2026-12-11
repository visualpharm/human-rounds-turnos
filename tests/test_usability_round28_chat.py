"""Usability round 28, the chat (J4, J5).

J4: «Para cancelar, abrí el turno y confirmá la cancelación.» came without its link on the site: the tool
handed over the turno's page as an absolute address and the answer's links admit only site paths.
J5: «¿Confirmás la solicitud para …, Medicina general? Jueves 10, 08:40.» named neither the centre nor
who attends; the receipt, one message later, named both.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import _env  # noqa: E402
from app.core import tz
from app.modules.chat import chat_agent, chat_tools

ORIGIN = "https://sitio.example"
SERVICE = {"id": "clinica-norte", "nombre": "Medicina general", "centro": "norte", "modo": "solicitud"}


def _day():
    return (datetime.now(tz.tzinfo()).date() + timedelta(days=9)).isoformat()


class _Turn:
    """One chat turn with the scripted model (`TOOL:<name>:<json>`), no storage."""

    def __enter__(self):
        self._patches = [
            _env.patched_env({"TURNOS_FAKE_AI": "1", "TURNOS_FAKE_CHAT_AI": "1"}),
            patch.object(chat_agent, "_load_history", return_value=[]),
            patch.object(chat_agent, "_save"),
            patch.object(chat_agent, "_prompt_with_knowledge", return_value=("Synthetic system", [])),
            patch.object(chat_agent, "_memory_block", return_value=""),
            patch.object(chat_agent, "_turns_used", return_value=0),
            patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"),
        ]
        for p in self._patches:
            p.__enter__()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.__exit__(*exc)
        return False


class TestCancelLink(unittest.TestCase):
    def test_the_tool_hands_over_a_site_path(self):
        with patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"):
            result = chat_tools.TOOL_FNS["cancel_request"](
                {"dni": "99000001"}, {"id": 71}, chat_tools.ToolInvocation())
        self.assertEqual(result["href"], "/request/71")

    def test_the_site_answer_carries_the_link_of_the_turno(self):
        with _Turn():
            reply = chat_agent.chat_full({"dni": "99000001"}, 'TOOL:cancel_request:{"id":71}',
                                         "dni:synthetic", "web")
        links = {e["href"]: e["label"] for e in reply["enlaces"]}
        self.assertIn("/request/71", links, reply)
        # the widget links a label where the answer says it: the label is in the sentence
        self.assertIn(links["/request/71"].casefold(), reply["texto"].casefold())

    def test_whatsapp_gets_the_whole_address_once(self):
        with _Turn():
            text = chat_agent.chat({"dni": "99000001"}, 'TOOL:cancel_request:{"id":71}',
                                   "wa:synthetic", "whatsapp")
        self.assertTrue(text.rstrip().endswith(ORIGIN + "/request/71"), text)
        self.assertEqual(text.count("https://"), 1, text)

    def test_every_language_says_its_link_label_inside_the_sentence(self):
        from app.core import i18n
        for lang in ("es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"):
            with self.subTest(lang=lang):
                note = i18n.t_or("ai.cancel.confirm", "", lang)
                label = i18n.t_or("ai.cancel.link", "", lang)
                self.assertTrue(label and label.casefold() in note.casefold(), (label, note))


class TestProposalNamesPlaceAndPerson(unittest.TestCase):
    def _propose(self, service=None, holder="Laura Uno", center="Centro Norte", lang="es"):
        service = service or SERVICE
        saved = Mock()
        with patch("app.patient_web.site_catalog._service_by_id", return_value=service), \
             patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
             patch("app.patient_web.catalog.center_animals", return_value=False), \
             patch.object(chat_tools.chat_store, "get_user", return_value={"nombre": "Ana", "apellido": "Prueba"}), \
             patch.object(chat_tools.chat_store, "chat_save_message", saved), \
             patch.object(chat_tools, "_horas_del_dia", return_value={"extra": [], "tramos": []}), \
             patch.object(chat_tools, "_slot_holder", return_value=holder), \
             patch("app.core.pack_l10n.center_name", return_value=center), \
             patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"):
            result = chat_tools.TOOL_FNS["request_appointment"](
                {"dni": "99000001"}, {"service_id": service["id"], "date": _day(), "time": "08:40"},
                chat_tools.ToolInvocation(channel="web", conversation_key="dni:synthetic", language=lang))
        self.assertTrue(result["confirmation_required"], result)
        self.assertEqual(saved.call_count, 1)
        return result

    def test_it_names_the_centre_and_who_holds_the_time(self):
        result = self._propose()
        self.assertEqual(
            result["nota"].split("?")[0],
            "¿Confirmás la solicitud para Ana Prueba, Medicina general con Laura Uno, en Centro Norte")
        self.assertIn("«Confirmar»", result["nota"])

    def test_nobody_holds_the_time_alone_the_centre_is_still_named(self):
        nota = self._propose(holder="")["nota"]
        self.assertIn("Medicina general, en Centro Norte?", nota)
        self.assertNotIn(" con ", nota.split("?")[0])

    def test_a_service_that_already_says_its_centre_does_not_say_it_twice(self):
        service = dict(SERVICE, nombre="Medicina general — Centro Norte")
        nota = self._propose(service=service)["nota"]
        self.assertEqual(nota.count("Centro Norte"), 1, nota)
        self.assertIn("con Laura Uno?", nota)

    def test_no_centre_and_nobody_the_old_sentence(self):
        nota = self._propose(holder="", center="")["nota"]
        self.assertTrue(nota.startswith("¿Confirmás la solicitud para Ana Prueba, Medicina general? "), nota)

    def test_english_has_the_three_sentences(self):
        self.assertIn("Medicina general with Laura Uno, at Centro Norte?", self._propose(lang="en")["nota"])
        self.assertIn("Medicina general, at Centro Norte?", self._propose(holder="", lang="en")["nota"])

    def test_the_link_to_the_service_is_a_site_path(self):
        result = self._propose()
        self.assertEqual(result["href"], "/service/clinica-norte/book?slot=" + _day() + "T08%3A40")
        self.assertNotIn(ORIGIN, result["href"])


class TestSlotHolder(unittest.TestCase):
    def test_the_holder_is_the_doctor_the_booking_would_name(self):
        with patch("app.modules.turnos.booking_requests._resolve_slot_doctor", return_value="d7") as who, \
             patch("app.modules.turnos.booking_create._auto_confirm_doctor",
                   return_value=("PEREZ JUANA", "d7")) as named:
            self.assertEqual(chat_tools._slot_holder(SERVICE, _day(), "08:40"), "Perez Juana")
        self.assertEqual(who.call_args.args[:3], ("clinica-norte", _day(), "08:40"))
        self.assertEqual(named.call_args.args[:2], ("clinica-norte", "d7"))

    def test_no_holder_or_a_failed_read_names_nobody(self):
        with patch("app.modules.turnos.booking_requests._resolve_slot_doctor", return_value=None):
            self.assertEqual(chat_tools._slot_holder(SERVICE, _day(), "08:40"), "")
        with patch("app.modules.turnos.booking_requests._resolve_slot_doctor", side_effect=RuntimeError("x")):
            self.assertEqual(chat_tools._slot_holder(SERVICE, _day(), "08:40"), "")


class TestPanelOpensOnThePausedThread(unittest.TestCase):
    """J3: the widget starts a new conversation after its pause (4 hours) in the tab that held the old
    one, while a new tab was handed the same old thread for a whole day. One pause, both ways in."""

    def _thread(self, hours_ago):
        from datetime import timezone
        at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        rows = [{"canal": "web", "created": at - timedelta(minutes=2),
                 "contenido": {"role": "user", "content": "Quiero un turno"}},
                {"canal": "web", "created": at,
                 "contenido": {"role": "assistant", "content": "Listo, el turno ya está confirmado."}}]
        with patch.object(chat_agent, "_conversation_pairs", return_value=[("web", "dni:99000001")]), \
             patch.object(chat_agent.chat_store, "chat_history_multi", return_value=rows):
            return chat_agent.thread_for_widget({"dni": "99000001"}, "web", "dni:99000001")

    def test_a_thread_paused_past_the_widget_pause_opens_empty(self):
        self.assertEqual(self._thread(5), [])
        self.assertEqual(self._thread(20), [])

    def test_a_thread_of_this_visit_is_still_handed_over(self):
        self.assertEqual([m["rol"] for m in self._thread(1)], ["user", "assistant"])

    def test_the_pause_is_the_widgets_own(self):
        from pathlib import Path
        widget = (Path(__file__).resolve().parent.parent / "static/platform/chat-widget.mjs").read_text(encoding="utf-8")
        self.assertIn("var AUTO_SPLIT_MS = %d * 60 * 60 * 1000;" % chat_agent.WIDGET_PAUSE_HOURS, widget)

    def test_the_model_still_reads_the_day(self):
        # the pause is what the panel shows; the session the model reads keeps its own, longer rule
        self.assertGreater(chat_agent._session_gap_hours(), chat_agent.WIDGET_PAUSE_HOURS)


if __name__ == "__main__":
    unittest.main()
