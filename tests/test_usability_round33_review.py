"""Code review of usability round 33: one test per finding.

The conversations run on the round 31-33 harness (`chat_agent.chat_full`
with a scripted model, a real test database); the calendar, the sentence
splitter and the weekday name are read directly.
"""
import datetime as _dt
import time
import unittest
from datetime import timedelta
from unittest import mock
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round33_chat as r33  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking, db_slots, i18n, tz  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_tools  # noqa: E402
from app.patient_web import patient_site_router, site_availability, site_base, site_catalog  # noqa: E402
from app.patient_web import site_schedule, site_slot_lines  # noqa: E402

_db = r31._db


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _agenda_day(fecha):
    """The agenda's weekday number (Sunday = 0) of a date."""
    return (fecha.weekday() + 1) % 7


class _Review(r33._Round33):
    clave = "r33-review"

    def _nombre_dia(self, dias, lang="es"):
        dia = (self.hoy + timedelta(days=dias)).date()
        _, tok = i18n.bind_lang(lang)
        try:
            # the one weekday formatter (Monday = 0)
            return site_schedule._day_name(dia.weekday())
        finally:
            i18n.unbind(tok)

    def _fecha(self, dias):
        return (self.hoy + timedelta(days=dias)).date()

    def _espera(self):
        return ((chat_agent._proposal_waiting("web", self.clave) or {}).get("args") or {})

    def _cartas(self, out):
        return {(str(t.get("dia"))[:10], t.get("hora")) for t in out.get("turnos") or []}

    # one service, two afternoon slots tomorrow (14:00, 16:40) and one the day
    # after (17:00): every time the chat names is a card it showed
    def _tarde(self):
        manana, pasado = self._fecha(1), self._fecha(2)
        self._servicios({"id": "tarde-r33", "nombre": "Nutrición", "centro": "hospital",
                         "modo": "solicitud",
                         "agenda": {"cada_min": 20, "franjas": [
                             {"dias": [_agenda_day(manana)], "desde": "14:00", "hasta": "14:20"},
                             {"dias": [_agenda_day(manana)], "desde": "16:40", "hasta": "17:00"},
                             {"dias": [_agenda_day(pasado)], "desde": "17:00", "hasta": "17:20"}]}})
        out = self._say_turn(
            "¿Hay turnos de nutrición?",
            _call("available_appointments", service_id="tarde-r33"),
            _say("Estos son los horarios de nutrición."))
        self.assertIn((manana.isoformat(), "16:40"), self._cartas(out), out.get("turnos"))
        return manana

    def _proponer_tarde(self, **extra):
        manana = self._fecha(1)
        out = self._say_turn(
            "Quiero el de las 14:00",
            _call("request_appointment", service_id="tarde-r33", date=manana.isoformat(),
                  time="14:00", **extra))
        self.assertTrue(out.get("human_confirmation"), out)

    def _horas_de(self, dni, servicio):
        horas = []
        for r in db_booking.list_by_dni(dni):
            # the account's view holds its dependents' rows too: the row's own person
            if r.get("dni") != dni or r.get("servicio_id") != servicio or r.get("estado") == "cancelada":
                continue
            valor = r.get("turno_dt") or r.get("requested_at")
            if isinstance(valor, str):
                valor = _dt.datetime.fromisoformat(valor)
            horas.append(valor.astimezone(tz.tzinfo()).strftime("%H:%M") if valor else "")
        return sorted(horas)


# ---- 1: a clock that is no slot never retires the proposal ---------------------------

class F1OnlyASlotCompetes(_Review):
    def test_the_hours_of_the_centre_keep_the_proposal_the_question_restates(self):
        self._proponer("10:20", dias=2)
        nombre = self._nombre_dia(2)
        self._say_turn("¿Tengo que llevar algo?",
                       _say(f"Atienden de 08:00 a 14:00. ¿Confirmo tu turno del {nombre} a las 10:20?"))
        self.assertEqual(self._espera().get("time"), "10:20")
        out = self._say_turn("sí")  # the code books, no model call
        self.assertEqual(self._horas_reservadas(), ["10:20"], out["texto"])

    def test_an_amount_with_a_dot_is_no_clock(self):
        self._proponer("10:20", dias=2)
        nombre = self._nombre_dia(2)
        self._say_turn("¿Cuánto sale?",
                       _say(f"La consulta cuesta 15.00 pesos. ¿Confirmo el turno del {nombre} a las 10:20?"))
        self.assertEqual(self._espera().get("time"), "10:20")

    def test_a_dotted_date_is_no_clock(self):
        self._proponer("10:20", dias=2)
        nombre = self._nombre_dia(2)
        self._say_turn("¿Hay que llevar la orden?",
                       _say(f"La orden vale desde el 7.12. ¿Confirmo el turno del {nombre} a las 10:20?"))
        self.assertEqual(self._espera().get("time"), "10:20")


