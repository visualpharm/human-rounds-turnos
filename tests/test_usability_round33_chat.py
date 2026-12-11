"""Usability round 33: the chat conversations of the round, replayed turn by turn.

The same harness as `test_usability_round31_chat` and `_round32_chat`: each
conversation runs through `chat_agent.chat_full` with a scripted model
(`_call_chat`, so the PII scrub runs as in production) on a real test
database, with the account actions between the turns made through the domain
(`db_booking`). Every test here is a finding of round 33 (J1-J10), with the
patient's own words of the round's traces.
"""
import ast
import os
import re
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round32_chat as r32  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking, i18n, tz  # noqa: E402
from app.modules.chat import chat_agent, chat_tools  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402

_db = r31._db
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# a code of the server, as the booking endpoint returns it: «limite_turnos_activos»
_RE_CODE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _agenda_sin(dia_python):
    """Every day 07-19 except one (Python weekday): the agenda counts Sunday as 0."""
    fuera = (dia_python + 1) % 7
    return dict(r31._TODOS, dias=[d for d in range(7) if d != fuera])


class _Round33(r32._Round32):
    clave = "r33-conv"

    def _links(self, out):
        return [str(e.get("href") or "") for e in out.get("enlaces") or []]


# ---- J1: a refusal of the booking is its remedy, never its code ---------------------

class J1TheLimitRefusalIsTheRemedy(_Round33):
    """c5 steps 27-33: a cardiology turno held tomorrow 08:00; the chat
    proposed Wednesday 11:20 and «Confirm» answered «limite_turnos_activos»."""

    def test_confirm_over_the_limit_says_the_held_turno_and_how_to_move_it(self):
        # round 37 (J2): the proposal at the limit IS the move of the held
        # turno — it names it, and «Confirm» moves it; nothing new is booked
        # and no confirm is ever refused by the limit
        held = self._turno("cardiologia-hospital", "hospital", 1, "08:00")
        out = self._say_turn("Please book that day at 11:20 at Sampleton Hospital.",
                             _call("request_appointment", service_id="cardiologia-hospital",
                                   date=(self.hoy + timedelta(days=3)).date().isoformat(), time="11:20"))
        self.assertIn(f"change={held}", out.get("human_confirmation") or "", out)
        self.assertIn("08:00", out["texto"])          # the turno that holds the limit
        self.assertIn("11:20", out["texto"])
        out = self._say_turn("Confirm")  # the code moves it, no model call
        texto = out["texto"]
        self.assertNotIn("limite_turnos_activos", texto)
        self.assertIsNone(_RE_CODE.search(texto), texto)
        self.assertNotIn("One at a time", texto)
        self.assertIn("11:20", texto)
        self.assertEqual(self._horas_reservadas(), ["11:20"])  # the held one moved, none added


def _refusal_codes():
    """Every snake_case `error` code a dict literal of the booking POST's
    modules returns — the inventory the walk below must cover."""
    codigos = set()
    for rel in ("app/modules/turnos/booking_create.py", "app/modules/turnos/booking_horizon.py",
                "app/modules/turnos/daily_cap.py", "app/modules/turnos/animal_booking.py",
                "app/modules/turnos/slot_holds.py"):
        with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
            arbol = ast.parse(f.read())
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Dict):
                for k, v in zip(nodo.keys, nodo.values):
                    if (isinstance(k, ast.Constant) and k.value in ("error", "codigo")
                            and isinstance(v, ast.Constant) and isinstance(v.value, str)
                            and _RE_CODE.fullmatch(v.value)):
                        codigos.add(v.value)
            # animal_booking._refusal("animal_requerido", ...)
            if (isinstance(nodo, ast.Call) and getattr(nodo.func, "id", "") == "_refusal"
                    and nodo.args and isinstance(nodo.args[0], ast.Constant)):
                codigos.add(nodo.args[0].value)
    return codigos


