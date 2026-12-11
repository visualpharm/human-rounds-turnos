"""Code review of usability round 48: the guide read for one service and one
person, server side (the browser twin: tests/usability-round48-review.test.mjs).

R1: the service's arrival minutes are matched clause by clause. A number
leans on the clause right before it only across a colon, and only when that
clause states no number of its own («Atención por orden de llegada: vení 30
minutos antes»). «Ayuno de 8 horas; podés tomar agua hasta 2 horas antes»
never turns «Ayuná 8 horas antes.» into 2, and «… orden de llegada, turnos
cada 20 minutos de lunes» never turns «Llegá 15 minutos de anticipación.»
into 20.

R2: on a turno for another person the guide's own DNI-only line goes whatever
its wording or language («DNI (national ID card)», «Your DNI (national ID
card)», «DNI（身分証明書）»), and a DNI line that says more («DNI del chico o
partida de nacimiento», a passport or DNI) stays without hiding whose DNI.

R3: the Mis turnos card says whose DNI from the reader's side: the patient
reading a turno someone else booked for them reads «Tu DNI»; the mail and
WhatsApp, which go to the one who booked, keep the row's rule.

N1: the name comes from the patient's given name only, the same in the
wizard (prep.mjs paraQuien) and the mail; a DNI written with dots is the
same person («Tu DNI»)."""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.cuentas import claim_gate  # noqa: E402
from app.modules.turnos import booking_patient, prep_model  # noqa: E402
from app.notifications import send  # noqa: E402

SVC = {"id": "laboratorio-r48", "nombre": "Laboratorio", "modo": "solicitud"}
FONO = {"id": "fonoaudiologia", "nombre": "Fonoaudiología", "modo": "solicitud"}
# «\u041f\u0430\u0441\u043f\u043e\u0440\u0442 \u0438\u043b\u0438 DNI» and «\u0412\u0430\u0448 DNI»-style text, written as escapes (tests/test_no_cyrillic.py)
PASAPORTE_RU = "\u041f\u0430\u0441\u043f\u043e\u0440\u0442 \u0438\u043b\u0438 DNI"
DNI_JA = "DNI（身分証明書）"


def _antes(e, svc):
    return prep_model.antes(prep_model.para_modo(e, svc.get("modo"), svc))


class R1ClauseByClauseTest(unittest.TestCase):
    def test_the_water_hours_never_become_the_fasting_hours(self):
        svc = dict(SVC, descripcion="Ayuno de 8 horas; podés tomar agua hasta 2 horas antes del estudio.")
        guia = {"antes": ["Ayuná 8 horas antes."], "traer": ["Estudios anteriores"]}
        self.assertEqual(_antes(guia, svc), ["Ayuná 8 horas antes."])
        mail = "\n".join(send._prep_lines([guia], "es", "solicitud", servicio=svc))
        self.assertIn("Ayuná 8 horas antes.", mail)
        self.assertNotIn("2 horas antes.", mail)

    def test_a_listed_clause_is_not_the_arrival_time(self):
        svc = dict(SVC, modo="walkin",
                   descripcion="Atención por orden de llegada, turnos cada 20 minutos de lunes a viernes.")
        self.assertEqual(_antes({"antes": ["Llegá 15 minutos de anticipación."]}, svc),
                         ["Llegá 15 minutos de anticipación."])

    def test_the_heading_clause_before_a_colon_still_counts(self):
        svc = dict(SVC, modo="walkin", descripcion="Atención por orden de llegada: vení 30 minutos antes.")
        self.assertEqual(_antes({"antes": ["Llegá 10 minutos antes."]}, svc), ["Llegá 30 minutos antes."])

    def test_a_heading_with_its_own_number_does_not_lend_its_words(self):
        svc = dict(SVC, modo="walkin", descripcion="Llegada 8 horas: turnos cada 20 minutos de lunes.")
        self.assertEqual(_antes({"antes": ["Llegá 15 minutos de anticipación."]}, svc),
                         ["Llegá 15 minutos de anticipación."])


def _traer(entradas, para, lang=None, svc=FONO):
    out = prep_model.para_lista(entradas, svc["modo"], svc, lang, para=para)
    return [x for e in out for x in prep_model._field_list(e, "traer")]