# ---- 2: only a free slot is proposed ------------------------------------------------

class F2OnlyAFreeSlotIsProposed(_Review):
    def test_a_time_that_is_no_slot_never_becomes_the_proposal(self):
        self._proponer("10:20", dias=2)
        nombre = self._nombre_dia(2)
        out = self._say_turn("¿hay más tarde?",
                             _say(f"Más tarde hay 19:30. ¿Te reservo el {nombre} a las 19:30?"))
        self.assertNotEqual(self._espera().get("time"), "19:30", out["texto"])
        # the original waits, and the answer ends asking it again
        self.assertEqual(self._espera().get("time"), "10:20", out["texto"])
        self.assertTrue(out.get("human_confirmation"), out)

    def test_propose_refuses_a_time_that_is_not_free(self):
        dia = self._fecha(2).isoformat()
        args = {"service_id": "cardiologia-hospital", "date": dia, "time": "19:30"}
        self.assertIsNone(chat_agent._propose(self.usuario, "web", self.clave, args, "es"))
        self.assertIsNone(chat_agent._proposal_waiting("web", self.clave))
        libre = dict(args, time="10:20")
        self.assertTrue(chat_agent._propose(self.usuario, "web", self.clave, libre, "es"))


# ---- 3: a proposal moved to another time keeps who it is for --------------------------

class F3TheMovedProposalKeepsThePatient(_Review):
    def test_a_childs_proposal_moved_to_a_shown_time_books_the_child(self):
        hijo = r31.CHILD
        db_slots.save_dependent(r31.PATIENT["dni"], hijo["dni"], hijo["nombre"], hijo["apellido"],
                                hijo["nacimiento"], hijo["sexo"], "hijo")
        self._tarde()
        self._proponer_tarde(patient_dni=hijo["dni"])
        self.assertEqual(self._espera().get("patient_dni"), hijo["dni"])
        out = self._say_turn("¿hay más tarde?",
                             _say("Más tarde hay 16:40. ¿Te reservo el de las 16:40?"))
        espera = self._espera()
        self.assertEqual(espera.get("time"), "16:40", out["texto"])
        self.assertEqual(espera.get("patient_dni"), hijo["dni"], espera)
        out = self._say_turn("sí")  # the code books, no model call
        self.assertEqual(self._horas_de(hijo["dni"], "tarde-r33"), ["16:40"], out["texto"])
        self.assertEqual(self._horas_de(r31.PATIENT["dni"], "tarde-r33"), [], out["texto"])

    def test_one_function_moves_a_proposal(self):
        base = {"service_id": "s", "date": "2031-03-04", "time": "10:00", "patient_dni": "51444555",
                "orden_token": "tok", "preference": "mañana"}
        movida = chat_agent._moved_args(base, {"dia": "2031-03-05", "hora": "16:40", "servicio_id": "s"})
        self.assertEqual(movida, dict(base, date="2031-03-05", time="16:40"))
        otro = chat_agent._moved_args(base, {"dia": "2031-03-05", "hora": "16:40", "servicio_id": "t"})
        self.assertEqual(otro["service_id"], "t")
        self.assertEqual(otro["patient_dni"], "51444555")
        self.assertNotIn("orden_token", otro)  # an order is read for one service


# ---- 4: a disjunction, a time, a service or a need is no yes ------------------------

_NOT_THE_SAME_ACT = (
    ("es", "Sí o más temprano"), ("es", "Sí y necesito turno para pediatría"),
    ("es", "dale o mejor otro día"), ("es", "Dale y también pediatría"),
    ("en", "Yes or next week"), ("en", "Yes and I need pediatrics too"),
    ("en", "ok or something later"), ("en", "yes and pediatrics"),
    ("de", "Ja oder nächste Woche"), ("de", "Ja und ich brauche Pädiatrie"),
    ("de", "Ja oder früher"), ("de", "Ja und lieber später"),
)


class F4AnotherRequestIsNoYes(_Review):
    def _propuesta(self, lang):
        return {"args": {"service_id": "cardiologia-hospital", "date": self._fecha(2).isoformat(),
                         "time": "10:20"}, "lang": lang}

    def test_the_new_sentences_do_not_book(self):
        for lang, texto in _NOT_THE_SAME_ACT:
            with self.subTest(texto=texto):
                self.assertFalse(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)

    def test_the_round_33_yeses_still_book(self):
        reserva = [(lang, si) for lang, _pedido, si in r33._SAME_YES] + [
            ("en", "yes and book it"), ("es", "sí, dale y reservalo"), ("de", "ja und buchen Sie es")]
        for lang, texto in reserva:
            with self.subTest(texto=texto):
                self.assertTrue(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)


