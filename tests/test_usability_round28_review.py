"""Code review of usability round 28 (2026-12-02): what the review found in the round's own fixes.

1. The remedy «No tengo horarios libres…» was written under ANY answer that ended in a colon. It is for
   one case: a tool that lists times ran, had none, and nothing follows the colon on the screen.
2. A turn where one tool crashed and another answered was stored as an outage reply.
3. A list item was kept as «hours» when its clocks were any two hours of any service of the turn.
4. The block of the patient's appointments took the first rows of every state: a live appointment was
   left out behind old ones, no row said whose it was, and a cut list was called the only truth.
5. «Ver fuentes» dropped a source the answer paraphrased, and every source of a non-Spanish answer.
6. The panel's 4-hour pause looked only at the last row: one new message brought the old visit back.
8. One slots request read what is taken once for the grid and once more per person beside it.
9. Every tool call of a turn read the patient's own holds again; a center's name rebuilt the map of
   all centers on each call.
No Postgres needed.
"""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import _env  # noqa: F401
from app.core import pack_l10n, tz
from app.modules.chat import chat_agent, chat_facts, chat_tools
from app.modules.turnos import slot_holds
from app.patient_web import patient_site_router, site_availability, site_page_service

ORIGIN = "https://sitio.example"
PATIENT = {"dni": "99000001"}
SERVICE = {"id": "clinica-norte", "nombre": "Medicina general", "centro": "norte", "modo": "solicitud"}
ANNOUNCES = "El de las 08:40 ya no está disponible. El primer turno libre para Medicina general es:"
NO_TIMES = ("available_appointments", {"servicio_id": "clinica-norte", "nombre": "Medicina general",
                                       "href": "/service/clinica-norte", "turnos": []})


def _day(ahead=9):
    return (datetime.now(tz.tzinfo()).date() + timedelta(days=ahead)).isoformat()


# ten days of a booking window, more than the first days a patient's grid shows
_WINDOW = [_day(3 + n) for n in range(10)]


def _scripted(texto, tools=(), idioma="es"):
    """`chat_full` over a turn already run: the model's text and the tool results under it."""
    return [patch.object(chat_agent, "_run_turn", return_value={
                "texto": texto, "tools": list(tools), "fuentes": [], "idioma": idioma}),
            patch.object(chat_tools, "enlaces_para", return_value=[]),
            patch.object(chat_tools, "_base_url", return_value=ORIGIN + "/"),
            patch.object(chat_agent, "_save", Mock())]


def _with(patches, fn):
    for p in patches:
        p.__enter__()
    try:
        return fn()
    finally:
        for p in reversed(patches):
            p.__exit__(None, None, None)