# The codes the walk sends, each as the endpoint shapes it: with its remedy
# (`detalle` + `accion`) where the producer writes one, bare where it does not.
_WALK = {
    "limite_turnos_activos": True, "paciente_no_vinculado": True, "edad_fuera_de_rango": True,
    "bloqueado_por_ausencias": True, "turno_fuera_de_anticipacion": True, "turno_ya_paso": True,
    "turno_dia_completo": True, "animal_otra_especie": True, "animal_ya_castrado": True,
    "animal_requerido": True, "animal_con_turno": True, "pregunta_sin_responder": True,
    "turno_tomado": False, "turno_medico_tomado": False,
    "catalogo_no_disponible": False, "un_codigo_que_nadie_mapeo": False,
}
# the refusals about the time picked: answered with the next free times
_SLOT_GONE = {"turno_tomado", "turno_medico_tomado", "turno_ya_paso"}


class J1EveryRefusalCodeIsMapped(_Round33):
    """Every refusal the booking endpoint can return reaches the patient as a
    sentence in the conversation's language, never as its code."""

    def test_the_walk_covers_every_code_of_the_endpoint(self):
        falta = _refusal_codes() - set(_WALK)
        self.assertEqual(falta, set(), "a refusal code of the booking POST the walk does not send")

    def test_no_code_comes_out_raw(self):
        dia = (self.hoy + timedelta(days=2)).date().isoformat()
        intent = {"service_id": "cardiologia-hospital", "date": dia, "time": "10:20"}
        for codigo, con_detalle in sorted(_WALK.items()):
            for forma in ("bare", "full") if con_detalle else ("bare",):
                respuesta = {"error": codigo}
                if forma == "full":
                    respuesta.update(detalle="That day is full.",
                                     accion={"texto": "Pick another time",
                                             "url": "/service/cardiologia-hospital/book?slots=1"})
                if codigo == "catalogo_no_disponible":
                    respuesta = {"error": "The catalogue is not available right now.", "codigo": codigo}
                with self.subTest(codigo=codigo, forma=forma), \
                        patch("app.modules.turnos.booking_create.create_request",
                              return_value=(409, respuesta)):
                    hecho = chat_tools._tool_request(
                        dict(r31.PATIENT), dict(intent),
                        chat_tools.ToolInvocation(channel="web", conversation_key=self.clave,
                                                  confirmed_booking=dict(intent), language="en"))
                    out = chat_agent._confirmed_turn(hecho, "web", self.clave, "en", dict(r31.PATIENT))
                    self.assertTrue(out["texto"].strip(), hecho)
                    self.assertIsNone(_RE_CODE.search(out["texto"]), out["texto"])
                    if codigo in _SLOT_GONE:
                        # the time went: the next free times, as the wizard's grid
                        self.assertIn("horario_no_disponible", hecho)
                    elif forma == "full":
                        self.assertIn("That day is full.", out["texto"])
                        enlaces = chat_tools.enlaces_para(out["texto"], out["texto"], out["tools"], 6, "en")
                        self.assertIn("/service/cardiologia-hospital/book?slots=1",
                                      [e.get("href") for e in enlaces])


# ---- J2: the own-turnos list keeps its rows under a period lead ----------------------

class J2TheActiveListKeepsItsRows(_Round33):
    """c5 step 14: «Your active appointments» printed with no row while the
    patient held two: the period lead dropped every sentence naming
    «tomorrow», the code-written rows included."""

    def test_tomorrow_morning_with_nothing_free_keeps_the_active_rows(self):
        manana = (self.hoy + timedelta(days=1)).date()
        self._servicios({"id": "cardio-r33", "nombre": "Cardiología", "centro": "hospital",
                         "modo": "solicitud", "agenda": _agenda_sin(manana.weekday())})
        self._turno("cardio-r33", "hospital", 1, "08:00")
        otro_dia = 0 if self.hoy.hour < 22 else 2
        self._turno("medicina-general-caps", "caps-norte", otro_dia, "23:00")
        out = self._say_turn(
            "I need to see a heart doctor at Sampleton Hospital. Is there anything tomorrow morning?",
            _call("available_appointments", service_id="cardio-r33", periodo="tomorrow", franja="morning"),
            _call("my_requests", anteriores=True),
            _say("There is nothing tomorrow morning. Your Cardiology appointment is tomorrow at 08:00."))
        texto = out["texto"]
        activos = i18n.t_or("assistant.own_turnos_active", "Tus turnos activos", "en")
        self.assertIn(activos, texto)
        bloque = texto.split(activos, 1)[1].split("\n\n", 1)[0]
        filas = [l for l in bloque.split("\n") if l.startswith("- ")]
        self.assertEqual(len(filas), 2, texto)
        self.assertTrue(any("08:00" in l for l in filas), texto)
        self.assertTrue(any("23:00" in l for l in filas), texto)


