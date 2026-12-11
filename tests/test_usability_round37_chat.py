"""Usability round 37: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-36: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database. The patient's messages are
the exact ones of the round's traces; every expected day is computed from
today (`chat_facts._period_days`), never a fixed date.

The theme stays: every day and time the patient reads comes from the same
slot list the booking uses. At the booking limit the first answer says whose
turno it is and the proposal moves that turno, never a confirm the booking
then refuses (J2); «¿y a la tarde?» keeps every allowed day of the week named
(J3); the one-slot proposal is headed «El primero de la tarde del sábado …:
14:00.» (J6); «dame el primero que tengas» proposes the first free slot (P1).
"""
import unittest
from datetime import timedelta

import _env  # noqa: E402,F401
import _clock  # noqa: E402
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import clock as core_clock  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_slot_state  # noqa: E402

_db = r31._db
_semana = r34._semana
_dias = r34._dias
_horas = r35._horas


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


# every day 08:00-20:00, as the demo's Medicina general (the agenda counts Sunday as 0)
_TODA_LA_SEMANA = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "08:00", "hasta": "20:00", "cada_min": 20}
SID = "medicina-general-riverside"
# a Wednesday, 10:00 in Buenos Aires. Far ahead of the real day on purpose: the limit counts the
# held turno against the database's own now(), which this freeze cannot move, so the turno the
# round holds «tomorrow» must still be in the future for the database.
AHORA = "2031-06-04T13:00:00Z"
C5_MENSAJE = ("Hola, buen día. Necesito un médico clínico en Riverside Clinic para un control general. "
              "¿Qué tenés la semana que viene?")


class _Round37(r35._Round35):
    clave = "r37-conv"

    def setUp(self):
        # the periods («la semana que viene») and the held turno's day are read from today: freeze the
        # application's clock so the round replays the same on every weekday
        _clock.freeze(self, AHORA)
        super().setUp()
        self.hoy = core_clock.now().replace(second=0, microsecond=0)
        self._centros([{"slug": "riverside", "name": "Riverside Clinic", "address": "Station St. 456",
                        "phone": "011 4000-0005"}])
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside",
                    "modo": "solicitud", "agenda": _TODA_LA_SEMANA})
        self.desde, self.hasta = _semana("next_week")
        self.sabado = self.desde + timedelta(days=5)
        self.domingo = self.desde + timedelta(days=6)

    def _primero(self):
        return self._say_turn(C5_MENSAJE, _call("search_services", query="medicina general"),
                              _call("available_appointments", service_id=SID, periodo="next_week"),
                              _say("¡Hola! En Riverside Clinic hay Medicina general. Estos son los horarios:"))

    def _sin_lunes_ni_miercoles(self):
        self._primero()
        out = self._say_turn("Los lunes y los miércoles no puedo")       # the code answers
        self.assertTrue(out.get("turnos"), out)
        return out

    def _tarde(self, *guion):
        return self._say_turn("¿Y a la tarde? A la mañana estoy ocupado", *guion)

    def _el_primero_del_sabado(self):
        return self._say_turn("Dame el primero de la tarde del sábado",
                              _call("available_appointments", service_id=SID),
                              _say("Estos son los horarios del sábado. ¿Te lo pido?"))


# ---- J3: the afternoon keeps the week's Saturday and Sunday --------------------------