class TestTheRemedyIsForOneCase(unittest.TestCase):
    """Finding 1."""

    # Round 30 (J5) moved this check to the last step of every answer, `chat_facts.final_check`, and
    # dropped the round-28 gate «only after a slot tool»: c6 announced the first times with no tool at
    # all and the colon reached the patient.

    def test_a_colon_over_a_link_chip_without_a_slot_tool_is_a_whole_answer(self):
        text = "Primero tenés que subir la orden médica:"
        self.assertEqual(chat_facts.final_check(text, [], "es", False, True), (text, None))
        other = [("my_requests", {"solicitudes": []})]
        self.assertEqual(chat_facts.final_check(text, other, "es", False, True), (text, None))
        # with no chip under it, it is a sentence (no times were announced)
        self.assertEqual(chat_facts.final_check(text, [], "es"), ("Primero tenés que subir la orden médica.", None))

    def test_something_under_the_colon_leaves_the_answer_alone(self):
        self.assertEqual(chat_facts.final_check(ANNOUNCES, [NO_TIMES], "es", True), (ANNOUNCES, None))

    def test_a_slot_tool_with_no_times_gets_the_remedy_and_its_link(self):
        text, link = chat_facts.final_check(ANNOUNCES, [NO_TIMES], "es")
        self.assertEqual(link, {"label": "Medicina general", "href": "/service/clinica-norte"})
        self.assertTrue(text.startswith("El de las 08:40 ya no está disponible."), text)
        self.assertIn("No tengo horarios libres para mostrarte acá.", text)
        self.assertNotIn("El primer turno libre", text)

    def test_a_slot_tool_that_refused_sends_to_the_services(self):
        # round 30: the times were asked and none can be shown — the patient gets where they are
        refused = [("available_appointments", {"error": "ese servicio no da turnos"})]
        text, link = chat_facts.final_check(ANNOUNCES, refused, "es")
        self.assertTrue(text.startswith("El de las 08:40 ya no está disponible.\n\n"), text)
        self.assertNotIn("El primer turno libre", text)
        self.assertEqual(link["href"], "/")
        alone, link = chat_facts.final_check("Los turnos libres son:", refused, "es")
        self.assertFalse(alone.endswith(":"), alone)
        self.assertEqual(link["href"], "/")

    def test_times_the_screen_did_not_take_add_no_fact(self):
        day = _day(3)
        with_times = [("available_appointments", {
            "servicio_id": "clinica-norte", "nombre": "Medicina general", "href": "/service/clinica-norte",
            "turnos": [{"dia": day, "hora": "09:00", "href": "/service/clinica-norte/book?slot=%sT09:00" % day}]})]
        text, link = chat_facts.final_check(ANNOUNCES, with_times, "es")
        self.assertIsNone(link)
        self.assertNotIn("No tengo horarios libres", text)
        self.assertFalse(text.rstrip().endswith(":"), text)

    def test_a_link_chip_is_not_the_time_that_was_announced(self):
        # the chip of the service the sentence names follows nearly every answer: with a slot tool
        # that had no times the colon still announces nothing (J3 of the round stays fixed)
        text, link = chat_facts.final_check(ANNOUNCES, [NO_TIMES], "es", False, True)
        self.assertIn("No tengo horarios libres para mostrarte acá.", text)
        self.assertEqual(link["href"], "/service/clinica-norte")
        # the tool refused: a chip does not hold the colon up either (round 30)
        refused = [("available_appointments", {"error": "ese servicio no da turnos"})]
        text, link = chat_facts.final_check(ANNOUNCES, refused, "es", False, True)
        self.assertFalse(text.rstrip().endswith(":"), text)
        self.assertEqual(link["href"], "/")

    def test_the_page_is_one_chip_when_the_answer_already_links_it(self):
        chip = {"label": "Medicina general", "href": "/service/clinica-norte"}
        patches = _scripted(ANNOUNCES, [NO_TIMES])
        patches[1] = patch.object(chat_tools, "enlaces_para", return_value=[chip])
        reply = _with(patches, lambda: chat_agent.chat_full(PATIENT, "¿Hay turnos?", "dni:synthetic", "web"))
        self.assertEqual(reply["enlaces"], [chip])
        self.assertIn("No tengo horarios libres para mostrarte acá.", reply["texto"])

    def test_a_model_answer_with_no_tool_loses_its_hanging_announcement(self):
        # round 30 (J5, c6 step 10): no tool, nothing under the colon — the sentence before it stays
        reply = _with(_scripted(ANNOUNCES), lambda: chat_agent.chat_full(PATIENT, "Hola", "dni:synthetic", "web"))
        self.assertEqual(reply["texto"], "El de las 08:40 ya no está disponible.")
        self.assertEqual(reply["enlaces"], [])

    def test_the_widget_gets_the_link_as_a_chip(self):
        reply = _with(_scripted(ANNOUNCES, [NO_TIMES]),
                      lambda: chat_agent.chat_full(PATIENT, "¿Hay turnos?", "dni:synthetic", "web"))
        self.assertEqual(reply["enlaces"], [{"label": "Medicina general", "href": "/service/clinica-norte"}])
        self.assertNotIn(ORIGIN, reply["texto"])

    def test_whatsapp_reads_the_address_in_the_text(self):
        text = _with(_scripted(ANNOUNCES, [NO_TIMES]),
                     lambda: chat_agent.chat(PATIENT, "¿Hay turnos?", "wa:synthetic", "whatsapp"))
        self.assertIn("Los que hay están en la página de Medicina general.", text)
        self.assertIn(ORIGIN + "/service/clinica-norte", text)

    def test_whatsapp_gets_no_address_when_no_remedy_was_written(self):
        text = _with(_scripted("Atiende de lunes a viernes."),
                     lambda: chat_agent.chat(PATIENT, "¿Cuándo atiende?", "wa:synthetic", "whatsapp"))
        self.assertNotIn(ORIGIN, text)