# ---- J4: the same yes books in every language ---------------------------------------

# c5 steps 18 and 30, word for word, and the same yes in Spanish and German:
# the acceptance's two verbs joined by «and» / «y» / «und».
_SAME_YES = (
    ("en", "Please book that day at 10:20 at Sampleton Hospital.",
     "Yes, that's perfect, please go ahead and book it for me"),
    ("es", "Quiero turno de cardiología en el Hospital ese día a las 10:20.",
     "Sí, es perfecto, por favor seguí y reservámelo"),
    ("de", "Bitte buchen Sie an dem Tag um 10:20 im Krankenhaus Kardiologie.",
     "Ja, das ist perfekt, bitte machen Sie weiter und buchen Sie ihn für mich"),
)


class J4TheSameYesBooksInEveryLanguage(_Round33):
    """c5 steps 18/30: «Yes, that's perfect, please go ahead and book it for
    me» was re-asked as «reply Confirm» while the Spanish yes booked."""

    def _propuesta(self, lang):
        dia = (self.hoy + timedelta(days=2)).date()
        return {"args": {"service_id": "cardiologia-hospital", "date": dia.isoformat(),
                         "time": "10:20"}, "lang": lang}

    def test_the_table_is_symmetric(self):
        reserva = [(lang, si) for lang, _pedido, si in _SAME_YES] + [
            ("en", "yes and book it"), ("es", "sí, dale y reservalo"), ("de", "ja und buchen Sie es")]
        # what a conjunction opens that asks for something else, in all three
        no_reserva = [
            ("en", "yes and the phone number of the hospital"), ("en", "ok and my son too"),
            ("es", "sí, y el teléfono del hospital"), ("es", "dale y una consulta para mi hija"),
            ("de", "ja und die Telefonnummer vom Hospital"), ("de", "ja und einen Termin für meine Tochter"),
        ]
        for lang, texto in reserva:
            with self.subTest(books=texto):
                self.assertTrue(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)
        for lang, texto in no_reserva:
            with self.subTest(does_not_book=texto):
                self.assertFalse(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)

    def _books(self, lang):
        _lang, pedido, si = next(x for x in _SAME_YES if x[0] == lang)
        self._proponer("10:20", dias=2, mensaje=pedido)
        out = self._say_turn(si)  # the code books, no model call
        self.assertEqual(self._horas_reservadas(), ["10:20"], out["texto"])

    def test_the_c5_yes_books_in_english(self):
        self._books("en")

    def test_the_same_yes_books_in_spanish(self):
        self._books("es")

    def test_the_same_yes_books_in_german(self):
        self._books("de")


# ---- J5: a reply naming another day is a new availability question ------------------

def _day_name(dia, lang):
    """The weekday's name in `lang` through the one formatter."""
    _, tok = i18n.bind_lang(lang)
    try:
        return site_schedule._day_name(dia.weekday())
    finally:
        i18n.unbind(tok)


class J5AnotherDayIsANewQuestion(_Round33):
    """c5 step 17: a proposal waiting, «Yes, but Friday would be better for
    me» — not booked, but the answer ignored the free Friday slot."""

    def _weekday(self, dias, lang):
        dia = (self.hoy + timedelta(days=dias)).date()
        return dia, _day_name(dia, lang)

    def test_the_named_day_brings_its_free_times_and_no_proposal_waits(self):
        self._proponer("10:20", dias=1, mensaje="Please book tomorrow at 10:20 at Sampleton Hospital.")
        viernes, nombre = self._weekday(3, "en")
        out = self._say_turn(f"Yes, but {nombre} would be better for me")  # the code answers
        dias = {str(t.get("dia"))[:10] for t in out.get("turnos") or []}
        self.assertEqual(dias, {viernes.isoformat()}, out)
        self.assertEqual(self._horas_reservadas(), [], out["texto"])
        self.assertIsNone(chat_agent._proposal_waiting("web", self.clave))
        self.assertIsNone(_RE_CODE.search(out["texto"]), out["texto"])
        self.assertIn("Cardiolog", out["texto"])

    def test_a_question_for_another_day_is_the_same_question(self):
        self._proponer("10:20", dias=1)
        jueves, nombre = self._weekday(2, "es")
        out = self._say_turn(f"¿y el {nombre}?")
        dias = {str(t.get("dia"))[:10] for t in out.get("turnos") or []}
        self.assertEqual(dias, {jueves.isoformat()}, out)
        self.assertIsNone(chat_agent._proposal_waiting("web", self.clave))

    def test_the_same_day_or_a_plain_no_is_not_this_question(self):
        self._proponer("10:20", dias=1)
        _dia, nombre = self._weekday(1, "es")
        out = self._say_turn(f"sí, el {nombre} a las 10:20")  # the day proposed: it books
        self.assertEqual(self._horas_reservadas(), ["10:20"], out["texto"])


