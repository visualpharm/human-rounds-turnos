"""Usability round 34: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-33: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database, with the account actions
between the turns made through the domain. The patient's messages are the
exact ones of the round's traces; every expected day is computed from today
(`chat_facts._period_days`), never a fixed date.

The theme of the round: what the patient reads comes from the same filtered
list the booking uses, computed once — the days ruled out stay out (J3), the
period asked is the period of the cards (J6, J7), a weekday asked is answered
from that weekday's slots by the code (J5, J2), a centre named restricts the
search (J1), the model's one-slot question is the proposal (J8), and a card's
accessible name is one whole phrase (J9).
"""
import json
import os
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round32_chat as r32  # noqa: E402
import test_usability_round33_chat as r33  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking, db_slots  # noqa: E402
from app.modules.chat import chat_facts, chat_tools  # noqa: E402
from app.patient_web import catalog, site_base  # noqa: E402
from app.modules.turnos import slot_holds  # noqa: E402

_db = r31._db


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _semana(clave):
    """(first day, last day) of a period, from today in the installation."""
    return chat_facts._period_days(clave, chat_tools._hoy_local())


def _dias(out):
    """The days of the slot cards an answer printed."""
    return {date.fromisoformat(str(t.get("dia"))[:10]) for t in out.get("turnos") or []}


class _Round34(r33._Round33):
    clave = "r34-conv"

    def _centros(self, centros):
        with open(os.path.join(self._tmp, "webdata", "centros-salud.json"), "w", encoding="utf-8") as f:
            json.dump({"centros": centros}, f)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()

    def _solo(self, *servicios):
        """Only these services in the catalog."""
        with open(os.path.join(self._tmp, "webdata", "servicios.json"), "w", encoding="utf-8") as f:
            json.dump({"servicios": list(servicios)}, f)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()


# ---- J3 + J6: c6, German, signed out ------------------------------------------------

