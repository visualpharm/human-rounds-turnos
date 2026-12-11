"""Code review of usability round 37: the defects of the round's own fixes.

- F1: a change proposal at the booking limit looked up the held turno of
  whatever DNI the model passed as `patient_dni` and printed its day and
  time. The person is resolved through the holder and their dependents
  first; any other DNI gets the «not in your care» remedy, never a turno.
- F2: the calendar's «X no atiende los lunes» was decided per agenda inside
  that agenda's own window, so in a block of two doctors a Monday the
  shorter-window doctor works read «not worked» past its window. The weekday
  is now read from the live bands of every agenda of the block.
- F3: that sentence named the doctor as stored («PEREZ JUAN»): it goes
  through the shared name formatter.
- F4: the «sí» to a change named «tu turno» for a dependent's turno, turned
  every refusal into one generic line, and moved a turno cancelled or moved
  since the question. The receipt names the person, «same time» says so, and
  a held turno that is no longer the one proposed is not moved: the patient
  gets a fresh proposal.
- F6: the held turno's date in the proposal was formatted in whatever
  language was active, not the conversation's.
- F7: over a named period the model's weekday was dropped when the message
  named no weekday — also when it named a date.
- F8: the age a walk-in sign is read for came from the session row (often
  without a birth date) and read the dependents again for every row.
- F10 (not real, pinned): a holiday today whose window has already ended is
  not named before tomorrow's window.
"""
import datetime
import json
import unittest
from datetime import timedelta
from unittest import mock

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round37_calendar as cal  # noqa: E402
import test_usability_round37_chat as r37  # noqa: E402

from app.core import db_booking, format, hours_parse, i18n  # noqa: E402
from app.modules.chat import chat_slot_state, chat_store, chat_tools  # noqa: E402
from app.modules.turnos import booking_create, booking_horizon  # noqa: E402
from app.patient_web import site_availability, site_catalog, site_slot_lines  # noqa: E402

_db = r31._db
SID = r37.SID
STRANGER = {"dni": "30111222", "nombre": "Ajena", "apellido": "Otra", "nacimiento": "1980-01-01",
            "sexo": "F", "contacto": "wa:11-9999"}
HIJO = dict(r37.HIJO, nacimiento="2018-03-01", contacto="wa:11-5555")
_ES_WORDS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo", "mañana",
             "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
             "octubre", "noviembre", "diciembre")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Review(r37._Round37):
    clave = "r37-review"

    def _pide(self, dia, hora, quien=None, lang="es"):
        args = {"service_id": SID, "date": dia, "time": hora}
        if quien:
            args["patient_dni"] = quien
        return chat_tools._tool_request(self.usuario, args, chat_tools.ToolInvocation(
            channel="web", conversation_key=self.clave, language=lang))

    def _si(self):
        return chat_tools.confirm_booking_reply(self.usuario, "Sí", "web", self.clave, "es")

    def _guardada(self):
        return chat_store.chat_metadata_get("web", self.clave, "booking_proposal") or {}

    def _hijo(self):
        from app.core import db_slots
        db_slots.save_dependent(self.usuario["dni"], HIJO["dni"], HIJO["nombre"], HIJO["apellido"],
                                datetime.date(2018, 3, 1), HIJO["sexo"], HIJO["vinculo"])
        self.addCleanup(db_slots.delete_dependent, self.usuario["dni"], HIJO["dni"])


# ---- F1: a stranger's DNI never reaches the held-turno lookup -----------------------------

class F1AStrangersTurnoIsNeverShown(_Review):

    def test_a_dni_outside_the_account_gets_no_turno_and_no_change(self):
        self._turno(SID, "riverside", 1, "08:00", quien=STRANGER)
        out = self._pide(self.sabado.isoformat(), "13:00", quien=STRANGER["dni"])
        texto = json.dumps(out, ensure_ascii=False)
        self.assertNotIn("08:00", texto)
        self.assertNotIn("cambia", out)
        self.assertNotIn("limite_turnos", out)
        self.assertEqual(out.get("error"), "paciente_no_vinculado", out)
        self.assertNotIn("cambia", self._guardada())

    def test_a_dependent_still_gets_the_change(self):
        self._hijo()
        held = self._turno(SID, "riverside", 1, "08:00", quien=HIJO, solicitante=self.usuario["dni"])
        out = self._pide(self.sabado.isoformat(), "13:00", quien=HIJO["dni"])
        self.assertEqual(out.get("cambia"), held, out)
        self.assertIn("Tomi", out["nota"])