# ---- J8: a phone answer prints one centre's phone and no other centre's hours ---------

class J8ThePhoneAnswerIsOneCentre(_Round33):
    """c6 steps 9-13 (German, anonymous): the hours of Pediatría at Lakeview,
    then «Welche Telefonnummer hat die Lakeview Clinic?» — the phone came
    with the hours of the two other clinics."""

    def setUp(self):
        super().setUp()
        self.usuario = None
        self.clave = "r33-c6"

    def test_the_phone_of_the_centre_whose_hours_were_just_printed(self):
        self._say_turn(
            "Und im CAPS Norte? An welchen Tagen?",
            _call("search_services", query="Fonoaudiología", horario=True),
            _say("Im CAPS Norte gibt es Fonoaudiología."))
        out = self._say_turn(
            "Welche Telefonnummer hat das CAPS Norte?",
            _call("search_services", query="Fonoaudiología", telefono=True),
            _say("Das CAPS Norte erreichen Sie telefonisch."))
        texto = out["texto"]
        self.assertIn(r31.TEL_CAPS, texto)
        self.assertNotIn("Hospital", texto)       # no other centre's hours block
        self.assertNotIn("011 4000-0001", texto)  # nor its phone

    def test_hours_asked_with_the_phone_are_the_phone_centres_only(self):
        out = self._say_turn(
            "Welche Telefonnummer und welche Zeiten hat das CAPS Norte?",
            _call("search_services", query="Fonoaudiología", telefono=True, horario=True),
            _say("Fonoaudiología im CAPS Norte."))
        texto = out["texto"]
        self.assertIn(r31.TEL_CAPS, texto)
        self.assertNotIn("Hospital", texto)


# ---- J6: «other times» are other times ------------------------------------------------

class J6OtherTimesAreOtherTimes(_Round33):
    """c2: «¿qué otros horarios hay esa semana?» reprinted the same four
    slots. The lookup asked for other times excludes every slot this
    conversation showed for that service; with none left in the period, the
    answer says so first."""

    def _cartas(self, out):
        return {(t.get("dia"), t.get("hora")) for t in out.get("turnos") or []}

    def test_other_times_exclude_the_ones_shown(self):
        primero = self._say_turn(
            "¿Hay turnos de cardiología la semana que viene?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week"),
            _say("Estos son los horarios de cardiología."))
        vistos = self._cartas(primero)
        self.assertTrue(vistos, primero)
        out = self._say_turn(
            "¿Qué otros horarios hay esa semana?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week",
                  otros=True),
            _say("Estos son otros horarios."))
        otros = self._cartas(out)
        self.assertTrue(otros, out)
        self.assertFalse(otros & vistos, out["texto"])
        self.assertNotIn("No hay otros horarios", out["texto"])

    def test_nothing_else_in_the_period_is_said_first(self):
        # one weekday, two slots: the week asked has exactly those two
        self._servicios({"id": "pocos-r33", "nombre": "Nutrición", "centro": "hospital",
                         "modo": "solicitud",
                         "agenda": {"dias": [3], "desde": "09:00", "hasta": "10:00", "cada_min": 30}})
        primero = self._say_turn(
            "¿Hay turnos de nutrición la semana que viene?",
            _call("available_appointments", service_id="pocos-r33", periodo="next_week"),
            _say("Estos son los horarios de nutrición."))
        vistos = self._cartas(primero)
        self.assertTrue(vistos, primero)
        out = self._say_turn(
            "¿Y otros horarios esa semana?",
            _call("available_appointments", service_id="pocos-r33", periodo="next_week", otros=True),
            _say("Hay estos otros horarios."))
        self.assertTrue(out["texto"].startswith("No hay otros horarios libres la semana que viene."),
                        out["texto"])
        self.assertFalse(self._cartas(out) & vistos, out["texto"])

    def test_other_times_without_a_period_exclude_the_ones_shown(self):
        manana = (self.hoy + timedelta(days=1)).date()
        self._servicios({"id": "uno-r33", "nombre": "Nutrición", "centro": "hospital",
                         "modo": "solicitud", "agenda": {"dias": [(manana.weekday() + 1) % 7],
                                                         "desde": "09:00", "hasta": "09:30",
                                                         "cada_min": 30}})
        primero = self._say_turn(
            "¿Hay turnos de nutrición?",
            _call("available_appointments", service_id="uno-r33"),
            _say("Estos son los horarios de nutrición."))
        vistos = self._cartas(primero)
        self.assertTrue(vistos, primero)
        out = self._say_turn(
            "¿Hay otros horarios?",
            _call("available_appointments", service_id="uno-r33", otros=True),
            _say("Hay estos otros horarios."))
        self.assertTrue(self._cartas(out), out["texto"])
        self.assertFalse(self._cartas(out) & vistos, out["texto"])