# ---- 5: another weekday is this turn only while the proposal lives ------------------

class F5AnotherDayIsThisTurnOnly(_Review):
    def test_an_expired_proposal_goes_the_normal_way(self):
        self._proponer("10:20", dias=1)
        nombre = self._nombre_dia(3)
        tarde = time.time() + 700
        with patch.object(chat_tools, "clock_time", return_value=tarde):
            self._say_turn(f"¿y el {nombre}?", _say("Decime qué servicio buscás."))

    def test_a_negated_day_is_skipped_for_the_day_asked(self):
        self._proponer("10:20", dias=1)
        no, si = self._nombre_dia(2), self._nombre_dia(3)
        out = self._say_turn(f"El {no} no puedo, ¿hay algo el {si}?")
        dias = {d for d, _h in self._cartas(out)}
        self.assertEqual(dias, {self._fecha(3).isoformat()}, out["texto"])

    def test_another_service_goes_the_normal_way(self):
        self._proponer("10:20", dias=1)
        nombre = self._nombre_dia(3)
        self._say_turn(f"¿tienen turnos de pediatría el {nombre}?",
                       _say("Pediatría atiende en el CAPS Norte."))

    def test_an_hours_question_goes_the_normal_way(self):
        self._proponer("10:20", dias=1)
        nombre = self._nombre_dia(3)
        self._say_turn(f"¿El {nombre} hasta qué hora atienden?",
                       _say("Atienden hasta las 19:00."))

    def test_a_phone_question_goes_the_normal_way(self):
        self._proponer("10:20", dias=1)
        nombre = self._nombre_dia(3)
        self._say_turn(f"¿Hay un teléfono para llamar el {nombre}?",
                       _say("Podés llamar al hospital."))


# ---- 8: «otros» excludes the last answer only -----------------------------------------

class F8OtherTimesAreTheLastAnswers(_Review):
    def _tres(self, anticipacion=None, hasta="10:30"):
        manana = self._fecha(1)
        agenda = {"dias": [_agenda_day(manana)], "desde": "09:00", "hasta": hasta, "cada_min": 30}
        if anticipacion:
            agenda["dias_anticipacion"] = anticipacion
        self._servicios({"id": "tres-r33", "nombre": "Nutrición", "centro": "hospital",
                         "modo": "solicitud", "agenda": agenda})
        return self._say_turn("¿Hay turnos de nutrición?",
                              _call("available_appointments", service_id="tres-r33"),
                              _say("Estos son los horarios de nutrición."))

    def test_after_the_window_the_shown_ones_count_again(self):
        vistos = self._cartas(self._tres())
        self.assertTrue(vistos)
        with patch.object(chat_tools, "clock_time", return_value=time.time() + 700):
            out = self._say_turn("¿Hay otros horarios?",
                                 _call("available_appointments", service_id="tres-r33", otros=True),
                                 _say("Hay estos otros horarios."))
        self.assertTrue(self._cartas(out) & vistos, out["texto"])

    def test_the_total_is_unfiltered(self):
        self._tres()
        s = site_catalog._service_by_id("tres-r33")
        out = chat_tools.TOOL_FNS["available_appointments"](
            dict(self.usuario), {"service_id": "tres-r33", "otros": True},
            chat_tools.ToolInvocation(channel="web", conversation_key=self.clave, language="es"))
        self.assertEqual(out.get("total_turnos_disponibles"), len(chat_tools._slots_de(s)), out)

    def test_nothing_else_shows_the_same_ones_again(self):
        # two slots in a two-day window: the first answer shows both
        vistos = self._cartas(self._tres(anticipacion=2, hasta="10:00"))
        self.assertEqual(len(vistos), 2, vistos)
        self.assertTrue(vistos)
        out = self._say_turn("¿Hay otros horarios?",
                             _call("available_appointments", service_id="tres-r33", otros=True),
                             _say("Hay estos otros horarios."))
        self.assertEqual(self._cartas(out), vistos, out["texto"])
        primera = i18n.t_or("assistant.no_other_times_same", "", "es")
        self.assertTrue(primera)
        self.assertTrue(out["texto"].startswith(primera), out["texto"])


# ---- 6 and 9: the calendar's greyed days -------------------------------------------

