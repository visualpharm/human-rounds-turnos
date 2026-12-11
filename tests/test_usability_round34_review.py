"""Code review of usability round 34: the defects of the round's slot search,
each replayed through the round 33-34 harness (`chat_agent.chat_full` with a
scripted model on a real test database) or read off the one helper it is.

1-2. A day is ruled out only by the patient's refusal of it, never by a
     question («¿No hay nada el lunes?»), and «tampoco» / «neither» / «auch
     nicht» rule it out in every shipped language.
3.   A weekday named after a slot answer is a new slot search only when the
     message is about availability: «Cancelá mi turno del lunes» goes to the
     model.
4.   Days ruled out that leave nothing free say so, over the nearest cards,
     never «nothing for now».
5.   An empty period is said first even when the code drops the model's text.
6.   The booking-limit lead is for the person the search is for.
7.   An unknown age fits an age range, so the person of a code proposal is
     ambiguous when a dependent fits too.
8.   «Earlier» never filters through a period it has left.
9.   «el de la mañana» is the morning, not tomorrow, in `_restates`.
"""
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_accounts, db_booking, db_slots  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_slot_state, chat_tools  # noqa: E402

_db = r31._db
_dias = r34._dias


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _hasta(weekday, hoy):
    """Days from `hoy` to the next `weekday` (Python), at least one."""
    return (weekday - hoy.weekday() - 1) % 7 + 1


# ---- 1 + 2: what rules a day out ----------------------------------------------------

class F1F2WhatRulesADayOut(unittest.TestCase):

    def test_a_question_with_a_negation_asks_for_the_day(self):
        for frase in ("¿No hay nada el lunes?", "¿el lunes no tenés nada?", "Is there nothing on Monday?",
                      "Gibt es am Montag nichts?"):
            with self.subTest(frase=frase):
                pedidos, fuera = chat_slot_state.weekdays_of(frase)
                self.assertEqual(pedidos, [0])
                self.assertEqual(fuera, set())

    def test_a_refusal_still_rules_the_day_out(self):
        for frase in ("el viernes no puedo", "El jueves no puedo, ¿hay algo el viernes?",
                      "Am Freitag kann ich nicht."):
            with self.subTest(frase=frase):
                self.assertIn(4 if "jueves" not in frase else 3, chat_slot_state.weekdays_of(frase)[1])
        self.assertEqual(chat_slot_state.weekdays_of("El jueves no puedo, ¿hay algo el viernes?")[0], [4])

    def test_neither_rules_the_day_out_in_every_language(self):
        for lang, frase in (
                ("es", "El lunes tampoco puedo"),
                ("en", "Neither on Monday."),
                ("en", "Nor Monday."),
                ("de", "Am Montag auch nicht."),
                ("fr", "Lundi non plus."),
                ("it", "Nemmeno lunedì."),
                ("it", "Neanche il lunedì."),
                ("pt", "Segunda-feira também não."),
                ("pt", "Segunda-feira tampouco."),
                # ru: v ponedelnik tozhe ne mogu; uk: u ponedilok tezh ne mozhu
                ("ru", "\u0412 \u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a "
                       "\u0442\u043e\u0436\u0435 \u043d\u0435 \u043c\u043e\u0433\u0443"),
                ("uk", "\u0423 \u043f\u043e\u043d\u0435\u0434\u0456\u043b\u043e\u043a "
                       "\u0442\u0435\u0436 \u043d\u0435 \u043c\u043e\u0436\u0443"),
                ("ja", "月曜日もだめです"),
                ("zh", "星期一也不行")):
            with self.subTest(lang=lang, frase=frase):
                pedidos, fuera = chat_slot_state.weekdays_of(frase)
                self.assertEqual(pedidos, [])
                self.assertEqual(fuera, {0})


