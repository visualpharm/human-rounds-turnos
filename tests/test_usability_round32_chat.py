"""Usability round 32: the chat conversations of the round, replayed turn by turn.

The same harness as `test_usability_round31_chat`: each conversation runs
through `chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII
scrub runs as in production) on a real test database, with the account actions
between the turns made through the domain (`db_booking`). Every test here is a
finding of round 32 (J1-J10), with the patient's own words where the finding
hangs on them.
"""
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
from test_usability_round31_chat import PATIENT, TEL_CAPS, _call, _say  # noqa: E402

from app.core import db_booking, i18n, tz  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402
from app.modules.turnos import slot_holds  # noqa: E402
from app.patient_web import catalog, site_base  # noqa: E402

_db = r31._db
# the agenda counts Sunday as 0: Monday, Wednesday and Friday
_LUN_MIE_VIE = {"dias": [1, 3, 5], "desde": "09:00", "hasta": "13:00", "cada_min": 30}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Round32(r31._Conversation):
    clave = "r32-conv"

    def _servicios(self, *extra):
        """The fixture's services plus `extra`, read again by the catalog."""
        servicios = {"servicios": r31._SERVICIOS["servicios"] + list(extra)}
        with open(os.path.join(self._tmp, "webdata", "servicios.json"), "w", encoding="utf-8") as f:
            json.dump(servicios, f)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()

    def _proponer(self, hora="10:20", dias=2, mensaje="Quiero turno de cardiología"):
        dia = (self.hoy + timedelta(days=dias)).date().isoformat()
        out = self._say_turn(
            mensaje,
            _call("request_appointment", service_id="cardiologia-hospital", date=dia, time=hora))
        self.assertTrue(out.get("human_confirmation"), out)
        return self.hoy + timedelta(days=dias)

    def _reservas(self):
        return [r for r in db_booking.list_by_dni(PATIENT["dni"])
                if r.get("servicio_id") == "cardiologia-hospital" and r.get("estado") != "cancelada"]

    def _horas_reservadas(self):
        # a pending request keeps its hour in requested_at (turno_dt is set on
        # approval), read in the installation's timezone
        horas = []
        for r in self._reservas():
            valor = r.get("turno_dt") or r.get("requested_at")
            if isinstance(valor, str):
                valor = datetime.fromisoformat(valor)
            horas.append(valor.astimezone(tz.tzinfo()).strftime("%H:%M") if valor else "")
        return sorted(horas)


# ---- confirmation (J1, J4, J10) ---------------------------------------------

class J1ANaturalYesBooks(_Round32):
    """c1 steps 3-5: a proposal, «sí, pero mejor a las 11:10» (a new proposal),
    then «sí, dale, reservame ese» — read as no, and the model wrote «Listo,
    quedó confirmado…» with nothing booked."""

    def test_si_dale_reservame_ese_books_the_live_proposal(self):
        dia = self._proponer("08:40", dias=1)
        # another hour is no yes to the first proposal: the model proposes it
        self._say_turn(
            "sí, pero mejor a las 11:00",
            _call("request_appointment", service_id="cardiologia-hospital",
                  date=dia.date().isoformat(), time="11:00"))
        self.assertEqual(self._reservas(), [])
        self._say_turn("sí, dale, reservame ese")  # the code books, no model call
        self.assertEqual(self._horas_reservadas(), ["11:00"])

    def test_a_yes_with_words_of_its_own_books(self):
        for texto in ("dale, me sirve, reservalo", "perfecto, ese me queda bien"):
            with self.subTest(texto=texto):
                r31._truncate()
                self._proponer()
                self._say_turn(texto)
                self.assertEqual(len(self._reservas()), 1, texto)

    def test_a_hedge_or_another_place_is_no_yes(self):
        for texto in ("sí, pero capaz más tarde", "sí, aunque prefiero el CAPS Norte",
                      "sí, y también quiero pediatría"):
            with self.subTest(texto=texto):
                r31._truncate()
                self._proponer()
                self._say_turn(texto, _say("¿Qué preferís?"))
                self.assertEqual(self._reservas(), [], texto)


