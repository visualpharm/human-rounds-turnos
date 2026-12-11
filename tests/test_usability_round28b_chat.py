"""Usability round 28b, the chat (J1, J2, J3, J4, J8, J10).

J1: «ya tenés un turno aprobado» about an appointment the patient had cancelled — read from the stored
history. What the model is sent carries the appointments as the database has them at that turn.
J2: after «Confirmar» the patient read «el horario 2026-12-10 08:40 no está entre los elegibles». A time
the same person holds stays theirs; a time that did go is answered by a remedy the code writes.
J3: answers that announce times and end at a colon with none under it.
J4: «Martes de 10 a 12 h» for a service whose page prints three days: the other two lines went with
the offered slots.
J8: a reply over a crashed tool, or «se me complicó», is stored as an outage reply.
J10: «Ver fuentes» listed a document the answer never named.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import _env  # noqa: E402
from app.core import tz
from app.modules.chat import chat_agent, chat_facts, chat_tools

ORIGIN = "https://sitio.example"
PATIENT = {"dni": "99000001"}
SERVICE = {"id": "clinica-norte", "nombre": "Medicina general", "centro": "norte", "modo": "solicitud"}
# the lines a service's page prints for three days of the week
HOURS = "Martes de 10 a 12 h · Jueves de 8 a 11:40 h · Viernes de 14 a 17:20 h"


def _day(ahead=9):
    return (datetime.now(tz.tzinfo()).date() + timedelta(days=ahead)).isoformat()


class _Turn:
    """One chat turn with the scripted model (`TOOL:<name>:<json>` / `MARKERS:<text>`), no storage."""

    def __init__(self, sources=(), history=()):
        self.saved = Mock()
        self._sources = list(sources)
        self._history = list(history)

    def __enter__(self):
        self._patches = [
            _env.patched_env({"TURNOS_FAKE_AI": "1", "TURNOS_FAKE_CHAT_AI": "1"}),
            patch.object(chat_agent, "_load_history", return_value=self._history),
            patch.object(chat_agent, "_save", self.saved),
            patch.object(chat_agent, "_prompt_with_knowledge",
                         return_value=("Synthetic system", self._sources)),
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

    def stored_replies(self):
        return [c.args[2] for c in self.saved.call_args_list
                if c.args[2].get("role") == "assistant" and c.args[2].get("content")]


def _requests(rows):
    """The patient's requests as the store hands them, read by the `my_requests` tool."""
    return [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
            patch.object(chat_tools.claim_gate, "hidden", return_value=False),
            patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
            patch("app.modules.turnos.booking_requests._service_name", return_value="Medicina general"),
            patch("app.patient_web.catalog.services", return_value=[SERVICE])]


class TestAppointmentsComeFromTheDatabase(unittest.TestCase):
    HISTORY = [
        {"role": "user", "content": "Quiero un turno de medicina general"},
        {"role": "assistant", "content": "Listo: ya tenés un turno aprobado de Medicina general."},
    ]

    def _system(self, rows, usuario=PATIENT):
        patches = _requests(rows) + [
            patch.object(chat_agent, "_prompt_with_knowledge", return_value=("Synthetic system", [])),
            patch.object(chat_agent, "_memory_block", return_value="")]
        for p in patches:
            p.__enter__()
        try:
            messages, _sources = chat_agent._turn_messages(
                usuario, "¿Tengo algún turno?", list(self.HISTORY),
                {"role": "user", "content": "¿Tengo algún turno?"}, "es", None, None)
        finally:
            for p in reversed(patches):
                p.__exit__(None, None, None)
        self.assertEqual(messages[0]["role"], "system")
        return messages[0]["content"]

    def test_history_says_approved_the_database_says_cancelled(self):
        system = self._system([{"id": 71, "servicio_id": "clinica-norte", "estado": "cancelada",
                                "cancelada_por": "paciente", "turno_dt": _day() + "T08:40"}])
        self.assertIn("THE PATIENT'S APPOINTMENTS NOW", system)
        # the day as the pages print it, never the stored ISO string (round 29, J11)
        when = chat_tools._cuando_del_turno(_day() + "T08:40")
        self.assertTrue(when)
        self.assertIn("request #71: Medicina general; " + when + "; state: cancelada", system)
        self.assertNotIn("state: aprobada", system)
        self.assertIn("may be out of date", system)

    def test_no_request_at_all_says_none(self):
        system = self._system([])
        self.assertIn("none: the patient has no appointment or request.", system)

    def test_an_anonymous_chat_gets_no_block(self):
        self.assertNotIn("APPOINTMENTS NOW", self._system([], usuario=None))

    def test_an_unreadable_store_adds_nothing_and_the_turn_goes_on(self):
        with patch.object(chat_tools.chat_store, "list_by_dni", side_effect=RuntimeError("down")), \
             patch.object(chat_tools.claim_gate, "hidden", return_value=False):
            self.assertEqual(chat_agent._appointments_now_block(PATIENT), "")

    def test_the_block_is_capped(self):
        rows = [{"id": n, "servicio_id": "clinica-norte", "estado": "pendiente"} for n in range(40)]
        system = self._system(rows)
        self.assertEqual(system.count("- request #"), chat_agent.MAX_APPOINTMENTS_NOW)