class J3TheAfternoonKeepsTheWholeWeek(_Round37):
    """c5 steps: «la semana que viene», «los lunes y los miércoles no puedo»,
    «¿y a la tarde?» listed Tue, Thu and Fri afternoons only."""

    def _esperados(self):
        return {self.desde + timedelta(days=n) for n in (1, 3, 4, 5, 6)}

    def test_the_afternoon_answer_lists_saturday_and_sunday(self):
        self._sin_lunes_ni_miercoles()
        out = self._tarde(_call("available_appointments", service_id=SID, franja="afternoon"),
                          _say("Decime cuál te va bien y lo pedimos."))
        self.assertEqual(_dias(out), self._esperados(), sorted(_dias(out)))
        self.assertTrue(all(str(t.get("hora")) >= "13:00" for t in out["turnos"]), out["turnos"])

    def test_the_afternoon_search_cards_list_saturday_and_sunday(self):
        self._sin_lunes_ni_miercoles()
        out = self._tarde(_call("search_services", query="medicina general", horario=True),
                          _say("Decime cuál te va bien y lo pedimos."))
        self.assertEqual(_dias(out), self._esperados(), sorted(_dias(out)))

    def test_the_models_weekday_calls_keep_the_weekend(self):
        """c5 step 14: the answer carried «Tus turnos activos» and two cards of
        Tuesday, two of Thursday, one of Friday — the model's own weekday per
        call (four calls, the turn's most), the weekend never asked."""
        self._sin_lunes_ni_miercoles()
        out = self._tarde(_call("my_requests"),
                          _call("available_appointments", service_id=SID, franja="afternoon", dia_semana=1),
                          _call("available_appointments", service_id=SID, franja="afternoon", dia_semana=3),
                          _call("available_appointments", service_id=SID, franja="afternoon", dia_semana=4),
                          _say("Decime cuál te va bien y lo pedimos."))
        self.assertEqual(_dias(out), self._esperados(), sorted(_dias(out)))

    def test_a_weekday_the_patient_names_is_still_that_day(self):
        self._sin_lunes_ni_miercoles()
        out = self._say_turn("¿Y el jueves a la tarde?")                # the code answers
        self.assertEqual(_dias(out), {self.desde + timedelta(days=3)}, sorted(_dias(out)))

    def test_the_afternoon_at_the_limit_lists_saturday_and_sunday(self):
        self._turno(SID, "riverside", 1, "08:00")
        self._sin_lunes_ni_miercoles()
        out = self._tarde(_call("available_appointments", service_id=SID, franja="afternoon"),
                          _say("Decime cuál te va bien y lo pedimos."))
        self.assertTrue({self.sabado, self.domingo} <= _dias(out), sorted(_dias(out)))


# ---- J6: one slot is «El primero de la tarde del sábado …: 14:00.» --------------------

class J6TheFirstIsOnePhrase(_Round37):

    def test_the_first_of_the_saturday_afternoon_is_one_phrase(self):
        self._sin_lunes_ni_miercoles()
        out = self._el_primero_del_sabado()
        primera = out["texto"].split("\n")[0]
        self.assertIn("El primero de la tarde del sábado " + str(self.sabado.day), primera, out["texto"])
        self.assertIn("13:00", primera)
        self.assertNotIn("horarios libres", out["texto"])
        self.assertIn("slot=" + self.sabado.isoformat() + "T13%3A00", out.get("human_confirmation") or "", out)


# ---- J2: at the limit the proposal moves the held turno --------------------------------

class J2TheLimitIsAChange(_Round37):
    """c5: Medicina general held tomorrow 08:00; the chat offered next week's
    slots with no word of it, asked «¿Confirmás…?» for Saturday, and «Sí»
    answered the limit; «Confirmar» asked the same question again."""

    def setUp(self):
        super().setUp()
        self.held = self._turno(SID, "riverside", 1, "08:00")

    def test_the_first_answer_says_the_held_turno(self):
        out = self._primero()
        self.assertIn("Ya tenés tu turno de Medicina general", out["texto"])
        self.assertIn("08:00", out["texto"].split("\n")[0])

    def test_the_first_of_saturday_is_a_change_and_si_moves_it(self):
        self._sin_lunes_ni_miercoles()
        out = self._el_primero_del_sabado()
        self.assertNotIn("¿Confirmás la solicitud", out["texto"])
        # round 38, J1: the limit's sentence names the held turno, then the
        # short «¿Lo cambio al …?» under it
        pregunta = [l for l in out["texto"].split("\n") if "¿Lo cambio al" in l]
        self.assertTrue(pregunta, out["texto"])
        self.assertIn("08:00", out["texto"].split("\n")[0])      # the held one
        self.assertIn("13:00", pregunta[-1])                     # the new one
        self.assertIn("sábado " + str(self.sabado.day), pregunta[-1].lower())
        out = self._say_turn("Sí")                                # the code moves it
        self.assertNotIn("Se puede tener uno por vez", out["texto"])
        self.assertIn("13:00", out["texto"])
        self.assertEqual(_horas(SID), ["13:00"])
        fila = db_booking.get_booking_request(self.held)
        self.assertEqual(str(fila.get("turno_dt").date() if hasattr(fila.get("turno_dt"), "date")
                             else fila.get("turno_dt"))[:10], self.sabado.isoformat())


# ---- P1: «dame el primero que tengas» is the first slot --------------------------------

