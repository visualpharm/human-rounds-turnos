"""Usability round 30, the chat: the facts are written by the code, not by the model's prose.

J1/J11 (c6): Medicina general at CAPS Ostende attends Monday 16–17 and Thursday 16–19:40 on its page;
the chat said Monday only. Round 29 kept a model list item when its clocks matched a window of the
page's weekly text, and its test fed fixture lines in the shape the filter expected: the live model
wrote the hours in a shape the filter dropped. Now the code prints the page's weekly card under the
answer (`chat_facts.hours_block`, the lines `site_page_service.service_hours_lines` carries as `semana`)
and every model line of hours goes.
J2/J3/J10 (c1, c3): the patient's own turnos — a cancelled one first, a centre and an hour no card has,
«Ese es el único turno activo que tenés» after the only one was cancelled. The list is now the rows
`my_requests` read this turn (`chat_facts.own_turnos_block`), active first.
J5 (c2 step-18, c6 step-10): an answer ending at a colon over nothing. The check is the LAST step of
`chat_full`, over the final text and cards, on every channel (`chat_facts.final_check`).
J4 (c6): a Portuguese conversation answered in Spanish for two turns. J6 (c2): the variant
«Medicina general - Salud de la mujer» listed above «Medicina general». J7 (c1): «Sí, confirmar.»
repeated the question. J8 (c6): a raw «[options: …]» and Spanish cards under a Portuguese answer.
J9 (c6): «no tengo el teléfono» of a clinic whose page shows one.
Names are neutral; no Postgres.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import _env  # noqa: F401
from app.core import i18n, tz
from app.modules.chat import api_models, chat_agent, chat_facts, chat_tools
from app.patient_web import site_schedule

PATIENT = {"dni": "99000030"}
ORIGIN = "https://sitio.example"
NUTRITION = {"id": "nutricion-caps", "nombre": "Nutrición", "centro": "caps", "modo": "solicitud"}

# The c6 service's agenda as the pinamar catalogue has it (read-only): Monday 16 to 17 and Thursday
# 16 to 19:40 (getDay numbering). The round 29 CAPS Pinamar shape: four days, one closing at 11:40.
OSTENDE = [{"dias": [1], "desde": "16:00", "hasta": "17:00"},
           {"dias": [4], "desde": "16:00", "hasta": "19:40"}]
CAPS_PINAMAR = [{"dias": [1], "desde": "08:00", "hasta": "11:40"},
                {"dias": [2], "desde": "08:00", "hasta": "14:00"},
                {"dias": [4], "desde": "08:00", "hasta": "12:00"},
                {"dias": [5], "desde": "08:00", "hasta": "13:00"}]


def _today():
    return datetime.now(tz.tzinfo()).date()


def _day(ahead):
    return (_today() + timedelta(days=ahead)).isoformat()


def _week(franjas):
    """The lines of the page's weekly card for an agenda (`site_schedule.week_phrases` over the
    agenda's weekly text, what `service_hours_lines` hands the tools)."""
    return site_schedule.week_phrases(site_schedule.weekly_hours_text([{"franjas": franjas}], _today()))


def _service_row(nombre, centro, franjas):
    return {"servicio_id": "svc", "nombre": nombre, "centro": centro, "semana": _week(franjas),
            "horario": "texto de la página", "href": "/service/svc"}


def _with(patches, fn):
    for p in patches:
        p.__enter__()
    try:
        return fn()
    finally:
        for p in reversed(patches):
            p.__exit__(None, None, None)


def _scripted(texto, tools=(), idioma="es"):
    return [patch.object(chat_agent, "_run_turn", return_value={
                "texto": texto, "tools": list(tools), "fuentes": [], "idioma": idioma}),
            patch.object(chat_tools, "enlaces_para", return_value=[]),
            patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"),
            patch.object(chat_agent, "_save", Mock())]


# ---- J1/J11: the hours ----------------------------------------------------------------------------

