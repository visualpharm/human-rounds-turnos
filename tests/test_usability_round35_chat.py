"""Usability round 35: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-34: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database, with the account actions
between the turns made through the domain. The patient's messages are the
exact ones of the round's traces; every expected day is computed from today
(`chat_facts._period_days`), never a fixed date.

The theme of the round: ONE list of slots per answer. The sentence over the
cards and the cards come from the same filtered slots of the same service
(F1, F2); the part of the day asked is read like the period and said when it
is empty (F4); «el primero …» is the earliest free slot of what was asked, and
that slot is the proposal (F3); the limit answer names whose turno it is and
offers only other days (F7); the model's greeting stays above the cards (F11).
"""
import unittest
from datetime import datetime, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking, db_slots, tz  # noqa: E402
from app.modules.chat import chat_slot_state  # noqa: E402

_db = r31._db
_semana = r34._semana
_dias = r34._dias

# weekday afternoons only (the agenda counts Sunday as 0)
_TARDES = {"dias": [1, 2, 3, 4, 5], "desde": "14:00", "hasta": "18:00", "cada_min": 20}
# Mondays, a morning block and a short afternoon one
_LUNES = {"cada_min": 20, "franjas": [{"dias": [1], "desde": "08:00", "hasta": "12:00"},
                                      {"dias": [1], "desde": "15:00", "hasta": "16:00"}]}
HIJO = dict(r31.CHILD, nombre="Benjamín", nacimiento="2017-03-01")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _cerrado_hasta(desde, hasta):
    return {"tipo": "cerrado", "desde_fecha": desde.isoformat(), "hasta_fecha": hasta.isoformat()}


def _ultima_con_dos_puntos(texto):
    """The index of the line the widget puts the cards under (the last one
    ending in a colon, `chat-widget.mjs` `partirEnDosPuntos`)."""
    lineas = str(texto or "").split("\n")
    return max((i for i, l in enumerate(lineas) if l.rstrip().endswith(":")), default=-1), lineas


def _horas(servicio, quien=None):
    """The hours of the live bookings of a service on the account (a pending
    request keeps its hour in requested_at), in the installation's timezone;
    `quien` keeps only the bookings of that person's name."""
    horas = []
    for r in db_booking.list_by_dni(r31.PATIENT["dni"]):
        if r.get("servicio_id") != servicio or r.get("estado") == "cancelada":
            continue
        if quien and str(r.get("nombre") or "") != quien:
            continue
        valor = r.get("turno_dt") or r.get("requested_at")
        if isinstance(valor, str):
            valor = datetime.fromisoformat(valor)
        horas.append(valor.astimezone(tz.tzinfo()).strftime("%H:%M") if valor else "")
    return sorted(horas)


class _Round35(r34._Round34):
    clave = "r35-conv"


# ---- F1 + F11: c1, Spanish, signed in ----------------------------------------------

C1_MENSAJE = ("hola, necesito turno con una ginecóloga en el hospital para el control de todos los "
              "años y el pap, ¿tenés algo la semana que viene?")
C1_SALUDO = ("¡Hola! En el Hospital el servicio de Ginecología atiende con turno programado, sin "
             "necesidad de orden médica, y sirve para el control anual y el PAP.")


