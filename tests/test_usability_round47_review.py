"""Usability round 47, code review of the J3-J5 fixes.

R1: the mail, WhatsApp and the Mis turnos card never print the service's own
text, so dropping the guide's «Llegá 10 minutos antes.» there left no arrival
time at all. Rule: the guide line keeps its place and says the service's
number, «Llegá 30 minutos antes.», on every surface.

R5: only the same clause is the service's: one word before the number (the
line's verb) whose root starts the word before the service's number
(«Llegá» / «llegada»), then the same two words. «Turnos cada 20 minutos de
lunes» says nothing about «Llegá 15 minutos de anticipación», «Podés tomar
agua 2 horas antes» nothing about «No comas 8 horas antes.».

R4: the species filter reads the catalog's species (`perro`, `gato`), never
every word of the guide's name: «Esterilización: …» and «El día del …» stay
on the dog's castration.

R6: «Tu DNI» is added once per list of guides (a multi-study order), and
never for a service the catalog does not know.

R2: the DNI is one item in every language: «Your ID (DNI)» and
«DNI（身分証明書）» are the DNI, by its catalog text or the word DNI.

R8: the later windows of the day belong to a weekly sign; a monthly rule
(«Primer martes de cada mes») reads as before.

N2: one catalog lookup of the service per message."""

import datetime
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

from app.core import i18n  # noqa: E402
from app.modules.turnos import api_models, prep_model  # noqa: E402,F401
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.notifications import send  # noqa: E402
from app.patient_web import site_availability, site_base  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

CONSULTA = {
    "id": "consulta-medica", "nombre": "Consulta médica",
    "traer": ["Tu DNI", "Estudios anteriores"],
    "antes": ["Anotá dos o tres preguntas.", "Llegá 10 minutos antes."],
    "ayuno": {"required": False},
}
GP_WALKIN = {
    "id": "medicina-general-centro-cultural-ostende", "nombre": "Medicina general - Demanda espontánea",
    "modo": "walkin", "centro": "caps-ostende",
    "descripcion": "Turnos por orden de llegada 30 minutos antes de anota en admsion de Caps ostende.",
}
CASTRACION = {
    "id": "castracion-animal", "nombre": "Castración / esterilización de perros y gatos (control del postoperatorio)",
    "animales": True,
    "traer": ["Al gato, contenido: en una caja transportadora.", "Una manta."],
    "antes": ["Esterilización: ayuno de sólidos de 8 horas.", "El día del turno, llegá puntual."],
}
PERRO = {"id": "castracion-perro-zoonosis", "nombre": "Castración de perro", "modo": "solicitud",
         "centro": "zoonosis", "especie": "perro"}


class ArrivalTimeOnEverySurfaceTest(unittest.TestCase):
    """R1: the service's own arrival time reaches the surfaces that do not print its text."""

    def test_the_guide_line_says_the_service_time(self):
        e = prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN)
        self.assertIn("Llegá 30 minutos antes.", prep_model.antes(e))
        self.assertNotIn("Llegá 10 minutos antes.", prep_model.antes(e))

    def test_mail_whatsapp_and_card_say_30_minutes(self):
        row = {"servicio_id": GP_WALKIN["id"], "ai_json": {"preparacion": [dict(CONSULTA)]}}
        with mock.patch("app.patient_web.catalog.service_by_id",
                        side_effect=lambda i: GP_WALKIN if i == GP_WALKIN["id"] else None):
            mail = "\n".join(send._prep_lines([dict(CONSULTA)], "es", "walkin", servicio=GP_WALKIN))
            wa = send._wa_prep([prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN)], "es")
            tarjeta = br._for_service_mode([dict(CONSULTA)], GP_WALKIN["id"])
        self.assertIn("30 minutos antes", mail)
        self.assertIn("30 minutos antes", wa)
        self.assertIn("Llegá 30 minutos antes.", prep_model.antes(tarjeta[0]))
        del row


class OnlyTheSameClauseTest(unittest.TestCase):
    """R5: a time of another clause of the service never touches a guide line."""

    def _antes(self, linea, **svc):
        return prep_model.antes(prep_model.para_modo({"antes": [linea]}, "solicitud", dict(GP_WALKIN, **svc)))

    def test_a_shift_length_is_no_arrival_time(self):
        self.assertEqual(self._antes("Llegá 15 minutos de anticipación.",
                                     descripcion="Turnos cada 20 minutos de lunes a viernes."),
                         ["Llegá 15 minutos de anticipación."])

    def test_the_water_hours_are_not_the_fasting_hours(self):
        self.assertEqual(self._antes("No comas 8 horas antes.", nota="Podés tomar agua 2 horas antes"),
                         ["No comas 8 horas antes."])
        self.assertEqual(self._antes("Ayuná 8 horas antes.", nota="Podés tomar agua 2 horas antes"),
                         ["Ayuná 8 horas antes."])

    def test_reading_twice_changes_nothing(self):
        una = prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN)
        self.assertEqual(prep_model.para_modo(una, "walkin", GP_WALKIN), una)