class TestOutageIsTheAnswerOverNothingElse(unittest.TestCase):
    """Finding 2."""
    CRASH = ("my_requests", {"error": "error interno ejecutando la herramienta", chat_agent.TOOL_FAILED: True})

    def test_a_crash_alone_is_an_outage(self):
        self.assertTrue(chat_agent._answer_over_failure_only([self.CRASH]))

    def test_a_crash_beside_a_refusal_is_an_outage(self):
        self.assertTrue(chat_agent._answer_over_failure_only(
            [self.CRASH, ("available_appointments", {"error": "ese servicio no da turnos"})]))

    def test_a_crash_beside_a_tool_that_answered_is_a_real_answer(self):
        self.assertFalse(chat_agent._answer_over_failure_only([self.CRASH, NO_TIMES]))

    def test_no_crash_is_never_an_outage(self):
        self.assertFalse(chat_agent._answer_over_failure_only([]))
        self.assertFalse(chat_agent._answer_over_failure_only(
            [("available_appointments", {"error": "ese servicio no da turnos"})]))


# Finding 3 (hours kept by window): round 30 prints the page's week itself, tests/test_usability_round30_chat.py.


class TestTheBlockLeadsWithWhatIsAhead(unittest.TestCase):
    """Finding 4."""

    def _rows(self):
        old = [{"id": n, "servicio_id": "clinica-norte", "estado": "cancelada", "cancelada_por": "paciente",
                "turno_dt": _day(-40 + n) + "T08:40", "paciente_nombre": "Ana Uno"} for n in range(30)]
        ahead = [{"id": 71, "servicio_id": "clinica-norte", "estado": "aprobada",
                  "turno_dt": _day(5) + "T09:00", "paciente_nombre": "Beto Dos"},
                 {"id": 72, "servicio_id": "clinica-norte", "estado": "pendiente", "paciente_nombre": "Ana Uno"}]
        gone = [{"id": 73, "servicio_id": "clinica-norte", "estado": "aprobada",
                 "turno_dt": _day(-2) + "T09:00", "paciente_nombre": "Ana Uno"}]
        return old + ahead + gone

    def _block(self, rows):
        patches = [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
                   patch.object(chat_tools.claim_gate, "hidden", return_value=False),
                   patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
                   patch("app.modules.turnos.booking_requests._service_name", return_value="Medicina general"),
                   patch("app.patient_web.catalog.services", return_value=[SERVICE])]
        return _with(patches, lambda: chat_agent._appointments_now_block(PATIENT))

    def test_pending_and_approved_ahead_go_first_whatever_their_place(self):
        shown, left_out = chat_agent._appointments_now_rows(self._rows())
        self.assertEqual([r["id"] for r in shown[:2]], [71, 72])
        self.assertEqual(len(shown), chat_agent.MAX_APPOINTMENTS_NOW)
        self.assertEqual(left_out, 33 - chat_agent.MAX_APPOINTMENTS_NOW)
        # then the closed ones, the most recent first: the approved one of two days ago leads them
        self.assertEqual(shown[2]["id"], 73)
        self.assertEqual([r["id"] for r in shown[3:5]], [29, 28])

    def test_every_open_request_is_listed_up_to_the_cap(self):
        rows = [{"id": n, "servicio_id": "clinica-norte", "estado": "pendiente"} for n in range(25)]
        shown, left_out = chat_agent._appointments_now_rows(rows)
        self.assertEqual((len(shown), left_out), (chat_agent.MAX_APPOINTMENTS_NOW, 5))

    def test_each_row_names_its_patient(self):
        block = self._block(self._rows())
        # the day as the pages print it, never the stored ISO string (round 29, J11)
        when = chat_tools._cuando_del_turno(_day(5) + "T09:00")
        self.assertTrue(when)
        self.assertIn("request #71: Medicina general; " + when + "; state: aprobada", block)
        line = next(ln for ln in block.split("\n") if ln.startswith("- request #71:"))
        self.assertTrue(line.endswith("; patient: Beto Dos"), line)

    def test_a_cut_list_says_so_and_is_not_the_only_truth(self):
        block = self._block(self._rows())
        self.assertIn("(there are 13 more, older or closed, not listed here", block)
        self.assertIn("the list is not complete", block)
        self.assertNotIn("only truth", block)

    def test_a_whole_list_is_the_only_truth(self):
        block = self._block(self._rows()[-3:])
        self.assertIn("This list is the only truth about the patient's appointments.", block)
        self.assertNotIn("not listed here", block)


