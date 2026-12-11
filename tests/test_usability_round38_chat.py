"""Usability round 38: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-37: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database. The patient's messages are
the exact ones of the round's traces; every expected day is computed from
today, never a fixed date.

At the booking limit the FIRST answer to a slot search names whose turno it
is and asks to move it to one concrete slot of the same list, and «sí» moves
it (J1); a date the patient names replaces the weekday saved before (J2); a
change to another doctor names that doctor (J7).
"""
import unittest
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
import test_usability_round37_chat as r37  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_booking  # noqa: E402

_db = r31._db
_horas = r35._horas
SID = r37.SID


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


# c1 step 9 / c5 step 35: the first message at the limit
C1_VIERNES = "otro turno con el médico de Valeria para el viernes a la tarde"
C1_EL_22 = "¿y el 22 a la mañana?"


def _slot_of(href):
    """(date, "HH:MM") of the slot a proposal's link names."""
    slot = parse_qs(urlparse(str(href or "")).query).get("slot", [""])[0]
    dia, _, hora = slot.partition("T")
    return date.fromisoformat(dia), hora[:5]


def _dia_del_turno(rid):
    fila = db_booking.get_booking_request(rid)
    valor = fila.get("turno_dt")
    return valor.date() if hasattr(valor, "date") else date.fromisoformat(str(valor)[:10])


class _Round38(r37._Round37):
    clave = "r38-conv"


# ---- J1: at the limit the first answer is the change offer ---------------------------

class J1TheFirstLimitAnswerOffersTheChange(_Round38):
    """c1 step 9: «otro turno … para el viernes a la tarde» with a turno held
    answered «Ya tenés tu turno … Se puede tener uno por vez. El próximo se
    puede pedir después de esa consulta.» over «Sacar turno» cards; the model
    called available_appointments, never request_appointment — the round 37
    test drove only the request_appointment entry."""

    def setUp(self):
        super().setUp()
        self.held = self._turno(SID, "riverside", 1, "08:00")

    def _viernes(self):
        return self._say_turn(C1_VIERNES,
                              _call("available_appointments", service_id=SID, franja="afternoon",
                                    dia_semana=4),
                              _say("Estos son los horarios del viernes a la tarde."))

    def test_the_first_answer_names_the_turno_and_asks_to_move_it(self):
        out = self._viernes()
        texto = out["texto"]
        self.assertIn("Ya tenés tu turno de Medicina general", texto)
        self.assertNotIn("El próximo se puede pedir", texto)
        self.assertIn("¿Lo cambio al viernes", texto)
        self.assertIn("change=" + str(self.held), out.get("human_confirmation") or "", out)
        dia, hora = _slot_of(out["human_confirmation"])
        self.assertEqual(dia.weekday(), 4)
        self.assertGreaterEqual(hora, "13:00")
        self.assertIn(hora, texto.split("¿Lo cambio al")[1])
        # no «Sacar turno» card books a second turno the limit refuses
        self.assertFalse([t for t in out.get("turnos") or []
                          if "change=" not in str(t.get("href") or "")], out.get("turnos"))
        if out.get("turnos"):
            self.assertTrue(out["turnos_textos"]["aria"].startswith("Cambiar el turno"), out["turnos_textos"])
        # each card's own accessible name too: the widget reads it first
        self.assertFalse([t for t in out.get("turnos") or []
                          if not str(t.get("aria") or "").startswith("Cambiar el turno")], out.get("turnos"))

    def test_si_moves_the_turno_to_the_offered_slot(self):
        out = self._viernes()
        dia, hora = _slot_of(out["human_confirmation"])
        out = self._say_turn("sí")                                  # the code moves it
        self.assertNotIn("Se puede tener uno por vez", out["texto"])
        self.assertIn(hora, out["texto"])
        self.assertEqual(_horas(SID), [hora])
        self.assertEqual(_dia_del_turno(self.held), dia)
        # J3: the page under the chat hears that a turno changed
        self.assertIs(out.get("turnos_cambiados"), True, out)


# ---- J2: a named date replaces the weekday saved before ---------------------------------