class TestOwnHeldTimeStaysEligible(unittest.TestCase):
    def test_a_tool_runs_with_the_patients_own_holds_free(self):
        from app.patient_web import site_availability
        seen = {}

        def slots(_service):
            seen["own"] = site_availability._OWN.get()
            return []

        with patch("app.modules.turnos.slot_holds.own_tokens", return_value=("acct-synthetic",)), \
             patch("app.patient_web.site_catalog._service_by_id", return_value=SERVICE), \
             patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
             patch("app.patient_web.site_availability._opens_same_day", return_value=False), \
             patch.object(chat_tools, "_info_servicio", return_value={"nombre": "Medicina general"}), \
             patch.object(chat_tools, "_centros_nombre", return_value={}), \
             patch.object(chat_tools, "_slots_de", side_effect=slots), \
             _Turn():
            chat_agent.chat_full(PATIENT, 'TOOL:available_appointments:{"service_id":"clinica-norte"}',
                                 "dni:synthetic", "web")
        self.assertEqual((seen.get("own") or {}).get("tokens"), ("acct-synthetic",))
        self.assertIsNone(site_availability._OWN.get())

    def test_the_confirmation_reads_the_grid_with_the_own_holds_free(self):
        from app.patient_web import site_availability
        seen = {}
        intent = {"service_id": "clinica-norte", "date": _day(), "time": "08:40"}
        proposal = {"args": intent, "patient_dni": "99000001", "created": chat_tools.clock_time(), "lang": "es"}

        def request(_user, _args, _invocation):
            seen["own"] = site_availability._OWN.get()
            return {"ok": True}

        with patch("app.modules.turnos.slot_holds.own_tokens", return_value=("acct-synthetic",)), \
             patch.object(chat_tools.chat_store, "chat_metadata_get", return_value=proposal), \
             patch.object(chat_tools.chat_store, "chat_take_booking_proposal", return_value=proposal), \
             patch.object(chat_tools, "_tool_request", side_effect=request):
            out = chat_tools.confirm_booking_reply(PATIENT, "Confirmar", "web", "dni:synthetic", "es")
        self.assertEqual(out, {"ok": True})
        self.assertEqual((seen.get("own") or {}).get("tokens"), ("acct-synthetic",))


