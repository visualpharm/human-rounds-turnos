"""Code review of usability round 38: the findings, each pinned.

1. A lone number is a day of the month only after an article («el 22», «y el
   22», «para el 22») or when the shared date reader reads it: «¿hay algo a
   las 9 o 10?», «a la tarde tipo 4», «necesito 2 turnos», «mi hijo tiene 5»
   and «kinesiología, 10 sesiones» named no date.
2. A named date with no free time shows the nearest slots after it on any
   weekday, never only that weekday a week later.
3. «¿y el lunes 4?» is the first 4th that is a Monday, never today's 4th
   that is a Friday.
5. Over the cards that move a held turno (`cambio`), the code's proposal is
   the change of THAT turno for its own person, or none: never a plain
   booking for another person of the account.
6. The walk-in window replaces only the model's sentences about the walk-in
   service's hours; a sentence about a bookable service stays, and so do the
   paragraph breaks.
7. A period's day is «not open yet» only when no schedule of the service
   reaches it and works it: one doctor's short window is not the service's.
8. A named date keeps the other slots of the held turno's own day; only the
   held slot itself is out.
10. The new doctor of a change is named when it is another doctor by id,
    never because the same doctor's name is written another way.
"""
import datetime
import unittest
from datetime import date, timedelta
from unittest import mock

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
import test_usability_round37_chat as r37  # noqa: E402
import test_usability_round38_chat as r38c  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking, db_slots, i18n  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402

_db = r31._db
SID = r37.SID
_slot_of = r38c._slot_of


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _dias(out):
    return sorted({date.fromisoformat(str(t.get("dia"))[:10]) for t in out.get("turnos") or []})


# ---- 1 + 3: the date a message names ------------------------------------------------

class _FridayTheFourth(unittest.TestCase):
    """Today is Friday 4 December 2026 for `date_asked` (its clock patched)."""

    def setUp(self):
        patcher = mock.patch.object(chat_tools, "_hoy_local", return_value=date(2026, 12, 4))
        patcher.start()
        self.addCleanup(patcher.stop)


class F1ALoneNumberIsNoDate(_FridayTheFourth):
    def test_numbers_that_are_hours_or_amounts_name_no_date(self):
        for texto in ("¿hay algo a las 9 o 10?", "a la tarde tipo 4", "necesito 2 turnos",
                      "mi hijo tiene 5", "kinesiología, 10 sesiones"):
            with self.subTest(texto=texto):
                self.assertIsNone(chat_tools.date_asked(texto))

    def test_a_number_after_an_article_is_the_day(self):
        for texto in ("¿y el 22 a la mañana?", "y el 22", "para el 22 si puede ser"):
            with self.subTest(texto=texto):
                self.assertEqual(chat_tools.date_asked(texto), date(2026, 12, 22))


class F3TheWeekdayNamedWithTheDay(_FridayTheFourth):
    def test_monday_the_4th_is_the_next_monday_the_4th(self):
        self.assertEqual(chat_tools.date_asked("¿y el lunes 4?"), date(2027, 1, 4))

    def test_friday_the_4th_is_today(self):
        self.assertEqual(chat_tools.date_asked("¿y el viernes 4?"), date(2026, 12, 4))


# ---- 2: a named date with no free time -----------------------------------------------

class F2ANamedDateWithNoTimesShowsTheNextDays(r38c._Round38):
    """The 22nd closed, the 23rd free: the answer showed the 29th, the next
    day of the same weekday."""

    def setUp(self):
        super().setUp()
        self.fecha = self.hoy.date() + timedelta(days=10)
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside", "modo": "solicitud",
                    "agenda": dict(r37._TODA_LA_SEMANA,
                                   excepciones=[{"tipo": "cerrado", "fecha": self.fecha.isoformat()}])})

    def test_the_next_day_with_times_leads(self):
        out = self._say_turn("¿y el " + str(self.fecha.day) + " a la mañana?",
                             _call("available_appointments", service_id=SID),
                             _say("Estos son los horarios."))
        dias = _dias(out)
        self.assertTrue(dias, out)
        self.assertNotIn(self.fecha, dias)
        self.assertEqual(dias[0], self.fecha + timedelta(days=1), out.get("turnos"))


# ---- 8: the held turno's own day, named ----------------------------------------------