_LUNES = _dt.datetime(2026, 7, 6, 7, 0)
_DOCTOR = {"id": "doc-x", "nombre": "Profesional Prueba", "centro": "caps-x", "servicios": ["svc-x"],
           "agenda": {"franjas": [{"dias": [2], "desde": "08:00", "hasta": "09:00", "servicio": "svc-x"}],
                      "excepciones": [{"tipo": "cerrado", "desde_fecha": "2026-07-13",
                                       "hasta_fecha": "2026-07-17"}]}}


class _Bound(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for name, value in (("_today_art", _LUNES.date()), ("_now_art", _LUNES)):
            patcher = mock.patch.object(site_base, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)


class F6TheDoctorsDaysOff(_Bound):
    def test_a_day_the_doctor_is_off_is_not_full(self):
        s = r33_calendar_service()
        block = {"medico": "Profesional Prueba", "medico_id": "doc-x",
                 "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}
        with mock.patch.object(site_availability, "_doctor_for_ref", return_value=_DOCTOR):
            dias = {d["dia"]: d for d in site_slot_lines._calendar_days(s, block, now=_LUNES)}
        self.assertEqual(dias["2026-07-07"]["estado"], "lleno")
        # round 35, F6: a day off now says why — «no hay turnos para pedir», never «lleno»
        self.assertEqual(dias["2026-07-14"]["estado"], "cerrado", dias)
        self.assertEqual(dias["2026-07-16"]["estado"], "cerrado", dias)


def r33_calendar_service():
    return {"id": "svc-x", "nombre": "Pediatría", "centro": "caps-x", "modo": "turno",
            "agenda": {"franjas": [{"dias": [2, 4], "desde": "08:00", "hasta": "10:00", "cada_min": 20}],
                       "dias_anticipacion": 10, "apertura_turnos": "08:00"}}


class F9ACalendarThatFailsStillSendsTheSlots(_Bound):
    def test_the_slots_go_out_without_greyed_days(self):
        s = r33_calendar_service()
        slots = {"medicos": [{"medico": "", "medico_id": "", "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}]}
        with mock.patch.object(site_catalog, "_service_by_id", return_value=s), \
                mock.patch.object(patient_site_router, "_service_slots_only", return_value=slots), \
                mock.patch.object(site_slot_lines, "_calendar_days", side_effect=ValueError("mal")), \
                self.assertLogs(level="ERROR"):
            out = patient_site_router._service_slots_answer("svc-x", None, "fixed", None)
        bloque = out["medicos"][0]
        self.assertEqual(bloque["turnos"], [{"dia": "2026-07-09", "hora": "08:00"}])
        self.assertNotIn("dias_grises", bloque)


# ---- 7: a sentence ends at every stop but an abbreviation's -----------------------------

class F7SentencesEndAtTheStop(unittest.TestCase):
    def test_a_digit_or_a_lowercase_word_after_a_stop_starts_a_sentence(self):
        for linea, esperadas in (
                ("La consulta es gratuita con PAMI. 10 minutos antes presentate con tu DNI.",
                 ["La consulta es gratuita con PAMI.", "10 minutos antes presentate con tu DNI."]),
                ("Llamá al centro. después pasá por la ventanilla.",
                 ["Llamá al centro.", "después pasá por la ventanilla."]),
                ("Traé la orden, p. ej. la del médico de cabecera. Llegá antes.",
                 ["Traé la orden, p. ej. la del médico de cabecera.", "Llegá antes."]),
                ("Bringen Sie z. B. die Karte mit. Danke.",
                 ["Bringen Sie z. B. die Karte mit.", "Danke."])):
            with self.subTest(linea=linea):
                self.assertEqual(chat_facts.sentences(linea), esperadas)

    def test_round_33_cases_stay(self):
        for linea, esperadas in r33._SENTENCES:
            with self.subTest(linea=linea):
                self.assertEqual(chat_facts.sentences(linea), esperadas)


# ---- 11: the weekday is the one formatter's --------------------------------------------

class F11TheWeekdayFormatter(unittest.TestCase):
    def test_no_composed_key_with_an_empty_fallback(self):
        import inspect
        fuente = inspect.getsource(chat_tools.other_day_answer)
        self.assertNotIn('f"date.day.', fuente)
        self.assertNotIn('", "", lang)', fuente)

    def test_the_other_day_answer_names_the_day_with_it(self):
        libres = {"turnos": [{"dia": "2031-03-05", "hora": "08:00"}], "periodo_vacio": True,
                  "nombre": "Pediatría"}
        with patch.object(chat_tools, "_tool_slots", return_value=libres), \
                patch.object(site_schedule, "_day_name", return_value="DIAMARCA"):
            texto, _ = chat_tools.other_day_answer(None, {"args": {"service_id": "x"}}, 2, "es")
        self.assertIn("DIAMARCA", texto)


if __name__ == "__main__":
    unittest.main()