class TestATimeThatWentGetsTheRemedy(unittest.TestCase):
    def _refusal(self):
        return {"error": "el horario %s 08:40 no está entre los elegibles" % _day(),
                "horario_no_disponible": {"service_id": "clinica-norte", "dia": _day(), "hora": "08:40"},
                "turnos_disponibles": []}

    def _free(self, n=2):
        day = _day(10)
        return {"servicio_id": "clinica-norte", "nombre": "Medicina general", "centro": "Centro Norte",
                "href": "/service/clinica-norte", "turno_href": "/service/clinica-norte/book",
                "turnos": [{"dia": day, "hora": h, "etiqueta": "x " + h,
                            "href": "/service/clinica-norte/book?slot=%sT%s" % (day, h)}
                           for h in ("09:00", "11:20")[:n]]}

    def _confirm(self, free, lang_text="Confirmar"):
        with patch.object(chat_tools, "confirm_booking_reply", return_value=self._refusal()), \
             patch.object(chat_tools, "_tool_slots", return_value=free), _Turn() as turn:
            reply = chat_agent.chat_full(PATIENT, lang_text, "dni:synthetic", "web")
        return reply, turn

    def test_the_refusal_carries_the_mark_of_the_time(self):
        day = _day()
        intent = {"service_id": "clinica-norte", "date": day, "time": "08:40"}
        with patch("app.patient_web.site_catalog._service_by_id", return_value=SERVICE), \
             patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
             patch("app.patient_web.catalog.center_animals", return_value=False), \
             patch.object(chat_tools.chat_store, "active_booking_request_by_slot", return_value=None), \
             patch.object(chat_tools, "_slots_de", return_value=[{"dia": day, "hora": "09:00"}]):
            out = chat_tools._tool_request(PATIENT, intent, chat_tools.ToolInvocation(
                channel="web", conversation_key="dni:synthetic", confirmed_booking=intent, language="es"))
        self.assertEqual(out["horario_no_disponible"],
                         {"service_id": "clinica-norte", "dia": day, "hora": "08:40"})

    def test_the_patient_reads_the_remedy_and_the_next_times(self):
        reply, turn = self._confirm(self._free())
        text = reply["texto"]
        self.assertNotIn("elegibles", text)
        self.assertNotIn(_day(), text)          # the friendly date, never the ISO one
        self.assertIn("08:40", text)
        self.assertIn("ese horario ya no está. Los próximos de Medicina general, en Centro Norte:", text)
        self.assertEqual([t["hora"] for t in reply["turnos"]], ["09:00", "11:20"])
        # what the history keeps is the same sentence
        self.assertEqual(turn.stored_replies()[-1]["content"], text)

    def test_no_other_free_time_says_what_to_do_and_announces_nothing(self):
        reply, _turn = self._confirm(dict(self._free(0), turnos=[]))
        text = reply["texto"]
        self.assertNotIn("elegibles", text)
        self.assertFalse(text.rstrip().endswith(":"), text)
        self.assertIn("no tiene otros libres por ahora", text)
        self.assertFalse(reply.get("turnos"))

    def test_whatsapp_gets_the_same_remedy(self):
        with patch.object(chat_tools, "confirm_booking_reply", return_value=self._refusal()), \
             patch.object(chat_tools, "_tool_slots", return_value=self._free()), _Turn():
            text = chat_agent.chat(PATIENT, "Confirmar", "wa:synthetic", "whatsapp")
        self.assertNotIn("elegibles", text)
        self.assertIn("ese horario ya no está", text)
        self.assertIn("09:00", text)

    def test_a_date_that_cannot_be_written_leaves_a_whole_sentence(self):
        gone = {"service_id": "clinica-norte", "dia": "", "hora": ""}
        with patch.object(chat_tools, "_tool_slots", return_value=self._free()), \
             patch("app.patient_web.site_schedule._friendly_date", side_effect=ValueError("no date")):
            text, _free = chat_tools.slot_gone_remedy(PATIENT, gone, "es")
        self.assertTrue(text.startswith("Ese horario ya no está."), text)

    def test_english_and_spanish_have_the_three_sentences(self):
        from app.core import i18n
        for lang in ("es", "en"):
            for key in ("ai.booking.slot_gone", "ai.booking.slot_gone_no_center", "ai.booking.slot_gone_none"):
                with self.subTest(lang=lang, key=key):
                    line = i18n.t_or(key, "", lang)
                    self.assertTrue(line and "{when}" in line and "{service}" in line, line)


