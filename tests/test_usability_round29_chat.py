"""Usability round 29, the chat (J2, J3, J5, J6, J7, J9, J11).

J2 (c1): the chat said Tuesday, Thursday and Friday where the page has Monday too, under no lead line.
The page's weekly text is the agenda's own («Lunes de 8 a 11.40 h y martes de 8 a 14 h y …», one
sentence over four days, `site_schedule.weekly_hours_text`) followed by the dated opening; the model's
«- Lunes de 8 a 11:40 h» was read as the one clock 11:40 and went as a slot, its lead line with it.
Round 28b's test wrote the hours as «Jueves: 08:00 a 11:40» under one line per day: neither shape.
J3 (c3): «Todas las demás solicitudes están canceladas» with nothing before it — the item naming the
confirmed appointment carried its clock and was stripped as a slot, its heading with it.
J5: an answer that is only «…» over the time cards.
J6 (c1): «Telemedicina municipal» and «Servicios de salud de Pinamar» under «Ver fuentes» of a Medicina
general answer: «te» of «Te recomiendo» was a prefix of «telemedicin», and the town named the other.
J7: the panel opened empty after a pause, the model still read the earlier visit.
J9 (c1): «Medicina general» under the booking's confirmation opened /d/clinica.
J11: the chat wrote the day as «15/12» and the state in its own words.
"""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import _env  # noqa: E402
from app.core import tz
from app.modules.chat import chat_agent, chat_facts, chat_tools
from app.patient_web import site_schedule

PATIENT = {"dni": "99000002"}
NUTRITION = {"id": "nutricion-caps", "nombre": "Nutrición", "centro": "caps", "modo": "solicitud"}


def _today():
    return datetime.now(tz.tzinfo()).date()


def _day(ahead):
    return (_today() + timedelta(days=ahead)).isoformat()


def _page_hours():
    """The c1 service's hours exactly as `chat_tools._horario_publicado` hands them: the agenda's weekly
    text (`weekly_hours_text`, getDay numbering) and the dated opening of `service_hours_text`."""
    franjas = [{"dias": [1], "desde": "08:00", "hasta": "11:40"},
               {"dias": [2], "desde": "08:00", "hasta": "14:00"},
               {"dias": [4], "desde": "08:00", "hasta": "12:00"},
               {"dias": [5], "desde": "08:00", "hasta": "13:00"}]
    semana = site_schedule.weekly_hours_text([{"franjas": franjas}], _today())
    return semana + ". Además, el lunes 21 de diciembre, de 8 a 12"