class J2TheNamedDateIsThatDate(_Round38):
    """c1 step 11: after the Friday-afternoon answer, «¿y el 22 a la mañana?»
    got Friday's cards again — the search read only weekdays, so the date
    was lost and the weekday saved (or passed again by the model) stood."""

    def setUp(self):
        super().setUp()
        self.held = self._turno(SID, "riverside", 1, "08:00")
        # a date ten days ahead, named by its day of the month only
        self.fecha = self.hoy.date() + timedelta(days=10) if hasattr(self.hoy, "date") \
            else self.hoy + timedelta(days=10)
        self.mensaje = "¿y el " + str(self.fecha.day) + " a la mañana?"

    def _viernes(self):
        return self._say_turn(C1_VIERNES,
                              _call("available_appointments", service_id=SID, franja="afternoon",
                                    dia_semana=4),
                              _say("Estos son los horarios del viernes a la tarde."))

    def _check(self, out):
        dias = {date.fromisoformat(str(t.get("dia"))[:10]) for t in out.get("turnos") or []}
        self.assertEqual(dias, {self.fecha}, out.get("turnos"))
        self.assertTrue(all(str(t.get("hora")) < "13:00" for t in out["turnos"]), out["turnos"])
        dia, hora = _slot_of(out.get("human_confirmation"))
        self.assertEqual(dia, self.fecha)
        self.assertIn(str(self.fecha.day), out["texto"].split("¿Lo cambio al")[1])

    def test_the_models_friday_again_gives_way_to_the_date(self):
        self._viernes()
        out = self._say_turn(self.mensaje,
                             _call("available_appointments", service_id=SID, dia_semana=4),
                             _say("Estos son los horarios del viernes."))
        self._check(out)

    def test_a_call_without_a_day_reads_the_date(self):
        self._viernes()
        out = self._say_turn(self.mensaje,
                             _call("available_appointments", service_id=SID),
                             _say("Estos son los horarios."))
        self._check(out)


# ---- J7: a change to another doctor names that doctor -----------------------------------

_MANANA = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "08:00", "hasta": "12:00", "cada_min": 20}
_TARDE = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "14:00", "hasta": "18:00", "cada_min": 20}


class J7TheNewDoctorIsNamed(_Round38):
    """c2: the held turno was with one doctor; the change moved it to a slot
    of another, and neither the question nor the receipt said so."""

    def setUp(self):
        super().setUp()
        import json
        import os
        from app.patient_web import catalog
        medicos = {"medicos": [
            {"id": "ana-manana", "nombre": "Ana Mañana", "especialidad": "Médica clínica",
             "cluster": "medicina-general", "centro": "riverside",
             "centros": [{"centro": "riverside", "franjas": [dict(_MANANA)]}]},
            {"id": "bruno-tarde", "nombre": "Bruno Tarde", "especialidad": "Médico clínico",
             "cluster": "medicina-general", "centro": "riverside",
             "centros": [{"centro": "riverside", "franjas": [dict(_TARDE)]}]}]}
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
                           medico_asignado="Ana Mañana")

    def test_the_question_and_the_receipt_name_the_new_doctor(self):
        out = self._say_turn(C1_VIERNES,
                             _call("available_appointments", service_id=SID, franja="afternoon",
                                   dia_semana=4),
                             _say("Estos son los horarios del viernes a la tarde."))
        pregunta = [l for l in out["texto"].split("\n") if "¿Lo cambio al" in l]
        self.assertTrue(pregunta, out["texto"])
        self.assertIn("Bruno Tarde", pregunta[-1])
        out = self._say_turn("sí")
        self.assertIn("Listo", out["texto"])
        self.assertIn("Bruno Tarde", out["texto"])

    def test_the_same_doctor_is_not_named_again(self):
        out = self._say_turn("¿y el viernes a la mañana?",
                             _call("available_appointments", service_id=SID, franja="morning",
                                   dia_semana=4),
                             _say("Estos son los horarios del viernes a la mañana."))
        pregunta = [l for l in out["texto"].split("\n") if "¿Lo cambio al" in l]
        self.assertTrue(pregunta, out["texto"])
        self.assertNotIn("Ana Mañana", pregunta[-1])


# ---- J4: the child's walk-in window, written by the code -----------------------------

C2_MENSAJE = "¿cuándo puedo llevar a Benjamín al dentista sin turno en Ostende?"
C2_RESPUESTA = ("En el CAPS Ostende la Odontología es sin turno, por orden de llegada. "
                "No necesitás orden médica. Llegá temprano.")
DENTAL_OSTENDE = "odontologia-ostende"


def _proximo_de_chicos(hoy):
    """The first Monday or Wednesday after today (the children's mornings)."""
    for k in range(1, 8):
        d = hoy + timedelta(days=k)
        if d.weekday() in (0, 2):
            return d
    raise AssertionError(hoy)