class TestSourcesTheAnswerUsed(unittest.TestCase):
    """Finding 5 — and J10 of the round stays fixed."""
    SOURCES = [
        {"titulo": "Certificado Único de Discapacidad", "url": "https://docs.example/cud", "organismo": "X"},
        {"titulo": "Calendario Nacional de Vacunación", "url": "https://docs.example/vacunas", "organismo": "Y"},
    ]

    def _titles(self, text, links=(), lang="es", tools=()):
        return [f["titulo"] for f in chat_agent._fuentes_nombradas(self.SOURCES, text, list(links), lang, tools)]

    def test_a_paraphrase_of_the_title_is_still_the_source(self):
        self.assertEqual(self._titles("Según el calendario de vacunación, la antigripal es anual."),
                         ["Calendario Nacional de Vacunación"])
        self.assertEqual(self._titles("El certificado de discapacidad se tramita en la junta."),
                         ["Certificado Único de Discapacidad"])

    def test_a_link_under_the_answer_named_as_the_source(self):
        link = {"label": "Certificado Único de Discapacidad", "href": "/programs/cud"}
        self.assertEqual(self._titles("Te dejo el trámite abajo.", [link]), ["Certificado Único de Discapacidad"])

    def test_a_source_the_answer_never_used_is_not_listed(self):
        # J10: the answer is about vaccines; the disability certificate was only near the question
        self.assertEqual(self._titles("Según el calendario de vacunación, la antigripal es anual."),
                         ["Calendario Nacional de Vacunación"])
        self.assertEqual(self._titles("La guardia atiende las 24 horas."), [])
        self.assertEqual(self._titles("Un certificado médico lo firma tu médico."), [])

    def test_an_answer_in_another_language_keeps_the_nearest_source(self):
        self.assertEqual(self._titles("The flu shot is given once a year.", lang="en"),
                         ["Certificado Único de Discapacidad"])

    def test_in_another_language_a_tool_that_answered_is_what_it_stands_on(self):
        self.assertEqual(self._titles("The first free time is on Monday.", lang="en", tools=[NO_TIMES]), [])

    def test_an_empty_answer_lists_nothing(self):
        self.assertEqual(self._titles("", lang="en"), [])