class F1F2Conversation(r34._Round34):

    def _primero(self):
        out = self._say_turn("Quiero turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(_dias(out), out)

    def test_a_question_about_monday_brings_monday(self):
        self.clave = "r34r-f1"
        self._primero()
        out = self._say_turn("¿No hay nada el lunes?")              # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {0}, out.get("texto"))
        self.assertNotIn(0, chat_slot_state.load("web", self.clave).get("excluidos") or [])

    def test_monday_neither_after_friday(self):
        self.clave = "r34r-f2"
        self._primero()
        self._say_turn("el viernes no puedo")
        out = self._say_turn("El lunes tampoco puedo")              # the code answers
        dias = {d.weekday() for d in _dias(out)}
        self.assertTrue(dias, out)
        self.assertFalse(dias & {0, 4}, out.get("texto"))


# ---- 3: a weekday about something else goes to the model -------------------------------

class F3NotEveryWeekdayIsASlotSearch(r34._Round34):

    def _primero(self):
        out = self._say_turn("Quiero turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(_dias(out), out)

    def test_cancel_my_monday_turno_is_for_the_model(self):
        self.clave = "r34r-f3a"
        self._primero()
        out = self._say_turn("Cancelá mi turno del lunes", _say("¿Cuál de tus turnos querés cancelar?"))
        self.assertFalse(out.get("turnos"), out)
        self.assertIn("cancelar", out["texto"])

    def test_what_to_bring_to_my_monday_turno_is_for_the_model(self):
        self.clave = "r34r-f3b"
        self._primero()
        out = self._say_turn("Mi turno es el lunes, ¿qué tengo que llevar?",
                             _say("Llevá tu DNI y la orden."))
        self.assertFalse(out.get("turnos"), out)
        self.assertIn("DNI", out["texto"])

    def test_the_day_of_a_held_turno_names_that_turno(self):
        self.clave = "r34r-f3c"
        hoy = self.hoy.date()
        self._turno("medicina-general-caps", "caps-norte", _hasta(0, hoy), "10:00")
        self._primero()
        out = self._say_turn("Cancelá el turno del lunes", _say("¿Querés cancelar el turno del lunes?"))
        self.assertFalse(out.get("turnos"), out)

    def test_a_follow_up_about_a_day_is_still_the_code(self):
        self.clave = "r34r-f3d"
        self._primero()
        out = self._say_turn("¿y el lunes?")                         # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {0}, out.get("texto"))


# ---- 4: every day ruled out ---------------------------------------------------------

class F4EveryDayRuledOut(r34._Round34):

    def test_the_nearest_ones_stay_when_the_days_ruled_out_leave_nothing(self):
        self.clave = "r34r-f4"
        # (not «Clínica médica»: the catalog shows that one as «Medicina General»)
        self._servicios({"id": "solo-lunes", "nombre": "Traumatología", "centro": "caps-norte",
                         "modo": "solicitud", "agenda": dict(r31._TODOS, dias=[1])})
        out = self._say_turn("Quiero turno de traumatología",
                             _call("available_appointments", service_id="solo-lunes"),
                             _say("Estos son los horarios libres:"))
        self.assertEqual({d.weekday() for d in _dias(out)}, {0}, out)
        out = self._say_turn("el lunes no puedo")                    # the code answers
        self.assertTrue(out.get("turnos"), out)                      # they are still free
        self.assertNotIn("por ahora", out["texto"])
        self.assertIn("lunes", out["texto"].lower())
        self.assertIn("Traumatología", out["texto"])


# ---- 5: an empty period leads whatever else the code drops ----------------------------

class F5TheEmptyPeriodLeads(r34._Round34):

    def setUp(self):
        super().setUp()
        hoy = self.hoy.date()
        domingo = hoy + timedelta(days=13 - hoy.weekday())
        cerrado = {"tipo": "cerrado", "desde_fecha": hoy.isoformat(), "hasta_fecha": domingo.isoformat()}
        self._servicios({"id": "clinica-caps", "nombre": "Clínica médica", "centro": "caps-norte",
                         "modo": "solicitud", "agenda": dict(r31._TODOS, excepciones=[cerrado])})
        self.despues = domingo

    def test_a_denial_dropped_keeps_the_period_line_first(self):
        self.clave = "r34r-f5a"
        out = self._say_turn(
            "Quiero un turno de clínica médica la semana que viene",
            _call("available_appointments", service_id="clinica-caps", periodo="next_week"),
            _say("El lunes no tengo nada. Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(t["dia"] > self.despues.isoformat() for t in out["turnos"]))
        self.assertTrue(out["texto"].startswith("No hay horarios libres la semana que viene."), out["texto"])

    def test_the_limit_lead_keeps_the_period_line(self):
        self.clave = "r34r-f5b"
        self._turno("clinica-caps", "caps-norte", 20, "14:40")
        out = self._say_turn(
            "Quiero otro turno de clínica médica la semana que viene",
            _call("available_appointments", service_id="clinica-caps", periodo="next_week"),
            _say("Estos son los horarios libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertIn("14:40", out["texto"].split("\n")[0])
        self.assertIn("No hay horarios libres la semana que viene.", out["texto"])


# ---- 6: the limit is the searched person's --------------------------------------------

class F6TheLimitOfThePersonSearchedFor(r34._Round34):

    def setUp(self):
        super().setUp()
        db_slots.save_dependent(r31.PATIENT["dni"], r31.CHILD["dni"], r31.CHILD["nombre"],
                                r31.CHILD["apellido"], r31.CHILD["nacimiento"], r31.CHILD["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, r31.PATIENT["dni"], r31.CHILD["dni"])

    def test_the_holders_turno_is_no_limit_for_the_child(self):
        self.clave = "r34r-f6a"
        self._turno("medicina-general-caps", "caps-norte", 3, "10:00")
        out = self._say_turn(
            "turnos de medicina general para mi hijo",
            _call("available_appointments", service_id="medicina-general-caps"),
            _say("Estos son los horarios libres para tu hijo:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("Ya tenés", out["texto"])
        self.assertNotIn("10:00", out["texto"].split("\n")[0])

    def test_the_model_naming_the_child_is_the_child(self):
        self.clave = "r34r-f6b"
        self._turno("medicina-general-caps", "caps-norte", 3, "10:00")
        out = self._say_turn(
            "general medicine appointments for my son",
            _call("available_appointments", service_id="medicina-general-caps",
                  patient_dni=r31.CHILD["dni"]),
            _say("Here are the free times:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("10:00", out["texto"].split("\n")[0])

    def test_the_childs_own_turno_is_its_limit(self):
        self.clave = "r34r-f6c"
        self._turno("medicina-general-caps", "caps-norte", 3, "11:40", quien=r31.CHILD,
                    solicitante=r31.PATIENT["dni"])
        out = self._say_turn(
            "turnos de medicina general para mi hijo",
            _call("available_appointments", service_id="medicina-general-caps"),
            _say("Estos son los horarios libres para tu hijo:"))
        self.assertIn("11:40", out["texto"].split("\n")[0])


# ---- 7: an unknown age fits -------------------------------------------------------------

_SIN_EDAD = {"dni": "27444666", "nombre": "Sinfecha", "apellido": "Ronda", "nacimiento": None,
             "sexo": "F", "contacto": "wa:11-6666"}


class F7AnUnknownAgeFits(r34._Round34):

    def setUp(self):
        super().setUp()
        if not db_accounts.get_user(_SIN_EDAD["dni"]):
            db_accounts.create_user(_SIN_EDAD["dni"], _SIN_EDAD["nombre"], _SIN_EDAD["apellido"],
                                    None, _SIN_EDAD["sexo"], _SIN_EDAD["contacto"], "x" * 24)
        self.usuario = dict(_SIN_EDAD)
        hoy = date.today()
        self.hija = {"dni": "51444666", "nombre": "Hija", "apellido": "Ronda",
                     "nacimiento": date(hoy.year - 15, 1, 1).isoformat(), "sexo": "F"}
        db_slots.save_dependent(_SIN_EDAD["dni"], self.hija["dni"], self.hija["nombre"], self.hija["apellido"],
                                self.hija["nacimiento"], self.hija["sexo"], "hija")
        self.addCleanup(db_slots.delete_dependent, _SIN_EDAD["dni"], self.hija["dni"])
        self._servicios({"id": "gineco-caps", "nombre": "Ginecología", "centro": "caps-norte",
                         "modo": "solicitud", "edad": {"min": 12},
                         "agenda": dict(r31._TODOS, desde="08:00", hasta="12:00")})

    def test_the_person_is_not_clear(self):
        self.assertIsNone(chat_agent._person_of_the_service(self.usuario, "gineco-caps"))

    def test_the_holder_alone_is_the_holder(self):
        db_slots.delete_dependent(_SIN_EDAD["dni"], self.hija["dni"])
        self.assertEqual(chat_agent._person_of_the_service(self.usuario, "gineco-caps"),
                         {"service_id": "gineco-caps"})

    def test_no_code_proposal_for_the_daughter(self):
        self.clave = "r34r-f7"
        out = self._say_turn(
            "quiero un turno de ginecología",
            _call("available_appointments", service_id="gineco-caps", periodo="tomorrow"),
            _say("Estos son los horarios libres:"))
        self.assertIn("08:00", {t["hora"] for t in out.get("turnos") or []}, out)
        out = self._say_turn("¿cuál es el primero?",
                             _say("El más temprano es mañana a las 08:00. ¿Te reservo el de mañana a las 08:00?"))
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertEqual([r for r in db_booking.list_by_dni(self.hija["dni"])
                          if r.get("servicio_id") == "gineco-caps"], [])


# ---- 8: «earlier» leaves the period it has left ------------------------------------------

class F8EarlierLeavesThePeriod(r34._Round34):

    def test_earlier_than_next_week_is_this_week(self):
        self.clave = "r34r-f8a"
        desde, _hasta_ = r34._semana("next_week")
        out = self._say_turn(
            "Quiero turno de cardiología la semana que viene",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week"),
            _say("Estos son los horarios libres:"))
        self.assertTrue(all(d >= desde for d in _dias(out)), out)
        out = self._say_turn(
            "¿hay algo antes?",
            _call("available_appointments", service_id="cardiologia-hospital", antes=True),
            _say("Sí, hay antes:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(d < desde for d in dias), sorted(dias))
        self.assertNotIn("No hay horarios libres", out["texto"])
        self.assertIsNone(chat_slot_state.load("web", self.clave).get("periodo"))

    def test_any_period_clears_the_saved_one(self):
        self.clave = "r34r-f8b"
        desde, _hasta_ = r34._semana("next_week")
        self._say_turn(
            "Quiero turno de cardiología la semana que viene",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week"),
            _say("Estos son los horarios libres:"))
        self.assertIn("any", next(t for t in chat_tools.TOOLS if t["name"] == "available_appointments")
                      ["inputSchema"]["properties"]["periodo"]["enum"])
        out = self._say_turn(
            "¿y cuándo es el primero que haya?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="any"),
            _say("Estos son los horarios libres:"))
        dias = _dias(out)
        self.assertTrue(dias and min(dias) < desde, sorted(dias))
        self.assertIsNone(chat_slot_state.load("web", self.clave).get("periodo"))


# ---- 9: the morning is not tomorrow --------------------------------------------------------

class F9TheMorningIsNotTomorrow(unittest.TestCase):

    def _propuesta(self):
        manana = chat_tools._hoy_local() + timedelta(days=1)
        return {"args": {"date": manana.isoformat(), "time": "08:00"}}

    def test_the_morning_one_is_no_restatement_of_tomorrow(self):
        for frase in ("¿Te reservo el de la mañana a las 08:00?", "¿Te reservo uno por la mañana a las 08:00?"):
            with self.subTest(frase=frase):
                self.assertFalse(chat_agent._restates(frase, self._propuesta()))

    def test_tomorrows_one_still_is(self):
        for frase in ("¿Te reservo el de mañana a las 08:00?", "¿Te reservo mañana a la mañana a las 08:00?"):
            with self.subTest(frase=frase):
                self.assertTrue(chat_agent._restates(frase, self._propuesta()))

    def test_the_period_reading_agrees(self):
        self.assertEqual(chat_facts._period_asked("el de mañana a las 08:00"), "tomorrow")
        self.assertIsNone(chat_facts._period_asked("el de la mañana"))


if __name__ == "__main__":
    unittest.main()