class F8TheHeldDayNamedKeepsItsOtherTimes(r38c._Round38):
    """«¿y el 22 a la tarde?» with the held turno on the 22nd at 08:00: the
    whole 22nd was dropped before the date was read, and the answer said the
    22nd had nothing."""

    def setUp(self):
        super().setUp()
        self.held = self._turno(SID, "riverside", 10, "08:00")
        self.fecha = self.hoy.date() + timedelta(days=10)

    def test_the_afternoon_of_the_held_day_is_offered(self):
        out = self._say_turn("¿y el " + str(self.fecha.day) + " a la tarde?",
                             _call("available_appointments", service_id=SID),
                             _say("Estos son los horarios."))
        self.assertEqual(_dias(out), [self.fecha], out.get("turnos"))
        self.assertTrue(all(str(t.get("hora")) >= "13:00" for t in out["turnos"]), out["turnos"])
        self.assertIn("change=" + str(self.held), out.get("human_confirmation") or "", out)
        self.assertEqual(_slot_of(out["human_confirmation"])[0], self.fecha)

    def test_the_held_slot_itself_is_never_a_card(self):
        out = self._say_turn("¿y el " + str(self.fecha.day) + " a la mañana?",
                             _call("available_appointments", service_id=SID),
                             _say("Estos son los horarios."))
        self.assertEqual(_dias(out), [self.fecha], out.get("turnos"))
        self.assertNotIn("08:00", [t.get("hora") for t in out["turnos"]])


# ---- 5: the change proposal is the held turno's own --------------------------------------

DENTAL = "odontologia-riverside"


class F5TheChangeIsForTheTurnosOwnPerson(r38c._Round38):
    """The child at the limit, the parent under it: the child's search gave
    cards that move the child's turno; a second search of the same turn (for
    another service) replaced the saved search, so the proposal fell back to
    the account holder and asked for a new turno for the parent."""

    def setUp(self):
        super().setUp()
        hijo = r35.HIJO
        db_slots.save_dependent(r31.PATIENT["dni"], hijo["dni"], hijo["nombre"], hijo["apellido"],
                                hijo["nacimiento"], hijo["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, r31.PATIENT["dni"], hijo["dni"])
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside",
                    "modo": "solicitud", "agenda": r37._TODA_LA_SEMANA},
                   {"id": DENTAL, "nombre": "Odontología", "centro": "riverside",
                    "modo": "solicitud", "agenda": r37._TODA_LA_SEMANA})
        self.held = self._turno(SID, "riverside", 2, "09:00", quien=hijo, solicitante=r31.PATIENT["dni"])

    def test_the_proposal_moves_the_childs_turno(self):
        out = self._say_turn("¿qué horarios hay?",
                             _call("available_appointments", service_id=SID, patient_dni=r35.HIJO["dni"]),
                             _call("available_appointments", service_id=DENTAL),
                             _say("Estos son los horarios."))
        enlace = out.get("human_confirmation") or ""
        self.assertIn("/service/" + SID + "/", enlace, out["texto"])
        self.assertIn("change=" + str(self.held), enlace, out["texto"])
        self.assertNotIn("para Prueba", out["texto"])
        # «sí» never books a second Medicina general for the parent
        self._say_turn("sí")
        mios = [f for f in db_booking.requests_of_patient(r31.PATIENT["dni"])
                if f.get("servicio_id") == SID and f.get("estado") in ("pendiente", "aprobada")]
        self.assertEqual(mios, [])


# ---- 10: the same doctor written another way --------------------------------------------

class F10TheSameDoctorById(r38c._Round38):
    """The held turno's doctor written «MAÑANA ANA» (surname first, as the
    desk types it) and the slot's «Ana Mañana»: the same doctor, named as new."""

    def setUp(self):
        super().setUp()
        import json
        import os
        from app.patient_web import catalog
        medicos = {"medicos": [
            {"id": "ana-manana", "nombre": "Ana Mañana", "especialidad": "Médica clínica",
             "cluster": "medicina-general", "centro": "riverside",
             "centros": [{"centro": "riverside", "franjas": [dict(r38c._MANANA)]}]},
            {"id": "bruno-tarde", "nombre": "Bruno Tarde", "especialidad": "Médico clínico",
             "cluster": "medicina-general", "centro": "riverside",
             "centros": [{"centro": "riverside", "franjas": [dict(r38c._TARDE)]}]}]}
        with open(os.path.join(self._tmp, "webdata", "medicos.json"), "w", encoding="utf-8") as f:
            json.dump(medicos, f)
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside",
                    "cluster": "medicina-general", "modo": "solicitud"})
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        quien = r31.PATIENT
        self.held = db_booking.create_booking_request(
            quien["dni"], quien["nombre"], quien["apellido"], quien["nacimiento"],
            quien["contacto"], SID, "riverside", sexo=quien["sexo"])
        cuando = (self.hoy + timedelta(days=1)).replace(hour=8, minute=0)
        db_booking.approve(self.held, cuando, servicio_id=SID, centro_slug="riverside",
                           medico_asignado="MAÑANA ANA", medico_asignado_id="ana-manana")

    def _pregunta(self, out):
        lineas = [l for l in out["texto"].split("\n") if "¿Lo cambio al" in l]
        self.assertTrue(lineas, out["texto"])
        return lineas[-1]

    def test_the_same_doctor_is_not_named(self):
        out = self._say_turn("¿y el viernes a la mañana?",
                             _call("available_appointments", service_id=SID, franja="morning", dia_semana=4),
                             _say("Estos son los horarios del viernes a la mañana."))
        self.assertNotIn(", con ", self._pregunta(out))

    def test_another_doctor_is_still_named(self):
        out = self._say_turn(r38c.C1_VIERNES,
                             _call("available_appointments", service_id=SID, franja="afternoon", dia_semana=4),
                             _say("Estos son los horarios del viernes a la tarde."))
        self.assertIn("Bruno Tarde", self._pregunta(out))