class TestNoAnswerEndsAnnouncingNothing(unittest.TestCase):
    ANSWER = ("El de las 08:40 ya no está disponible. El primer turno libre en Centro Norte para "
              "Medicina general es:")

    def test_an_answer_that_announces_times_with_none_gets_the_remedy(self):
        # the turn asked for times and the tool had none (code review of round 28: only then)
        turn = {"texto": self.ANSWER, "tools": [("available_appointments", {"turnos": []})],
                "fuentes": [], "idioma": "es"}
        with patch.object(chat_agent, "_run_turn", return_value=turn), _Turn():
            reply = chat_agent.chat_full(PATIENT, "¿Hay turnos?", "dni:synthetic", "web")
        text = reply["texto"]
        self.assertFalse(reply.get("turnos"))
        self.assertFalse(text.rstrip().endswith(":"), text)
        self.assertIn("El de las 08:40 ya no está disponible.", text)
        self.assertNotIn("El primer turno libre", text)
        self.assertIn("No tengo horarios libres para mostrarte acá.", text)
        links = {e["href"]: e["label"] for e in reply["enlaces"]}
        self.assertIn("/", links, reply)
        self.assertIn(links["/"], text)

    def test_with_the_service_known_the_remedy_links_its_page(self):
        tools = [("available_appointments", {"servicio_id": "clinica-norte", "nombre": "Medicina general",
                                             "href": "/service/clinica-norte", "turnos": []})]
        text, link = chat_facts.final_check(self.ANSWER, tools, "es")
        self.assertEqual(link, {"label": "Medicina general", "href": "/service/clinica-norte"})
        self.assertTrue(text.endswith("Los que hay están en la página de Medicina general."), text)

    def test_an_answer_that_ends_in_a_sentence_is_left_alone(self):
        text, link = chat_facts.final_check("Atiende de lunes a viernes. ¿Te ayudo con algo más?", [], "es")
        self.assertEqual(text, "Atiende de lunes a viernes. ¿Te ayudo con algo más?")
        self.assertIsNone(link)

    def test_a_question_before_option_chips_is_left_alone(self):
        with _Turn():
            reply = chat_agent.chat_full(PATIENT, "MARKERS:¿En cuál centro?: [opciones: Norte | Sur]",
                                         "dni:synthetic", "web")
        self.assertEqual(reply["opciones"], ["Norte", "Sur"])
        self.assertNotIn("No tengo horarios", reply["texto"])

    def test_the_times_of_the_slot_tool_reach_the_widget(self):
        # the tool stamps each time with the site's full address (WhatsApp needs it); the cards
        # of the widget took only an address that begins with «/», so its times never arrived
        day = _day(3)
        info = {"servicio_id": "clinica-norte", "nombre": "Medicina general", "centro": "Centro Norte",
                "href": "/service/clinica-norte", "turno_href": "/service/clinica-norte/book"}
        with patch("app.patient_web.site_catalog._service_by_id", return_value=SERVICE), \
             patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
             patch("app.patient_web.site_availability._opens_same_day", return_value=False), \
             patch.object(chat_tools, "_centros_nombre", return_value={"norte": "Centro Norte"}), \
             patch.object(chat_tools, "_info_servicio", return_value=info), \
             patch.object(chat_tools, "_slots_de", return_value=[{"dia": day, "hora": "09:00"}]), \
             patch.object(chat_tools, "_con_agenda", side_effect=lambda _i, _s, turnos, *_a: turnos), \
             patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"):
            result = chat_tools._tool_slots(PATIENT, {"service_id": "clinica-norte"}, None)
            self.assertTrue(result["turnos"][0]["href"].startswith(ORIGIN + "/service/"), result)
            turnos, more = chat_agent._slots_de_las_tools([("available_appointments", result)])
            # another site's address is never a card
            foreign = dict(result, turnos=[{"dia": day, "hora": "10:00",
                                            "href": "https://otro.example/service/x/book?slot=y"}])
            self.assertEqual(chat_agent._slots_de_las_tools([("available_appointments", foreign)])[0], [])
        self.assertEqual([(t["dia"], t["hora"], t["href"]) for t in turnos],
                         [(day, "09:00", "/service/clinica-norte/book?slot=%sT09:00" % day)])
        self.assertEqual(more, "/service/clinica-norte/book?slots=1")

    def test_the_widget_never_leaves_a_tail_that_ends_at_a_colon(self):
        from pathlib import Path
        widget = (Path(__file__).resolve().parent.parent / "static/platform/chat-widget.mjs").read_text(encoding="utf-8")
        self.assertIn("if (anuncia.test(lineas[lineas.length - 1])) return null;", widget)


