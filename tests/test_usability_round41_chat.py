"""Usability round 41: the c1 conversation of the round, replayed turn by turn.

The same harness as rounds 31-40: `chat_agent.chat_full` with a scripted
model (`_call_chat`, so the PII scrub runs as in production) on a real test
database. Unlike the round 40 tests, the conversation is NOT a clean session:
an old chat about another service comes first, and the patient holds past
cancelled turnos of the page's service on the very date asked. Every date is
computed from today.

J3: «¿qué turnos hay?» on a service page, answered by the model with the
held-turnos lookup (`my_requests`), printed «No tenés turnos activos.» — a
question about the turnos there are, without a possessive, is a slot search
for the page's service.

J2: «El miércoles me tomé la presión y la tenía alta.» (a statement) got the
page service's Wednesday cards: the model searched, as the page's note told
it to, and the code printed the cards and its own «los horarios libres» line.
A message that asks nothing gets the model's words, never code-made cards.

J1: «¿Hay algo el miércoles 16?» on the same page after an hours answer: the
model answered with no search, restating times; the restated 08:00 matched
the patient's CANCELLED 08:00 turnos of that date, so the answer printed them
under «Cancelados y pasados», left a bare «1.» and asked «¿alguno de los dos?»
over nothing. A date asked on a service page is answered by the code with
that date's free slots of the page's service.
"""
import re
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_tools  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402

_db = r31._db

NUTRI = "nutricion-caps"
DIABETO = "diabetologia-caps"
CARDIO = "cardiologia-caps"
# Mondays and Wednesdays (the agenda counts Sunday as 0)
_LUNES_MIERCOLES = {"dias": [1, 3], "desde": "08:00", "hasta": "12:00", "cada_min": 30}
_SOLO_NUMERO = re.compile(r"^\s*(?:[*\-•]|\d+[.)])\s*$", re.M)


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


class _Round41(r34._Round34):
    clave = "r41-conv"

    def setUp(self):
        super().setUp()
        self._solo({"id": NUTRI, "nombre": "Nutrición", "centro": "caps-norte",
                    "modo": "solicitud", "agenda": _LUNES_MIERCOLES},
                   {"id": DIABETO, "nombre": "Diabetología", "centro": "caps-norte",
                    "modo": "solicitud", "agenda": _LUNES_MIERCOLES},
                   {"id": CARDIO, "nombre": "Cardiología", "centro": "caps-norte",
                    "modo": "solicitud", "agenda": _LUNES_MIERCOLES})
        self.miercoles = _un_miercoles()

    def _turn_free(self, pagina, texto, *guion):
        """A turn whose model may be called or not: the code may answer it."""
        self.model.guion = list(guion)
        return chat_agent.chat_full(self.usuario, texto, self.clave, "web", pagina=pagina)

    def _cancelled_on_the_wednesday(self):
        """Two past bookings of the page's service on the Wednesday at 08:00,
        both cancelled (the live account had them from earlier rounds)."""
        dias = (self.miercoles - self.hoy.date()).days
        for _ in range(2):
            rid = self._turno(CARDIO, "caps-norte", dias, "08:00")
            db_booking.cancel(rid, actor="paciente")

    def _old_chat_on_home(self):
        # the «charla vieja»: an earlier conversation about another service
        out = self._say_turn("¿Qué días atiende la nutricionista?",
                             _call("available_appointments", service_id=NUTRI, horario=True),
                             _say("Atiende lunes y miércoles."))
        self.assertTrue(out.get("turnos"), out)

    def _servicios(self, out):
        return {t.get("nombre") for t in out.get("turnos") or []}


# ---- the c1 sequence, whole -----------------------------------------------------------

class C1Replayed(_Round41):

    def _j3(self):
        return self._turn_free({"servicio_id": DIABETO}, "¿qué turnos hay?",
                               _call("my_requests"), _say("No tenés turnos activos."))

    def _j2(self):
        return self._turn_free({"servicio_id": CARDIO},
                               "El miércoles me tomé la presión y la tenía alta.",
                               _call("available_appointments", service_id=CARDIO),
                               _say("Si la tenías alta, conviene que te vea un cardiólogo. "
                                    "¿Te sentís bien ahora?"))

    def _lunes(self):
        return self._turn_free({"servicio_id": CARDIO}, "¿Atiende los lunes?",
                               _call("available_appointments", service_id=CARDIO, horario=True),
                               _say("Sí, atiende los lunes."))

    def _j1(self):
        largo = site_schedule.long_date(self.miercoles.isoformat())
        repite = (f"Sí, el {largo} hay estos horarios:\n"
                  f"1. {largo}, 08:00, Cardiología\n"
                  f"2. {largo}, 11:40, Cardiología\n"
                  "¿Querés alguno de los dos?")
        return self._turn_free({"servicio_id": CARDIO},
                               "¿Hay algo el miércoles " + str(self.miercoles.day) + "?",
                               _say(repite))

    def test_j3_what_turnos_are_there_is_a_slot_search_of_the_page(self):
        self._cancelled_on_the_wednesday()
        self._old_chat_on_home()
        out = self._j3()
        self.assertNotIn("No tenés turnos activos", out["texto"])
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Diabetología"}, out["turnos"])

    def test_j2_a_statement_gets_no_cards(self):
        self._cancelled_on_the_wednesday()
        self._old_chat_on_home()
        self._j3()
        out = self._j2()
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertNotIn("horarios libres", out["texto"])
        self.assertIn("cardiólogo", out["texto"])

    def test_j1_the_date_asked_gets_its_free_slots(self):
        self._cancelled_on_the_wednesday()
        self._old_chat_on_home()
        self._j3()
        self._j2()
        self._lunes()
        out = self._j1()
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Cardiología"}, out["turnos"])
        self.assertEqual(r34._dias(out), {self.miercoles}, sorted(r34._dias(out)))
        self.assertNotIn("Cancelados y pasados", out["texto"])
        self.assertIsNone(_SOLO_NUMERO.search(out["texto"]), out["texto"])
        self.assertNotIn("alguno de los dos", out["texto"])
        self.assertEqual(len(self.model.guion), 1, "the model was asked")


