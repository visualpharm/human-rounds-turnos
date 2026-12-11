"""Usability round 40: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-39: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database; every expected day is
computed from today, never a fixed date.

J1 (regression of round 39, D1): the chat on the home page answered when a
nutrition service works, with its cards; the patient then opened the chat on
the Traumatología page and asked «¿hay algo para el miércoles 9?». The answer
was the nutrition cards again, the date ignored. Round 39 redirected only the
model's search for the conversation's own service; the model that repeated
the cards it had shown (no search at all), or searched once the conversation's
search had expired, still answered for the other service. Now the first
message from a service page that differs from the conversation's service, and
that names a day and no other service, is answered by the code over the
page's service (`chat_page.switched`), and a proposal of the other service
waiting is retired.

J3: hours stated by the model go out of its text (the page's block prints
them); a sentence whose only clause without hours was a one-word connector
(«Además, el lunes 21 de diciembre, de 8 a 12.») was left as «Además.». A
lead-in of one word now goes with its hours (`chat_facts._cut_hours`).

J4: the chat's cancel answer named the person only when the turno was of a
person in the account's care; the holder's own turno now says the holder's
given name too, in the phrase the chat uses for a person in their care
(«el turno de <name> de <service> del <day>, <time>»).
"""
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.modules.chat import chat_agent, chat_facts, chat_slot_state, chat_tools  # noqa: E402

_db = r31._db

NUTRI = "nutricion-caps"
TRAUMA = "traumatologia-hospital"
_TODOS = r31._TODOS
# Mondays and Wednesdays (the agenda counts Sunday as 0)
_LUNES_MIERCOLES = {"dias": [1, 3], "desde": "08:00", "hasta": "12:00", "cada_min": 30}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _un_miercoles():
    """A Wednesday at least eight days ahead, inside the booking horizon."""
    d = date.today() + timedelta(days=8)
    while d.weekday() != 2:
        d += timedelta(days=1)
    return d


class _Round40(r34._Round34):
    clave = "r40-conv"

    def setUp(self):
        super().setUp()
        self._solo({"id": NUTRI, "nombre": "Nutrición", "centro": "caps-norte",
                    "modo": "solicitud", "agenda": _LUNES_MIERCOLES},
                   {"id": TRAUMA, "nombre": "Traumatología", "centro": "hospital",
                    "modo": "solicitud", "agenda": _TODOS})
        self.miercoles = _un_miercoles()

    def _turn_on(self, pagina, texto, *guion):
        self.model.guion = list(guion)
        out = chat_agent.chat_full(self.usuario, texto, self.clave, "web", pagina=pagina)
        self.assertEqual(self.model.guion, [], "the scripted model was not called to the end")
        return out

    def _turn_free(self, pagina, texto, *guion):
        """A turn whose model may be called or not: the code may answer it."""
        self.model.guion = list(guion)
        return chat_agent.chat_full(self.usuario, texto, self.clave, "web", pagina=pagina)

    def _nutri_hours_on_home(self):
        # the live c1 turn: an hours question on the home page, answered with
        # the service's cards and the model's offer of the next ones
        out = self._say_turn("¿Qué días atiende la nutricionista?",
                             _call("available_appointments", service_id=NUTRI, horario=True),
                             _say("Atiende lunes y miércoles. Si querés, te muestro los próximos "
                                  "horarios libres."))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Nutrición"})
        return out

    def _pregunta(self):
        return "¿hay algo para el miércoles " + str(self.miercoles.day) + "?"

    def _assert_trauma_that_day(self, out):
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Traumatología"}, out["turnos"])
        self.assertEqual(r34._dias(out), {self.miercoles}, sorted(r34._dias(out)))


# ---- J1: the page the chat is opened on, after a conversation elsewhere ------------