class TestTheHoursAreThePagesWeek(unittest.TestCase):
    ROW = None

    def setUp(self):
        self.row = _service_row("Medicina general", "CAPS Ostende", OSTENDE)
        self.tools = [("search_services", {"resultados": [self.row], "pide_horario": True})]

    def test_the_week_has_both_days_with_the_shared_formatter(self):
        semana = self.row["semana"]
        self.assertEqual(len(semana), 2, semana)
        self.assertTrue(semana[0].startswith("Lunes"), semana)
        self.assertTrue(semana[1].startswith("Jueves"), semana)
        self.assertIn("19:40", semana[1])
        self.assertNotIn("19.40", " ".join(semana))

    def test_the_model_left_thursday_out_and_the_answer_has_it(self):
        # the c6 answer: Monday only, under a heading, then a question
        model = ("Medicina general en CAPS Ostende atiende:\n- Lunes de 16 a 17 h\n\n"
                 "¿Querés que te busque un turno?")
        text = chat_facts.hours_block(model, self.tools, "¿Qué días atiende el clínico en Ostende?")
        self.assertIn("Medicina general — CAPS Ostende", text)
        for line in self.row["semana"]:
            self.assertIn("- " + line, text)
        self.assertNotIn("de 16 a 17 h", text)
        self.assertNotIn("atiende:", text)
        self.assertTrue(text.endswith("¿Querés que te busque un turno?"), text)

    def test_hours_the_model_wrote_in_prose(self):
        # code review of round 30, 5: the block runs only when the hours were asked (`pide_horario`);
        # the question «¿Cuándo atiende?» is what sets the flag in the live tool
        tools = [("search_services", {"resultados": [self.row], "pide_horario": True})]
        model = "Atiende los lunes de 16 a 17 h y los martes de 9 a 12 h. Podés pedir turno en la página."
        text = chat_facts.hours_block(model, tools, "¿Cuándo atiende?")
        self.assertNotIn("martes de 9 a 12", text)
        self.assertIn("Podés pedir turno en la página.", text)
        self.assertIn("- " + self.row["semana"][1], text)

    def test_an_answer_without_hours_and_no_hours_asked_is_left_alone(self):
        tools = [("search_services", {"resultados": [self.row]})]
        self.assertEqual(chat_facts.hours_block("Te dejo el servicio.", tools, "Clínico"), "Te dejo el servicio.")

    def test_slot_cards_on_the_screen_are_not_hours(self):
        tools = [("search_services", {"resultados": [self.row]})]
        slots = [{"dia": _day(3), "hora": "16:00"}]
        model = "El primero es el lunes a las 16:00."
        self.assertEqual(chat_facts.hours_block(model, tools, "turno", slots), model)

    def test_the_round_29_caps_pinamar_shape_prints_every_day(self):
        row = _service_row("Medicina general", "CAPS Pinamar", CAPS_PINAMAR)
        tools = [("available_appointments", dict(row, pide_horario=True))]
        text = chat_facts.hours_block("Medicina general atiende:\n- Martes de 8 a 14 h", tools, "horarios")
        self.assertEqual(len(row["semana"]), 4, row["semana"])
        for line in row["semana"]:
            self.assertIn("- " + line, text)
        self.assertIn("11:40", text)

    def test_the_named_service_is_the_one_printed(self):
        other = _service_row("Pediatría", "CAPS Ostende", CAPS_PINAMAR)
        tools = [("search_services", {"resultados": [other, self.row], "pide_horario": True})]
        text = chat_facts.hours_block("Medicina general atiende así.", tools, "clínico")
        self.assertIn("Medicina general — CAPS Ostende", text)
        self.assertNotIn("Pediatría", text)

    def test_the_whole_turn_prints_it_after_the_clock_list_was_cut(self):
        # every model line carried a clock: the slot cut took them and their heading first; the hours
        # are still printed (what the model wrote is read before the cut)
        model = "Medicina general en CAPS Ostende atiende:\n- Lunes 16:00 a 17:00\n- Jueves 16:00 a 19:40"
        # asked for the hours (code review of round 30, 5)
        tools = [("search_services", {"resultados": [self.row], "pide_horario": True})]
        reply = _with(_scripted(model, tools),
                      lambda: chat_agent.chat_full(PATIENT, "¿Qué días atiende?", "dni:synthetic", "web"))
        for line in self.row["semana"]:
            self.assertIn("- " + line, reply["texto"])
        self.assertIn("Medicina general — CAPS Ostende", reply["texto"])

    def test_the_tool_carries_the_week_and_the_flag(self):
        s = {"id": "mg-ostende", "nombre": "Medicina general", "centro": "ostende", "modo": "turno",
             "horario": "Lunes de 16 a 17 h y jueves de 16 a 19.40 h"}
        with patch.object(chat_tools, "_lectura_de_agenda", return_value=(None, None)), \
                patch("app.patient_web.site_availability._offers_appointments", return_value=False), \
                patch.object(chat_tools, "_telefonos_del_centro", return_value={}):
            info = chat_tools._info_servicio(s, {"ostende": "CAPS Ostende"}, lang="es")
        self.assertEqual([ln.split(",")[0] for ln in info["semana"]][:2], ["Lunes", "Jueves"])
        self.assertIn("19:40", info["semana"][1])


