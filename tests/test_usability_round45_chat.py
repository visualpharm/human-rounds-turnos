"""Usability round 45, J3: the chat's «se habilitan» answer names the service
and the centre and ends with the page's next step.

c3 (Pinamar, phone): «Hola necesito turno para control ginecologico con
papanicolau en Valeria del Mar…» got one bare line — «Los turnos del viernes 8
de enero de 2027 se habilitan el jueves 10 de diciembre, 08:00.» — with no
service, no centre, no link and no way forward, while the service page shows
«No hay turnos disponibles · Se habilitan desde … · Contanos tu caso». Now the
code writes one reply for every opening-date answer (`chat_opening.opens_reply`):
the service and its centre, the calendar's sentence, and the page's «Contanos
tu caso» as the last line, linked to `/service/<id>/book?slots=1` (on WhatsApp
the address goes in the text). Whether the model calls the search and repeats
the sentence, says something of its own, or the request is answered by the
code, the reply is the same (`chat_opening.with_the_next_step`).

The harness of rounds 31-44; every day is computed from today.
"""
import unittest

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round44_chat as r44  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.modules.chat import chat_agent, chat_opening, chat_tools  # noqa: E402
from app.patient_web import site_catalog  # noqa: E402

_db = r31._db
GINE = r44.GINE
CASO = "Contanos tu caso"
C3 = ("Hola necesito turno para control ginecologico con papanicolau en Valeria del Mar. "
      "Trabajo ahi y me sirve un viernes temprano.")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Round45(r44._Round44):
    clave = "r45-conv"

    def _abre(self, lang="es"):
        return chat_opening.service_opens(site_catalog._service_by_id(GINE), lang)

    def _centro(self, lang="es"):
        return chat_tools._centros_nombre(lang).get("riverside")

    def _links(self, out):
        return {e.get("label"): e.get("href") for e in out.get("enlaces") or []}

    def _the_reply(self, out):
        texto = out["texto"]
        self.assertIn("Ginecología", texto)
        self.assertIn(self._centro(), texto)
        self.assertIn(self._abre(), texto)
        self.assertTrue(texto.rstrip(" .").endswith(CASO), texto)
        enlaces = self._links(out)
        self.assertEqual(enlaces.get(CASO), f"/service/{GINE}/book?slots=1", enlaces)
        self.assertIn(f"/service/{GINE}", enlaces.values(), enlaces)


class J3_TheOpeningAnswerHasItsWayForward(_Round45):

    def test_the_model_repeats_the_sentence(self):
        # c3: the search, then the model says `habilita` as the note asks
        self.assertTrue(self._abre())
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE), _say(self._abre()))
        self._the_reply(out)
        self.assertEqual(out["texto"].count(self._abre()), 1, out["texto"])

    def test_the_model_says_it_in_its_own_words(self):
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE),
                             _say("Ginecología no tiene horarios libres por ahora."))
        self._the_reply(out)

    def test_a_request_with_no_time_gets_the_same_reply(self):
        out = self._say_turn(C3, _call("request_appointment", service_id=GINE,
                                       preference="viernes temprano"))
        self._the_reply(out)
        self.assertEqual(self._filed(), [], "no request is filed")

    def test_the_search_tells_the_model_the_whole_reply(self):
        self._say_turn(C3, _call("available_appointments", service_id=GINE), _say(self._abre()))
        visto = self.model.vistos[-1]
        self.assertIn(CASO, visto)
        self.assertIn(self._centro(), visto)

    def test_on_whatsapp_the_address_is_in_the_text(self):
        self.model.guion = [_call("available_appointments", service_id=GINE), _say(self._abre())]
        salida = chat_agent.chat(self.usuario, C3, "wa:r45", "whatsapp")
        self.assertIn(CASO, salida)
        self.assertIn(f"/service/{GINE}/book?slots=1", salida)

    def test_in_english_the_step_is_english(self):
        s = site_catalog._service_by_id(GINE)
        reply = chat_opening.opens_reply(s, GINE, "en")
        self.assertIn("Tell us about your case", reply["texto"])
        self.assertNotIn(CASO, reply["texto"])
        self.assertIn(self._centro("en"), reply["texto"])
        self.assertEqual(reply["accion"]["url"], f"/service/{GINE}/book?slots=1")

    def test_a_service_with_free_slots_has_no_such_reply(self):
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud",
                    "agenda": r44.r37._TODA_LA_SEMANA})
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE),
                             _say("Estos son los horarios libres:"))
        self.assertNotIn(CASO, out["texto"])


if __name__ == "__main__":
    unittest.main()
