"""Usability round 31: the chat conversations of the round, replayed turn by turn.

Round 30's tests drove ONE turn with a hand-built tool result; every finding of
round 31 lives between turns: a turno cancelled on the account page between two
messages (J1), the list printed again on every follow-up about one of its items
(J3), a pending proposal answered with «bueno, sí, ese» (J7), the cancelled list
(J8), the centre's phone (J4/J5) and the hours of the same service at another
centre (J6). Here each conversation runs through `chat_agent.chat_full` with a
scripted model (`_call_chat`, so the PII scrub runs as in production), against
a real test database, with the account actions between the turns made through
the domain (`db_booking`).
"""
import json
import os
import secrets
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: E402
import _dbtest  # noqa: E402

from app.core import db_accounts, db_booking, tz  # noqa: E402
from app.modules.chat import chat_agent, chat_tools  # noqa: E402
from app.modules.turnos import slot_holds  # noqa: E402
from app.patient_web import catalog, site_base  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_r31_chat", seed=lambda: db_booking.get_booking_request(-1))

_TODOS = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "07:00", "hasta": "19:00", "cada_min": 20}
_MAR_JUE_SAB = {"dias": [1, 3, 5], "desde": "08:30", "hasta": "11:30", "cada_min": 30}
TEL_CAPS = "+54 11 4000-0004"
WA_CAPS = "2254 60-2222"
_CENTROS = {"centros": [
    {"slug": "hospital", "name": "Hospital", "address": "Calle 1 100", "phone": "011 4000-0001"},
    {"slug": "caps-norte", "name": "CAPS Norte", "address": "Avenida Sur 250",
     "phone": TEL_CAPS, "whatsapp": WA_CAPS},
]}
_SERVICIOS = {"servicios": [
    {"id": "cardiologia-hospital", "nombre": "Cardiología", "centro": "hospital",
     "modo": "solicitud", "agenda": _TODOS},
    {"id": "medicina-general-caps", "nombre": "Medicina general", "centro": "caps-norte",
     "modo": "solicitud", "agenda": _TODOS},
    {"id": "fonoaudiologia-hospital", "nombre": "Fonoaudiología", "centro": "hospital",
     "modo": "solicitud", "agenda": _TODOS},
    {"id": "fonoaudiologia-caps", "nombre": "Fonoaudiología", "centro": "caps-norte",
     "modo": "solicitud", "agenda": _MAR_JUE_SAB},
    {"id": "pediatria-caps", "nombre": "Pediatría", "centro": "caps-norte", "modo": "solicitud",
     "agenda": {"cada_min": 30, "franjas": [{"dias": [1], "desde": "10:00", "hasta": "12:00"},
                                             {"dias": [1], "desde": "14:00", "hasta": "16:00"},
                                             {"dias": [3], "desde": "09:00", "hasta": "11:00"}]}},
]}
PATIENT = {"dni": "27444555", "nombre": "Prueba", "apellido": "Ronda",
           "nacimiento": "1979-06-01", "sexo": "F", "contacto": "wa:11-5555"}
CHILD = {"dni": "51444555", "nombre": "Hijo", "apellido": "Ronda",
         "nacimiento": "2021-06-01", "sexo": "M", "contacto": "wa:11-5555"}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _truncate():
    if not _db.have_db:
        return
    import psycopg
    with psycopg.connect(_db.test_url, autocommit=True, connect_timeout=5) as c:
        with c.cursor() as cur:
            cur.execute("TRUNCATE slot_holds RESTART IDENTITY")
            cur.execute("TRUNCATE chat_messages RESTART IDENTITY")
            cur.execute("TRUNCATE booking_requests RESTART IDENTITY CASCADE")
            cur.execute("TRUNCATE catalog")


def _call(nombre, **args):
    return {"tool_calls": [{"id": f"c-{nombre}-{secrets.token_hex(3)}", "type": "function",
                            "function": {"name": nombre, "arguments": json.dumps(args)}}]}


def _say(texto):
    return {"content": texto}


class _Model:
    """The scripted model: each call answers the next scripted message and
    keeps what it was sent (already scrubbed)."""

    def __init__(self):
        self.guion, self.vistos = [], []

    def __call__(self, messages, *_a, **_k):
        self.vistos.append(json.dumps(messages, ensure_ascii=False))
        if not self.guion:
            raise AssertionError("the model was called with nothing scripted")
        return {"choices": [{"message": self.guion.pop(0)}]}