# ---- J2/J3/J10: the patient's own turnos -----------------------------------------------------------

def _requests(rows):
    return [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
            patch.object(chat_tools.claim_gate, "hidden", return_value=False),
            patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
            patch("app.modules.turnos.booking_requests._service_name", return_value="Nutrición"),
            patch("app.patient_web.catalog.services", return_value=[NUTRITION]),
            patch.object(chat_tools, "_centros_nombre", return_value={"caps": "CAPS Pinamar"})]


def _rows():
    return [{"id": 29, "servicio_id": "nutricion-caps", "centro_slug": "caps", "estado": "cancelada",
             "cancelada_por": "paciente", "turno_dt": _day(4) + "T10:40"},
            {"id": 31, "servicio_id": "nutricion-caps", "centro_slug": "caps", "estado": "aprobada",
             "turno_dt": _day(6) + "T08:00", "medico_asignado": "Dra. Uno"},
            {"id": 30, "servicio_id": "nutricion-caps", "centro_slug": "caps", "estado": "cancelada",
             "cancelada_por": "paciente", "turno_dt": _day(5) + "T09:20"}]


class TestTheOwnTurnosAreTheRows(unittest.TestCase):
    def _mine(self, rows, args=None):
        return _with(_requests(rows), lambda: chat_tools._tool_mine(PATIENT, args or {}, None))

    def test_the_active_one_first_with_its_centre_and_professional(self):
        tools = [("my_requests", self._mine(_rows()))]
        text = chat_facts.own_turnos_block("Tenés estos turnos: Nutrición en el Hospital, 10:40.", tools, "es")
        lines = text.split("\n")
        self.assertEqual(lines[0], "Tus turnos activos")
        when = chat_tools._cuando_del_turno(_day(6) + "T08:00")
        self.assertEqual(lines[1], "- Nutrición · CAPS Pinamar · Dra. Uno · %s · Confirmado" % when)
        self.assertEqual(len(lines), 2, text)
        self.assertNotIn("Hospital", text)
        self.assertNotIn("10:40", text)

    def test_a_row_stored_without_its_centre_takes_its_services(self):
        rows = [dict(r, centro_slug="") for r in _rows()]
        out = self._mine(rows)["solicitudes"]
        self.assertEqual({r.get("centro") for r in out}, {"CAPS Pinamar"})

    def test_asked_for_the_cancelled_ones_they_follow(self):
        tools = [("my_requests", self._mine(_rows(), {"anteriores": True}))]
        text = chat_facts.own_turnos_block("", tools, "es")
        active, closed = text.split("\n\n")
        self.assertTrue(active.startswith("Tus turnos activos"))
        self.assertTrue(closed.startswith("Cancelados y pasados"))
        self.assertEqual(closed.count("\n- "), 2)
        # the most recent first, the patient's own cancellations included
        self.assertLess(closed.index(chat_tools._cuando_del_turno(_day(5) + "T09:20")),
                        closed.index(chat_tools._cuando_del_turno(_day(4) + "T10:40")))

    def test_none_active_is_the_catalog_sentence(self):
        rows = [r for r in _rows() if r["estado"] == "cancelada"]
        tools = [("my_requests", self._mine(rows))]
        self.assertEqual(chat_facts.own_turnos_block("Ese es el único turno activo que tenés.", tools, "es"),
                         "No tenés turnos activos.")
        self.assertEqual(chat_facts.own_turnos_block("", tools, "en"), "You have no active appointments.")

    def test_a_closing_question_without_facts_stays(self):
        tools = [("my_requests", self._mine(_rows()))]
        text = chat_facts.own_turnos_block("Tenés uno.\n\n¿Querés cancelarlo?", tools, "es")
        self.assertTrue(text.endswith("\n\n¿Querés cancelarlo?"), text)
        text = chat_facts.own_turnos_block("Tenés uno.\n\n¿Es el de Nutrición?", tools, "es")
        self.assertNotIn("¿Es el de", text)

    def test_a_turn_that_booked_keeps_its_receipt(self):
        tools = [("my_requests", self._mine(_rows())), ("cancel_request", {"ok": True})]
        self.assertEqual(chat_facts.own_turnos_block("Listo, cancelado.", tools, "es"), "Listo, cancelado.")

    def test_no_my_requests_call_leaves_the_answer(self):
        self.assertEqual(chat_facts.own_turnos_block("Hola.", [], "es"), "Hola.")

    def test_the_whole_turn_on_the_web_and_on_whatsapp(self):
        rows = [r for r in _rows() if r["estado"] == "cancelada"]
        tools = [("my_requests", self._mine(rows))]
        model = "Tenés este turno:\n- Nutrición, 08:00 — Confirmado\n\nEse es el único turno activo que tenés."
        reply = _with(_scripted(model, tools),
                      lambda: chat_agent.chat_full(PATIENT, "¿Me queda algún turno?", "dni:synthetic", "web"))
        self.assertEqual(reply["texto"], "No tenés turnos activos.")
        text = _with(_scripted(model, tools),
                     lambda: chat_agent.chat(PATIENT, "¿Me queda algún turno?", "wa:synthetic", "whatsapp"))
        self.assertNotIn("único turno activo", text)
        self.assertIn("No tenés turnos activos.", text)

    def test_each_turn_reads_the_rows_again(self):
        # J2: a cancellation made on the page between two turns is seen by the next one
        first, then = _rows(), [dict(r, estado="cancelada") for r in _rows()]
        calls = []

        def rows(_dni):
            calls.append(1)
            return first if len(calls) == 1 else then

        patches = _requests([])
        patches[0] = patch.object(chat_tools.chat_store, "list_by_dni", side_effect=rows)
        blocks = _with(patches, lambda: [chat_agent._appointments_now_block(PATIENT) for _turn in range(2)])
        self.assertIn("state: aprobada", blocks[0])
        self.assertNotIn("state: aprobada", blocks[1])
        self.assertIn("call my_requests", blocks[1])
        self.assertIn("Never list these rows yourself", blocks[1])