class TestHoursOfEveryDayOfThePage(unittest.TestCase):
    MODEL = ("Medicina general en CAPS Pinamar atiende:\n"
             "- Lunes de 8 a 11:40 h\n"
             "- Martes de 8 a 14 h\n"
             "- Jueves de 8 a 12 h\n"
             "- Viernes de 8 a 13 h\n\n"
             "Primeros turnos disponibles ahí:\n"
             "- Lunes 21, 08:00")
    SLOTS = [{"dia": "2026-12-21", "hora": "08:00", "etiqueta": "Lunes 21, 08:00"}]

    # Round 30 (J1): round 29 kept these lines when their clocks matched a window of the page's text,
    # and the live model wrote them in a shape the filter dropped. Now every model line of hours goes
    # and `chat_facts.hours_block` prints the page's week (tests/test_usability_round30_chat.py).

    def _turn(self, model=None):
        week = site_schedule.week_phrases(_page_hours().split(". Además")[0])
        tools = [("search_services", {"resultados": [{"servicio_id": "medicina-general-caps",
                                                      "nombre": "Medicina general", "centro": "CAPS Pinamar",
                                                      "horario": _page_hours(), "semana": week}],
                                      "pide_horario": True})]
        escrito = model or self.MODEL
        text = chat_agent._strip_slot_restatements(escrito, self.SLOTS, [])
        return chat_facts.hours_block(text, tools, "¿Qué días atiende?", self.SLOTS, "es", escrito), week

    def test_the_weekly_text_is_the_agendas_own(self):
        self.assertTrue(_page_hours().startswith("Lunes de 8 a 11.40 h y martes de 8 a 14 h"), _page_hours())

    def test_monday_and_every_day_are_printed(self):
        text, week = self._turn()
        self.assertEqual(len(week), 4, week)
        self.assertTrue(week[0].startswith("Lunes"), week)
        for line in week:
            self.assertIn("- " + line, text)
        self.assertIn("11:40", text)

    def test_the_offered_slot_still_goes(self):
        text, _week = self._turn()
        self.assertNotIn("Lunes 21, 08:00", text)
        self.assertNotIn("Primeros turnos disponibles", text)

    def test_hours_the_page_does_not_have_go(self):
        text, _week = self._turn("Atiende:\n- Martes y jueves de 8:00 a 12:00\n- Sábado de 9:00 a 13:00")
        self.assertNotIn("Martes y jueves", text)
        self.assertNotIn("Sábado", text)

    def test_the_day_of_the_month_is_not_an_hour(self):
        self.assertEqual(chat_agent._sin_dias_del_mes("Lunes 21, 08:00"), "Lunes , 08:00")
        self.assertEqual(chat_agent._sin_dias_del_mes("el lunes 21 de diciembre, de 8 a 12"),
                         "el lunes  de diciembre, de 8 a 12")
        for kept in ("Lunes 11:40", "Lunes 8 a 12", "Lunes 8 h"):
            self.assertEqual(chat_agent._sin_dias_del_mes(kept), kept)


def _requests(rows, servicios=(NUTRITION,)):
    return [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
            patch.object(chat_tools.claim_gate, "hidden", return_value=False),
            patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
            patch("app.modules.turnos.booking_requests._service_name", return_value="Nutrición"),
            patch("app.patient_web.catalog.services", return_value=list(servicios))]


class _Patches:
    def __init__(self, patches):
        self._patches = list(patches)

    def __enter__(self):
        for p in self._patches:
            p.__enter__()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.__exit__(*exc)
        return False


class TestTheOpenAppointmentIsNamed(unittest.TestCase):
    def _rows(self):
        return [{"id": 31, "servicio_id": "nutricion-caps", "estado": "aprobada", "turno_dt": _day(6) + "T08:00"},
                {"id": 30, "servicio_id": "nutricion-caps", "estado": "cancelada", "cancelada_por": "paciente",
                 "turno_dt": _day(5) + "T09:20"},
                {"id": 29, "servicio_id": "nutricion-caps", "estado": "cancelada", "cancelada_por": "paciente",
                 "turno_dt": _day(4) + "T10:40"}]

    def _chat(self, answer, tools=True):
        """One chat turn; with `tools`, the model called my_requests (what the block now tells it)."""
        def run(usuario, _texto, _clave, _canal):
            chat_agent._appointments_now_block(usuario)
            leido = [("my_requests", chat_tools._tool_mine(usuario, {}, None))] if tools else []
            return {"texto": answer, "tools": leido, "fuentes": [], "idioma": "es"}
        with _Patches(_requests(self._rows())), patch.object(chat_agent, "_run_turn", side_effect=run), \
                patch.object(chat_tools, "_centros_nombre", return_value={"caps": "CAPS Pinamar"}), \
                patch.object(chat_tools, "_base_url", return_value="https://sitio.example/"):
            return chat_agent.chat_full(PATIENT, "¿Qué turnos tengo?", "dni:synthetic", "web")

    def test_the_confirmed_appointment_is_printed_and_the_cancelled_ones_are_not(self):
        # round 30 (J2/J3): the code prints the rows; the model's list and its summary go
        when = chat_tools._cuando_del_turno(_day(6) + "T08:00")
        reply = self._chat("Tenés este turno:\n- Nutrición, %s — Confirmado\n\n"
                           "Todas las demás solicitudes están canceladas." % when)
        self.assertIn("Nutrición · CAPS Pinamar · %s · Confirmado" % when, reply["texto"])
        self.assertNotIn("canceladas", reply["texto"])

    def test_a_time_that_is_not_the_patients_still_goes(self):
        dia = int(_day(6)[8:10])
        reply = self._chat("Hay lugar:\n- Nutrición, el %d, 11:20" % dia, tools=False)
        self.assertNotIn("11:20", reply["texto"])