class J1NoBookingClaimWithoutABooking(_Round32):
    """J1 invariant: only a booking written this turn says booked."""

    def test_a_claim_over_a_dropped_proposal_is_the_proposal_again(self):
        dia = self._proponer()
        out = self._say_turn(
            "ah bueno",
            _say(f"Listo, quedó confirmado tu turno del {dia.day} a las 10:20. "
                 f"Lo podés ver en Mis turnos."))
        self.assertEqual(self._reservas(), [])
        self.assertNotIn("confirmado", out["texto"].lower())
        self.assertNotIn("Mis turnos", out["texto"])
        self.assertIn("10:20", out["texto"])
        self.assertTrue(out.get("human_confirmation"), out)
        self._say_turn("sí")  # the restated proposal books
        self.assertEqual(self._horas_reservadas(), ["10:20"])

    def test_a_refusal_keeps_the_models_answer(self):
        self._proponer()
        out = self._say_turn("no, ese no", _say("De acuerdo, no lo reservo."))
        self.assertEqual(self._reservas(), [])
        self.assertIn("no lo reservo", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)


class J4YesInEnglish(_Round32):
    """c5 steps 5-6: «Yes please, book that one for me» asked again."""

    def test_yes_please_book_that_one_for_me_books(self):
        self._proponer("08:00", dias=1,
                       mensaje="Please book the first time tomorrow morning at 08:00 for cardiology.")
        self._say_turn("Yes please, book that one for me")
        self.assertEqual(self._horas_reservadas(), ["08:00"])


class J4YesAfterASideQuestion(_Round32):
    """c2 steps 5-7: a side question answered without the slot, then «sí»."""

    def test_the_side_answer_restates_the_proposal_and_si_books(self):
        self._proponer()
        out = self._say_turn("¿y el hospital dónde queda exactamente?",
                             _say("El Hospital queda en Calle 1 100."))
        self.assertIn("Calle 1 100", out["texto"])
        self.assertIn("10:20", out["texto"])
        self.assertTrue(out.get("human_confirmation"), out)
        self._say_turn("sí")
        self.assertEqual(self._horas_reservadas(), ["10:20"])

    def test_new_cards_on_the_side_turn_still_retire_it(self):
        # review of round 31, finding 1 stays
        self._proponer()
        self._say_turn("¿hay algo más temprano?",
                       _call("available_appointments", service_id="cardiologia-hospital"),
                       _say("Estos son los horarios más tempranos."))
        self._say_turn("sí", _say("¿Cuál preferís?"))
        self.assertEqual(self._reservas(), [])


class J4TheModelsOwnQuestionIsAProposal(_Round32):
    """c2 step 4: «el segundo» got «¿Confirmo el turno del lunes 21 a las
    12:30?» in prose, with no proposal behind it; the first «sí» only made
    the proposal."""

    def test_a_question_naming_one_shown_slot_is_proposed_by_the_code(self):
        out = self._say_turn("quiero un turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios:"))
        segundo = out["turnos"][1]
        dia = int(segundo["dia"][8:10])
        out = self._say_turn("el segundo",
                             _say(f"¿Confirmo el turno del {dia} a las {segundo['hora']}?"))
        self.assertTrue(out.get("human_confirmation"), out)
        self.assertIn(segundo["hora"], out["texto"])
        self._say_turn("sí")
        self.assertEqual(self._horas_reservadas(), [segundo["hora"]])


class J10TheTimesOfferedAreNamed(_Round32):
    """c1 step 2: «¿y mañana a la mañana?» → «¿Te pido alguno de los dos?»."""

    def test_a_question_over_times_shown_before_shows_them(self):
        out = self._say_turn("quiero un turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios:"))
        a, b = out["turnos"][0], out["turnos"][1]
        out = self._say_turn("¿y a qué hora eran?",
                             _say(f"Están las {a['hora']} y las {b['hora']}. ¿Te pido alguno de los dos?"))
        horas = {(t["dia"], t["hora"]) for t in out.get("turnos") or []}
        self.assertIn((a["dia"], a["hora"]), horas, out)
        self.assertIn((b["dia"], b["hora"]), horas, out)