class C6RuledOutDaysStayOut(_Round34):
    """c6 steps 3-12: «nächste Woche» listed tomorrow (J6); «Am Freitag kann
    ich nicht.» filtered one answer, and «Ja, oder geht es auch früher?»
    brought Friday back and dropped Wednesday (J3)."""

    def test_c6_replayed(self):
        self.usuario = None
        self.clave = "r34-c6"
        desde, hasta = _semana("next_week")
        out = self._say_turn(
            "Guten Tag, ich möchte eine Beratung zur Verhütung in der Riverside Clinic. "
            "Gibt es nächste Woche einen Termin?",
            _call("available_appointments", service_id="cardiologia-hospital"),
            _say("Ja, nächste Woche gibt es freie Termine:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        # J6: the period's cards start on the period's first day
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))

        out = self._say_turn("Am Freitag kann ich nicht.")       # the code answers
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertNotIn(4, {d.weekday() for d in dias}, sorted(dias))
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))

        out = self._say_turn("Und am Mittwoch?")                 # the code answers
        self.assertEqual(_dias(out), {desde + timedelta(days=2)}, out.get("texto"))

        out = self._say_turn(
            "Ja, oder geht es auch früher?",
            _call("available_appointments", service_id="cardiologia-hospital", antes=True),
            _say("Ja, es gibt auch frühere Termine:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        # earlier than the Wednesday shown, next week, never the Friday ruled out
        self.assertTrue(all(desde <= d < desde + timedelta(days=2) for d in dias), sorted(dias))
        self.assertNotIn(4, {d.weekday() for d in dias})


# ---- J3 + J2: c1, Spanish, signed in ------------------------------------------------

class C1TheMondayAfterTheFriday(_Round34):
    """c1 steps 14-27: «el viernes no puedo», then «¿y el lunes?» reprinted
    Friday (J3); «¿me anotás también otro para el miércoles…?» over a service
    that does not attend on Wednesdays got «no tengo horarios concretos de
    ese día» above the Tuesday cards (J2)."""

    def test_the_friday_ruled_out_stays_out(self):
        out = self._say_turn("Quiero turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(_dias(out), out)
        out = self._say_turn("el viernes no puedo")
        self.assertNotIn(4, {d.weekday() for d in _dias(out)}, out.get("texto"))
        self.assertTrue(_dias(out), out)
        out = self._say_turn("¿y el lunes?")
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertEqual({d.weekday() for d in dias}, {0}, out.get("texto"))
        out = self._say_turn("¿me anotás también otro para el miércoles, así le llevo los análisis?")
        dias = _dias(out)
        self.assertEqual({d.weekday() for d in dias}, {2}, out.get("texto"))

    def test_no_sentence_denies_a_day_the_cards_have(self):
        self._servicios({"id": "sin-miercoles", "nombre": "Clínica médica", "centro": "caps-norte",
                         "modo": "solicitud", "agenda": r33._agenda_sin(2)})
        out = self._say_turn(
            "¿me anotás también otro para el miércoles, así le llevo los análisis?",
            _call("available_appointments", service_id="sin-miercoles"),
            _say("En Clínica médica en CAPS Norte no hay turnos de miércoles disponibles en este "
                 "momento. Lo más cercano a un miércoles es el martes, que se atiende además de "
                 "08:00 a 14:00, pero no tengo horarios concretos de ese día para ofrecerte ahora."))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("no tengo horarios", out["texto"])
        self.assertNotIn(2, {d.weekday() for d in _dias(out)})


# ---- J5 + J6 + J7: c5, English, signed in -------------------------------------------

class C5NextWeekThenThursday(_Round34):
    """c5 steps 10-28: an afternoon next week, other times, «the earliest one on
    Thursday» (denied though Thursday had 8 free slots, J5), then a second
    visit «the week after» answered «check back in a few days» (J7)."""

    def test_c5_replayed(self):
        desde, hasta = _semana("next_week")
        out = self._say_turn(
            "Hello, I need a dentist at Lakeview Clinic, an afternoon next week if possible.",
            _call("available_appointments", service_id="cardiologia-hospital", franja="afternoon"),
            _say("Here are free afternoon times next week:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))
        self.assertTrue(all(t["hora"] >= "13:00" for t in out["turnos"]), out["turnos"])

        out = self._say_turn(
            "What other times are there?",
            _call("available_appointments", service_id="cardiologia-hospital", otros=True),
            _say("Here are other times:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))

        # round 35, F3: «the earliest one on Thursday» is the model's `primero`
        # call, and that one slot is the code's proposal
        out = self._say_turn("Can I have the earliest one on Thursday?",
                             _call("available_appointments", service_id="cardiologia-hospital", primero=True),
                             _say("The earliest on Thursday is at 15:00."))
        jueves = desde + timedelta(days=3)
        self.assertEqual(_dias(out), {jueves}, out.get("texto"))
        self.assertTrue(out.get("human_confirmation"), out)
        self.assertNotIn("tool", out["texto"].lower())
        self.assertNotIn("no thursday", out["texto"].lower())

    def test_the_week_after_with_a_turno_held(self):
        held = self._turno("cardiologia-hospital", "hospital", 4, "14:40")
        desde, hasta = _semana("week_after_next")
        out = self._say_turn(
            "Could you also book me another one the week after, for a cleaning?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="week_after_next"),
            _say("There are no free times that week yet. Please check back in a few days, "
                 "or here are earlier times at another clinic."))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))
        self.assertNotIn("check back", out["texto"].lower())
        # the turno already held is named first, with the way to move it
        self.assertIn("14:40", out["texto"].split("\n")[0])
        self.assertTrue(any(f"change={held}" in h for h in self._links(out)), out.get("enlaces"))


# ---- J1: c1, the hospital named ------------------------------------------------------

class C1TheHospitalNamed(_Round34):
    """c1 step 8: «… un clínico en el hospital …» got Medicina general at the
    CAPS only; the hospital's Clínica was never offered."""

    def test_the_centre_named_restricts_the_search(self):
        self._centros([
            {"slug": "hospital", "name": "Hospital Comunitario de Prueba", "address": "Calle 1 100"},
            {"slug": "caps-norte", "name": "CAPS Norte", "address": "Avenida Sur 250"},
            {"slug": "caps-sur", "name": "CAPS Sur", "address": "Avenida Norte 50"},
        ])
        self._solo(
            {"id": "clinica-hospital", "nombre": "Clínica", "centro": "hospital", "modo": "solicitud",
             "palabras": ["clínico", "clínica médica"], "agenda": r31._TODOS},
            {"id": "medicina-general-norte", "nombre": "Medicina general", "centro": "caps-norte",
             "modo": "solicitud", "palabras": ["clínico", "médico clínico"], "agenda": r31._TODOS},
            {"id": "medicina-general-sur", "nombre": "Medicina general", "centro": "caps-sur",
             "modo": "solicitud", "palabras": ["clínico", "médico clínico"], "agenda": r31._TODOS},
        )
        self.assertEqual(chat_tools.centros_nombrados("quiero un turno en el hospital"), ["hospital"])
        self._say_turn(
            "hola, quiero un turno con un clínico en el hospital para hacerme un chequeo, "
            "¿qué tenés esta semana o la que viene?",
            _call("search_services", query="clínico"),
            _say("Encontré estos servicios."))
        visto = self.model.vistos[-1]
        self.assertIn("clinica-hospital", visto)
        self.assertNotIn("medicina-general-norte", visto)
        self.assertNotIn("medicina-general-sur", visto)


# ---- J8: c2, the child's one-slot question --------------------------------------------

class C2TheQuestionIsTheProposal(_Round34):
    """c2 steps 4-13: the model asked «¿Te reservo el de mañana a las 08:00?»
    for the child; «sí, reservámelo» got a second «Respondé Confirmar»."""

    def test_si_reservamelo_books_the_child(self):
        db_slots.save_dependent(r31.PATIENT["dni"], r31.CHILD["dni"], r31.CHILD["nombre"],
                                r31.CHILD["apellido"], r31.CHILD["nacimiento"], r31.CHILD["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, r31.PATIENT["dni"], r31.CHILD["dni"])
        self._servicios({"id": "pediatria-valeria", "nombre": "Pediatría", "centro": "caps-norte",
                         "modo": "solicitud", "edad": {"min": 0, "max": 14},
                         "agenda": dict(r31._TODOS, desde="08:00", hasta="12:00")})
        out = self._say_turn(
            "hola, quiero turno con el pediatra en la salita de Valeria para mi hijo de 9 años "
            "que anda con tos",
            _call("available_appointments", service_id="pediatria-valeria", periodo="tomorrow"),
            _say("Estos son los horarios libres:"))
        self.assertIn("08:00", {t["hora"] for t in out.get("turnos") or []}, out)
        out = self._say_turn("sí, o más temprano si hay",
                             _say("El más temprano es mañana a las 08:00. ¿Te reservo el de mañana a las 08:00?"))
        self.assertTrue(out.get("human_confirmation"), out)
        out = self._say_turn("sí, reservámelo")                  # the code books, no model call
        self.assertNotIn("Confirmar", out["texto"])
        reservas = [r for r in db_booking.list_by_dni(r31.CHILD["dni"])
                    if r.get("servicio_id") == "pediatria-valeria" and r.get("estado") != "cancelada"]
        self.assertEqual(len(reservas), 1, out["texto"])
        propias = [r for r in db_booking.list_by_dni(r31.PATIENT["dni"])
                   if r.get("servicio_id") == "pediatria-valeria" and r.get("dni") == r31.PATIENT["dni"]]
        self.assertEqual(propias, [])                      # the parent's list also holds the child's row


# ---- J9: a card's accessible name is one whole phrase ---------------------------------

class J9TheCardsNameTheirDayWhole(_Round34):

    def test_tomorrow_in_the_accessible_name(self):
        for lang, mensaje, malas in (
                ("es", "¿Hay turnos de cardiología mañana?", ("el Mañana", "el mañana")),
                ("en", "Are there cardiology appointments tomorrow?", ("on Tomorrow", "on tomorrow"))):
            with self.subTest(lang=lang):
                self.clave = f"r34-aria-{lang}"
                out = self._say_turn(mensaje,
                                     _call("available_appointments", service_id="cardiologia-hospital",
                                           periodo="tomorrow"),
                                     _say("Estos son los horarios:" if lang == "es" else "Here they are:"))
                self.assertTrue(out.get("turnos"), out)
                for t in out["turnos"]:
                    aria = t.get("aria") or ""
                    self.assertIn(t["hora"], aria)
                    for mala in malas:
                        self.assertNotIn(mala, aria)
                    self.assertIn("mañana" if lang == "es" else "tomorrow", aria)


if __name__ == "__main__":
    unittest.main()
