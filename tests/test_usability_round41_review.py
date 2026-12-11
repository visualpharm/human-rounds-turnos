"""Code review of usability round 41: the code's takeovers on a service page
stay narrow.

Round 41 let the code answer more turns on a service page: a date asked on
the same page (J1), a `my_requests` call over «¿qué turnos hay?» (J3), and it
dropped the cards the model searched for a statement after a page switch
(J2). The review found each takeover wider than the case it fixed:

1. «¿Qué turnos tengo?», «¿Cuándo es el turno?», a request just made on the
   page, or a turno held of the page's service lost the held list to free
   slot cards.
2. «¿Qué tengo que llevar el 16 de diciembre?», «¿Puedo cancelar el turno del
   16?», «¿El 16 es feriado?» on the same page got slot cards.
3. The same-page date answer kept a waiting proposal: a later «sí» booked it.
4. «Quiero el turno del miércoles 16 a las 10:00» re-listed the day.
5. A cancelled turno restated as current («Tu cita de Cardiología es …») with
   no cards stayed in the answer.
6. «El lunes me caí, ¿hay traumatólogo?» lost its cards after a page switch.
7. A trailing question went after ANY removed clock list (weekly hours, own
   turnos), not only after restated slots.
8. An urgent message got plain cards out of the `my_requests` rewrite.

Same harness as round 41 (`test_usability_round41_chat`).
"""
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round41_chat as r41  # noqa: E402
from test_usability_round31_chat import PATIENT, _call, _say  # noqa: E402

from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_page, chat_tools  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402

_db = r31._db
NUTRI, DIABETO, CARDIO = r41.NUTRI, r41.DIABETO, r41.CARDIO
TRAUMA = "traumatologia-caps"


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _un_lunes():
    """A Monday at least two days ahead, inside the booking horizon."""
    d = date.today() + timedelta(days=2)
    while d.weekday() != 0:
        d += timedelta(days=1)
    return d


class _Review41(r41._Round41):
    clave = "r41r-conv"

    def setUp(self):
        super().setUp()
        agenda = r41._LUNES_MIERCOLES
        self._solo(*({"id": sid, "nombre": nombre, "centro": "caps-norte", "modo": "solicitud",
                      "agenda": agenda}
                     for sid, nombre in ((NUTRI, "Nutrición"), (DIABETO, "Diabetología"),
                                         (CARDIO, "Cardiología"), (TRAUMA, "Traumatología"))))

    def _asked(self):
        """True when the scripted model was called to the end."""
        return self.model.guion == []

    def _dia(self):
        return str(self.miercoles.day)

    def _held_on_the_wednesday(self, servicio=CARDIO, hora="08:00"):
        return self._turno(servicio, "caps-norte", (self.miercoles - self.hoy.date()).days, hora)

    def _activas(self, servicio):
        return [r for r in db_booking.list_by_dni(PATIENT["dni"])
                if r.get("servicio_id") == servicio and r.get("estado") != "cancelada"]


# ---- 1: the held list stays the held list -------------------------------------------------

class F1TheHeldListStays(_Review41):

    def _held_question(self, texto, pagina=None):
        return self._turn_free(pagina or {"servicio_id": DIABETO}, texto,
                               _call("my_requests"), _say("Estos son tus turnos."))

    def test_what_turnos_do_i_have_is_the_held_list(self):
        self._old_chat_on_home()
        out = self._held_question("¿Qué turnos tengo?")
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertTrue(self._asked())

    def test_when_is_the_turno_is_the_held_list(self):
        self._old_chat_on_home()
        out = self._held_question("¿Cuándo es el turno?")
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertTrue(self._asked())

    def test_a_request_made_on_the_page_keeps_the_held_list(self):
        self._old_chat_on_home()
        rid = self._turno(NUTRI, "caps-norte", 3, "09:00")
        out = self._held_question("¿qué turnos hay?", {"servicio_id": DIABETO, "solicitud_id": rid})
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertTrue(self._asked())

    def test_a_turno_held_of_the_page_service_keeps_the_held_list(self):
        self._old_chat_on_home()
        self._turno(DIABETO, "caps-norte", 3, "09:00")
        out = self._held_question("¿qué turnos hay?")
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertIn("Diabetolog", out["texto"])
        self.assertTrue(self._asked())