# ---- unasked blocks (J2, J8, J9) ----------------------------------------------

class J2APhoneQuestionGetsNoTurno(_Round32):
    """c1 step 6: «¿me pasás el teléfono o el WhatsApp de DiabetPin?» got
    another centre's cancelled turno."""

    def test_the_phone_of_the_centre_named_and_no_turno(self):
        rid = self._turno("cardiologia-hospital", "hospital", 3, "09:40")
        db_booking.cancel(rid, actor="paciente")
        out = self._say_turn("¿me pasás el teléfono o el WhatsApp del CAPS Norte?",
                             _call("my_requests", telefono=True),
                             _say("Te paso los datos del centro."))
        self.assertIn(TEL_CAPS, out["texto"])
        self.assertNotIn("Calle 1 100", out["texto"])
        self.assertNotIn("Cardiolog", out["texto"])
        self.assertNotIn("Cancelad", out["texto"])


class J2AnHoursFollowUpGetsNoTurno(r31.C1OneWeekday):
    """c2 step 2: «el lunes que me dijiste, ¿hasta qué hora es?» got a
    cancelled Cardiología card of the same Monday at 08:00."""

    def test_the_weekday_hours_and_no_cancelled_turno(self):
        dias = (self.extra - self.hoy.date()).days
        rid = self._turno("cardiologia-hospital", "hospital", dias, "08:00")
        db_booking.cancel(rid, actor="paciente")
        self._say_turn(
            "¿Qué días atiende pediatría en el CAPS Norte?",
            _call("search_services", query="Pediatría", horario=True),
            _say("Pediatría en el CAPS Norte atiende estos días:"))
        out = self._say_turn(
            "el lunes que me dijiste, ¿hasta qué hora es?",
            _say(f"El lunes {self.extra.day} atiende de 08:00 a 12:00."))
        self.assertNotIn("Cardiolog", out["texto"])
        self.assertNotIn("Cancelad", out["texto"])
        self.assertIn("de 8 a 12", out["texto"])


class J8OneCentresPhone(_Round32):
    """c6 step 3: «Welche Telefonnummer hat das Maternity Center?» got every
    clinic's phone and the cards again."""

    def setUp(self):
        super().setUp()
        self.usuario = None
        self.clave = "r32-c6-phone"

    def test_only_the_named_centres_phone(self):
        out = self._say_turn(
            "Welche Telefonnummer hat das CAPS Norte?",
            _call("search_services", query="Fonoaudiología", telefono=True),
            _say("Hier sind die Telefonnummern:"))
        self.assertIn(TEL_CAPS, out["texto"])
        self.assertNotIn("4000-0001", out["texto"])
        self.assertFalse(out.get("turnos"), out)


class J9NoRepeatedCancelledRow(_Round32):
    """c2 step 8: «¿cuál cancelé?» printed the same 15 Dec 12:20 row twice."""

    def test_the_same_turno_cancelled_twice_is_one_row(self):
        for _ in range(2):
            rid = self._turno("medicina-general-caps", "caps-norte", 4, "12:20")
            db_booking.cancel(rid, actor="paciente")
        otro = self._turno("cardiologia-hospital", "hospital", 5, "09:00")
        db_booking.cancel(otro, actor="paciente")
        out = self._say_turn("¿cuál cancelé?", _call("my_requests", cancelados=True),
                             _say("Estos son los que cancelaste."))
        lineas = [l for l in out["texto"].split("\n") if l.startswith("- ")]
        self.assertEqual(len(lineas), 2, out["texto"])
        self.assertEqual(sum("12:20" in l for l in lineas), 1, out["texto"])


# ---- reference (J3, J6) ---------------------------------------------------------