class P1TheFirstYouHave(_Round37):

    def test_the_three_phrases(self):
        self.assertTrue(chat_slot_state.first_named("dame el primero que tengas", "es"))
        self.assertFalse(chat_slot_state.first_named("es la primera vez que voy al médico", "es"))
        self.assertFalse(chat_slot_state.first_named("el primero no me sirve", "es"))

    def test_the_first_you_have_is_proposed(self):
        self._primero()
        out = self._say_turn("dame el primero que tengas",
                             _call("available_appointments", service_id=SID),
                             _say("Estos son los horarios libres. ¿Cuál te queda mejor?"))
        self.assertTrue(out.get("human_confirmation"), out)
        self.assertEqual(len(out.get("turnos") or []), 1, out.get("turnos"))


# ---- P2: a child's walk-in reads the children's window --------------------------------

# the c3 sign: two mornings for children, two for everyone
DENTAL = ("Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); "
          "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h")
DENTAL_SID = "odontologia-riverside"
HIJO = {"dni": "57111222", "nombre": "Tomi", "apellido": "Ronda", "sexo": "M", "vinculo": "hijo"}


class P2TheChildsWindow(_Round37):
    """Owner's addition: «el dentista para mi hijo» read every group's window
    («Hoy de 8 a 11:30; Lun 7 de 8 a 11:30 (odontopediatría)»), the adults'
    first. The person's age — the one the model reads from the sentence
    (`patient_age`) or the dependent the search is for — goes into the one
    walk-in reading, which then gives the children's group alone."""

    def setUp(self):
        super().setUp()
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside",
                    "modo": "solicitud", "agenda": _TODA_LA_SEMANA},
                   {"id": DENTAL_SID, "nombre": "Odontología", "centro": "riverside",
                    "modo": "walkin", "horario": DENTAL})
        from app.patient_web import site_listing_render
        self.chico = site_listing_render.walkin_state(DENTAL, nota="odontopediatría")["texto"]
        self.todos = site_listing_render.walkin_state(DENTAL)["texto"]
        self.assertNotEqual(self.chico, self.todos)

    def _visto(self):
        return self.model.vistos[-1]

    def test_the_age_the_model_reads_picks_the_childrens_window(self):
        self.usuario = None
        self._say_turn("Hola, necesito el dentista para mi hijo de 6 años, ¿cuándo atienden?",
                       _call("search_services", query="odontología", patient_age=6),
                       _say("Odontología atiende por orden de llegada."))
        self.assertIn(self.chico, self._visto())
        self.assertNotIn(self.todos, self._visto())

    def test_the_dependent_the_search_is_for_picks_the_childrens_window(self):
        from datetime import date

        from app.core import db_slots
        hoy = core_clock.today()
        db_slots.save_dependent(self.usuario["dni"], HIJO["dni"], HIJO["nombre"], HIJO["apellido"],
                                date(hoy.year - 6, 1, 1), HIJO["sexo"], HIJO["vinculo"])
        self.addCleanup(db_slots.delete_dependent, self.usuario["dni"], HIJO["dni"])
        self._say_turn("Hola, ¿cuándo atiende el dentista para mi hijo?",
                       _call("search_services", query="odontología"),
                       _say("Odontología atiende por orden de llegada."))
        self.assertIn(self.chico, self._visto())
        self.assertNotIn(self.todos, self._visto())

    def test_an_adult_still_reads_every_groups_window(self):
        self._say_turn("Hola, ¿cuándo atiende el dentista?",
                       _call("search_services", query="odontología", patient_age=40),
                       _say("Odontología atiende por orden de llegada."))
        self.assertIn(self.todos, self._visto())


class P2OneChildrensRule(unittest.TestCase):
    """The chat and the search read «a children's group» by the same rule:
    hours_parse.CHILDREN_NOTE is search.mjs's DE_CHICOS, character for character."""

    def test_the_python_rule_is_the_search_rule(self):
        import os
        import re

        from app.core import hours_parse
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, "static", "platform", "search.mjs"), encoding="utf-8") as f:
            fuente = f.read()
        js = re.search(r"var DE_CHICOS = /(.+)/;", fuente)
        self.assertIsNotNone(js)
        self.assertEqual(hours_parse.CHILDREN_NOTE.pattern, js.group(1))


if __name__ == "__main__":
    unittest.main()