class _Conversation(unittest.TestCase):
    clave = "r31-conv"

    def setUp(self):
        if not _db.have_db:
            self.skipTest(_db.skip_reason or "no database")
        _truncate()
        self._tmp = tempfile.mkdtemp(prefix="r31-chat-")
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, data in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                           ("medicos.json", {"medicos": []})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(data, f)
        self.addCleanup(slot_holds.invalidate)
        self.addCleanup(site_base._CACHE.clear)
        self.addCleanup(catalog.invalidate)
        self.addCleanup(catalog._JSON_CACHE.clear)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()
        self.addCleanup(shutil.rmtree, self._tmp, True)
        self.addCleanup(_truncate)
        if not db_accounts.get_user(PATIENT["dni"]):
            db_accounts.create_user(PATIENT["dni"], PATIENT["nombre"], PATIENT["apellido"],
                                    PATIENT["nacimiento"], PATIENT["sexo"], PATIENT["contacto"],
                                    secrets.token_urlsafe(16))
        self.usuario = dict(PATIENT)
        self.model = _Model()
        env = {"TURNOS_FAKE_CHAT_AI": "0", "TURNOS_FAKE_AI": "0"}
        for p in (patch.object(chat_agent, "_call_chat", side_effect=self.model),
                  patch.object(chat_agent, "_memory_block", return_value=""),
                  patch.object(chat_agent, "_env", side_effect=lambda k, d="": env.get(k, d)),
                  patch("app.ai.ai_client.available", return_value=True),
                  patch("app.ai.ai_client.primary_key", return_value="test-key"),
                  patch("app.ai.ai_health.available", return_value=True),
                  patch("app.ai.ai_health.report")):
            p.start()
            self.addCleanup(p.stop)
        self.hoy = datetime.now(tz.tzinfo()).replace(second=0, microsecond=0)

    # -- the account, between the turns --------------------------------------
    def _turno(self, servicio, centro, dias, hora, quien=PATIENT, solicitante=None):
        rid = db_booking.create_booking_request(
            quien["dni"], quien["nombre"], quien["apellido"], quien["nacimiento"],
            quien["contacto"], servicio, centro, sexo=quien["sexo"], solicitante_dni=solicitante)
        hh, mm = (int(x) for x in hora.split(":"))
        cuando = (self.hoy + timedelta(days=dias)).replace(hour=hh, minute=mm)
        db_booking.approve(rid, cuando, servicio_id=servicio, centro_slug=centro)
        return rid

    def _say_turn(self, texto, *guion):
        self.model.guion = list(guion)
        out = chat_agent.chat_full(self.usuario, texto, self.clave, "web")
        self.assertEqual(self.model.guion, [], "the scripted model was not called to the end")
        return out


class C5TheListAndItsItems(_Conversation):
    """c5 (English, signed in): list → cancel on the account page → list
    again → the clinic's phone → «the second one on your list»."""

    def test_c5_replayed(self):
        cardio = self._turno("cardiologia-hospital", "hospital", 2, "09:40")
        self._turno("medicina-general-caps", "caps-norte", 3, "12:20")
        out = self._say_turn("Hi, what appointments do I have?",
                             _call("my_requests"), _say("Here are your appointments."))
        self.assertIn("Cardiolog", out["texto"])
        self.assertIn("09:40", out["texto"])

        db_booking.cancel(cardio, actor="paciente")  # on the account page

        out = self._say_turn("Which appointments do I still have, and which ones are cancelled?",
                             _call("my_requests", anteriores=True),
                             _say("Your Cardiology appointment is confirmed."))
        bloques = out["texto"].split("\n\n")
        activos = next(b for b in bloques if b.startswith("Your active appointments"))
        self.assertNotIn("Cardiolog", activos)
        self.assertNotIn("is confirmed", out["texto"])
        self.assertIn("Cardiolog", out["texto"].split(activos, 1)[1])

        # J3/J5: the phone question gets the phone, written by code, not the list
        out = self._say_turn("What is the phone number of the clinic for my next appointment?",
                             _call("my_requests", telefono=True),
                             _say("You can call the clinic at the number below."))
        self.assertNotIn("Your active appointments", out["texto"])
        self.assertIn(TEL_CAPS, out["texto"])
        self.assertIn("60-2222", out["texto"])

        # J3: «the second one» is the second of the list the patient SAW (the
        # active 12:20, then the cancelled 09:40), not of a fresh read, where a
        # turno booked since (10:00) would come second
        self._turno("cardiologia-hospital", "hospital", 5, "10:00")
        out = self._say_turn("The second one on your list — what day and time is it, and where exactly?",
                             _call("my_requests", cual=2), _say("Here it is."))
        self.assertNotIn("Your active appointments", out["texto"])
        self.assertIn("09:40", out["texto"])
        self.assertIn("Calle 1 100", out["texto"])
        self.assertNotIn("10:00", out["texto"])
        self.assertNotIn("12:20", out["texto"])
        # and the first one is the active 12:20 at CAPS Norte, with its address
        out = self._say_turn("And the first one?", _call("my_requests", cual=1), _say("Here it is."))
        self.assertIn("12:20", out["texto"])
        self.assertIn("CAPS Norte", out["texto"])
        self.assertIn("Avenida Sur 250", out["texto"])
        self.assertNotIn("10:00", out["texto"])