class J3TheWeekdayShownIsNeverDenied(_Round32):
    """c6 step 6: «Der Mittwoch, den Sie genannt haben – bis wann ist da
    geöffnet?» got «…keinen Mittwoch… ist montags»."""

    def setUp(self):
        super().setUp()
        self.usuario = None
        self.clave = "r32-c6-weekday"

    def test_the_stored_weekday_is_answered_with_its_hours(self):
        self._say_turn(
            "An welchen Tagen arbeitet die Kinderärztin im CAPS Norte?",
            _call("search_services", query="Pediatría", horario=True),
            _say("Die Kinderärztin im CAPS Norte arbeitet an diesen Tagen:"))
        out = self._say_turn(
            "Der Mittwoch, den Sie genannt haben – bis wann ist da geöffnet?",
            _say("Ich habe keinen Mittwoch genannt; die Kinderärztin ist montags da."))
        texto = out["texto"]
        self.assertIn("Mittwoch", texto)
        self.assertIn("11", texto)  # Wednesday 9 to 11
        self.assertNotIn("keinen", texto)
        self.assertNotIn("montags da", texto)
        self.assertNotIn("14", texto)  # Monday's afternoon is not asked


class J6ThePeriodFiltersTheCards(_Round32):
    """c5 step 4 and c6 steps 4-5: «tomorrow morning» started with today, and
    «nächste Woche» returned the cards of «morgen Vormittag»."""

    def test_tomorrow_morning_is_only_tomorrow_morning(self):
        manana = (self.hoy + timedelta(days=1)).date().isoformat()
        out = self._say_turn(
            "I also need cardiology. Is there anything tomorrow morning?",
            _call("available_appointments", service_id="cardiologia-hospital",
                  periodo="tomorrow", franja="morning"),
            _say("Here are the times:"))
        self.assertTrue(out.get("turnos"), out)
        for t in out["turnos"]:
            self.assertEqual(t["dia"], manana, out["turnos"])
            self.assertLess(t["hora"], "13:00", out["turnos"])

    def test_next_week_is_not_tomorrow(self):
        hoy = self.hoy.date()
        lunes = hoy + timedelta(days=7 - hoy.weekday())
        out = self._say_turn(
            "Und nächste Woche?",
            _call("available_appointments", service_id="cardiologia-hospital", periodo="next_week"),
            _say("Nächste Woche gibt es diese Termine:"))
        self.assertTrue(out.get("turnos"), out)
        for t in out["turnos"]:
            self.assertGreaterEqual(t["dia"], lunes.isoformat(), out["turnos"])
            self.assertLessEqual(t["dia"], (lunes + timedelta(days=6)).isoformat(), out["turnos"])

    def test_an_empty_period_is_said_first_in_german(self):
        hoy = self.hoy.date()
        domingo = hoy + timedelta(days=13 - hoy.weekday())
        cerrado = {"tipo": "cerrado", "desde_fecha": hoy.isoformat(), "hasta_fecha": domingo.isoformat()}
        self._servicios({"id": "clinica-caps", "nombre": "Clínica médica", "centro": "caps-norte",
                         "modo": "solicitud", "agenda": dict(r31._TODOS, excepciones=[cerrado])})
        out = self._say_turn(
            "Und nächste Woche?",
            _call("available_appointments", service_id="clinica-caps", periodo="next_week"),
            _say("Nächste Woche gibt es diese Termine:"))
        self.assertTrue(out.get("turnos"), out)
        periodo = i18n.t_or("assistant.period.next_week", "la semana que viene", "de")
        lead = i18n.t_or("assistant.period_empty",
                         "No hay horarios libres {period}. Estos son los más cercanos:", "de",
                         period=periodo)
        self.assertTrue(out["texto"].startswith(lead), out["texto"])


# ---- names (J7) --------------------------------------------------------------------