# ---- J5: nothing announced over nothing -------------------------------------------------------------

class TestTheLastStep(unittest.TestCase):
    def test_c6_step_10_a_colon_with_no_tool(self):
        # the model announced the first times and called no tool: no card follows
        text, link = chat_facts.final_check("Os primeiros horários livres são:", [], "pt")
        self.assertFalse(text.rstrip().endswith(":"), text)
        self.assertEqual(link["href"], "/")
        self.assertEqual(text, i18n.t_or("assistant.no_times_to_show_section", "", "pt",
                                         place=link["label"]))

    def test_a_sentence_before_the_announcement_stays_alone(self):
        text, link = chat_facts.final_check("Atiende los lunes. Los primeros turnos son:", [], "es")
        self.assertEqual((text, link), ("Atiende los lunes.", None))

    def test_cards_options_or_a_list_under_it_keep_it(self):
        self.assertEqual(chat_facts.final_check("Los primeros turnos son:", [], "es", True),
                         ("Los primeros turnos son:", None))
        listed = "Atiende:\n- Lunes"
        self.assertEqual(chat_facts.final_check(listed, [], "es"), (listed, None))

    def test_a_chip_without_a_search_keeps_it(self):
        self.assertEqual(chat_facts.final_check("Primero subí la orden médica:", [], "es", False, True),
                         ("Primero subí la orden médica:", None))

    def test_c2_step_18_the_service_asked_keeps_its_times(self):
        # the answer named «Medicina general» and its variant: the plain one lost its cards and the
        # colon announced nothing
        turnos = [{"dia": _day(2), "hora": "09:00", "nombre": "Medicina general - Salud de la mujer"},
                  {"dia": _day(3), "hora": "10:00", "nombre": "Medicina general"}]
        tools = [("search_services", {"resultados": [{"nombre": t["nombre"]} for t in turnos]})]
        answer = ("Para Medicina general los primeros turnos son estos. También hay Medicina general - "
                  "Salud de la mujer:")
        kept = chat_agent._turnos_del_servicio_nombrado(turnos, answer, tools)
        self.assertEqual({t["nombre"] for t in kept}, {t["nombre"] for t in turnos})

    def test_an_unparsed_marker_never_reaches_the_patient(self):
        self.assertEqual(chat_facts.strip_markers("Escolha um horário. [options A | B]"), "Escolha um horário.")
        self.assertEqual(chat_facts.strip_markers("Veja [a página](/service/x)."), "Veja [a página](/service/x).")

    def test_the_portuguese_marker_is_read(self):
        parsed = chat_agent._parse_markers("Qual prefere? [opções: Manhã | Tarde]")
        self.assertEqual(parsed["opciones"], ["Manhã", "Tarde"])
        self.assertNotIn("[", parsed["texto"])

    def test_whatsapp_runs_the_same_last_step(self):
        text = _with(_scripted("Os primeiros horários livres são: [opcoes x]", [], "pt"),
                     lambda: chat_agent.chat(PATIENT, "horários?", "wa:synthetic", "whatsapp"))
        self.assertNotIn("[", text)
        self.assertNotIn("são:", text)