class J4TheChildsWalkinWindow(_Round38):
    """c2: «¿cuándo puedo llevar a Benjamín al dentista sin turno en Ostende?»
    answered «… es sin turno, por orden de llegada …» with no day and no
    window; the next turn invented «Los días cerrados son martes, sábados y
    domingos». The round 37 test checked only what the model SAW. The chat
    read the sign without the closures the page reads, and the window was the
    model's to write. Now the reading is the page's (`walkin_reading`: the
    service's closures, the age's group) and the code writes it."""

    def setUp(self):
        super().setUp()
        from app.core import db_slots
        self._centros([{"slug": "riverside", "name": "Riverside Clinic", "address": "Station St. 456",
                        "phone": "011 4000-0005"},
                       {"slug": "ostende", "name": "CAPS Ostende", "address": "Avenida Sur 250",
                        "phone": "011 4000-0006"}])
        self.cerrado = _proximo_de_chicos(r37.core_clock.today())
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside",
                    "modo": "solicitud", "agenda": r37._TODA_LA_SEMANA},
                   {"id": DENTAL_OSTENDE, "nombre": "Odontología", "centro": "ostende",
                    "modo": "walkin", "horario": r37.DENTAL,
                    "excepciones": [{"fecha": self.cerrado.isoformat(), "tipo": "cerrado"}]})
        hijo = r35.HIJO
        db_slots.save_dependent(self.usuario["dni"], hijo["dni"], hijo["nombre"], hijo["apellido"],
                                date(r37.core_clock.today().year - 9, 1, 1), hijo["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, self.usuario["dni"], hijo["dni"])
        from app.patient_web import site_listing_render
        self.chico = site_listing_render.walkin_state(r37.DENTAL, nota="odontopediatría",
                                                      off=[self.cerrado.isoformat()])["texto"]
        self.todos = site_listing_render.walkin_state(r37.DENTAL, off=[self.cerrado.isoformat()])["texto"]

    def test_c2_the_answer_names_the_childrens_window(self):
        out = self._say_turn(C2_MENSAJE, _call("search_services", query="odontología"),
                             _say(C2_RESPUESTA))
        self.assertIn(self.chico, out["texto"])
        self.assertNotIn(self.todos, out["texto"])
        self.assertIn("orden de llegada", out["texto"])

    def test_the_models_own_weekdays_go(self):
        out = self._say_turn(C2_MENSAJE, _call("search_services", query="odontología"),
                             _say(C2_RESPUESTA + " Los días cerrados son martes, sábados y domingos."))
        self.assertIn(self.chico, out["texto"])
        self.assertNotIn("martes, sábados", out["texto"])


# ---- J6: a week not open yet says when it opens -----------------------------------------

C2_SEMANA = "¿y tenés algo la semana siguiente a la que viene?"


class J6AWeekNotOpenYet(_Round38):
    """c2: «No hay horarios libres la semana siguiente a la que viene» over a
    week the patient window did not reach yet; the calendar said «Los turnos
    del lunes 14 de diciembre se habilitan el martes 8 de diciembre, 08:00».
    The chat's period line only knew «nothing free»: now it asks the agenda
    when the period's first day opens, through the calendar's own sentence."""

    def setUp(self):
        super().setUp()
        self._solo({"id": SID, "nombre": "Medicina general", "centro": "riverside", "modo": "solicitud",
                    "agenda": dict(r37._TODA_LA_SEMANA, dias_anticipacion=7)})
        self.desde, self.hasta = r37._semana("week_after_next")

    def _linea(self, out):
        lineas = [l for l in out["texto"].split("\n") if "se habilitan" in l]
        self.assertTrue(lineas, out["texto"])
        return lineas[0]

    def _pedir(self):
        return self._say_turn(C2_SEMANA,
                              _call("available_appointments", service_id=SID, periodo="week_after_next"),
                              _say("Estos son los horarios más cercanos:"))

    def test_the_answer_says_when_the_week_opens(self):
        out = self._pedir()
        linea = self._linea(out)
        self.assertIn(f"{self.desde.day} de", linea)
        self.assertNotIn("No hay horarios libres", out["texto"])
        self.assertTrue(out.get("turnos"), out)

    def test_at_the_limit_too(self):
        self._turno(SID, "riverside", 1, "08:00")
        out = self._pedir()
        self.assertIn(f"{self.desde.day} de", self._linea(out))
        self.assertNotIn("No hay horarios libres la semana siguiente", out["texto"])

    def test_a_week_inside_the_window_still_says_nothing_free(self):
        from app.patient_web import site_slot_lines
        from app.patient_web.site_catalog import _service_by_id
        self.assertIsNone(site_slot_lines.period_opening(_service_by_id(SID), self.desde - timedelta(days=14),
                                                         self.desde - timedelta(days=8)))


if __name__ == "__main__":
    unittest.main()