class TestThePanelCutsAtTheLastPause(unittest.TestCase):
    """Finding 6."""

    def _thread(self, minutes_ago):
        now = datetime.now(timezone.utc)
        rows = [{"canal": "web", "created": now - timedelta(minutes=m),
                 "contenido": {"role": role, "content": text}} for m, role, text in minutes_ago]
        with patch.object(chat_agent, "_conversation_pairs", return_value=[("web", "dni:99000001")]), \
             patch.object(chat_agent.chat_store, "chat_history_multi", return_value=rows):
            return [m["texto"] for m in chat_agent.thread_for_widget(PATIENT, "web", "dni:99000001")]

    def test_one_message_after_the_pause_does_not_bring_the_old_visit_back(self):
        pause = chat_agent.WIDGET_PAUSE_HOURS * 60
        self.assertEqual(self._thread([(pause + 62, "user", "Quiero un turno"),
                                       (pause + 60, "assistant", "Listo, confirmado."),
                                       (5, "user", "Hola de nuevo")]), ["Hola de nuevo"])

    def test_the_cut_is_the_last_pause_of_several(self):
        pause = chat_agent.WIDGET_PAUSE_HOURS * 60
        self.assertEqual(self._thread([(3 * pause, "user", "Primera visita"),
                                       (pause + 90, "user", "Segunda visita"),
                                       (20, "user", "Tercera"), (19, "assistant", "Decime.")]),
                         ["Tercera", "Decime."])

    def test_a_visit_without_a_pause_is_whole(self):
        self.assertEqual(self._thread([(90, "user", "Quiero un turno"), (89, "assistant", "¿De qué?"),
                                       (2, "user", "Clínica")]), ["Quiero un turno", "¿De qué?", "Clínica"])


class TestOneReadingOfWhatIsTaken(unittest.TestCase):
    """Finding 8."""
    PEOPLE = [{"id": "ana-uno", "nombre": "Ana Uno"}, {"id": "beto-dos", "nombre": "Beto Dos"}]
    DAYS = _WINDOW
    OWN = {"ana-uno": _WINDOW[:2], "beto-dos": _WINDOW}

    def test_inside_the_block_every_grid_shares_one_read(self):
        with patch.object(slot_holds, "taken", return_value={"x"}) as taken:
            with site_availability.one_taken_read():
                for _person in range(8):
                    self.assertEqual(site_availability._taken_for("tok-a"), {"x"})
                with site_availability.one_taken_read():   # a nested block is the same reading
                    site_availability._taken_for("tok-a")
            self.assertEqual(taken.call_count, 1)
            self.assertIsNone(site_availability._TAKEN_ONCE.get())

    def test_another_token_is_another_read(self):
        with patch.object(slot_holds, "taken", return_value=set()) as taken:
            with site_availability.one_taken_read():
                site_availability._taken_for("tok-a")
                site_availability._taken_for("tok-b")
                site_availability._taken_for(None)
                site_availability._taken_for(("tok-b", "tok-a"))
                site_availability._taken_for(["tok-a", "tok-b"])
            self.assertEqual(taken.call_count, 4)

    def test_outside_the_block_each_call_reads(self):
        with patch.object(slot_holds, "taken", return_value=set()) as taken:
            site_availability._taken_for("tok-a")
            site_availability._taken_for("tok-a")
            self.assertEqual(taken.call_count, 2)

    def test_a_database_that_is_not_there_reads_as_nothing_taken(self):
        with patch.object(slot_holds, "taken", side_effect=RuntimeError("down")):
            with site_availability.one_taken_read():
                self.assertEqual(site_availability._taken_for("tok-a"), set())

    def test_the_slots_answer_is_built_inside_the_block(self):
        seen = {}

        def answer(*_args):
            seen["open"] = site_availability._TAKEN_ONCE.get() is not None
            return {}

        with patch.object(patient_site_router, "_service_slots_answer", side_effect=answer):
            patient_site_router._service_slots_sync("clinica", "tok-a", None, None)
        self.assertIs(seen["open"], True)
        self.assertIsNone(site_availability._TAKEN_ONCE.get())

    def _own_grid(self, _sv, ref, exclude_token=None):
        days = site_availability._desk_or_six(self.OWN.get(ref) or [])
        turnos = [{"dia": d, "hora": "08:00"} for d in days]
        return {"medicos": [{"medico": ref, "medico_id": ref, "turnos": turnos}]} if turnos else {}

    def test_the_day_the_others_reach_is_a_day_the_screen_offers(self):
        # «Podés elegir hasta…» beside the marked person names the others' last day: it is one of
        # the days the answer carries for that person, the days their calendar is drawn over
        grid = {"medicos": [{"medico": "Ana Uno", "medico_id": "ana-uno", "turnos": []}]}
        with patch.object(site_page_service, "service_doctors", return_value=(self.PEOPLE, self.PEOPLE)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=self._own_grid) as grids:
            out = patient_site_router._with_professionals({"id": "clinica"}, grid, preferred="ana-uno")
        people = {p["id"]: p for p in out["profesionales"]}
        self.assertEqual(out["otros_hasta"], self.DAYS[-1])
        self.assertIn(out["otros_hasta"], people["beto-dos"]["dias"])
        self.assertNotIn(out["otros_hasta"], people["ana-uno"]["dias"])
        # one grid per person, not one for the days and one for the times
        self.assertEqual(grids.call_count, len(self.PEOPLE))


