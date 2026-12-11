"""Code review of usability round 45, the chat's opening-date answer (J3).

R4: the opening reply's chips («Contanos tu caso», «<Servicio> — <Centro>»)
were added for every result carrying `habilita_paso`, also when the answer
had slot cards of another service and the reply's text was left out: the
cards came with a chip into the other service's case form. The chips go
with the text, never without it.

R5: any answer naming «Contanos tu caso» counted as complete, so «Por ahora
no hay turnos. Si querés, Contanos tu caso.» kept no service, no centre and
no date — J3 again. Complete means the calendar's sentence AND the step.

R6: the bare sentence was replaced in place, so the model's later lines
(«Requiere orden médica.») came after «Contanos tu caso». The step is the
last line.

R7: the reply went under the pending proposal's question, which round 32
(finding 6) keeps last so that the next «sí» answers the last line on the
screen. The proposal's question stays last.

The harness of rounds 31-45; every day is computed from today.
"""
import unittest

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round37_chat as r37  # noqa: E402
import test_usability_round44_chat as r44  # noqa: E402
import test_usability_round45_chat as r45  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.modules.chat import chat_opening  # noqa: E402
from app.patient_web import site_catalog  # noqa: E402

_db = r31._db
GINE = r45.GINE
CASO = r45.CASO
C3 = r45.C3
OTRO = "clinica-riverside"


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class R4_NoOpeningChipsOverCards(r45._Round45):

    def test_cards_of_another_service_carry_no_opening_chips(self):
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud",
                    "agenda": {"dias": [r44._agenda_day(self.dia)], "desde": "08:00", "hasta": "12:00",
                               "cada_min": 20, "dias_anticipacion": 1}},
                   {"id": OTRO, "nombre": "Clínica médica", "centro": "riverside", "modo": "solicitud",
                    "agenda": r37._TODA_LA_SEMANA})
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE),
                             _call("available_appointments", service_id=OTRO),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn(CASO, out["texto"])
        enlaces = self._links(out)
        self.assertNotIn(CASO, enlaces, enlaces)
        self.assertNotIn(f"Ginecología — {self._centro()}", enlaces, enlaces)
        self.assertNotIn(f"/service/{GINE}/book?slots=1", enlaces.values(), enlaces)


class R5R6_CompleteMeansSentenceAndStep(r45._Round45):

    def test_a_lone_step_gets_the_whole_reply(self):
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE),
                             _say("Por ahora no hay turnos. Si querés, Contanos tu caso."))
        self._the_reply(out)
        self.assertEqual(out["texto"].count(CASO), 1, out["texto"])

    def test_the_step_is_the_last_line(self):
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE),
                             _say(self._abre() + "\nRequiere orden médica."))
        self._the_reply(out)
        self.assertIn("Requiere orden médica.", out["texto"])
        self.assertEqual(out["texto"].count(self._abre()), 1, out["texto"])

    def test_a_complete_answer_stays(self):
        texto = f"Ginecología: {self._abre()}\nSi no podés esperar: {CASO}."
        out = self._say_turn(C3, _call("available_appointments", service_id=GINE), _say(texto))
        self.assertEqual(out["texto"].count(CASO), 1, out["texto"])
        self.assertTrue(out["texto"].rstrip(" .").endswith(CASO), out["texto"])


class R7_ThePendingProposalStaysLast(r45._Round45):

    def test_the_proposal_question_stays_last(self):
        s = site_catalog._service_by_id(GINE)
        paso = chat_opening.opens_reply(s, GINE, "es")
        nota = "¿Te reservo el martes a las 09:00 en Clínica médica?"
        texto, hecho = chat_opening.with_the_next_step(
            "Ginecología no tiene horarios.\n\n" + nota,
            [("available_appointments", {"habilita_paso": paso})], None, ultima=nota)
        self.assertTrue(hecho)
        self.assertTrue(texto.endswith(nota), texto)
        self.assertIn(paso["texto"], texto)
        self.assertEqual(texto.count(nota), 1, texto)


if __name__ == "__main__":
    unittest.main()