# ---- J9: whole sentences --------------------------------------------------------------

# (line, the sentences it holds): an abbreviation's dot followed by a number,
# a lower-case word or a name ends no sentence; a dot before a new sentence does
_SENTENCES = (
    ("Lakeview Clinic (Harbor Ave. 789) answers at +54 11 4000-0003. Bring your ID.",
     ["Lakeview Clinic (Harbor Ave. 789) answers at +54 11 4000-0003.", "Bring your ID."]),
    ("It is at Station St. 456 and opens at 8. Call first.",
     ["It is at Station St. 456 and opens at 8.", "Call first."]),
    ("Queda en Av. Shaw 255, frente a la plaza.", ["Queda en Av. Shaw 255, frente a la plaza."]),
    ("Atiende la Dra. Pérez los lunes. Llevá la orden.",
     ["Atiende la Dra. Pérez los lunes.", "Llevá la orden."]),
    ("Abre de 8 a 12 hs. y de 14 a 18 hs. Sin turno.",
     ["Abre de 8 a 12 hs. y de 14 a 18 hs.", "Sin turno."]),
    ("Die Klinik liegt in der Harbor Ave. gleich am Hafen. Rufen Sie an!",
     ["Die Klinik liegt in der Harbor Ave. gleich am Hafen.", "Rufen Sie an!"]),
    ("Hola. ¿Cómo estás? Bien.", ["Hola.", "¿Cómo estás?", "Bien."]),
)


class J9SentencesAreWhole(_Round33):
    """c5 step 11: «Lakeview Clinic (Harbor Ave.» and the sentence ended
    there — the phone pass split at «Ave.», dropped the half with the number
    and kept the other."""

    def test_the_one_splitter_keeps_abbreviations_inside(self):
        from app.modules.chat import chat_facts
        for linea, esperadas in _SENTENCES:
            with self.subTest(linea=linea):
                self.assertEqual(chat_facts.sentences(linea), esperadas)

    def test_no_other_splitter_in_the_chat_code(self):
        carpeta = os.path.join(_ROOT, "app", "modules", "chat")
        propio = re.compile(r"\(\?<=\[\.!")
        for nombre in sorted(os.listdir(carpeta)):
            if not nombre.endswith(".py") or nombre == "chat_facts.py":
                continue
            with open(os.path.join(carpeta, nombre), encoding="utf-8") as f:
                with self.subTest(archivo=nombre):
                    self.assertIsNone(propio.search(f.read()))

    def test_the_phone_answer_drops_the_whole_sentence(self):
        self.usuario = None
        self.clave = "r33-c5-j9"
        self._say_turn(
            "Where can my mother see a general doctor?",
            _call("search_services", query="Medicina general"),
            _say("Medicina general is at CAPS Norte."))
        out = self._say_turn(
            "What is the phone number of CAPS Norte?",
            _call("search_services", query="Medicina general", telefono=True),
            _say("You can call CAPS Norte (Harbor Ave. 789) at +54 11 4000-0004 from Monday. "
                 "Bring your ID."))
        texto = out["texto"]
        self.assertIn(r31.TEL_CAPS, texto)
        self.assertNotIn("Harbor Ave.", texto)   # the sentence went whole, not its first half
        self.assertIn("Bring your ID.", texto)