# ---- J3: the held list stays the held list ----------------------------------------------

class J3TheHeldListStays(_Round41):

    def test_my_turnos_on_a_service_page_is_the_held_list(self):
        self._old_chat_on_home()
        out = self._turn_free({"servicio_id": DIABETO}, "¿cuáles son mis turnos?",
                              _call("my_requests"), _say("No tenés turnos activos."))
        self.assertFalse(out.get("turnos"), out.get("turnos"))
        self.assertEqual(self.model.guion, [])

    def test_no_page_keeps_the_held_list(self):
        out = self._turn_free(None, "¿qué turnos hay?",
                              _call("my_requests"), _say("No tenés turnos activos."))
        self.assertFalse(out.get("turnos"), out.get("turnos"))


# ---- J2: a question still gets its cards -----------------------------------------------

class J2AQuestionStillSearches(_Round41):

    def test_a_question_for_the_day_still_gets_cards(self):
        self._old_chat_on_home()
        out = self._turn_free({"servicio_id": CARDIO}, "¿Hay turnos el miércoles?",
                              _call("available_appointments", service_id=CARDIO),
                              _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Cardiología"}, out["turnos"])

    def test_a_statement_with_a_slot_request_still_gets_cards(self):
        self._old_chat_on_home()
        out = self._turn_free({"servicio_id": CARDIO},
                              "Quiero un turno, el miércoles puedo.",
                              _call("available_appointments", service_id=CARDIO),
                              _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual(self._servicios(out), {"Cardiología"}, out["turnos"])

    def test_a_day_statement_is_a_statement(self):
        self.assertTrue(chat_agent._day_statement("El miércoles me tomé la presión y la tenía alta."))
        for mensaje in ("¿Hay algo el miércoles?", "Quiero un turno para el miércoles",
                        "Am Freitag kann ich nicht.", "Me duele la cabeza."):
            self.assertFalse(chat_agent._day_statement(mensaje), mensaje)


# ---- J1: the pieces --------------------------------------------------------------------

class J1ThePieces(_Round41):

    def test_a_cancelled_turno_is_not_named_by_a_bare_time(self):
        dt = f"{self.miercoles.isoformat()}T08:00:00-03:00"
        cerrada = {"turno_dt": dt, "servicio": "Cardiología", "estado": "cancelada"}
        largo = site_schedule.long_date(self.miercoles.isoformat())
        # with the code's cards of the date on screen (J1 is the code's
        # answer); without them a restated date names the row, open or
        # closed (code review of round 41, 5)
        self.assertFalse(chat_facts.names_own_row(f"1. {largo}, 08:00", cerrada, con_tarjetas=True))
        self.assertTrue(chat_facts.names_own_row(f"Tu turno del {largo}, 08:00 fue cancelado.", cerrada))

    def test_an_open_turno_is_still_named_by_its_date(self):
        dt = f"{self.miercoles.isoformat()}T08:00:00-03:00"
        abierta = {"turno_dt": dt, "servicio": "Cardiología", "estado": "aprobada"}
        largo = site_schedule.long_date(self.miercoles.isoformat())
        self.assertTrue(chat_facts.names_own_row(f"{largo}, 08:00", abierta))

    def test_a_bare_list_number_goes(self):
        limpio = chat_agent._strip_slot_restatements(
            "Hay estos horarios:\n1.\n2. Miércoles, 11:40\n¿Querés alguno?", [])
        self.assertIsNone(_SOLO_NUMERO.search(limpio), limpio)

    def test_a_cancelled_turno_of_another_service_is_not_held(self):
        dias = (self.miercoles - self.hoy.date()).days
        rid = self._turno(DIABETO, "caps-norte", dias, "09:00")
        db_booking.cancel(rid, actor="paciente")
        texto = "¿Hay algo el miércoles " + str(self.miercoles.day) + "?"
        self.assertFalse(chat_tools.about_a_held_turno(self.usuario, texto, CARDIO))


if __name__ == "__main__":
    unittest.main()