# ---- J6: the service asked leads ---------------------------------------------------------------------

class TestTheServiceAskedLeads(unittest.TestCase):
    TURNOS = [{"dia": _day(1), "hora": "09:00", "nombre": "Medicina general - Salud de la mujer"},
              {"dia": _day(2), "hora": "10:00", "nombre": "Medicina general"}]

    def test_the_exact_name_goes_first(self):
        out = chat_agent._servicio_pedido_primero(self.TURNOS, "Quiero turno de medicina general")
        self.assertEqual([t["nombre"] for t in out], ["Medicina general", "Medicina general - Salud de la mujer"])

    def test_asked_for_the_variant_it_goes_first(self):
        out = chat_agent._servicio_pedido_primero(self.TURNOS, "medicina general salud de la mujer")
        self.assertEqual(out, self.TURNOS)
        out = chat_agent._servicio_pedido_primero(list(reversed(self.TURNOS)),
                                                  "Medicina general - Salud de la mujer")
        self.assertEqual(out[0]["nombre"], "Medicina general - Salud de la mujer")

    def test_naming_none_nothing_moves(self):
        self.assertEqual(chat_agent._servicio_pedido_primero(self.TURNOS, "un turno"), self.TURNOS)


# ---- J7: any clear yes books --------------------------------------------------------------------------

class TestAnyClearYesBooks(unittest.TestCase):
    # each yes in its conversation's language (code review of round 30, 6: only the yes-words of
    # the conversation's language count, so «Yes, please» books in English, not in Spanish)
    YES = (("Sí, confirmar.", "es"), ("Confirmar", "es"), ("dale", "es"), ("ok", "es"), ("Confirmo!", "es"),
           ("sí, dale, gracias", "es"), ("Yes, please", "en"), ("Sim, confirmo", "pt"), ("Oui, merci", "fr"),
           ("Sì, confermo", "it"), ("Ja, bitte", "de"),
           ("\u0414\u0430, \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0430\u044e", "ru"),
           ("\u0422\u0430\u043a, \u0434\u044f\u043a\u0443\u044e", "uk"), ("はい、お願いします", "ja"), ("好的，确认", "zh"))
    NO = ("Sí, pero mañana", "no", "Sí 👎", "ok no", "dale, a las 10", "¿confirmar?no", "", "ja ja",
          "Yes, please")

    def test_every_clear_yes(self):
        for reply, lang in self.YES:
            self.assertTrue(chat_tools._is_confirm_reply(reply, lang), (reply, lang))

    def test_anything_more_is_not(self):
        for reply in self.NO:
            self.assertFalse(chat_tools._is_confirm_reply(reply, "es"), reply)

    def test_si_confirmar_books_the_stored_proposal(self):
        proposal = {"patient_dni": PATIENT["dni"], "created": chat_tools.clock_time(),
                    "args": {"service_id": "svc", "slot": _day(3) + "T09:00"}, "lang": "es"}
        booked = Mock(return_value={"ok": True})
        with patch.object(chat_tools.chat_store, "chat_metadata_get", return_value=proposal), \
                patch.object(chat_tools.chat_store, "chat_take_booking_proposal", return_value=proposal), \
                patch.object(chat_tools, "_tool_request", booked):
            out = chat_tools.confirm_booking_reply(PATIENT, "Sí, confirmar.", "web", "dni:synthetic")
        self.assertEqual(out, {"ok": True})
        self.assertEqual(booked.call_count, 1)


