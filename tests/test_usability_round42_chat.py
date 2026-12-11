"""Usability round 42: the c1 conversation of the round, replayed turn by turn.

The same harness as rounds 31-41: `chat_agent.chat_full` with a scripted
model (`_call_chat`, so the PII scrub runs as in production) on a real test
database. The patient holds cancelled turnos of another service, the same
slot booked and cancelled three times among them, as the live account did.
Every date is computed from today.

F3 (step 10): on the Nutrición page, «El lunes me pesé en la farmacia y había
subido cuatro kilos.» (a statement) got the patient's CANCELLED Cardiología
turnos under «Cancelados y pasados», three of the four lines the same: the
model's answer named one of them with its hour, and the code rewrote every
own turno that sentence matched from the rows — the closed ones too, and
without the dedupe the held-turnos list has had since round 32. A statement
gets the model's words, never a list of turnos it did not ask about; a list
the code does print shows each turno once.

F4 (step 22): «¿Hay algún jueves con turnos?» on the page of a service that
does not work Thursdays printed the model's «Si te sirve, puedo buscar
Nutrición en otro centro.» above the code's «Jueves: Nutrición no tiene
horarios libres. Los más cercanos:». The model's lines went above the code's
line so that the cards stay under the line announcing them (round 35, F11),
and that moved the answer to the day asked below them. The code's fact about
the day asked leads; only the announcing sentence stays over the cards.
"""
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round41_chat as r41  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_agent, chat_facts  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402

_db = r31._db
NUTRI, CARDIO = r41.NUTRI, r41.CARDIO

C1_PESO = "El lunes me pesé en la farmacia y había subido cuatro kilos."
C1_JUEVES = ("Busco un jueves para nutrición en Valeria. El calendario dice que no atienden "
             "los jueves. ¿Hay algún jueves con turnos?")
CONSEJO = ("Gracias por contarme. Un cambio de peso así es algo bueno para comentar con tu "
           "médica o nutricionista en el próximo control.")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _un_jueves(desde):
    d = desde + timedelta(days=1)
    while d.weekday() != 3:
        d += timedelta(days=1)
    return d


class _Round42(r41._Round41):
    clave = "r42-conv"

    def _cancelled_cardiologia(self):
        """The live account: the same Wednesday 08:00 of Cardiología booked
        and cancelled three times, and a Thursday 08:00 cancelled once."""
        dias = (self.miercoles - self.hoy.date()).days
        for _ in range(3):
            db_booking.cancel(self._turno(CARDIO, "caps-norte", dias, "08:00"), actor="paciente")
        self.jueves = _un_jueves(self.miercoles)
        db_booking.cancel(self._turno(CARDIO, "caps-norte", (self.jueves - self.hoy.date()).days, "08:00"),
                          actor="paciente")

    def _de_la_cuenta(self, texto):
        """The lines of an answer that print one of the account's turnos."""
        return [r for r in texto.split("\n") if r.startswith("- ") and "Cardiología" in r]


# ---- F3: a statement gets no list of turnos ---------------------------------------------

class F3AStatementGetsNoTurnos(_Round42):

    def _peso(self, *guion):
        return self._turn_free({"servicio_id": NUTRI}, C1_PESO, *guion)

    def test_c1_step10_the_model_naming_a_cancelled_turno(self):
        self._cancelled_cardiologia()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._peso(_say(CONSEJO + f" Veo que tus turnos de Cardiología del {largo} a las 08:00 "
                                        "están cancelados."))
        self.assertNotIn("Cancelados y pasados", out["texto"])
        self.assertEqual(self._de_la_cuenta(out["texto"]), [], out["texto"])
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertIn("nutricionista", out["texto"])
        self.assertNotIn("08:00", out["texto"])

    def test_c1_step10_after_the_model_read_the_turnos(self):
        self._cancelled_cardiologia()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._peso(_call("my_requests"),
                         _say(CONSEJO + f" Tus turnos de Cardiología del {largo} a las 08:00 fueron "
                                        "cancelados."))
        self.assertNotIn("Cancelados y pasados", out["texto"])
        self.assertEqual(self._de_la_cuenta(out["texto"]), [], out["texto"])
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertIn("nutricionista", out["texto"])

    def test_a_question_about_them_still_gets_them_once(self):
        self._cancelled_cardiologia()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._turn_free({"servicio_id": NUTRI}, "¿Qué pasó con mis turnos de cardiología?",
                              _say(f"Tus turnos de Cardiología del {largo} a las 08:00 fueron cancelados."))
        filas = self._de_la_cuenta(out["texto"])
        self.assertTrue(filas, out["texto"])
        self.assertEqual(len(filas), len(set(filas)), out["texto"])

    def test_a_statement_is_told_from_a_question(self):
        for mensaje in (C1_PESO, "Me pesé en la farmacia y subí cuatro kilos."):
            self.assertTrue(chat_agent._a_statement(mensaje), mensaje)
        for mensaje in ("¿Qué pasó con mis turnos?", "Quiero un turno para el lunes",
                        "Tus turnos cancelados"):
            self.assertFalse(chat_agent._a_statement(mensaje), mensaje)


class F3TheRowsOnce(unittest.TestCase):

    def test_the_prose_block_prints_a_turno_once(self):
        dt = (date.today() + timedelta(days=9)).isoformat()
        fila = {"servicio": "Cardiología", "centro": "CAPS Norte", "cuando": "miércoles, 08:00",
                "estado_texto": "Cancelada por vos", "estado": "cancelada", "turno_dt": dt + "T08:00:00-03:00"}
        filas = [dict(fila, id=i) for i in (1, 2, 3)]
        largo = site_schedule.long_date(dt)
        _texto, bloque = chat_facts.own_rows_in_prose(
            f"Tu turno de Cardiología del {largo} a las 08:00 fue cancelado.", filas, "es")
        self.assertEqual(sum(1 for r in bloque.split("\n") if r.startswith("- ")), 1, bloque)


# ---- F4: the day asked first ------------------------------------------------------------

class F4TheDayAskedFirst(_Round42):

    def test_c1_step22_the_thursday_before_the_other_centre(self):
        self._cancelled_cardiologia()
        out = self._turn_free({"servicio_id": NUTRI}, C1_JUEVES,
                              _call("available_appointments", service_id=NUTRI, dia_semana=3),
                              _say("Si te sirve, puedo buscar Nutrición en otro centro."))
        texto = out["texto"]
        self.assertTrue(out.get("turnos"), out)
        self.assertIn("no tiene horarios libres", texto)
        self.assertIn("otro centro", texto)
        self.assertLess(texto.index("no tiene horarios libres"), texto.index("otro centro"), texto)
        # the announcing sentence stays right over the cards
        self.assertTrue(texto.rstrip().endswith(":"), texto)

    def test_the_lead_keeps_a_greeting_over_a_one_sentence_line(self):
        hecho = chat_facts._led_by("Jueves 10 de diciembre: los horarios libres de X:",
                                   "¡Hola! Te ayudo.", set(), "¡Hola! Te ayudo.")
        self.assertTrue(hecho.startswith("¡Hola!"), hecho)


if __name__ == "__main__":
    unittest.main()