# ---- 2: the same-page date path answers only a slot question ------------------------------

class F2TheSamePageDateAsksForSlots(_Review41):

    def _model_answers(self, texto):
        out = self._turn_free({"servicio_id": CARDIO}, texto, _say("Te cuento."))
        self.assertTrue(self._asked(), texto)
        self.assertFalse(out.get("turnos"), (texto, out.get("turnos")))
        return out

    def test_what_to_bring_on_the_date_of_a_turno_held(self):
        self._held_on_the_wednesday()
        mes = chat_facts._MONTHS_ES[self.miercoles.month - 1]
        self._model_answers(f"¿Qué tengo que llevar el {self._dia()} de {mes}?")

    def test_cancelling_the_turno_of_a_date(self):
        self._held_on_the_wednesday()
        self._model_answers(f"¿Puedo cancelar el turno del {self._dia()}?")

    def test_is_the_date_a_holiday(self):
        self._model_answers(f"¿El {self._dia()} es feriado?")

    def test_the_date_of_a_turno_held_of_the_page_service(self):
        self._held_on_the_wednesday()
        self._model_answers(f"¿Hay algo el miércoles {self._dia()}?")

    def test_a_slot_question_for_a_free_date_is_still_the_codes(self):
        out = self._turn_free({"servicio_id": CARDIO}, f"¿Hay algo el miércoles {self._dia()}?",
                              _say("no debería preguntarse"))
        self.assertEqual(len(self.model.guion), 1, "the model was asked")
        self.assertEqual(r41.r34._dias(out), {self.miercoles})


# ---- 3: a waiting proposal is retired by the date answer -----------------------------------

class F3TheProposalIsRetired(_Review41):

    def _proposed(self, dia):
        out = self._turn_free({"servicio_id": CARDIO}, "Quiero turno de cardiología",
                              _call("request_appointment", service_id=CARDIO,
                                    date=dia.isoformat(), time="08:30"))
        self.assertTrue(out.get("human_confirmation"), out)

    def test_a_later_yes_books_nothing(self):
        self._proposed(_un_lunes())
        out = self._turn_free({"servicio_id": CARDIO}, f"¿Hay algo el miércoles {self._dia()}?",
                              _say("no debería preguntarse"))
        self.assertTrue(out.get("turnos"), out)
        self._turn_free({"servicio_id": CARDIO}, "sí", _say("¿Cuál de los horarios querés?"))
        self.assertEqual(self._activas(CARDIO), [])

    def test_the_date_answer_itself_retires_it(self):
        # the date path does not lean on the step after the turn: it answers
        # with no proposal left waiting
        self._proposed(_un_lunes())
        with chat_page.turn({"servicio_id": CARDIO}, "web", self.clave):
            turno = chat_agent._page_day_turn(self.usuario, f"¿Hay algo el miércoles {self._dia()}?",
                                              "web", self.clave, "es")
        self.assertTrue(turno and turno.get("linea_del_codigo"), turno)
        self.assertFalse(chat_tools.chat_store.chat_metadata_get("web", self.clave, "booking_proposal"))

    def test_a_proposal_on_the_date_asked_is_retired_too(self):
        # the code's answer lists the proposal's own time among that date's:
        # it is no restatement of the proposal, and «sí» chooses no card
        self._proposed(self.miercoles)
        out = self._turn_free({"servicio_id": CARDIO}, f"¿Hay algo el miércoles {self._dia()}?",
                              _say("no debería preguntarse"))
        self.assertTrue(out.get("turnos"), out)
        self.assertFalse(chat_tools.chat_store.chat_metadata_get("web", self.clave, "booking_proposal"))
        self._turn_free({"servicio_id": CARDIO}, "sí", _say("¿Cuál de los horarios querés?"))
        self.assertEqual(self._activas(CARDIO), [])


# ---- 4: a clock asked is the model's to book ------------------------------------------------

class F4AClockIsTheModels(_Review41):

    def test_the_turno_of_a_date_and_time_goes_to_the_model(self):
        mes = chat_facts._MONTHS_ES[self.miercoles.month - 1]
        texto = f"Quiero el turno del {self._dia()} de {mes} a las 10:00"
        self._turn_free({"servicio_id": CARDIO}, texto, _say("Te lo pido."))
        self.assertTrue(self._asked())