class TestHoursAreThePagesLines(unittest.TestCase):
    # Round 30 (J1): a model line of hours is never kept — the page's week is printed by the code
    # (`chat_facts.hours_block`, tests/test_usability_round30_chat.py). What stays here: the slot cut.
    MODEL = ("Medicina general atiende:\n"
             "- Martes: de 10 a 12 h\n"
             "- Jueves: 08:00 a 11:40\n"
             "- Viernes: 14:00 a 17:20\n\n"
             "Estos son los primeros turnos:\n"
             "- Martes 8, 10:00\n"
             "- Jueves 10, 08:40")

    def _slots(self):
        return [{"dia": _day(6), "hora": "10:00", "etiqueta": "Martes 8, 10:00"},
                {"dia": _day(8), "hora": "08:40", "etiqueta": "Jueves 10, 08:40"}]

    def test_a_clock_item_goes_and_the_offered_slots_are_the_apps(self):
        text = chat_agent._strip_slot_restatements(self.MODEL, self._slots(), [])
        self.assertNotIn("Jueves: 08:00 a 11:40", text)
        self.assertNotIn("08:40", text)


class TestDeadEndsAreStoredAsOutage(unittest.TestCase):
    def test_the_answer_over_a_crashed_tool(self):
        with patch.object(chat_tools.chat_store, "list_by_dni", side_effect=RuntimeError("down")), \
             patch.object(chat_tools.claim_gate, "hidden", return_value=False), _Turn() as turn:
            chat_agent.chat_full(PATIENT, "TOOL:my_requests:{}", "dni:synthetic", "web")
        self.assertIs(turn.stored_replies()[-1].get("outage"), True)

    def test_an_answer_over_a_tool_that_worked_is_a_plain_reply(self):
        patches = _requests([])
        for p in patches:
            p.__enter__()
        try:
            with _Turn() as turn:
                chat_agent.chat_full(PATIENT, "TOOL:my_requests:{}", "dni:synthetic", "web")
        finally:
            for p in reversed(patches):
                p.__exit__(None, None, None)
        self.assertNotIn("outage", turn.stored_replies()[-1])

    def test_too_many_steps(self):
        with patch.object(chat_agent, "MAX_ITER", 0), _Turn() as turn:
            reply = chat_agent.chat_full(PATIENT, "Hola", "dni:synthetic", "web")
        self.assertIn("Se me complicó", reply["texto"])
        self.assertIs(turn.stored_replies()[-1].get("outage"), True)


class TestSourcesAreTheOnesTheAnswerNames(unittest.TestCase):
    SOURCES = [
        {"titulo": "Certificado Único de Discapacidad", "url": "https://docs.example/cud", "organismo": "X"},
        {"titulo": "Calendario Nacional de Vacunación", "url": "https://docs.example/vacunas", "organismo": "Y"},
    ]

    def test_only_the_source_the_answer_names(self):
        with _Turn(sources=self.SOURCES):
            reply = chat_agent.chat_full(
                PATIENT, "MARKERS:Según el Calendario Nacional de Vacunación, la antigripal es anual.",
                "dni:synthetic", "web")
        self.assertEqual([f["titulo"] for f in reply["fuentes"]], ["Calendario Nacional de Vacunación"])

    def test_a_source_the_answer_links(self):
        kept = chat_agent._fuentes_nombradas(
            self.SOURCES, "Está en https://docs.example/cud y nada más.", [])
        self.assertEqual([f["titulo"] for f in kept], ["Certificado Único de Discapacidad"])

    def test_an_answer_that_names_none_shows_none(self):
        with _Turn(sources=self.SOURCES):
            reply = chat_agent.chat_full(PATIENT, "MARKERS:La guardia atiende las 24 horas.",
                                         "dni:synthetic", "web")
        self.assertEqual(reply["fuentes"], [])


if __name__ == "__main__":
    unittest.main()