class J1ThePageAnswersTheDateNamed(_Round40):

    def test_the_model_repeating_the_cards_shown_gives_way_to_the_page(self):
        # the live answer: no search, the earlier nutrition cards restated
        primero = self._nutri_hours_on_home()["turnos"][0]
        repite = (f"Para Nutrición tenés el {primero['dia']} a las {primero['hora']}. "
                  "¿Te sirve?")
        out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(), _say(repite))
        self._assert_trauma_that_day(out)

    def test_the_model_searching_the_conversation_service_gives_way_to_the_page(self):
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(),
                              _call("available_appointments", service_id=NUTRI,
                                    fecha=self.miercoles.isoformat()),
                              _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)

    def test_an_expired_search_still_gives_way_to_the_page(self):
        # the conversation's search older than ten minutes, a message naming
        # no day (the model's turn): its search for the service the
        # conversation showed is still the page's
        self._nutri_hours_on_home()
        ahora = chat_tools.clock_time() + chat_tools.PROPOSAL_TTL_S + 60
        with patch.object(chat_tools, "clock_time", return_value=ahora):
            out = self._turn_on({"servicio_id": TRAUMA}, "¿qué turnos hay?",
                                _call("available_appointments", service_id=NUTRI),
                                _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Traumatología"}, out["turnos"])

    def test_a_named_day_is_answered_by_the_code(self):
        # the model is not asked: it repeated the other service's cards
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(),
                              _call("available_appointments", service_id=NUTRI),
                              _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)
        self.assertEqual(len(self.model.guion), 2, "the model was asked")

    def test_a_proposal_of_the_other_service_does_not_carry_over(self):
        self._nutri_hours_on_home()
        chat_tools.chat_store.chat_save_message(
            "web", self.clave,
            {"role": "booking_proposal",
             "args": {"service_id": NUTRI, "date": (self.miercoles + timedelta(days=5)).isoformat(),
                      "time": "08:00"},
             "patient_dni": self.usuario["dni"], "created": chat_tools.clock_time()})
        out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(),
                              _call("available_appointments", service_id=NUTRI),
                              _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)
        self.assertFalse(chat_tools.chat_store.chat_metadata_get("web", self.clave, "booking_proposal"))

    def test_the_search_kept_is_the_page_service(self):
        # the next message on the page («¿y a la tarde?») goes on over the page's service
        self._nutri_hours_on_home()
        self._turn_free({"servicio_id": TRAUMA}, self._pregunta(),
                        _call("available_appointments", service_id=NUTRI), _say("Estos son los horarios:"))
        self.assertEqual(chat_slot_state.load("web", self.clave).get("servicio_id"), TRAUMA)

    def test_a_service_named_in_the_message_still_wins(self):
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": TRAUMA},
                              "¿y nutrición el miércoles " + str(self.miercoles.day) + "?",
                              _call("available_appointments", service_id=NUTRI),
                              _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Nutrición"}, out["turnos"])

    def test_no_page_keeps_the_conversation_service(self):
        self._nutri_hours_on_home()
        out = self._turn_free(None, self._pregunta(),
                              _call("available_appointments", service_id=NUTRI),
                              _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Nutrición"}, out["turnos"])

    def test_the_same_page_as_the_conversation_changes_nothing(self):
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": NUTRI}, self._pregunta(),
                              _call("available_appointments", service_id=NUTRI),
                              _say("Estos son los horarios:"))
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Nutrición"}, out["turnos"])
        self.assertEqual(r34._dias(out), {self.miercoles}, sorted(r34._dias(out)))



# ---- J3: no connector left without its clause ----------------------------------------

class J3NoConnectorAlone(_Round40):
    # the live c1 answer, before the code printed the weekly hours: the
    # hours went out of both sentences, and «Además» stood alone
    MODELO = ("En el CAPS Valeria del Mar (Guanca 300), los lunes de 11 a 13 y los miércoles de 13 a 20. "
              "Además, el lunes 21 de diciembre, de 8 a 12. No necesitás orden médica y el turno se saca "
              "por acá. Si querés, te muestro los próximos horarios libres.")

    def test_the_c1_hours_answer_has_no_connector_alone(self):
        out = self._say_turn("¿Qué días atiende la nutricionista en Valeria del Mar?",
                             _call("available_appointments", service_id=NUTRI, horario=True),
                             _say(self.MODELO))
        texto = out["texto"]
        self.assertNotIn("Además.", texto)
        self.assertIn("No necesitás orden médica", texto)

    def test_a_one_word_lead_in_goes_with_its_hours(self):
        self.assertEqual(chat_facts._cut_hours("Además, el lunes 21 de diciembre, de 8 a 12.", False), "")
        self.assertEqual(chat_facts._cut_hours("Also, on Monday from 8 to 12.", False), "")

    def test_a_lead_in_that_says_something_stays(self):
        self.assertEqual(chat_facts._cut_hours("La Dra. Uno atiende en Av. Bunge 123, los lunes de 16 a 17 h.", False),
                         "La Dra. Uno atiende en Av. Bunge 123.")
        self.assertEqual(chat_facts._cut_hours("Además, atiende en el CAPS, los lunes de 8 a 12.", False),
                         "Además, atiende en el CAPS.")


# ---- J4: the cancel answer says whose turno it is ----------------------------------

class J4TheCancelAnswerSaysWhose(_Round40):

    def test_the_holders_turno_says_the_holders_name(self):
        rid = self._turno(TRAUMA, "hospital", 9, "09:40")
        out = self._say_turn("Quiero cancelar mi turno de traumatología",
                             _call("cancel_request", id=rid))
        texto = out["texto"]
        nombre = chat_tools.given_name(r31.PATIENT["nombre"])
        self.assertIn("el turno de " + nombre + " de Traumatología", texto)
        self.assertIn("09:40", texto)
        self.assertIn("/request/" + str(rid), out.get("human_confirmation") or "")
        # one phrase for every person of the account: a turno of someone in
        # their care keeps «el turno de Hijo de …» (test_usability_round39_chat, D6)


if __name__ == "__main__":
    unittest.main()