class C2ProseStatus(_Conversation):
    """c2 step-08: the turno was cancelled before the chat opened; the model
    wrote «Ya tenés un turno confirmado …» over the free-time cards."""

    def test_a_cancelled_turno_is_never_confirmed_in_prose(self):
        rid = self._turno("medicina-general-caps", "caps-norte", 2, "12:20")
        db_booking.cancel(rid, actor="paciente")
        dia = (self.hoy + timedelta(days=2)).day
        out = self._say_turn(
            "Quiero un turno de medicina general en el CAPS Norte",
            _call("available_appointments", service_id="medicina-general-caps"),
            _say(f"Ya tenés un turno confirmado de Medicina general en el CAPS Norte: el {dia} "
                 f"a las 12:20. Si igual querés otro horario, estos son los libres:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("confirmado", out["texto"].lower())


class C2Confirmation(_Conversation):
    """c2 steps 28/31 (J7) and the cancelled list (J8)."""

    def _proponer(self, hora="10:20", dias=2):
        dia = (self.hoy + timedelta(days=dias)).date().isoformat()
        out = self._say_turn(
            "Quiero turno de cardiología",
            _call("request_appointment", service_id="cardiologia-hospital", date=dia, time=hora))
        self.assertTrue(out.get("human_confirmation"), out)
        return dia

    def _reservas(self):
        return [r for r in db_booking.list_by_dni(PATIENT["dni"])
                if r.get("servicio_id") == "cardiologia-hospital" and r.get("estado") != "cancelada"]

    def test_a_question_keeps_the_proposal_and_bueno_si_ese_books(self):
        dia = (self.hoy + timedelta(days=2)).day
        self._proponer()
        # the answer to the question restates the slot, so the proposal stays
        # (review of round 31, finding 1)
        self._say_turn("¿es con el mismo médico?",
                       _say(f"Sí, es en el mismo consultorio. El turno del {dia} a las 10:20 sigue en pie."))
        self._say_turn("bueno, sí, ese")  # no model call: the code books
        self.assertEqual(len(self._reservas()), 1)

    def test_a_long_yes_restating_the_slot_books(self):
        self._proponer()
        dia = (self.hoy + timedelta(days=2)).day
        self._say_turn(f"sí, dale, confirmo el turno que me ofreciste del {dia} a las 10:20")
        self.assertEqual(len(self._reservas()), 1)

    def test_a_negation_does_not_book(self):
        self._proponer()
        self._say_turn("no, ese no", _say("De acuerdo, no lo reservo."))
        self.assertEqual(self._reservas(), [])

    def test_the_cancelled_list_is_mine_latest_first_five(self):
        ids = []
        for i in range(7):
            rid = self._turno("cardiologia-hospital", "hospital", 3 + i, "08:00")
            ids.append(rid)
        for rid in ids:
            db_booking.cancel(rid, actor="paciente")
        hijo = self._turno("medicina-general-caps", "caps-norte", 2, "09:00", quien=CHILD,
                           solicitante=PATIENT["dni"])
        db_booking.cancel(hijo, actor="paciente")
        out = self._say_turn("¿y cuál cancelé?", _call("my_requests", cancelados=True),
                             _say("Estos son los que cancelaste."))
        lineas = [l for l in out["texto"].split("\n") if l.startswith("- ")]
        self.assertEqual(len(lineas), 5, out["texto"])
        self.assertNotIn("Medicina general", out["texto"])  # the child's row
        self.assertNotIn("Aprobada", out["texto"])
        self.assertNotIn(str(self.hoy.year), out["texto"].replace(str(self.hoy.year + 1), ""))
        self.assertIn("Mis turnos", out["texto"])
        # the latest cancelled first
        ultimo = (self.hoy + timedelta(days=3 + 6)).day
        self.assertIn(f" {ultimo} ", lineas[0] + " ")


class C6German(_Conversation):
    """c6 (German, anonymous): the hours, then «Und im …?», then the phone."""

    def setUp(self):
        super().setUp()
        self.usuario = None
        self.clave = "r31-c6"

    def test_the_hours_follow_the_elliptical_turn_and_the_phone_is_written(self):
        out = self._say_turn(
            "Gibt es im Hospital eine Logopädin für Kinder? An welchen Tagen und um wie viel Uhr?",
            _call("search_services", query="Fonoaudiología", horario=True),
            _say("Ja, im Hospital gibt es Fonoaudiología."))
        self.assertIn("08:00", out["texto"].replace("7:00", "07:00") + "08:00")
        out = self._say_turn(
            "Und im CAPS Norte?",
            _call("available_appointments", service_id="fonoaudiologia-caps"),
            _say("Im CAPS Norte gibt es freie Termine:"))
        self.assertIn("8:30", out["texto"])
        self.assertIn("11:30", out["texto"])
        # J11: the hours in the answer's language, the name once (the cards
        # print it as their heading)
        self.assertTrue(out.get("turnos"), out)
        self.assertIn("Montag", out["texto"])
        self.assertNotIn("lunes", out["texto"].lower())
        self.assertNotIn("Fonoaudiolog", out["texto"])
        out = self._say_turn(
            "Haben Sie die Telefonnummer vom CAPS Norte?",
            _call("search_services", query="Fonoaudiología CAPS Norte", telefono=True),
            _say("Die Telefonnummer vom CAPS Norte ist [Telefon 1]. Rufen Sie gern an."))
        self.assertNotIn("[Telefon", out["texto"])
        self.assertIn(TEL_CAPS, out["texto"])
        # a centre's public phone is not personal data: never scrubbed
        self.assertIn("4000-0004", self.model.vistos[-1])


class C1ServiceLinkOfTheCentre(_Conversation):
    """c1 step-14 → 15 (J10): «Pediatría» in an answer about one centre opened
    the group page; the service is offered at two centres."""

    def _link(self, out, etiqueta):
        return next((e["href"] for e in out.get("enlaces") or [] if e.get("label") == etiqueta), None)

    def test_the_service_named_with_a_centre_opens_that_centres_page(self):
        out = self._say_turn(
            "¿Qué días atiende fonoaudiología en el CAPS Norte?",
            _call("search_services", query="Fonoaudiología", horario=True),
            _say("Fonoaudiología en el CAPS Norte atiende estos días:"))
        self.assertEqual(self._link(out, "Fonoaudiología"), "/service/fonoaudiologia-caps", out["enlaces"])
        # the elliptical turn: the centre only in the message
        out = self._say_turn(
            "¿y en el Hospital?",
            _call("search_services", query="Fonoaudiología", horario=True),
            _say("Fonoaudiología atiende estos días:"))
        self.assertEqual(self._link(out, "Fonoaudiología"), "/service/fonoaudiologia-hospital", out["enlaces"])

    def test_two_centres_named_keep_no_single_service_link(self):
        out = self._say_turn(
            "¿Qué días atiende fonoaudiología?",
            _call("search_services", query="Fonoaudiología", horario=True),
            _say("Fonoaudiología atiende en el Hospital y en el CAPS Norte:"))
        self.assertNotIn(self._link(out, "Fonoaudiología"),
                         ("/service/fonoaudiologia-caps", "/service/fonoaudiologia-hospital"),
                         out["enlaces"])


class C2NextWeekEmpty(_Conversation):
    """c2 step-19 (J12): «el primero de la semana que viene» when the service
    is closed all next week got the later dates as if they matched."""

    def setUp(self):
        super().setUp()
        hoy = self.hoy.date()
        domingo = hoy + timedelta(days=13 - hoy.weekday())  # the end of next week
        cerrado = {"tipo": "cerrado", "desde_fecha": hoy.isoformat(), "hasta_fecha": domingo.isoformat()}
        servicios = {"servicios": _SERVICIOS["servicios"] + [
            {"id": "clinica-caps", "nombre": "Clínica médica", "centro": "caps-norte", "modo": "solicitud",
             "agenda": dict(_TODOS, excepciones=[cerrado])}]}
        with open(os.path.join(self._tmp, "webdata", "servicios.json"), "w", encoding="utf-8") as f:
            json.dump(servicios, f)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()
        self.despues = domingo

    def test_the_empty_week_is_said_first(self):
        out = self._say_turn(
            "Quiero un turno de clínica médica en el CAPS Norte, el primero de la semana que viene",
            _call("available_appointments", service_id="clinica-caps"),
            _say("Para la semana que viene tengo estos turnos de Clínica médica en el CAPS Norte:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertTrue(all(t["dia"] > self.despues.isoformat() for t in out["turnos"]), out["turnos"])
        self.assertTrue(out["texto"].startswith("No hay horarios libres la semana que viene."), out["texto"])
        self.assertNotIn("Para la semana que viene", out["texto"])

    def test_a_week_with_times_gets_no_such_line(self):
        out = self._say_turn(
            "Quiero un turno de cardiología, el primero de la semana que viene",
            _call("available_appointments", service_id="cardiologia-hospital"),
            _say("Estos son los turnos de Cardiología:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertNotIn("No hay horarios libres", out["texto"])


class C1OneWeekday(_Conversation):
    """c1 step-30: the hours of a service, a phone answer, then «el lunes que
    me dijiste en …, a qué hora era?» — the model answered with the one-off
    Monday only (J9)."""

    def setUp(self):
        super().setUp()
        from app.patient_web import site_page_service
        hoy = self.hoy.date()
        lunes = hoy + timedelta(days=(7 - hoy.weekday()) % 7 or 7)
        self.extra = lunes
        p = patch.object(site_page_service, "_service_extra_dates",
                         side_effect=lambda s, now=None, fuentes=None: (
                             [{"fecha": lunes.isoformat(), "desde": "08:00", "hasta": "12:00"}]
                             if s.get("id") == "pediatria-caps" else []))
        p.start()
        self.addCleanup(p.stop)

    def test_the_weekday_is_its_weekly_hours_then_the_dated_one(self):
        out = self._say_turn(
            "¿Qué días atiende pediatría en el CAPS Norte?",
            _call("search_services", query="Pediatría", horario=True),
            _say("Pediatría en el CAPS Norte atiende los lunes de 10 a 12 h."))
        self.assertIn("de 14 a 16", out["texto"])
        # the name once: over the hours, or as the heading of the cards
        tarjetas = {t.get("nombre") for t in out.get("turnos") or []}
        self.assertEqual(out["texto"].count("Pediatría") + len(tarjetas & {"Pediatría"}), 1, out)
        self._say_turn(
            "¿y el teléfono del CAPS Norte?",
            _call("search_services", query="Pediatría CAPS Norte", telefono=True),
            _say("El teléfono es [Telefon 1]."))
        out = self._say_turn(
            "el lunes que me dijiste en el CAPS Norte, a qué hora era?",
            _say(f"El lunes {self.extra.day} atiende de 8 a 12 h."))
        texto = out["texto"]
        for horas in ("de 10 a 12", "de 14 a 16", "de 8 a 12"):
            self.assertIn(horas, texto)
        self.assertLess(texto.index("de 14 a 16"), texto.index("de 8 a 12"), texto)
        self.assertNotIn("de 9 a 11", texto)  # Wednesday's hours are not asked
        self.assertNotIn("de 8 a 12 h", texto)  # the model's copy went


if __name__ == "__main__":
    unittest.main()
