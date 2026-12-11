"""Code review of usability round 30: where the code-written facts fired when they should not,
dropped content, or were not kept.

1. Own turnos without `my_requests`: the model answered «qué turnos tengo?» from its prompt, the
   slot cut took its lines, the answer had no appointments. The code reads the rows itself.
2. `strip_markers` took every bracket («[70-110]», «[1] Hospital») and squeezed the spaces.
3. `final_check` said «No tengo horarios libres» after a walk-in service or a failed lookup.
4. What the patient saw was not what was stored: the reload and the next turn read the raw model text.
5. `hours_block` replaced «Listo, te pedí el turno para el martes a las 10:30» with weekly hours.
6. `_is_confirm_reply` took the yes-words of all ten languages and a «listo?».
7. `own_turnos_block` replaced the whole answer, the hours block and the cards' lead included.
8. A surname or «ok thanks» after a greeting set the conversation's language.
9. (widget, tests/usability-round30-review-widget.test.mjs) the server sends the other names.
10. `_without_model_hours` split at «Dra.», dropped an address beside the hours, and put the block
    before the lead-in.
Names are neutral; no Postgres.
"""
import inspect
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import _env  # noqa: F401
from app.core import i18n, tz
from app.modules.chat import api_models, chat_agent, chat_facts, chat_language, chat_tools
from app.patient_web import site_schedule

PATIENT = {"dni": "99000031"}
ORIGIN = "https://sitio.example"
NUTRITION = {"id": "nutricion-caps", "nombre": "Nutrición", "centro": "caps", "modo": "solicitud"}
OSTENDE = [{"dias": [1], "desde": "16:00", "hasta": "17:00"},
           {"dias": [4], "desde": "16:00", "hasta": "19:40"}]


def _today():
    return datetime.now(tz.tzinfo()).date()


def _day(ahead):
    return (_today() + timedelta(days=ahead)).isoformat()


def _week(franjas):
    return site_schedule.week_phrases(site_schedule.weekly_hours_text([{"franjas": franjas}], _today()))


def _service_row(nombre="Medicina general", centro="CAPS Ostende"):
    return {"servicio_id": "svc", "nombre": nombre, "centro": centro, "semana": _week(OSTENDE),
            "horario": "texto de la página", "href": "/service/svc"}


def _with(patches, fn):
    for p in patches:
        p.__enter__()
    try:
        return fn()
    finally:
        for p in reversed(patches):
            p.__exit__(None, None, None)