class TestOwnHoldsAreReadOncePerTurn(unittest.TestCase):
    """Finding 9, the chat."""

    def _turn(self):
        return [patch.object(slot_holds, "own_tokens", return_value=("acct-synthetic",)),
                patch.object(slot_holds, "taken", return_value={"busy"})]

    def test_a_turn_that_looks_at_no_grid_reads_nothing(self):
        with self._turn()[0], patch.object(slot_holds, "taken", return_value=set()) as taken:
            with chat_tools.lo_propio_libre(PATIENT):
                with chat_tools.lo_propio_libre(PATIENT):   # a tool call of the turn
                    pass
            self.assertEqual(taken.call_count, 0)
        self.assertIsNone(site_availability._OWN.get())

    def test_the_tools_of_one_turn_share_the_reading(self):
        with self._turn()[0], patch.object(slot_holds, "taken", return_value={"busy"}) as taken:
            with chat_tools.lo_propio_libre(PATIENT):
                for name in ("available_appointments", "search_services", "available_appointments"):
                    with chat_tools.lo_propio_libre(PATIENT):
                        chat_tools.lo_propio_releer(name)
                        self.assertEqual(site_availability._busy_default(), {"busy"})
                        chat_tools.lo_propio_releer(name)
            self.assertEqual(taken.call_count, 1)
            self.assertEqual(taken.call_args.args, (("acct-synthetic",),))

    def test_a_tool_that_writes_reads_the_grid_as_it_is_and_leaves_none_behind(self):
        with self._turn()[0], patch.object(slot_holds, "taken", return_value={"busy"}) as taken:
            with chat_tools.lo_propio_libre(PATIENT):
                site_availability._busy_default()                    # available_appointments
                chat_tools.lo_propio_releer("request_appointment")   # before the booking
                site_availability._busy_default()
                chat_tools.lo_propio_releer("request_appointment")   # after it
                site_availability._busy_default()                    # the next tool of the turn
                site_availability._busy_default()
            self.assertEqual(taken.call_count, 3)

    def test_the_turn_runs_inside_the_block_and_closes_it(self):
        seen = {}

        def tools(*_args):
            seen["own"] = site_availability._OWN.get()
            return {"texto": "", "tools": [], "fuentes": [], "idioma": "es"}

        with self._turn()[0], patch.object(chat_agent, "_run_turn_tools", side_effect=tools):
            chat_agent._run_turn(PATIENT, "Hola", "dni:synthetic", "web")
        self.assertEqual(seen["own"], {"tokens": ("acct-synthetic",), "busy": None})
        self.assertIsNone(site_availability._OWN.get())

    def test_a_crashing_tool_still_drops_the_reading_of_a_writing_tool(self):
        call = {"function": {"name": "request_appointment", "arguments": "{}"}}
        with self._turn()[0], patch.object(slot_holds, "taken", return_value={"busy"}) as taken, \
                patch.object(chat_agent, "_log"), \
                patch.object(chat_tools, "TOOL_FNS", dict(
                    chat_tools.TOOL_FNS, request_appointment=Mock(side_effect=RuntimeError("down")))):
            with chat_tools.lo_propio_libre(PATIENT):
                site_availability._busy_default()
                _name, result = chat_agent._run_tool_call(
                    PATIENT, "web", "dni:synthetic", call, ("request_appointment",), "es")
                site_availability._busy_default()
            self.assertIs(result.get(chat_agent.TOOL_FAILED), True)
            self.assertEqual(taken.call_count, 2)