class R2AnyDniWordingTest(unittest.TestCase):
    def test_an_english_dni_only_line_goes_for_the_named_one(self):
        for linea in ("DNI (national ID card)", "Your DNI (national ID card)"):
            traer = _traer([{"traer": [linea, "Previous studies"]}], "Hijo", "en")
            self.assertEqual(traer, [prep_model.dni_texto("Hijo", "en"), "Previous studies"], linea)
            self.assertIn("Hijo", traer[0])

    def test_a_japanese_dni_line_with_its_gloss_goes_too(self):
        traer = _traer([{"traer": [DNI_JA, "X"]}], "Hijo", "ja")
        self.assertEqual(traer, [prep_model.dni_texto("Hijo", "ja"), "X"])

    def test_a_dni_line_that_says_more_stays_and_the_named_line_comes_first(self):
        linea = "DNI del chico o partida de nacimiento"
        traer = _traer([{"traer": [linea, "Carnet de vacunas"]}], "Hijo")
        self.assertEqual(traer, ["DNI de Hijo y el tuyo", linea, "Carnet de vacunas"])

    def test_a_passport_or_dni_line_in_another_script_stays(self):
        traer = _traer([{"traer": [PASAPORTE_RU, "X"]}], "Hijo", "ru")
        self.assertEqual(traer, [prep_model.dni_texto("Hijo", "ru"), PASAPORTE_RU, "X"])

    def test_reading_twice_changes_nothing(self):
        una = prep_model.para_lista([{"traer": ["DNI", "X"]}], "solicitud", FONO, None, para="Hijo")
        self.assertEqual(prep_model.para_lista(una, "solicitud", FONO, None, para="Hijo"), una)


def _row(**kw):
    base = {"id": 7, "servicio_id": "fonoaudiologia", "estado": "rechazada", "dni": "90000002",
            "solicitante_dni": "90000001", "nombre": "Hija", "apellido": "Prueba", "ai_json": {}}
    base.update(kw)
    return base


class R3TheReaderSaysWhoseTest(unittest.TestCase):
    def _llevar(self, viewer):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"), \
                mock.patch.object(claim_gate, "hidden", return_value=False), \
                mock.patch.object(booking_patient.store, "list_by_dni", return_value=[_row()]), \
                mock.patch.object(booking_patient.store, "hsi_appointments_by_dni", return_value=[]), \
                mock.patch.object(booking_patient.store, "waitlist_active_ids", return_value=set()), \
                mock.patch.object(booking_patient.store, "list_dependents", return_value=[]):
            return booking_patient.patient_rows(viewer)[0]["llevar"]

    def test_the_patient_reading_her_own_card_reads_tu_dni(self):
        self.assertEqual(self._llevar("90000002")[0], "Tu DNI")

    def test_the_one_who_booked_reads_whose(self):
        self.assertEqual(self._llevar("90000001")[0], "DNI de Hija y el tuyo")

    def test_bring_items_takes_the_reader(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            self.assertEqual(send.bring_items(_row(), [], "es", viewer_dni="90.000.002"), ["Tu DNI"])
            self.assertEqual(send.bring_items(_row(), [], "es", viewer_dni="90000001"),
                             ["DNI de Hija y el tuyo"])
            # the mail and WhatsApp go to the one who booked: the row's rule
            self.assertEqual(send._wa_bring(_row(), [], "es"), "DNI de Hija y el tuyo")


class N2OneFoldingTest(unittest.TestCase):
    def test_two_items_in_another_script_are_two_items(self):
        # «\u0421\u043f\u0440\u0430\u0432\u043a\u0430» and «\u041f\u043e\u043b\u0438\u0441»: folded to nothing by an ASCII-only fold they
        # read as one and the second vanished from the card
        spravka, polis = "\u0421\u043f\u0440\u0430\u0432\u043a\u0430", "\u041f\u043e\u043b\u0438\u0441"
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            llevar = send.bring_items(_row(nombre="Ana", dni="1", solicitante_dni="1"),
                                      [{"traer": [spravka, polis]}], "ru")
        self.assertEqual(llevar[1:], [spravka.lower(), polis.lower()])


class N1OneNameSourceTest(unittest.TestCase):
    def test_the_given_name_only_never_the_surname(self):
        self.assertEqual(send._para_quien(_row(nombre="", apellido="Pérez")), "")
        self.assertEqual(send._para_quien(_row(nombre="BENJAMÍN TOMÁS")), "Benjamín")

    def test_the_holder_written_with_dots_is_the_same_person(self):
        row = _row(dni="12.345.678", solicitante_dni="12345678")
        self.assertEqual(send._para_quien(row), "")
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            self.assertEqual(send.bring_items(row, [], "es"), ["Tu DNI"])


if __name__ == "__main__":
    unittest.main()