def _scripted(texto, tools=(), idioma="es", save=True):
    patches = [patch.object(chat_agent, "_run_turn", return_value={
                   "texto": texto, "tools": list(tools), "fuentes": [], "idioma": idioma}),
               patch.object(chat_tools, "enlaces_para", return_value=[]),
               patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/")]
    if save:
        patches.append(patch.object(chat_agent, "_save", Mock()))
    return patches


def _requests(rows):
    return [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
            patch.object(chat_tools.claim_gate, "hidden", return_value=False),
            patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
            patch("app.modules.turnos.booking_requests._service_name", return_value="Nutrición"),
            patch("app.patient_web.catalog.services", return_value=[NUTRITION]),
            patch.object(chat_tools, "_centros_nombre", return_value={"caps": "CAPS Pinamar"})]


def _rows():
    return [{"id": 31, "servicio_id": "nutricion-caps", "centro_slug": "caps", "estado": "aprobada",
             "turno_dt": _day(6) + "T08:00", "medico_asignado": "Dra. Uno"},
            {"id": 30, "servicio_id": "nutricion-caps", "centro_slug": "caps", "estado": "cancelada",
             "cancelada_por": "paciente", "turno_dt": _day(5) + "T09:20"}]


def _mine(rows, args=None):
    return _with(_requests(rows), lambda: chat_tools._tool_mine(PATIENT, args or {}, None))


# ---- 1: the patient's own turnos when the model did not ask for them ----------------------------------

class TestOwnTurnosWithoutTheTool(unittest.TestCase):
    def _turn(self, model, usuario=PATIENT, rows=None):
        patches = _scripted(model, []) + _requests(_rows() if rows is None else rows)
        return _with(patches, lambda: chat_agent.chat_full(usuario, "¿Qué turnos tengo?", "dni:synthetic", "web"))

    def test_the_lines_the_cut_took_come_back_from_the_rows(self):
        day = int(_day(6)[8:10])
        model = "Tenés este turno:\n- Nutrición, el %d a las 08:00" % day
        reply = self._turn(model)
        self.assertIn("Tus turnos activos", reply["texto"])
        self.assertIn(chat_tools._cuando_del_turno(_day(6) + "T08:00", "es"), reply["texto"])
        self.assertIn("CAPS Pinamar", reply["texto"])

    def test_a_restated_cancelled_one_is_the_rows_too(self):
        # round 31, J1/J3 changed this test: the row the sentence restated is
        # written by the code with its TRUE state, under its own heading, and
        # the full list is no longer reprinted on a turn that did not ask for it
        model = "Tu turno de Nutrición es a las 09:20."
        reply = self._turn(model)
        self.assertNotIn("Tu turno de Nutrición es", reply["texto"])
        self.assertNotIn("Tus turnos activos", reply["texto"])
        lineas = reply["texto"].split("\n")
        self.assertEqual(lineas[0], "Cancelados y pasados")
        self.assertIn("09:20", lineas[1])
        self.assertIn("Cancelada por vos", lineas[1])

    def test_a_clock_that_is_no_turno_of_theirs_is_left(self):
        reply = self._turn("La guardia atiende desde las 20:00 todos los días.")
        self.assertNotIn("Tus turnos", reply["texto"])

    def test_without_an_account_nothing_is_read(self):
        reads = Mock(return_value=_rows())
        patches = _scripted("Tu turno de Nutrición es a las 08:00.", []) + _requests(_rows())
        patches[len(patches) - 6] = patch.object(chat_tools.chat_store, "list_by_dni", reads)
        _with(patches, lambda: chat_agent.chat_full(None, "¿Qué turnos tengo?", "k", "web"))
        reads.assert_not_called()


# ---- 2: only the known markers go -------------------------------------------------------------------------

class TestOnlyTheKnownMarkersGo(unittest.TestCase):
    def test_other_brackets_and_the_spacing_stay(self):
        for text in ("Glucosa 126 mg/dL [70-110]", "[1] Hospital, [2] CAPS Ostende",
                     "Pasos:\n- Uno\n    - sub uno\n    - sub dos", "Precio  [ver tabla]"):
            self.assertEqual(chat_facts.strip_markers(text), text)

    def test_the_markers_of_the_grammar_go(self):
        self.assertEqual(chat_facts.strip_markers("Entrá con tu cuenta. [login]"), "Entrá con tu cuenta.")
        self.assertEqual(chat_facts.strip_markers("Hallo. [titel: Termin]"), "Hallo.")
        self.assertEqual(chat_facts.strip_markers("Escolha. [opcoes x]"), "Escolha.")
        self.assertEqual(chat_facts.strip_markers("Elegí. [options: A | B]"), "Elegí.")
        self.assertEqual(chat_facts.strip_markers("Ok. [\u0432\u0430\u0440\u0438\u0430\u043d\u0442\u044b: A]"),
                         "Ok.")

    def test_the_labels_come_from_the_parser(self):
        self.assertTrue(hasattr(chat_agent, "MARKER_LABELS"))
        for label in ("opciones", "login", "titulo"):
            self.assertRegex(label, chat_agent.MARKER_LABELS)


# ---- 3: «no free times» only after a lookup of a bookable service that succeeded -----------------------

WALKIN = ("available_appointments", {"servicio_id": "vac", "nombre": "Vacunación", "href": "/service/vac",
                                     "se_pide_por_aca": False, "nota": "se atiende por orden de llegada"})


class TestTheRemedyNeedsALookupThatWorked(unittest.TestCase):
    def test_a_walk_in_service_never_gets_it(self):
        text, link = chat_facts.final_check(
            "Vacunación se atiende por orden de llegada. Los horarios libres son:", [WALKIN], "es")
        self.assertEqual((text, link), ("Vacunación se atiende por orden de llegada.", None))
        alone, link = chat_facts.final_check("Los horarios libres son:", [WALKIN], "es")
        self.assertIsNone(link)
        self.assertNotIn("No tengo horarios libres", alone)
        self.assertFalse(alone.endswith(":"), alone)

    def test_a_walk_in_refusal_of_the_booking_tool_never_gets_it(self):
        refused = ("request_appointment", {"error": "este servicio no reserva turnos: se atiende por orden de llegada",
                                           "por_orden_de_llegada": True, "horario": "lunes de 8 a 12"})
        text, link = chat_facts.final_check("Se atiende por orden de llegada. Los turnos son:", [refused], "es")
        self.assertEqual((text, link), ("Se atiende por orden de llegada.", None))

    def test_the_booking_tool_marks_its_walk_in_refusal(self):
        s = {"id": "vac", "nombre": "Vacunación", "centro": "caps", "modo": "walkin"}
        with patch("app.patient_web.site_catalog._service_by_id", return_value=s), \
                patch("app.patient_web.catalog.center_animals", return_value=False), \
                patch("app.patient_web.site_availability._offers_appointments", return_value=False), \
                patch.object(chat_tools, "_con_turno_de_admision", return_value=False), \
                patch.object(chat_tools, "_cierre_de", return_value=None), \
                patch.object(chat_tools, "_horario_publicado", return_value=("lunes de 8 a 12", None)), \
                patch.object(chat_tools, "_aviso_de", return_value=None):
            out = chat_tools._tool_request(PATIENT, {"service_id": "vac", "slot": _day(3) + "T09:00"}, None)
        self.assertTrue(out.get("por_orden_de_llegada"), out)

    def test_a_failed_lookup_gets_the_failure_wording(self):
        failed = ("available_appointments", {"error": "error interno ejecutando la herramienta",
                                             chat_agent.TOOL_FAILED: True})
        text, link = chat_facts.final_check("Los primeros turnos libres son:", [failed], "es")
        self.assertNotIn("No tengo horarios libres", text)
        services = chat_tools._etiqueta_seccion("chat.link_home", "Servicios y turnos", "es")
        centers = chat_tools._etiqueta_seccion("home.centers.heading", "Centros de salud", "es")
        self.assertIn(i18n.t_or("assistant.unavailable", "", "es", services=services, centers=centers), text)
        self.assertEqual(link["href"], "/")

    def test_a_lookup_that_worked_and_had_none_still_gets_it(self):
        none = ("available_appointments", {"servicio_id": "mg", "nombre": "Medicina general",
                                           "href": "/service/mg", "se_pide_por_aca": True, "turnos": []})
        text, link = chat_facts.final_check("Los primeros turnos libres son:", [none], "es")
        self.assertIn("No tengo horarios libres", text)
        self.assertEqual(link["href"], "/service/mg")


# ---- 4: what the patient saw is what is kept --------------------------------------------------------------

class _Store:
    """The conversation rows in memory, as `chat_history_multi` reads them."""

    def __init__(self):
        self.rows = []

    def save(self, canal, clave, mensaje):
        self.rows.append({"canal": canal, "clave": clave, "contenido": dict(mensaje),
                          "created": datetime.now(tz.tzinfo()) + timedelta(microseconds=len(self.rows))})

    def history(self, pares, _limit=200):
        from app.core import db_chat
        roles = set(db_chat._CONVERSATION_ROLES) | set(getattr(db_chat, "_SHOWN_ROLES", ()))
        return [dict(r) for r in self.rows
                if (r["canal"], r["clave"]) in pares and r["contenido"].get("role") in roles]

    def patches(self, canal, clave):
        return [patch.object(chat_agent.chat_store, "chat_save_message", side_effect=self.save),
                patch.object(chat_agent.chat_store, "chat_history_multi", side_effect=self.history),
                patch.object(chat_agent, "_conversation_pairs", return_value=[(canal, clave)]),
                patch.object(chat_agent, "_autocompactar", side_effect=lambda u, a: (None, a))]


class TestWhatThePatientSawIsKept(unittest.TestCase):
    def _turn(self, canal, clave, model, tools, extra=(), fn="chat_full"):
        store = _Store()
        raw = model

        def run_turn(usuario, texto, k, c):
            chat_agent._save(c, k, {"role": "user", "content": texto})
            chat_agent._save(c, k, {"role": "assistant", "content": raw})
            return {"texto": raw, "tools": list(tools), "fuentes": [], "idioma": "es"}

        patches = _scripted(model, tools, save=False) + store.patches(canal, clave) + list(extra)
        patches[0] = patch.object(chat_agent, "_run_turn", side_effect=run_turn)
        call = getattr(chat_agent, fn)
        out = _with(patches, lambda: call(PATIENT, "¿Qué turnos tengo?", clave, canal))
        thread = _with(store.patches(canal, clave), lambda: chat_agent.thread_for_widget(PATIENT, canal, clave))
        history = _with(store.patches(canal, clave), lambda: chat_agent._load_history(PATIENT, canal, clave))
        return out, thread, history

    def test_the_web_reload_shows_the_same_text(self):
        tools = [("my_requests", _mine(_rows()))]
        out, thread, history = self._turn("web", "dni:synthetic", "Acá están tus turnos.", tools)
        self.assertIn("Tus turnos activos", out["texto"])
        self.assertEqual(thread[-1], {"rol": "assistant", "texto": out["texto"], "canal": "web"})
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertTrue(history[-1]["content"].startswith(out["texto"]), history[-1])

    def test_whatsapp_keeps_the_numbered_text_it_sent(self):
        tools = [("my_requests", _mine(_rows()))]
        out, thread, history = self._turn("whatsapp", "wa:synthetic", "Acá están tus turnos.", tools, fn="chat")
        self.assertIn("Tus turnos activos", out)
        self.assertEqual(thread[-1]["texto"], out.strip())
        self.assertEqual(history[-1]["content"], out)

    def test_the_next_turn_reads_the_slots_in_the_order_shown(self):
        day = _day(3)
        cards = [{"dia": day, "hora": "11:00", "etiqueta": "jueves 11:00", "nombre": "Medicina general",
                  "centro": "CAPS Ostende", "href": "/service/svc/book?slot=%sT11:00" % day},
                 {"dia": day, "hora": "09:00", "etiqueta": "jueves 09:00", "nombre": "Medicina general",
                  "centro": "CAPS Norte", "href": "/service/svc2/book?slot=%sT09:00" % day}]
        slots = patch.object(chat_agent, "_slots_de_las_tools", return_value=(cards, None))
        out, _thread, history = self._turn("web", "dni:synthetic", "Estos son los primeros:", [], [slots])
        shown = chat_agent._opciones_de_turnos(out["turnos"])
        self.assertEqual(len(shown), 2)
        content = history[-1]["content"]
        self.assertIn("1. " + shown[0], content)
        self.assertIn("2. " + shown[1], content)
        self.assertLess(content.index(shown[0]), content.index(shown[1]))


# ---- 5: the hours block only when the hours were asked -----------------------------------------------------

class TestTheHoursOnlyWhenAsked(unittest.TestCase):
    def test_a_booking_turn_keeps_its_sentence(self):
        model = "Listo, te pedí el turno para el martes a las 10:30 en Cardiología."
        tools = [("search_services", {"resultados": [_service_row("Cardiología")], "pide_horario": True}),
                 ("request_appointment", {"ok": True, "solicitud_id": 9})]
        self.assertEqual(chat_facts.hours_block(model, tools, "pedime el del martes"), model)

    def test_hours_not_asked_leave_the_text(self):
        model = "Atiende los lunes de 16 a 17 h."
        tools = [("search_services", {"resultados": [_service_row()]})]
        self.assertEqual(chat_facts.hours_block(model, tools, "¿Hay turno?"), model)
        self.assertEqual(chat_facts.hours_block("El martes a las 10:30 hay uno.", tools, "turno"),
                         "El martes a las 10:30 hay uno.")


# ---- 6: a yes in the conversation's language, nothing else -------------------------------------------------

class TestAYesInTheConversationsLanguage(unittest.TestCase):
    YES = (("sí sí", "es"), ("Sí, confirmar.", "es"), ("dale", "es"), ("confirmo", "es"), ("ok", "es"),
           ("okay", "de"), ("ja ja", "de"), ("Yes, please", "en"), ("Confirmar", "ru"), ("confirm", "ja"),
           ("Sim, confirmo", "pt"), ("\u0414\u0430, \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0430\u044e", "ru"))
    NO = (("ja ja", "es"), ("listo?", "es"), ("¿dale?", "es"), ("ok gracias, lo pienso", "es"),
          ("Yes, please", "es"), ("oui", "es"), ("sí, después", "es"), ("no sé", "es"), ("todavía no", "es"),
          ("si", "en"), ("da", "es"), ("ok?", "en"))

    def test_the_yes_words_of_the_language(self):
        for reply, lang in self.YES:
            self.assertTrue(chat_tools._is_confirm_reply(reply, lang), (reply, lang))

    def test_a_question_a_hedge_or_another_language_is_not(self):
        for reply, lang in self.NO:
            self.assertFalse(chat_tools._is_confirm_reply(reply, lang), (reply, lang))


# ---- 7: the two blocks compose ----------------------------------------------------------------------------

class TestTheBlocksCompose(unittest.TestCase):
    def test_own_turnos_and_the_hours_both_stay(self):
        row = _service_row("Kinesiología", "CAPS Ostende")
        tools = [("my_requests", _mine(_rows())),
                 ("search_services", {"resultados": [row], "pide_horario": True})]
        model = "Tenés un turno de Nutrición. Kinesiología atiende los lunes de 16 a 17 h.\n\n¿Querés algo más?"
        reply = _with(_scripted(model, tools),
                      lambda: chat_agent.chat_full(PATIENT, "tengo turno? y qué horario tiene kinesiología?",
                                                   "dni:synthetic", "web"))
        self.assertIn("Tus turnos activos", reply["texto"])
        self.assertIn("Kinesiología — CAPS Ostende", reply["texto"])
        for line in row["semana"]:
            self.assertIn("- " + line, reply["texto"])
        self.assertTrue(reply["texto"].endswith("¿Querés algo más?"), reply["texto"])

    def test_the_lead_of_the_cards_stays(self):
        day = _day(3)
        card = {"dia": day, "hora": "09:00", "nombre": "Medicina general", "centro": "CAPS Ostende",
                "href": "/service/svc/book?slot=%sT09:00" % day}
        tools = [("my_requests", _mine(_rows()))]
        patches = _scripted("Estos son los primeros de Medicina general:", tools)
        patches.append(patch.object(chat_agent, "_slots_de_las_tools", return_value=([card], None)))
        reply = _with(patches, lambda: chat_agent.chat_full(PATIENT, "mis turnos y uno de clínica",
                                                            "dni:synthetic", "web"))
        self.assertIn("Tus turnos activos", reply["texto"])
        self.assertTrue(reply["texto"].rstrip().endswith("Estos son los primeros de Medicina general:"),
                        reply["texto"])


# ---- 8: the language anchor --------------------------------------------------------------------------------

class TestTheLanguageAnchor(unittest.TestCase):
    def _bound(self, lang, fn):
        _lang, token = i18n.bind_lang(lang)
        try:
            return fn()
        finally:
            i18n.unbind(token)

    def test_the_floor(self):
        for text in ("Oi, preciso de um clínico geral. Tem na clínica Lakeview? Em que dias e horários atende?",
                     "Quais são os primeiros horários livres?", "Hola, ¿qué días atiende el clínico?",
                     "I need an ophthalmologist.",
                     "\u041c\u043d\u0435 \u043d\u0443\u0436\u0435\u043d \u043e\u0444\u0442\u0430\u043b\u044c\u043c\u043e\u043b\u043e\u0433."):
            self.assertTrue(chat_language.is_sentence(text), text)
        for text in ("Di Stefano", "ok thanks", "Oi", "Hola", "Buenas", "ok", "Ana Pérez"):
            self.assertFalse(chat_language.is_sentence(text), text)

    def test_a_surname_after_a_greeting_keeps_the_page(self):
        history = [{"role": "user", "content": "Buenas"}, {"role": "assistant", "content": "¡Hola!"}]
        out = self._bound("es", lambda: chat_agent._turn_language(history, "Di Stefano", "Buenas"))
        self.assertEqual(out, ("", "es"))

    def test_ok_thanks_keeps_the_page(self):
        history = [{"role": "user", "content": "ok"}, {"role": "assistant", "content": "x"}]
        self.assertEqual(self._bound("es", lambda: chat_agent._turn_language(history, "ok thanks", "ok")),
                         ("", "es"))

    def test_an_established_language_is_not_flipped(self):
        history = [{"role": "user", "content": "I need an ophthalmologist."}]
        self.assertEqual(chat_agent._turn_language(history, "Hola, necesito un turno para mañana", "")[1], "en")

    def test_a_given_anchor_is_not_computed_again(self):
        detect = Mock(return_value="pt")
        with patch.object(chat_language, "detect", detect):
            out = chat_agent._turn_language([], "Oi, preciso de um turno", "", ancla=("x", "pt", "Português"))
        self.assertEqual(out, ("", "pt"))
        detect.assert_not_called()

    def test_computed_once_per_turn(self):
        src = inspect.getsource(chat_agent._run_turn_tools)
        self.assertEqual(src.count("_language_anchor("), 1)
        self.assertIn("ancla=", inspect.getsource(chat_agent._turn_messages))


# ---- 9: the other names the widget needs --------------------------------------------------------------------

class TestTheOtherNamesTravel(unittest.TestCase):
    def test_the_reply_carries_the_longer_names(self):
        day = _day(3)
        card = {"dia": day, "hora": "09:00", "nombre": "Medicina general", "centro": "CAPS Ostende",
                "href": "/service/svc/book?slot=%sT09:00" % day}
        services = [{"id": "mg", "nombre": "Medicina general"},
                    {"id": "mgm", "nombre": "Medicina general - Salud de la mujer"},
                    {"id": "ped", "nombre": "Pediatría"}]
        patches = _scripted("Medicina general - Salud de la mujer no tiene turnos; te muestro otros", [])
        patches += [patch.object(chat_agent, "_slots_de_las_tools", return_value=([card], None)),
                    patch("app.patient_web.catalog.services", return_value=services)]
        reply = _with(patches, lambda: chat_agent.chat_full(PATIENT, "turno de clínica", "dni:synthetic", "web"))
        self.assertEqual(reply.get("turnos_otros_nombres"), ["Medicina general - Salud de la mujer"])
        out = api_models.ChatTurnOut(respuesta="ok", autenticado=True, turnos=[card],
                                     turnos_otros_nombres=reply["turnos_otros_nombres"])
        self.assertEqual(out.model_dump()["turnos_otros_nombres"], ["Medicina general - Salud de la mujer"])


# ---- 10: the model's hours go, the other facts of the sentence stay ------------------------------------------

class TestTheOtherFactsOfTheSentenceStay(unittest.TestCase):
    TOOLS = [("search_services", {"resultados": [_service_row()], "pide_horario": True})]

    def test_no_split_at_an_abbreviation(self):
        model = "Claro. La Dra. Uno atiende en Av. Bunge 123, los lunes de 16 a 17 h.\n\n¿Querés turno?"
        text = chat_facts.hours_block(model, self.TOOLS, "horarios")
        self.assertIn("La Dra. Uno atiende en Av. Bunge 123.", text)
        self.assertNotIn("de 16 a 17 h", text)
        self.assertLess(text.index("Av. Bunge 123"), text.index("Medicina general — CAPS Ostende"))
        self.assertTrue(text.endswith("¿Querés turno?"), text)

    def test_the_phone_beside_the_hours_stays(self):
        model = "Atiende los lunes de 16 a 17 h, tel. 02254 491234."
        text = chat_facts.hours_block(model, self.TOOLS, "horarios")
        self.assertIn("02254 491234", text)

    def test_a_sentence_that_cannot_be_cut_stays_whole(self):
        model = "Los lunes de 16 a 17 h atiende la Dra. Uno, en Av. Bunge 123."
        text = chat_facts.hours_block(model, self.TOOLS, "horarios")
        self.assertIn("Dra. Uno", text)
        self.assertIn("Av. Bunge 123", text)

    def test_the_block_goes_after_the_lead_in(self):
        model = "Claro, te ayudo. Medicina general atiende los lunes de 16 a 17 h.\n\n¿Querés turno?"
        text = chat_facts.hours_block(model, self.TOOLS, "horarios")
        self.assertTrue(text.startswith("Claro, te ayudo.\n\nMedicina general — CAPS Ostende"), text)

    def test_a_range_after_hs_is_one_sentence(self):
        model = "Atiende de 8 a 12 hs. y de 14 a 18 hs. Traé el DNI."
        text = chat_facts.hours_block(model, self.TOOLS, "horarios")
        self.assertNotIn("14 a 18", text)
        self.assertIn("Traé el DNI.", text)


if __name__ == "__main__":
    unittest.main()