class TestCenterNamesAreBuiltOnce(unittest.TestCase):
    """Finding 9, the centers' names."""
    ROWS = [{"slug": "norte", "name": "Centro Norte"}, {"slug": "sur", "name": "Centro Sur"}]

    def setUp(self):
        pack_l10n._center_memo.clear()
        self.addCleanup(pack_l10n._center_memo.clear)

    def _reading(self, rows, state):
        localize = Mock(side_effect=lambda _kind, given, _lang: [dict(r, name=r["name"] + " (en)") for r in given])
        return localize, [patch.object(pack_l10n, "_center_rows", side_effect=lambda: rows["now"]),
                          patch.object(pack_l10n, "localize", localize),
                          patch.object(pack_l10n, "localize_state", side_effect=lambda _k, _l=None: state["now"])]

    def test_forty_rows_build_the_map_once(self):
        rows, state = {"now": self.ROWS}, {"now": ("live", ("entry-1",))}
        localize, patches = self._reading(rows, state)

        def read():
            return [pack_l10n.center_name(slug, "en") for _row in range(20) for slug in ("norte", "sur")]

        names = _with(patches, read)
        self.assertEqual(set(names), {"Centro Norte (en)", "Centro Sur (en)"})
        self.assertEqual(localize.call_count, 1)

    def test_a_renamed_center_or_a_new_translation_rebuilds_it(self):
        rows, state = {"now": self.ROWS}, {"now": ("live", ("entry-1",))}
        localize, patches = self._reading(rows, state)

        def read():
            first = pack_l10n.center_name("norte", "en")
            rows["now"] = [{"slug": "norte", "name": "Centro del Norte"}, self.ROWS[1]]
            renamed = pack_l10n.center_name("norte", "en")
            state["now"] = ("live", ("entry-2",))     # localize()'s memo was rebuilt
            pack_l10n.center_name("norte", "en")
            state["now"] = ("expired", state["now"][1])
            pack_l10n.center_name("norte", "en")
            return first, renamed

        self.assertEqual(_with(patches, read), ("Centro Norte (en)", "Centro del Norte (en)"))
        self.assertEqual(localize.call_count, 4)

    def test_each_language_has_its_own_map(self):
        rows, state = {"now": self.ROWS}, {"now": ("canonical", None)}
        localize, patches = self._reading(rows, state)
        _with(patches, lambda: [pack_l10n.center_name("sur", lang) for lang in ("es", "en", "es", "en")])
        self.assertEqual(localize.call_count, 2)

    def test_a_slug_no_center_has_reads_empty(self):
        rows, state = {"now": self.ROWS}, {"now": ("canonical", None)}
        _localize, patches = self._reading(rows, state)
        self.assertEqual(_with(patches, lambda: (pack_l10n.center_name("otro", "es"), pack_l10n.center_name("", "es"))),
                         ("", ""))


if __name__ == "__main__":
    unittest.main()