# ---- F4: the «sí» to a change ---------------------------------------------------------

class F4TheMoveNamesThePersonAndRereads(_Review):

    def test_a_dependents_receipt_names_the_dependent(self):
        self._hijo()
        held = self._turno(SID, "riverside", 1, "08:00", quien=HIJO, solicitante=self.usuario["dni"])
        self.assertEqual(self._pide(self.sabado.isoformat(), "13:00", quien=HIJO["dni"]).get("cambia"), held)
        out = self._si()
        self.assertTrue(out.get("ok"), out)
        self.assertIn("Tomi", out["nota"])
        self.assertNotIn("tu turno", out["nota"].lower())
        self.assertNotIn("tu pedido", out["nota"].lower())

    def test_the_same_time_says_it_is_already_that_time(self):
        held = self._turno(SID, "riverside", 1, "08:00")
        manana = (self.hoy + timedelta(days=1)).date().isoformat()
        self.assertEqual(self._pide(manana, "08:00").get("cambia"), held)
        out = self._si()
        texto = json.dumps(out, ensure_ascii=False)
        self.assertNotIn("No pude cambiar", texto)
        self.assertTrue(out.get("nota"), out)
        self.assertIn("08:00", out["nota"])
        self.assertEqual(r37._horas(SID), ["08:00"])

    def test_a_turno_cancelled_before_the_si_is_not_moved(self):
        held = self._turno(SID, "riverside", 1, "08:00")
        self.assertEqual(self._pide(self.sabado.isoformat(), "13:00").get("cambia"), held)
        db_booking.cancel(held, actor="paciente")                 # on the account page
        out = self._si()
        self.assertEqual(db_booking.get_booking_request(held).get("estado"), "cancelada")
        self.assertEqual(r37._horas(SID), [], "nothing is booked or moved on that «sí»")
        self.assertTrue(out.get("confirmation_required"), out)    # a fresh question instead
        self.assertNotIn("cambia", out)
        self.assertNotIn("cambia", self._guardada())
        self.assertTrue(self._guardada(), "the fresh proposal waits for its own «sí»")


# ---- F6: the held date is in the conversation's language -------------------------------

class F6TheHeldDateIsInTheProposalsLanguage(_Review):

    def test_an_english_proposal_has_no_spanish_date(self):
        self._turno(SID, "riverside", 1, "08:00")
        out = self._pide(self.sabado.isoformat(), "13:00", lang="en")
        self.assertTrue(out.get("cambia"), out)
        nota = out["nota"].lower()
        for palabra in _ES_WORDS:
            self.assertNotIn(palabra, nota, out["nota"])
        manana = (self.hoy + timedelta(days=1)).date()
        self.assertIn(manana.strftime("%A").lower(), nota)


# ---- F7: a date the patient names keeps the model's weekday ----------------------------

class F7ADateKeepsTheWeekday(unittest.TestCase):

    def _dia(self, mensaje, dia_semana=4):
        with mock.patch.object(chat_slot_state, "message", return_value=mensaje), \
                mock.patch.object(chat_slot_state, "load", return_value={}), \
                mock.patch.object(chat_slot_state, "conversation", return_value=("web", "r37-review-f7")):
            return chat_tools._slot_search(SID, {"dia_semana": dia_semana, "periodo": "next_week"},
                                           chat_tools.ToolInvocation(channel="web", conversation_key="r37-review-f7"),
                                           "es")["dia"]

    def test_a_date_only_message_keeps_the_day(self):
        # never dropped; since round 38 (J2) it is the named date's own weekday,
        # whatever the model passed
        mensaje = "¿Y el 10 de diciembre a la tarde?"
        self.assertEqual(self._dia(mensaje), chat_tools.date_asked(mensaje).weekday())

    def test_an_english_weekday_keeps_the_day(self):
        self.assertEqual(self._dia("And on Thursday afternoon?"), 4)

    def test_a_message_naming_no_day_still_drops_it(self):
        self.assertIsNone(self._dia("¿Y a la tarde? A la mañana estoy ocupado"))


# ---- F8: the age is read once, from the account ----------------------------------------