# ---- J9: the phone the page shows ---------------------------------------------------------------------

class TestTheCentresPhone(unittest.TestCase):
    def test_the_tool_has_the_phone_the_page_prints(self):
        from app.core import format as fmt
        from app.patient_web import site_centers
        centre = {"slug": "lake", "name": "Clínica Lago", "phone": "02254 491234", "whatsapp": "5492254000000"}
        with patch.object(site_centers, "_centers_by_slug", return_value={"lake": centre}):
            out = chat_tools._telefonos_del_centro("lake")
        self.assertEqual(out, {"centro_telefono": site_centers._phone_text(centre["phone"]),
                               "centro_whatsapp": fmt.tel_text(centre["whatsapp"])})

    def test_a_centre_without_one_adds_nothing(self):
        from app.patient_web import site_centers
        with patch.object(site_centers, "_centers_by_slug", return_value={"lake": {"slug": "lake"}}):
            self.assertEqual(chat_tools._telefonos_del_centro("lake"), {})


# ---- J4: the language of the first messages ------------------------------------------------------------

class TestPortugueseFromTheFirstTurn(unittest.TestCase):
    C6 = ("Oi, preciso de um clínico geral. Tem na clínica Lakeview? Em que dias e horários atende?",
          "Quais são os primeiros horários livres?")

    def test_the_first_two_messages_of_c6_are_portuguese(self):
        with i18n.bound("es") if hasattr(i18n, "bound") else _NoBind():
            self.assertEqual(chat_agent._turn_language([], self.C6[0], ""), ("", "pt"))
            history = [{"role": "user", "content": self.C6[0]}, {"role": "assistant", "content": "x"}]
            self.assertEqual(chat_agent._turn_language(history, self.C6[1], ""), ("", "pt"))

    def test_a_first_greeting_too_short_to_tell_does_not_lock_it(self):
        history = [{"role": "user", "content": "Oi"}, {"role": "assistant", "content": "¡Hola!"}]
        self.assertEqual(chat_agent._turn_language(history, self.C6[1], "Oi")[1], "pt")

    def test_spanish_stays_spanish(self):
        self.assertEqual(chat_agent._turn_language([], "Hola, ¿qué días atiende el clínico?", "")[1], "es")


class _NoBind:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---- J8: the cards in the turn's language ----------------------------------------------------------------

class TestTheCardsSpeakTheTurnsLanguage(unittest.TestCase):
    def test_the_day_label_is_portuguese(self):
        day = _day(3)
        card = chat_agent._cards_in_language([{"dia": day, "hora": "09:00", "fecha_etiqueta": "x"}], "pt")[0]
        _lang, token = i18n.bind_lang("pt")
        try:
            expected = site_schedule._friendly_date(day)
        finally:
            i18n.unbind(token)
        self.assertEqual(card["fecha_etiqueta"], expected)

    def test_the_words_around_the_cards_travel_with_them(self):
        textos = chat_agent._card_texts("pt")
        self.assertEqual(set(textos), {"centro_horas", "y", "mas", "aria"})
        self.assertEqual(textos["mas"], i18n.t_or("chat.more_times", "Otros horarios", "pt"))
        out = api_models.ChatTurnOut(respuesta="ok", autenticado=True, turnos=[{"dia": _day(3)}], turnos_textos=textos)
        self.assertEqual(out.model_dump()["turnos_textos"], textos)

    def test_the_whole_turn_hands_them(self):
        card = {"dia": _day(3), "hora": "09:00", "href": "/service/x/book?slot=%sT09:00" % _day(3),
                "nombre": "Clínica médica", "centro": "Lakeview"}
        patches = _scripted("Estes são os primeiros horários.", [], "pt")
        patches.append(patch.object(chat_agent, "_slots_de_las_tools", return_value=([card], None)))
        reply = _with(patches, lambda: chat_agent.chat_full(PATIENT, "Quais horários?", "dni:synthetic", "web"))
        self.assertEqual(reply["turnos_textos"], chat_agent._card_texts("pt"))
        self.assertNotEqual(reply["turnos"][0].get("fecha_etiqueta"), None)


if __name__ == "__main__":
    unittest.main()