# ---- 6: the walk-in window and the other services' sentences -----------------------------

_ODONTO = {"nombre": "Odontología", "centro": "CAPS Ostende", "ahora": "Lun 7 cerrado; Mié 9 de 8 a 11:30",
           "cerrado_ahora": True, "se_pide_por_aca": False}
_PEDIATRIA = {"nombre": "Pediatría", "centro": "CAPS Ostende", "se_pide_por_aca": True}


class F6OnlyTheWalkinsHoursGo(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def test_a_bookable_services_sentence_and_the_paragraphs_stay(self):
        from app.modules.chat import chat_walkin
        tools = [("search_services", {"servicios": [dict(_ODONTO), dict(_PEDIATRIA)]})]
        pedido = "¿cuándo atiende odontología en Ostende? y pediatría?"
        texto = ("La Odontología es por orden de llegada, de lunes a viernes de 8 a 12.\n\n"
                 "Pediatría da turnos el martes a las 10:00 y se pide acá.\n\n"
                 "¿Querés que te busque un turno de Pediatría?")
        linea = chat_walkin.window_line(tools, pedido, texto, "es")
        self.assertIn("Mié 9 de 8 a 11:30", linea)
        out = chat_walkin.with_window(texto, linea, tools, pedido)
        self.assertIn(linea, out)
        self.assertNotIn("lunes a viernes", out)
        self.assertIn("Pediatría da turnos el martes a las 10:00 y se pide acá.\n\n¿Querés", out)

    def test_a_sentence_naming_no_service_still_goes(self):
        from app.modules.chat import chat_walkin
        tools = [("search_services", {"servicios": [dict(_ODONTO)]})]
        texto = "En Ostende la Odontología es sin turno. Los días cerrados son martes y sábados."
        linea = chat_walkin.window_line(tools, "", texto, "es")
        out = chat_walkin.with_window(texto, linea, tools, "")
        self.assertNotIn("martes y sábados", out)
        self.assertIn("es sin turno", out)


# ---- 7: a period one doctor's window does not reach yet ----------------------------------

_LUNES = datetime.datetime(2026, 7, 6, 7, 0)
_DIARIO = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "08:00", "hasta": "10:00", "cada_min": 20}


class F7APeriodAnotherDoctorAlreadyReaches(unittest.TestCase):
    def setUp(self):
        from app.modules.turnos import site_holidays
        from app.patient_web import site_availability, site_base
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)
        self.sv = {"id": "svc-x", "nombre": "Clínica", "centro": "caps-x", "modo": "turno"}
        largo = {"id": "largo", "dias_anticipacion": 31}
        corto = {"id": "corto", "dias_anticipacion": 14}
        agendas = [({"franjas": [dict(_DIARIO)]}, largo), ({"franjas": [dict(_DIARIO)]}, corto)]
        for target, name, value in ((site_base, "_today_art", _LUNES.date()), (site_base, "_now_art", _LUNES),
                                    (site_holidays, "by_date", {}),
                                    (site_availability, "_schedules_of", agendas)):
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _linea(self, desde, hasta):
        from app.patient_web import site_slot_lines
        d = _LUNES.date()
        return site_slot_lines.period_opening(self.sv, d + timedelta(days=desde), d + timedelta(days=hasta),
                                              now=_LUNES)

    def test_a_week_inside_the_longer_window_is_open(self):
        self.assertIsNone(self._linea(20, 26))

    def test_a_week_past_both_windows_says_when_it_opens(self):
        self.assertIn("se habilitan", self._linea(40, 46) or "")


if __name__ == "__main__":
    unittest.main()