class J7OneNamePerService(_Round32):
    """c5: «Dentistry general» in the proposal, «General dentistry» in the
    receipt; c6: «mittwoch» in lower case."""

    def test_the_proposal_and_the_receipt_use_the_localized_name(self):
        nombres = {"cardiologia-hospital": "Cardiology"}
        with patch.object(chat_tools, "_nombres_localizados",
                          side_effect=lambda servicios, lang=None: (
                              {} if str(lang or "es").startswith("es")
                              else {s.get("id"): nombres.get(s.get("id"), s.get("nombre"))
                                    for s in servicios})):
            out = self._say_turn(
                "Please book cardiology tomorrow at 08:00.",
                _call("request_appointment", service_id="cardiologia-hospital",
                      date=(self.hoy + timedelta(days=1)).date().isoformat(), time="08:00"))
            self.assertIn("Cardiology", out["texto"])
            self.assertNotIn("Cardiología", out["texto"])
            enlaces = [e.get("label") for e in out.get("enlaces") or []]
            self.assertNotIn("Cardiología", enlaces)
            out = self._say_turn("Confirm")
            self.assertIn("Cardiology", out["texto"])
            self.assertNotIn("Cardiología", out["texto"])

    def test_german_weekdays_are_capitalised(self):
        self._servicios({"id": "clinica-hospital", "nombre": "Clínica médica", "centro": "hospital",
                         "modo": "solicitud", "agenda": _LUN_MIE_VIE})
        self.usuario = None
        self.clave = "r32-c6-days"
        out = self._say_turn(
            "Ich brauche einen Allgemeinarzt im Hospital. An welchen Tagen und zu welchen Uhrzeiten?",
            _call("search_services", query="Clínica médica", horario=True),
            _say("Im Hospital, montags, mittwochs und freitags von 9 bis 13 Uhr, an Montag, "
                 "keine ärztliche Überweisung nötig."))
        texto = out["texto"]
        self.assertIn("Mittwoch", texto)
        self.assertNotIn("mittwoch ", texto)
        self.assertNotIn(", mittwoch", texto)
        self.assertNotIn("an Montag, keine", texto)


# ---- the card in «Mis turnos» (J5) ---------------------------------------------------

class J5TheChatBookingCarriesWhatTheWizardSends(_Round32):
    """c3: the card the chat's booking left in «Mis turnos» had no day, no hour
    and «el profesional lo asigna el centro» beside a chat that had named the
    doctor — the chat sent neither the wizard's `preferencia` nor its
    `slot_medico_id`."""

    def test_the_booked_row_keeps_the_absolute_day_and_hour(self):
        from app.patient_web import site_schedule
        dia = self._proponer("10:20", dias=2)
        self._say_turn("sí")
        filas = self._reservas()
        self.assertEqual(len(filas), 1, filas)
        escrito = filas[0].get("preferencia_horario") or ""
        self.assertIn(site_schedule.long_date(dia.date().isoformat(), "10:20"), escrito)

    def test_the_public_doctor_of_the_minute_goes_with_it(self):
        from app.modules.turnos import booking_requests as bkr
        doctor = {"id": "dra-ejemplo", "nombre": "ANA EJEMPLO"}
        with patch.object(bkr, "_resolve_slot_doctor", return_value="dra-ejemplo"), \
                patch.object(catalog, "doctors", return_value=[doctor]):
            medico_id, escrito = chat_tools._lo_que_manda_el_wizard(
                "cardiologia-hospital", "2026-12-10", "10:20", "es")
        self.assertEqual(medico_id, "dra-ejemplo")
        self.assertTrue(escrito.startswith("Ana Ejemplo · "), escrito)
        # a doctor who is not public is not named and its id is not sent
        with patch.object(bkr, "_resolve_slot_doctor", return_value="oculto"), \
                patch.object(catalog, "doctors", return_value=[doctor]):
            medico_id, escrito = chat_tools._lo_que_manda_el_wizard(
                "cardiologia-hospital", "2026-12-10", "10:20", "es")
        self.assertIsNone(medico_id)
        self.assertNotIn(" · ", escrito)


if __name__ == "__main__":
    unittest.main()