class TestTheDaysAndStatesArePagesWords(unittest.TestCase):
    def test_the_tool_row_carries_the_pages_day_and_state(self):
        rows = [{"id": 31, "servicio_id": "nutricion-caps", "estado": "aprobada", "turno_dt": _day(6) + "T08:00"},
                {"id": 2, "servicio_id": "nutricion-caps", "estado": "aprobada", "turno_dt": _day(-6) + "T08:00"}]
        with _Patches(_requests(rows)):
            out = chat_tools._tool_mine(PATIENT, {}, None)["solicitudes"]
        ahead, past = out
        self.assertEqual(ahead["cuando"], chat_tools._cuando_del_turno(_day(6) + "T08:00"))
        self.assertIn("08:00", ahead["cuando"])
        self.assertNotIn("/", ahead["cuando"])
        self.assertEqual(ahead["estado_texto"], "Confirmado")
        self.assertNotEqual(past["estado_texto"], "Confirmado")

    def test_the_block_says_them_and_asks_to_repeat_them(self):
        rows = [{"id": 31, "servicio_id": "nutricion-caps", "estado": "aprobada", "turno_dt": _day(6) + "T08:00"}]
        with _Patches(_requests(rows)):
            block = chat_agent._appointments_now_block(PATIENT)
        when = chat_tools._cuando_del_turno(_day(6) + "T08:00")
        self.assertIn("- request #31: Nutrición; %s; state: aprobada (Confirmado)" % when, block)
        # round 30: the model no longer lists them — it calls my_requests and the code prints them
        self.assertIn("Never list these rows yourself", block)
        self.assertIn("call my_requests", block)


class TestNoBubbleOfDotsOverTheCards(unittest.TestCase):
    def _reply(self, text):
        turn = {"texto": text, "tools": [], "fuentes": [], "idioma": "es"}
        card = {"dia": _day(3), "hora": "09:00", "href": "/service/x/book?slot=%sT09:00" % _day(3),
                "nombre": "Medicina general", "centro": "CAPS"}
        with patch.object(chat_agent, "_run_turn", return_value=turn), \
                patch.object(chat_agent, "_slots_de_las_tools", return_value=([card], None)), \
                patch.object(chat_tools, "_base_url", return_value="https://sitio.example/"):
            return chat_agent.chat_full(PATIENT, "Quiero turno", "dni:synthetic", "web")

    def test_an_ellipsis_gets_the_catalogs_lead(self):
        for text in ("…", "...", "- Lunes 21, 09:00"):
            reply = self._reply(text)
            self.assertEqual(reply["texto"], "Estos son los horarios libres:", text)
            self.assertTrue(reply["turnos"])

    def test_a_real_sentence_is_left_alone(self):
        self.assertEqual(self._reply("Te dejo los primeros horarios.")["texto"], "Te dejo los primeros horarios.")

    def test_english_has_the_line(self):
        from app.core import i18n
        self.assertEqual(i18n.t_or("assistant.slots_lead", "", "en"), "These are the free times:")


