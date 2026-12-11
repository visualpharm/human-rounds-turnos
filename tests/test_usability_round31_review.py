"""Code review of usability round 31: the findings replayed turn by turn.

The same harness as `test_usability_round31_chat`: each conversation runs
through `chat_agent.chat_full` with a scripted model on a real test database,
the account actions between the turns made through the domain. The findings
that live inside one function (the public numbers of `pii.py`, the period a
message asks for) are pinned on that function.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
from test_usability_round31_chat import PATIENT, _call, _say  # noqa: E402

from app.core import db_booking, format as fmt, pii, tz  # noqa: E402
from app.modules.chat import chat_agent, chat_api, chat_facts  # noqa: E402

_db = r31._db
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Review(r31._Conversation):
    clave = "r31-review"

    def _proponer(self, hora="10:20", dias=2):
        dia = (self.hoy + timedelta(days=dias)).date().isoformat()
        out = self._say_turn(
            "Quiero turno de cardiología",
            _call("request_appointment", service_id="cardiologia-hospital", date=dia, time=hora))
        self.assertTrue(out.get("human_confirmation"), out)
        return self.hoy + timedelta(days=dias)

    def _reservas(self):
        return [r for r in db_booking.list_by_dni(PATIENT["dni"])
                if r.get("servicio_id") == "cardiologia-hospital" and r.get("estado") != "cancelada"]


class F1AQuestionRetiresTheProposal(_Review):
    """Finding 1: a yes confirms only the proposal of the answer it replies to."""

    def test_a_yes_to_another_question_never_books_the_old_proposal(self):
        self._proponer()
        self._say_turn("¿hay algo más temprano?",
                       _call("available_appointments", service_id="cardiologia-hospital"),
                       _say("Estos son los horarios más tempranos. ¿Querés que te muestre otro centro?"))
        self._say_turn("sí", _say("Te muestro los horarios del CAPS Norte."))
        self.assertEqual(self._reservas(), [])

    def test_an_answer_that_restates_the_slot_keeps_it(self):
        dia = self._proponer()
        self._say_turn("¿es con el mismo médico?",
                       _say(f"Sí, es en el mismo consultorio. El turno del {dia.day} a las 10:20 "
                            f"queda para vos si me decís que sí."))
        self._say_turn("bueno, sí, ese")  # no model call: the code books
        self.assertEqual(len(self._reservas()), 1)


class F2OnlyTheProposalsOwnNumbers(_Review):
    """Finding 2: another clock, day or month in the yes is no confirmation."""

    def _no_reserva(self, texto):
        self._say_turn(texto, _say("¿Qué horario preferís?"))
        self.assertEqual(self._reservas(), [], texto)

    def test_another_hour_is_no_yes(self):
        self._proponer()
        self._no_reserva("sí, a las 12")

    def test_another_day_is_no_yes(self):
        dia = self._proponer()
        # the proposal's minutes, or its hour, read as a day
        otro = 20 if dia.day != 20 else 10
        self._no_reserva(f"sí, el {otro}")

    def test_another_month_is_no_yes(self):
        dia = self._proponer()
        self._no_reserva(f"sí, el {dia.day} de {_MESES[dia.month % 12]}")

    def test_the_proposals_own_day_month_and_clock_book(self):
        dia = self._proponer()
        self._say_turn(f"sí, el {dia.day} de {_MESES[dia.month - 1]} a las 10:20")
        self.assertEqual(len(self._reservas()), 1)


class F3WhoCancelled(_Review):
    """Finding 3: the cancelled list says who cancelled, as the cards do."""

    def test_the_centres_cancel_says_so_under_a_neutral_heading(self):
        propio = self._turno("cardiologia-hospital", "hospital", 3, "08:00")
        db_booking.cancel(propio, actor="paciente")
        del_centro = self._turno("medicina-general-caps", "caps-norte", 4, "09:00")
        db_booking.cancel(del_centro, actor="mostrador1")
        out = self._say_turn("¿y cuál cancelé?", _call("my_requests", cancelados=True),
                             _say("Estos son los que cancelaste."))
        self.assertNotIn("Los que cancelaste", out["texto"])
        self.assertIn("Turnos cancelados", out["texto"])
        lineas = [l for l in out["texto"].split("\n") if l.startswith("- ")]
        centro = next(l for l in lineas if "Medicina general" in l)
        paciente = next(l for l in lineas if "Cardiolog" in l)
        self.assertIn("Cancelada por el centro", centro)
        self.assertIn("Cancelada por vos", paciente)


class F4OfferedTimesAreNotOwnRows(_Review):
    """Finding 4: the times offered this turn are no sentence about a turno."""

    def test_new_times_over_a_cancelled_turno_get_no_closed_block(self):
        hoy = self.hoy.date()
        martes = (1 - hoy.weekday()) % 7 or 7
        rid = self._turno("pediatria-caps", "caps-norte", martes, "10:00")
        db_booking.cancel(rid, actor="paciente")
        out = self._say_turn(
            "Quiero turno de pediatría en el CAPS Norte",
            _call("available_appointments", service_id="pediatria-caps"),
            _say("Para Pediatría hay 2 horarios: 10:00 y 10:30."))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("Cancelados y pasados", out["texto"])
        self.assertNotIn("Cancelada", out["texto"])

    def test_a_loose_day_number_is_not_the_turnos_date(self):
        fila = {"turno_dt": "2026-12-15T10:20:00-03:00", "servicio": "Cardiología", "estado": "aprobada"}
        self.assertFalse(chat_facts.names_own_row("Hay 15 lugares a las 10:20.", fila))
        self.assertTrue(chat_facts.names_own_row("Tu turno del 15 de diciembre a las 10:20.", fila))
        self.assertTrue(chat_facts.names_own_row("Tu turno del martes 15 a las 10:20.", fila))


class F5TheListWithAProposalWaiting(_Review):
    """Finding 5: the list is suppressed only when the confirmation consumed
    the proposal this turn."""

    def test_the_list_is_written_by_code_while_a_proposal_waits(self):
        self._turno("medicina-general-caps", "caps-norte", 3, "12:20")
        self._proponer()
        out = self._say_turn("¿qué turnos tengo?", _call("my_requests"),
                             _say("Tenés un turno confirmado de Cardiología."))
        self.assertIn("Tus turnos activos", out["texto"])
        self.assertIn("Medicina general", out["texto"])
        self.assertNotIn("Cardiolog", out["texto"])
        out = self._say_turn("¿y el primero?", _call("my_requests", cual=1), _say("Acá está."))
        self.assertIn("Avenida Sur 250", out["texto"])
        self.assertEqual(self._reservas(), [])


class F6PublicNumbersInTheFormattersForm(unittest.TestCase):
    """Finding 6: the centre's numbers pass in the form the tools write them."""

    def test_trunk_zero_mobile_15_and_two_numbers(self):
        for crudo in ("(011) 4000-0001", "02254 15-60-2222", "(02254) 49-1670 / 49-1671"):
            anon = pii.Scrubber()
            anon.allow([crudo])
            escrito = fmt.tel_text(crudo)
            texto = f"Llamá al {escrito} de 8 a 12."
            self.assertEqual(anon.scrub(texto), texto, crudo)
            # and the raw form of the page too
            self.assertEqual(anon.scrub(f"Llamá al {crudo}."), f"Llamá al {crudo}.", crudo)

    def test_another_number_is_still_scrubbed(self):
        anon = pii.Scrubber()
        anon.allow(["(011) 4000-0001"])
        self.assertNotIn("4000-0002", anon.scrub("Mi celular es +54 11 4000-0002."))