# ---- 5: a cancelled turno restated as current is the code's ---------------------------------

class F5ACancelledTurnoIsNamed(_Review41):

    def test_a_cancelled_turno_stated_as_current_goes(self):
        self._cancelled_on_the_wednesday()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._turn_free(None, "¿Cuándo es mi cita de cardiología?",
                              _say(f"Tu cita de Cardiología es el {largo} a las 08:00."))
        self.assertTrue(self._asked())
        self.assertNotIn("Tu cita de Cardiología es", out["texto"])
        self.assertIn("Cancelados y pasados", out["texto"])

    def test_the_closed_row_without_cards_is_named(self):
        dt = f"{self.miercoles.isoformat()}T12:20:00-03:00"
        cerrada = {"turno_dt": dt, "servicio": "Cardiología", "estado": "cancelada"}
        largo = site_schedule.long_date(self.miercoles.isoformat())
        self.assertTrue(chat_facts.names_own_row(
            f"Tu cita de Cardiología es el {largo} a las 12:20.", cerrada))

    def test_the_j1_case_with_code_cards_is_not(self):
        dt = f"{self.miercoles.isoformat()}T08:00:00-03:00"
        cerrada = {"turno_dt": dt, "servicio": "Cardiología", "estado": "cancelada"}
        largo = site_schedule.long_date(self.miercoles.isoformat())
        self.assertFalse(chat_facts.names_own_row(f"1. {largo}, 08:00", cerrada, con_tarjetas=True))


# ---- 6: a statement with a question keeps the cards after a page switch ---------------------

class F6AQuestionKeepsItsCards(_Review41):

    def _trauma(self, texto):
        self._old_chat_on_home()
        return self._turn_free({"servicio_id": TRAUMA}, texto,
                               _call("available_appointments", service_id=TRAUMA),
                               _say("Estos son los horarios de Traumatología:"))

    def test_a_question_after_the_statement(self):
        out = self._trauma("El lunes me caí, ¿hay traumatólogo?")
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Traumatología"})

    def test_a_service_asked_for_in_the_statement(self):
        out = self._trauma("El lunes me caí y necesito ver un traumatólogo")
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Traumatología"})


# ---- 7: the trailing question goes only after restated slots --------------------------------

class F7TheQuestionStays(unittest.TestCase):

    def test_after_weekly_hours(self):
        texto = ("Atiende:\n- Lunes: 08:00 a 12:00\n- Miércoles: 08:00 a 12:00\n"
                 "¿Querés que te busque un turno?")
        limpio = chat_agent._strip_slot_restatements(texto, [])
        self.assertIn("¿Querés que te busque un turno?", limpio)

    def test_after_the_own_turnos_list(self):
        texto = ("Tus turnos:\n1. Cardiología, martes 15 de diciembre, 12:20 (confirmado)\n"
                 "2. Nutrición, jueves 17 de diciembre, 09:00 (pendiente)\n"
                 "¿Querés cancelar alguno?")
        limpio = chat_agent._strip_slot_restatements(texto, [])
        self.assertIn("¿Querés cancelar alguno?", limpio)

    def test_after_restated_slots_it_goes(self):
        texto = ("Sí, el miércoles 16 de diciembre hay estos horarios:\n"
                 "1. miércoles 16 de diciembre, 08:00, Cardiología\n"
                 "2. miércoles 16 de diciembre, 11:40, Cardiología\n"
                 "¿Querés alguno de los dos?")
        limpio = chat_agent._strip_slot_restatements(texto, [])
        self.assertNotIn("alguno de los dos", limpio)


# ---- 8: an urgent message keeps the model's answer -------------------------------------------

class F8UrgencyIsTheModels(_Review41):

    def test_chest_pain_gets_no_plain_cards(self):
        out = self._turn_free({"servicio_id": DIABETO}, "Me duele mucho el pecho, ¿qué turnos hay?",
                              _call("my_requests"),
                              _say("Si te duele mucho el pecho, andá ahora a la guardia."))
        self.assertTrue(self._asked())
        self.assertFalse(out.get("turnos"), out.get("turnos"))


if __name__ == "__main__":
    unittest.main()
