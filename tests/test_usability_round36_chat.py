"""Usability round 36: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-35: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database. The patient's messages are
the exact ones of the round's traces; every expected day is computed from
today (`chat_facts._period_days`), never a fixed date.

The theme stays: every day and time the patient reads comes from the same
slot list the booking uses. A message naming a centre of the catalog is a
booking question whatever else it says (J1); a model sentence naming a day of
the month no card shows goes (J2); a named week lists every day of it with
free times, Saturday included (J3); the weekdays ruled out stay out of every
later list, the search's own cards too (J6); «el primero …» with a weekday
and a part of the day is the code's proposal (J7); every confirm question
names the day and the time (J11).
"""
import unittest
from datetime import timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.modules.chat import chat_agent  # noqa: E402

_db = r31._db
_semana = r34._semana
_dias = r34._dias
_horas = r35._horas


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Round36(r35._Round35):
    clave = "r36-conv"


def _proposal_text(out):
    return str(out.get("texto") or "")


# ---- J1 + J2 + J7: c2, Spanish, signed in, pinamar --------------------------------

# Monday and Thursday afternoons (the agenda counts Sunday as 0)
_LUN_JUE_TARDE = {"cada_min": 20, "franjas": [{"dias": [4], "desde": "16:00", "hasta": "20:00"},
                                              {"dias": [1], "desde": "16:00", "hasta": "18:00"}]}
C2_MENSAJE = ("buenas, necesito un medico clinico en la salita de ostende para un control y que me "
              "renueve la receta de la presion. tenes algo para la semana siguiente? la que viene "
              "estoy de viaje")


class C2TheSalitaTheWeekTheFirst(_Round36):
    """c2 steps 5-19: the first message got the off-topic refusal (J1); the
    model's prose named a Monday after «la semana siguiente» with hours of its
    own (J2); «bueno dame el primero de la tarde del jueves» re-listed the
    Thursday (J7)."""

    def setUp(self):
        super().setUp()
        self._centros([
            {"slug": "hospital", "name": "Hospital", "address": "Calle 1 100", "phone": "011 4000-0001"},
            {"slug": "caps-ostende", "name": "CAPS Ostende", "address": "Avenida 3 200",
             "phone": "011 4000-0002"}])
        self._solo(
            {"id": "medicina-general-ostende", "nombre": "Medicina general", "centro": "caps-ostende",
             "modo": "solicitud", "agenda": _LUN_JUE_TARDE},
            {"id": "cardiologia-hospital", "nombre": "Cardiología", "centro": "hospital",
             "modo": "solicitud", "agenda": r31._TODOS})

    def _primer_turno(self):
        return self._say_turn(
            C2_MENSAJE,
            _call("search_services", query="medicina general"),
            _call("available_appointments", service_id="medicina-general-ostende",
                  periodo="week_after_next"),
            _say("¡Hola! En el CAPS Ostende hay Medicina general. Estos son los horarios libres:"))

    def test_j1_a_message_naming_a_centre_is_no_off_topic(self):
        self.assertFalse(chat_agent._out_of_scope(C2_MENSAJE))
        out = self._primer_turno()
        self.assertNotIn("Solo puedo ayudarte", out["texto"])
        self.assertTrue(out.get("turnos"), out)

    def test_j1_a_recipe_question_is_still_off_topic(self):
        self.assertTrue(chat_agent._out_of_scope("pasame una receta de torta de chocolate"))

    def test_j2_a_day_no_card_shows_never_reaches_the_patient(self):
        desde, hasta = _semana("week_after_next")
        lunes = hasta + timedelta(days=1)
        self._primer_turno()
        out = self._say_turn(
            "y a la mañana? a la tarde trabajo",
            _call("available_appointments", service_id="medicina-general-ostende", franja="morning"),
            _say(f"En el CAPS Ostende la Medicina general atiende a la mañana solo el lunes {lunes.day} "
                 "(día especial, de 08:00 a 12:00); el resto de la semana los turnos son a la tarde. "
                 "No necesitás orden médica y el turno queda confirmado al elegirlo.\n"
                 f"Si te sirve el lunes {lunes.day} de la semana siguiente, hay de 08:00."))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(desde <= d <= hasta for d in _dias(out)), sorted(_dias(out)))
        texto = out["texto"].lower()
        self.assertNotIn(f"lunes {lunes.day}", texto, out["texto"])
        self.assertNotIn("08:00", texto, out["texto"])
        self.assertIn("a la mañana", texto)

    def test_j7_the_first_is_named_by_the_catalog_phrase_in_a_row(self):
        from app.modules.chat import chat_slot_state
        self.assertTrue(chat_slot_state.first_named("bueno dame el primero de la tarde del jueves", "es"))
        self.assertTrue(chat_slot_state.first_named("¿la primera del jueves?", "es"))
        self.assertTrue(chat_slot_state.first_named("Can I have the earliest one on Thursday?", "en"))
        # an earlier time is no first slot (rounds 31-32 keep the list)
        self.assertFalse(chat_slot_state.first_named("¿hay algo más temprano?", "es"))

    def test_j7_the_first_of_the_thursday_afternoon_is_proposed_and_si_books_it(self):
        desde, _hasta = _semana("week_after_next")
        jueves = desde + timedelta(days=3)
        self._primer_turno()
        out = self._say_turn("bueno dame el primero de la tarde del jueves, salgo antes",
                             _call("available_appointments", service_id="medicina-general-ostende"),
                             _say("Estos son los horarios del jueves. ¿Te lo pido?"))
        self.assertIn("slot=" + jueves.isoformat() + "T16%3A00", out.get("human_confirmation") or "", out)
        self.assertIn("16:00", out["texto"])
        self.assertIn("jueves", out["texto"].lower())
        self._say_turn("sí")                                                  # the code books
        self.assertEqual(_horas("medicina-general-ostende"), ["16:00"])