# ---- J7: one answer, one proposal ------------------------------------------------------

class J7OneAnswerOneProposal(_Round33):
    """c1: 14:00 proposed, «¿hay más tarde?», the answer named 16:50 and
    asked for it while the 14:00 proposal kept waiting — a later «sí» would
    have booked 14:00."""

    def _dia(self, dias=1):
        dia = (self.hoy + timedelta(days=dias)).date()
        return _day_name(dia, "es")

    # Narrowed by the code review of round 33 (findings 1 and 2): only a slot
    # card of the proposal's service shown before competes with the proposal,
    # so the later times are cards the chat showed first (one service, 14:00
    # and 16:40 tomorrow, 17:00 the day after).
    def _tarde(self):
        manana = (self.hoy + timedelta(days=1)).date()
        pasado = (self.hoy + timedelta(days=2)).date()

        def _num(d):
            return (d.weekday() + 1) % 7
        self._servicios({"id": "tarde-j7", "nombre": "Nutrición", "centro": "hospital",
                         "modo": "solicitud",
                         "agenda": {"cada_min": 20, "franjas": [
                             {"dias": [_num(manana)], "desde": "14:00", "hasta": "14:20"},
                             {"dias": [_num(manana)], "desde": "16:40", "hasta": "17:00"},
                             {"dias": [_num(pasado)], "desde": "17:00", "hasta": "17:20"}]}})
        self._say_turn("¿Hay turnos de nutrición?",
                       _call("available_appointments", service_id="tarde-j7"),
                       _say("Estos son los horarios de nutrición."))
        out = self._say_turn(
            "Quiero el de las 14:00",
            _call("request_appointment", service_id="tarde-j7", date=manana.isoformat(), time="14:00"))
        self.assertTrue(out.get("human_confirmation"), out)

    def _horas_tarde(self):
        horas = []
        for r in db_booking.list_by_dni(r31.PATIENT["dni"]):
            if r.get("servicio_id") != "tarde-j7" or r.get("estado") == "cancelada":
                continue
            valor = r.get("turno_dt") or r.get("requested_at")
            if isinstance(valor, str):
                valor = datetime.fromisoformat(valor)
            horas.append(valor.astimezone(tz.tzinfo()).strftime("%H:%M") if valor else "")
        return sorted(horas)

    def test_the_later_time_asked_for_becomes_the_proposal(self):
        self._tarde()
        nombre = self._dia()
        out = self._say_turn(
            "¿hay más tarde?",
            _say(f"El {nombre} a las 14:00 sigue libre, y más tarde hay 16:40. "
                 "¿Te reservo el de las 16:40?"))
        espera = chat_agent._proposal_waiting("web", self.clave)
        self.assertEqual((espera or {}).get("args", {}).get("time"), "16:40", out["texto"])
        self.assertIn("16:40", out["texto"])
        out = self._say_turn("sí")  # the code books, no model call
        self.assertEqual(self._horas_tarde(), ["16:40"], out["texto"])

    def test_two_times_offered_leave_no_proposal(self):
        self._tarde()
        nombre = self._dia()
        self._say_turn(
            "¿hay más tarde?",
            _say(f"El {nombre} a las 14:00 sigue libre; más tarde hay 16:40 y 17:00. ¿Cuál preferís?"))
        self.assertIsNone(chat_agent._proposal_waiting("web", self.clave))

    def test_a_restating_answer_alone_keeps_the_proposal(self):
        self._proponer("14:00", dias=1)
        nombre = self._dia()
        self._say_turn("¿es con el mismo médico?",
                       _say(f"Sí, el {nombre} a las 14:00 es con el mismo profesional."))
        espera = chat_agent._proposal_waiting("web", self.clave)
        self.assertEqual((espera or {}).get("args", {}).get("time"), "14:00")


# ---- J10: a service is named in the conversation's language on every surface ---------

_NOMBRES = {"en": {"cardiologia-hospital": "Cardiology", "pediatria-caps": "Pediatrics"},
            "de": {"cardiologia-hospital": "Kardiologie", "pediatria-caps": "Pädiatrie",
                   "pediatria-hospital": "Pädiatrie"}}