class SpeciesOnlyTest(unittest.TestCase):
    """R4: only a line naming the other species goes."""

    def test_the_dog_keeps_every_line_that_names_no_cat(self):
        e = prep_model.para_modo(CASTRACION, "solicitud", PERRO)
        self.assertEqual(prep_model.antes(e), CASTRACION["antes"])
        self.assertEqual(prep_model.traer(e), ["Tu DNI", "Una manta."])


class DniOncePerListTest(unittest.TestCase):
    """R6: one «Tu DNI» for a multi-study order; none for an unknown service."""

    ECO = {"id": "eco", "nombre": "Ecografía", "traer": ["La orden médica"], "antes": ["Vejiga llena."]}
    LAB = {"id": "lab", "nombre": "Laboratorio", "traer": ["El frasco"], "antes": ["Ayuno de 8 horas."]}
    SVC = {"id": "imagenes", "nombre": "Imágenes", "modo": "solicitud_con_orden"}

    def test_the_mail_lists_the_dni_once_for_two_studies(self):
        mail = "\n".join(send._prep_lines([dict(self.ECO), dict(self.LAB)], "es", "solicitud_con_orden",
                                          servicio=self.SVC))
        self.assertEqual(mail.count("Tu DNI"), 1, mail)

    def test_the_card_lists_the_dni_once_for_two_studies(self):
        with mock.patch("app.patient_web.catalog.service_by_id", return_value=self.SVC):
            tarjeta = br._for_service_mode([dict(self.ECO), dict(self.LAB)], "imagenes")
        self.assertEqual(sum(prep_model.traer(e).count("Tu DNI") for e in tarjeta), 1)

    def test_an_unknown_service_adds_nothing(self):
        mail = "\n".join(send._prep_lines([dict(self.ECO)], "es", "", servicio={}))
        self.assertNotIn("Tu DNI", mail)


class DniOnceInEveryLanguageTest(unittest.TestCase):
    """R2: «Qué llevar» on the card and WhatsApp names the DNI once in every language."""

    def test_bring_items_lists_one_dni(self):
        row = {"servicio_id": PERRO["id"], "ai_json": {}}
        for lang in ("es", "en", "ja", "zh", "de"):
            dni = i18n.t_or("upload.prep.bring_dni", "Tu DNI", lang)
            with mock.patch("app.patient_web.catalog.service_by_id", return_value=PERRO):
                llevar = send.bring_items(row, [{"traer": [dni, "Una manta."]}], lang)
            self.assertEqual(len(llevar), 2, (lang, llevar))


class MonthlyRuleTest(unittest.TestCase):
    """R8: a monthly rule's reading gets no weekly windows."""

    def test_a_monthly_rule_reads_as_before(self):
        horario = "Primer martes de cada mes a las 8 h; Martes de 8 a 10 h; Martes de 14 a 16 h"
        now = datetime.datetime(2026, 12, 2, 20, 0)
        with mock.patch.object(site_base, "_now_art", return_value=now), \
                mock.patch.object(R, "closed_days", return_value=frozenset()), \
                mock.patch.object(site_availability, "_walkin_cell", return_value={"horario": horario}):
            i18n.bind("es")
            w = R.walkin_state(horario, now=now, closed=frozenset())
            self.assertEqual(R.walkin_rest_of_day(horario, w), "", w)


class WholePhraseTest(unittest.TestCase):
    """N1: the day's later window is one whole phrase around the reading, `{when}`."""

    HORARIO = "Lunes a viernes de 8 a 12 h; Lunes a viernes de 14 a 16 h"

    def _dia(self, lang):
        now = datetime.datetime(2026, 12, 2, 6, 0)
        with mock.patch.object(site_base, "_now_art", return_value=now), \
                mock.patch.object(R, "closed_days", return_value=frozenset()):
            i18n.bind(lang)
            w = R.walkin_state(self.HORARIO, now=now, closed=frozenset())
            return w, R.walkin_rest_of_day(self.HORARIO, w)

    def test_the_catalog_phrase_carries_the_reading(self):
        for lang in ("es", "en"):
            w, dia = self._dia(lang)
            self.assertTrue(dia.startswith(w["texto"]), (lang, w, dia))
            self.assertIn("14", dia[len(w["texto"]):], (lang, dia))
        for lang in ("es", "en", "de", "fr", "it", "pt", "ru", "uk", "ja", "zh"):
            for k in ("listing.walkin.and_window", "listing.walkin.and_from"):
                self.assertIn("{when}", i18n.t_or(k, "", lang), (lang, k))


class OneLookupPerMessageTest(unittest.TestCase):
    """N2: one catalog read of the service for the preparation of a mail."""

    def test_the_whatsapp_fields_read_the_service_once(self):
        row = {"servicio_id": GP_WALKIN["id"], "ai_json": {"preparacion": [dict(CONSULTA)]}}
        with mock.patch("app.patient_web.catalog.service_by_id", return_value=GP_WALKIN) as leer, \
                mock.patch.object(send, "_service_name", return_value="Medicina general"), \
                mock.patch.object(send, "_center", return_value={}), \
                mock.patch.object(send, "_doctor_name", return_value=""), \
                mock.patch.object(send, "_my_requests_url", return_value="https://x"):
            send._wa_fields(row, "es")
        self.assertEqual(leer.call_count, 1)


if __name__ == "__main__":
    unittest.main()