# ---- J3 + J6 + J11: c5, Spanish, signed in, demo ------------------------------------

# Tuesday, Thursday and Saturday mornings (the agenda counts Sunday as 0)
_MAR_JUE_SAB = {"dias": [2, 4, 6], "desde": "08:30", "hasta": "11:30", "cada_min": 20}
C5_MENSAJE = ("hola, buen día. soy maestro y me estoy quedando sin voz, necesito una fonoaudióloga "
              "para mí. ¿tenés algo la semana que viene?")


class C5TheWholeWeekAndTheTuesdaysOut(_Round36):
    """c5 steps 9-21: the week's list dropped its Saturday (J3); «los martes no
    puedo» then «¿y a la tarde?» brought Tuesday back (J6); the proposal of
    «el primero de la mañana» of Saturday asked to confirm with no day and no
    time (J11)."""

    def setUp(self):
        super().setUp()
        self._centros([{"slug": "maternity", "name": "Maternity Center", "address": "Calle 2 200",
                        "phone": "011 4000-0003"}])
        self._solo({"id": "fono-maternity", "nombre": "Fonoaudiología", "centro": "maternity",
                    "modo": "solicitud", "agenda": _MAR_JUE_SAB})
        desde, _hasta = _semana("next_week")
        self.martes, self.jueves, self.sabado = (desde + timedelta(days=n) for n in (1, 3, 5))

    def test_j3_the_week_lists_every_day_saturday_included(self):
        out = self._say_turn(C5_MENSAJE,
                             _call("available_appointments", service_id="fono-maternity",
                                   periodo="next_week"),
                             _say("Estos son los turnos de la semana que viene:"))
        self.assertEqual(_dias(out), {self.martes, self.jueves, self.sabado}, out.get("turnos"))

    def test_j3_the_search_cards_list_every_day_too(self):
        out = self._say_turn(C5_MENSAJE, _call("search_services", query="fonoaudiología"),
                             _say("Estos son los turnos de la semana que viene:"))
        self.assertEqual(_dias(out), {self.martes, self.jueves, self.sabado}, out.get("turnos"))

    def _sin_martes(self):
        self._say_turn(C5_MENSAJE,
                       _call("available_appointments", service_id="fono-maternity", periodo="next_week"),
                       _say("Estos son los turnos de la semana que viene:"))
        out = self._say_turn("los martes no puedo")                    # the code answers
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn(self.martes, _dias(out))
        return out

    def test_j6_the_tuesday_stays_out_of_the_search_cards(self):
        self._sin_martes()
        out = self._say_turn("¿y a la tarde? a la mañana doy clases",
                             _call("search_services", query="fonoaudiología", horario=True),
                             _say("Fonoaudiología atiende martes, jueves y sábado de 8.30 a 11.30 h. "
                                  "Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(d.weekday() != 1 for d in _dias(out)), sorted(_dias(out)))

    def test_j6_the_tuesday_stays_out_of_the_afternoon_fallback(self):
        self._sin_martes()
        out = self._say_turn("¿y a la tarde? a la mañana doy clases",
                             _call("available_appointments", service_id="fono-maternity",
                                   franja="afternoon"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(d.weekday() != 1 for d in _dias(out)), sorted(_dias(out)))
        self.assertIn("a la tarde", out["texto"].split("\n")[0])

    def test_j11_the_confirm_question_names_the_day_and_the_time(self):
        self._sin_martes()
        out = self._say_turn(
            "bueno, el sábado entonces. ¿cuál es el primero de la mañana?",
            _call("available_appointments", service_id="fono-maternity", primero=True),
            _say(f"El primero del sábado {self.sabado.day} es a las 08:30. ¿Te lo reservo?"))
        self.assertIn("slot=" + self.sabado.isoformat() + "T08%3A30", out.get("human_confirmation") or "", out)
        pregunta = [l for l in out["texto"].split("\n") if "Confirmás" in l]
        self.assertTrue(pregunta, out["texto"])
        self.assertIn("08:30", pregunta[-1])
        self.assertIn("sábado", pregunta[-1].lower())
        self.assertIn(str(self.sabado.day), pregunta[-1])
        self._say_turn("sí")
        self.assertEqual(_horas("fono-maternity"), ["08:30"])


if __name__ == "__main__":
    unittest.main()