class C1OneListOneService(_Round35):
    """c1 steps 4-6: «No hay horarios libres la semana que viene» printed
    above next-week cards of «Ginecología - Pre y postoperatorio», a service
    nobody asked for (F1), and the model's greeting came after every card (F11)."""

    def setUp(self):
        super().setUp()
        _desde, fin = _semana("next_week")
        self._servicios(
            {"id": "gine-hospital", "nombre": "Ginecología", "centro": "hospital", "modo": "solicitud",
             "agenda": dict(r31._TODOS, excepciones=[_cerrado_hasta(self.hoy.date(), fin)])},
            {"id": "gine-preop-hospital", "nombre": "Ginecología - Pre y postoperatorio",
             "centro": "hospital", "modo": "solicitud", "agenda": r31._TODOS})
        self.fin = fin

    def test_c1_the_period_line_and_the_cards_are_one_service(self):
        out = self._say_turn(
            C1_MENSAJE,
            _call("search_services", query="ginecología"),
            _call("available_appointments", service_id="gine-hospital", periodo="next_week"),
            _say(C1_SALUDO + " Si preferís otro día u horario, avisame que busco más opciones."))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Ginecología"}, out["turnos"])
        self.assertTrue(all(d > self.fin for d in _dias(out)), sorted(_dias(out)))
        self.assertIn("No hay horarios libres la semana que viene", out["texto"])

    def test_c1_the_greeting_is_above_the_cards(self):
        out = self._say_turn(
            C1_MENSAJE,
            _call("search_services", query="ginecología"),
            _call("available_appointments", service_id="gine-hospital", periodo="next_week"),
            _say(C1_SALUDO))
        ultima, lineas = _ultima_con_dos_puntos(out["texto"])
        self.assertGreaterEqual(ultima, 0, out["texto"])
        arriba = "\n".join(lineas[:ultima + 1])
        self.assertIn("¡Hola!", arriba, out["texto"])
        self.assertLess(out["texto"].index("¡Hola!"), out["texto"].index("No hay horarios libres"))

    def test_a_search_alone_keeps_the_variant_out(self):
        out = self._say_turn(C1_MENSAJE, _call("search_services", query="ginecología"), _say(C1_SALUDO))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Ginecología"}, out["turnos"])
        self.assertTrue(out["texto"].find("No hay horarios libres la semana que viene") >= 0, out["texto"])

    def test_c1_the_second_one_offers_other_days(self):
        # the turno the first answer booked, then «otro para dentro de un mes»
        primero = min(_dias(self._say_turn(
            C1_MENSAJE, _call("available_appointments", service_id="gine-hospital"),
            _say("Estos son los horarios libres:"))))
        self._turno("gine-hospital", "hospital", (primero - self.hoy.date()).days, "08:00")
        out = self._say_turn(
            "¿me sacás también otro para dentro de un mes, para llevarle los resultados del pap?",
            _call("available_appointments", service_id="gine-hospital"),
            _say("Ya tenés un turno. Estos son otros horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn(primero, _dias(out), out["turnos"])
        primera = out["texto"].split("\n")[0]
        self.assertIn("08:00", primera)
        self.assertIn("¿Lo cambio al", out["texto"])  # round 38, J1: the offer to move it


# ---- F2 + F4 + F3 + F7: c5, Spanish, signed in, weekday afternoons ----------------------

C5_MENSAJE = ("buenas tardes, quisiera un turno con un psicólogo en Lakeview Clinic para la semana que "
              "viene, desde que me jubilé duermo mal y ando ansioso")


class C5TheWeekTheMorningTheFirst(_Round35):
    """c5 steps 9-28: a search for «la semana que viene» listed tomorrow (F2);
    «¿no tenés alguno de la mañana?» got afternoon times with no word (F4);
    «¿el primero del jueves?» re-listed (F3); «¿me reservás otro para la semana
    siguiente, así sigo?» kept «a la mañana» and offered earlier days (F4, F7)."""

    def setUp(self):
        super().setUp()
        self._servicios({"id": "psico-hospital", "nombre": "Psicología", "centro": "hospital",
                         "modo": "solicitud", "agenda": _TARDES})

    def test_a_search_for_next_week_lists_next_week(self):
        desde, hasta = _semana("next_week")
        out = self._say_turn(C5_MENSAJE, _call("search_services", query="psicología"),
                             _say("¡Buenas tardes! En el Hospital hay Psicología. Estos son los próximos horarios:"))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(desde <= d <= hasta for d in dias), sorted(dias))

    def test_c5_replayed(self):
        desde, hasta = _semana("next_week")
        jueves = desde + timedelta(days=3)
        self._say_turn(C5_MENSAJE, _call("search_services", query="psicología"),
                       _say("¡Buenas tardes! Estos son los próximos horarios:"))
        out = self._say_turn("los lunes no puedo, y los martes tampoco",
                             _call("available_appointments", service_id="psico-hospital",
                                   periodo="next_week"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(all(desde <= d <= hasta and d.weekday() > 1 for d in _dias(out)), sorted(_dias(out)))
        out = self._say_turn("¿y el jueves?")                              # the code answers
        self.assertEqual(_dias(out), {jueves}, out.get("texto"))

        # F4: the morning asked, none in it: said first, the Thursday's afternoon under it
        out = self._say_turn("¿no tenés alguno de la mañana?",
                             _call("available_appointments", service_id="psico-hospital", otros=True),
                             _say("Estos son los horarios libres del jueves:"))
        primera = out["texto"].split("\n")[0]
        self.assertIn("a la mañana", primera, out["texto"])
        self.assertIn("no", primera.lower())
        self.assertEqual(_dias(out), {jueves}, out.get("texto"))

        # F3: «el primero del jueves» is the earliest free slot of that Thursday, proposed
        out = self._say_turn("¿el primero del jueves?",
                             _call("available_appointments", service_id="psico-hospital", primero=True),
                             _say("El primero del jueves es a las 14:00."))
        self.assertTrue(out.get("human_confirmation"), out)
        self.assertIn("slot=" + jueves.isoformat() + "T14%3A00", out.get("human_confirmation") or "", out)
        self.assertNotIn("a la mañana", out["texto"])
        out = self._say_turn("sí")                                          # the code books
        self.assertEqual(_horas("psico-hospital"), ["14:00"], out["texto"])

        # F4 + F7: a new period without the morning drops it; the limit offers other days in it
        siguiente_desde, siguiente_hasta = _semana("week_after_next")
        out = self._say_turn("¿me reservás otro para la semana siguiente, así sigo?",
                             _call("available_appointments", service_id="psico-hospital",
                                   periodo="week_after_next"),
                             _say("Podés tener un turno por vez."))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertTrue(all(siguiente_desde <= d <= siguiente_hasta for d in dias), sorted(dias))
        self.assertNotIn("a la mañana", out["texto"])
        self.assertIsNone(chat_slot_state.load("web", self.clave).get("franja"))
        self.assertIn("¿Lo cambio al", out["texto"])  # round 38, J1: the offer to move it


# ---- F3 + F4 + F7: c2, Spanish, signed in, for the child ----------------------------

class C2TheFirstOfTheMorningForTheChild(_Round35):
    """c2 steps 8-20: «¿tenés algo de la mañana?» got 08:20 and 15:40 (F4);
    «el primero de la mañana para benjamín» proposed 08:20 while 08:00 was
    free and «sí» booked it (F3); «¿le sacás otro para una semana después,
    para el control?» answered «Ya tenés tu turno …» about the child, with
    times of the same day (F7)."""

    def setUp(self):
        super().setUp()
        db_slots.save_dependent(r31.PATIENT["dni"], HIJO["dni"], HIJO["nombre"], HIJO["apellido"],
                                HIJO["nacimiento"], HIJO["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, r31.PATIENT["dni"], HIJO["dni"])
        self._servicios({"id": "trauma-caps", "nombre": "Traumatología", "centro": "caps-norte",
                         "modo": "solicitud", "agenda": _LUNES})

    def test_c2_replayed(self):
        out = self._say_turn(
            "hola, necesito turno con el traumatólogo en la salita de Ostende para mi hijo benjamín de 9 "
            "años, se torció el tobillo jugando al fútbol hace 10 días y le sigue doliendo",
            _call("available_appointments", service_id="trauma-caps"),
            _say("Estos son los horarios libres:"))
        lunes = min(_dias(out))
        self.assertIn("08:00", {t["hora"] for t in out["turnos"]}, out["turnos"])

        out = self._say_turn("¿tenés algo de la mañana?",
                             _call("available_appointments", service_id="trauma-caps", otros=True),
                             _say("Estos son otros horarios:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(t["hora"] < "13:00" for t in out["turnos"]), out["turnos"])

        out = self._say_turn("el primero de la mañana para benjamín",
                             _call("available_appointments", service_id="trauma-caps", primero=True),
                             _say("El primero de la mañana es el lunes a las 08:20. ¿Te lo reservo?"))
        self.assertIn("slot=" + lunes.isoformat() + "T08%3A00", out.get("human_confirmation") or "", out)
        self.assertIn("para Benjamín", out["texto"])
        self.assertNotIn("08:20", out["texto"])
        self._say_turn("sí")                                                # the code books
        self.assertEqual(_horas("trauma-caps", HIJO["nombre"]), ["08:00"])

        out = self._say_turn("¿le sacás otro para una semana después, para el control?",
                             _call("available_appointments", service_id="trauma-caps"),
                             _say("Estos son los horarios libres:"))
        primera = out["texto"].split("\n")[0]
        self.assertIn("Benjamín", primera, out["texto"])
        self.assertNotIn("tu turno", out["texto"])
        self.assertIn("¿Lo cambio al", out["texto"])  # round 38, J1: the offer to move it
        self.assertNotIn(lunes, _dias(out), out.get("turnos"))


# ---- F9: c6, the chat's service search ---------------------------------------------

class C6TheCatFirst(_Round35):
    """c6: «castrar a mi gata» ranked the dog's castration first. The
    catalog says «gato» (its name, `palabras`); the patient says «gata». The
    chat's search reads the other gender of a word as the same whole word,
    and the services the patient's own words name lead."""

    def setUp(self):
        super().setUp()
        self._servicios(
            {"id": "castracion-perro", "nombre": "Castración de perro", "centro": "hospital",
             "modo": "solicitud", "palabras": ["castración", "perro", "esterilización"],
             "agenda": r31._TODOS},
            {"id": "castracion-gato", "nombre": "Castración de gato", "centro": "hospital",
             "modo": "solicitud", "palabras": ["castración", "gato", "esterilización"],
             "agenda": r31._TODOS})

    def _ids(self, mensaje, query):
        from app.modules.chat import chat_tools
        with chat_slot_state.turn(mensaje, "web", self.clave):
            out = chat_tools.TOOL_FNS["search_services"](
                dict(self.usuario), {"query": query},
                chat_tools.ToolInvocation(channel="web", conversation_key=self.clave, language="es"))
        return [r.get("servicio_id") for r in out.get("resultados") or []]

    def test_the_cat_for_a_female_cat(self):
        self.assertEqual(self._ids("castrar a mi gata", "castración gata")[:1], ["castracion-gato"])

    def test_the_dog_for_a_female_dog(self):
        self.assertEqual(self._ids("quiero castrar a mi perra", "castración")[:1], ["castracion-perro"])


if __name__ == "__main__":
    unittest.main()