class TestSourcesTheAnswerDoesNotName(unittest.TestCase):
    SOURCES = [{"titulo": "Telemedicina municipal", "url": "https://docs.example/tele"},
               {"titulo": "Servicios de salud de Pinamar", "url": "https://docs.example/servicios"}]
    ANSWER = ("Medicina general en CAPS Pinamar atiende:\n- Martes de 8 a 14 h\n"
              "Te recomiendo consultar por el cansancio y el dolor de cabeza.")

    def _city(self, key, default=None):
        return "Pinamar" if key == "city" else default

    def test_neither_title_is_listed(self):
        enlaces = [{"label": "Medicina general", "href": "/service/medicina-general-caps"},
                   {"label": "CAPS Pinamar", "href": "/c/caps"}]
        with patch.object(chat_agent.site_identity, "get", side_effect=self._city):
            kept = chat_agent._fuentes_nombradas(self.SOURCES, self.ANSWER, enlaces, "es", [])
        self.assertEqual(kept, [])

    def test_a_short_word_never_names_a_title(self):
        from app.patient_web import knowledge
        self.assertFalse(chat_agent._names_title("Telemedicina municipal", knowledge._stems("Te digo que sí")))
        self.assertTrue(chat_agent._names_title("Telemedicina municipal",
                                                knowledge._stems("La telemedicina municipal atiende hoy")))

    def test_a_paraphrase_and_another_language_are_still_sources(self):
        vacunas = [{"titulo": "Calendario Nacional de Vacunación", "url": "https://docs.example/vac"}]
        with patch.object(chat_agent.site_identity, "get", side_effect=self._city):
            self.assertEqual(len(chat_agent._fuentes_nombradas(
                vacunas, "Según el calendario de vacunación, la antigripal es anual.", [], "es", [])), 1)
            self.assertEqual(len(chat_agent._fuentes_nombradas(
                vacunas, "The flu shot is yearly.", [], "en", [])), 1)


class TestTheModelReadsWhatThePanelShows(unittest.TestCase):
    def _history(self, hours_ago, canal="web"):
        created = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        filas = [{"contenido": {"role": "user", "content": "Control y PAP"}, "canal": canal, "created": created},
                 {"contenido": {"role": "assistant", "content": "Ginecología atiende los martes."},
                  "canal": canal, "created": created + timedelta(minutes=1)}]
        with patch.object(chat_agent, "_conversation_pairs", return_value=[(canal, "k")]), \
                patch.object(chat_agent.chat_store, "chat_history_multi", return_value=filas), \
                patch.object(chat_agent, "_maybe_summarize_closed_session", return_value=None), \
                patch.object(chat_agent, "_session_gap_hours", return_value=24):
            return chat_agent._load_history(PATIENT, canal, "k")

    def test_after_the_pause_the_web_chat_reads_nothing(self):
        self.assertEqual(self._history(chat_agent.WIDGET_PAUSE_HOURS + 1), [])

    def test_inside_the_pause_it_reads_the_conversation(self):
        self.assertEqual(len(self._history(1)), 2)

    def test_whatsapp_keeps_its_own_session(self):
        self.assertEqual(len(self._history(chat_agent.WIDGET_PAUSE_HOURS + 1, canal="whatsapp")), 2)


class TestTheBookedServiceOpensItsPage(unittest.TestCase):
    def test_the_confirmation_links_the_service_not_the_specialty(self):
        result = {"ok": True, "solicitud_id": 5, "estado": "aprobada", "href": "/request/5",
                  **chat_tools._servicio_reservado({"nombre": "Medicina general"}, "medicina-general-caps")}
        enlaces = chat_tools.enlaces_para(
            "Confirmar", "Listo: tu turno de Medicina general en CAPS Pinamar quedó confirmado.",
            [("request_appointment", result)], lang="es")
        links = {e["label"]: e["href"] for e in enlaces}
        self.assertEqual(links.get("Medicina general"), "/service/medicina-general-caps", enlaces)

    def test_an_answer_that_does_not_name_it_gets_no_service_chip(self):
        result = {"ok": True, "solicitud_id": 5, "href": "/request/5",
                  **chat_tools._servicio_reservado({"nombre": "Medicina general"}, "medicina-general-caps")}
        enlaces = chat_tools.enlaces_para("Confirmar", "Listo, quedó pedido.", [("request_appointment", result)],
                                          lang="es")
        self.assertNotIn("/service/medicina-general-caps", {e["href"] for e in enlaces})


if __name__ == "__main__":
    unittest.main()