class F8TheAgeIsReadOnceFromTheAccount(unittest.TestCase):

    def test_the_account_row_gives_the_age_and_dependents_are_read_once(self):
        usuario = {"dni": "27444555", "nombre": "Prueba"}           # a session row: no birth date
        lista = mock.Mock(return_value=[])
        fila = {"dni": "27444555", "nombre": "Prueba", "nacimiento": "1979-06-01"}
        with mock.patch.object(chat_store, "list_dependents", lista), \
                mock.patch.object(chat_store, "get_user", return_value=fila), \
                mock.patch.object(site_catalog, "_service_by_id", return_value=None), \
                mock.patch.object(chat_slot_state, "message", return_value=""):
            edad_de = chat_tools._age_of_the_search(usuario, {})
            edades = [edad_de("svc-a"), edad_de("svc-b"), edad_de("svc-c")]
        esperada = booking_create._patient_age_years("1979-06-01")
        self.assertIsNotNone(esperada)
        self.assertEqual(edades, [esperada] * 3)
        self.assertLessEqual(lista.call_count, 1)


# ---- F2, F3: the calendar's «not worked» days ------------------------------------------

_LUN = {"dias": [1], "desde": "08:00", "hasta": "10:00", "cada_min": 20}
_MAR_JUE = {"dias": [2, 4], "desde": "08:00", "hasta": "10:00", "cada_min": 20}


class F2AWeekdayAnyAgendaWorksIsWorked(cal._Bound):

    def test_a_later_monday_of_the_short_window_doctor_is_not_not_worked(self):
        horizonte = {"a": 3, "b": 14}
        with mock.patch.object(site_availability, "_block_schedules",
                               return_value=[({"franjas": [_LUN]}, "a"), ({"franjas": [_MAR_JUE]}, "b")]), \
                mock.patch.object(booking_horizon, "available_days",
                                  side_effect=lambda sv, owner, now: horizonte[owner]), \
                mock.patch.object(booking_horizon, "opening", side_effect=lambda d, sv, owner: (d, "08:00")):
            dias = self.dias(block={"medico": "", "turnos": []})
        self.assertGreater(max(dias), cal._day(14), "the calendar reaches past the second Monday")
        self.assertNotEqual(dias.get(cal._day(14), {}).get("estado"), "no_atiende", dias.get(cal._day(14)))
        self.assertEqual(dias[cal._day(2)]["estado"], "no_atiende")          # Wednesday: nobody

    def test_a_band_that_starts_later_still_works_its_weekday(self):
        from app.modules.turnos import schedule_policy
        s = cal._service(franjas=[_MAR_JUE, dict(_LUN, **{schedule_policy.VALID_FROM: cal._day(21)})])
        dias = self.dias(s)
        self.assertNotEqual(dias.get(cal._day(7), {}).get("estado"), "no_atiende", dias.get(cal._day(7)))


class F3TheSentenceNamesThePersonAsWritten(cal._Bound):

    def test_a_shouted_doctor_name_is_normalized(self):
        texto = self.dias(block=dict(cal._BLOCK, medico="PEREZ JUAN"))[cal._day(0)]["texto"]
        self.assertNotIn("PEREZ", texto)
        self.assertEqual(texto, format.person_name("PEREZ JUAN") + " no atiende los lunes.")

    def test_the_service_name_is_the_rows_own(self):
        # the only caller passes site_catalog._service_by_id(sid): the row
        # localized into the request's language (pinned, not a defect)
        _, tok = i18n.bind_lang("en")
        self.addCleanup(i18n.unbind, tok)
        s = dict(cal._service(), nombre="Clinic")
        self.assertEqual(self.dias(s)[cal._day(0)]["texto"], "Clinic does not see patients on Mondays.")


# ---- F10 (not real): a holiday whose window has ended is not named --------------------

class F10AnEndedHolidayIsNotNamed(unittest.TestCase):
    SIGN = "Lunes de 8 a 12 h; Martes de 8 a 12 h"

    def test_before_the_window_the_holiday_is_named(self):
        out = hours_parse.estado(self.SIGN, datetime.datetime(2026, 12, 7, 7, 0), closed=["2026-12-07"])
        self.assertEqual(out.get("salta"), 0, out)

    def test_after_the_window_it_is_not(self):
        out = hours_parse.estado(self.SIGN, datetime.datetime(2026, 12, 7, 13, 0), closed=["2026-12-07"])
        self.assertNotIn("salta", out)
        self.assertEqual(out.get("off"), 1, out)


if __name__ == "__main__":
    unittest.main()