def _localizados(servicios, lang=None):
    """The pack's translations as the demo has them, for any language asked;
    {} in the pack's own (Spanish), as `_nombres_localizados` answers."""
    propios = _NOMBRES.get(str(lang or "es")[:2])
    if not propios:
        return {}
    return {s.get("id"): propios.get(s.get("id"), s.get("nombre")) for s in servicios}


class J10TheNameIsTheConversations(_Round33):
    """c5: the «Cardiología» card heading under English answers; c6 step 14:
    «Pediatría — Maternity Center» in a German answer that says «Pädiatrie».
    The demo has both translations: the page was in Spanish and the chat was
    not, and the tools named the service in the page's language."""

    def setUp(self):
        super().setUp()
        patcher = patch.object(chat_tools, "_nombres_localizados", side_effect=_localizados)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_slot_cards_carry_the_english_name(self):
        out = self._say_turn(
            "He is OK now, the ambulance is with him. Back to my appointment: what do you have next week?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week"),
            _say("For Cardiology at Hospital next week, no medical order is needed:"))
        nombres = {t.get("nombre") for t in out.get("turnos") or []}
        self.assertEqual(nombres, {"Cardiology"}, out.get("turnos"))
        self.assertNotIn("Cardiología", out["texto"])

    def test_the_hours_block_carries_the_german_name(self):
        # two centres give it, so each block is headed by the service's name
        self._servicios({"id": "pediatria-hospital", "nombre": "Pediatría", "centro": "hospital",
                         "modo": "solicitud", "agenda": r31._MAR_JUE_SAB})
        self.usuario = None
        self.clave = "r33-c6-names"
        out = self._say_turn(
            "Guten Tag, mein Enkel ist 6 Jahre alt. An welchen Tagen und zu welchen Uhrzeiten "
            "gibt es einen Kinderarzt?",
            _call("search_services", query="Pediatría", horario=True),
            _say("Pädiatrie gibt es im Hospital und im CAPS Norte."))
        texto = out["texto"]
        self.assertIn("Pädiatrie —", texto)
        self.assertNotIn("Pediatría", texto, texto)

    def test_the_spanish_conversation_keeps_the_pack_name(self):
        out = self._say_turn(
            "¿Qué turnos hay de cardiología?",
            _call("available_appointments", service_id="cardiologia-hospital"),
            _say("Estos son los primeros de Cardiología:"))
        nombres = {t.get("nombre") for t in out.get("turnos") or []}
        self.assertEqual(nombres, {"Cardiología"})


class J10ThePacksOwnNameStillFinds(unittest.TestCase):
    """Searching in the conversation's language must not lose the pack's own
    name: the model passes «Dermatología» under an English chat, and a two-letter
    «de» in «Castración de gato» was a prefix of it, so every service matched."""

    def test_a_short_word_is_no_prefix(self):
        self.assertFalse(chat_tools._stems_compatibles(["dermatologia"], ["castracion", "de", "gato"]))
        self.assertTrue(chat_tools._stems_compatibles(["gynecolog"], ["gynecology"]))

    def test_the_packs_name_ranks_first_in_another_language(self):
        servicios = [{"id": "castracion-gato", "nombre": "Castración de gato", "centro": "c", "modo": "solicitud"},
                     {"id": "dermatologia", "nombre": "Dermatología", "centro": "c", "modo": "solicitud"}]
        nombres = {"castracion-gato": "Cat neutering", "dermatologia": "Dermatology"}
        with patch("app.patient_web.catalog.services", return_value=servicios), \
                patch.object(chat_tools, "_nombres_localizados", return_value=nombres), \
                patch.object(chat_tools, "_info_servicio",
                             side_effect=lambda s, *a, **k: {"servicio_id": s["id"]}), \
                patch.object(chat_tools, "_paginas_de_la_busqueda", return_value=[]), \
                patch.object(chat_tools, "_variantes_del_centro", return_value=set()):
            out = chat_tools.TOOL_FNS["search_services"](
                None, {"query": "Dermatología"}, chat_tools.ToolInvocation(language="en"))
        self.assertEqual([r["servicio_id"] for r in out["resultados"]], ["dermatologia"], out)


if __name__ == "__main__":
    unittest.main()