class F7TheChangeFlag(_Review):
    """Finding 7: the server flags a turn that changed a turno."""

    def test_a_booking_turn_carries_the_flag(self):
        self._proponer()
        out = self._say_turn("sí")
        self.assertEqual(len(self._reservas()), 1)
        self.assertTrue(out.get("turnos_cambiados"), out)

    def test_a_lookup_turn_does_not(self):
        out = self._say_turn("¿qué turnos tengo?", _call("my_requests"), _say("Estos son."))
        self.assertFalse(out.get("turnos_cambiados"), out)

    def test_the_api_answer_carries_it(self):
        hecho = {"texto": "Listo.", "turnos_cambiados": True, "recibo_href": "/request/5"}
        with patch.object(chat_api, "_within_limits", return_value=True), \
                patch.object(chat_api, "_handoff", return_value=None), \
                patch.object(chat_agent, "chat_full", return_value=hecho):
            status, salida = chat_api.compute_output(chat_api.ChatTurnInput(
                dict(PATIENT), "10.0.0.9", body={"mensaje": "sí"}, headers={}))
        self.assertIsNone(status)
        self.assertTrue(salida.get("turnos_cambiados"), salida)
        self.assertEqual(salida.get("recibo_href"), "/request/5")


class F8TheOrderOfTheListStillOnScreen(_Review):
    """Finding 8: «el segundo» is of the list still on the screen."""

    def test_cards_printed_since_make_the_old_order_stale(self):
        self._turno("cardiologia-hospital", "hospital", 3, "09:40")
        self._turno("medicina-general-caps", "caps-norte", 4, "12:20")
        self._say_turn("¿qué turnos tengo?", _call("my_requests"), _say("Estos son."))
        out = self._say_turn("Quiero turno de fonoaudiología en el Hospital",
                             _call("available_appointments", service_id="fonoaudiologia-hospital"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self._turno("cardiologia-hospital", "hospital", 1, "08:00")
        out = self._say_turn("¿y el segundo de mis turnos?", _call("my_requests", cual=2),
                             _say("Acá está."))
        self.assertIn("09:40", out["texto"])
        self.assertNotIn("12:20", out["texto"])

    def test_rows_never_shown_are_not_counted(self):
        self._turno("cardiologia-hospital", "hospital", 3, "09:40")
        cancelado = self._turno("medicina-general-caps", "caps-norte", 4, "12:20")
        db_booking.cancel(cancelado, actor="paciente")
        out = self._say_turn("¿y el segundo de mis turnos?", _call("my_requests", cual=2),
                             _say("¿Cuál de tus turnos querés ver?"))
        self.assertNotIn("12:20", out["texto"])
        self.assertNotIn("Medicina general", out["texto"])


class F9TheMorningIsNotTomorrow(unittest.TestCase):
    """Finding 9: «mañana» after a word of the morning sense is the morning."""

    def test_the_morning(self):
        for texto in ("un turno a la mañana", "un turno en la mañana", "por la tarde o mañana",
                      "a la tarde o mañana", "cualquier día, tarde o mañana"):
            self.assertIsNone(chat_facts._period_asked(texto, "es"), texto)

    def test_this_morning_is_today(self):
        self.assertEqual(chat_facts._period_asked("¿hay algo esta mañana?", "es"), "today")

    def test_tomorrow(self):
        for texto in ("un turno para mañana", "mañana a la mañana", "¿hay algo mañana?"):
            self.assertEqual(chat_facts._period_asked(texto, "es"), "tomorrow", texto)


class F10APendingRequestWhoseDayPassed(_Review):
    """Finding 10: a pending request whose time passed goes with the past ones,
    as the account page puts it."""

    def _pendiente_pasada(self):
        cuando = (self.hoy - timedelta(days=2)).replace(hour=9, minute=0)
        return db_booking.create_booking_request_with_limit(
            PATIENT["dni"], PATIENT["nombre"], PATIENT["apellido"], PATIENT["nacimiento"],
            PATIENT["contacto"], "cardiologia-hospital", "hospital", 10, sexo=PATIENT["sexo"],
            turno_pedido=cuando)

    def test_it_is_not_active(self):
        self._pendiente_pasada()
        out = self._say_turn("¿qué turnos tengo?", _call("my_requests", anteriores=True),
                             _say("Estos son."))
        self.assertTrue(out["texto"].startswith("No tenés turnos activos."), out["texto"])
        self.assertIn("No llegó a confirmarse", out["texto"].split("Cancelados y pasados", 1)[1])

    def test_the_open_request_rule(self):
        ayer = (datetime.now(tz.tzinfo()) - timedelta(days=1)).isoformat(timespec="minutes")
        manana = (datetime.now(tz.tzinfo()) + timedelta(days=1)).isoformat(timespec="minutes")
        self.assertFalse(chat_facts.is_open_request({"estado": "pendiente", "turno_pedido": ayer}))
        self.assertFalse(chat_facts.is_open_request({"estado": "pendiente", "turno_pasado": True}))
        self.assertTrue(chat_facts.is_open_request({"estado": "pendiente", "turno_pedido": manana}))
        self.assertTrue(chat_facts.is_open_request({"estado": "pendiente"}))


if __name__ == "__main__":
    unittest.main()
