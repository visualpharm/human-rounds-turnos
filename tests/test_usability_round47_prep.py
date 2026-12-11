"""Usability round 47, J3 + J4: a guide read for ONE service.

J3 (pinamar, c2): the GP walk-in at CAPS Ostende says «Turnos por orden de
llegada 30 minutos antes …» in its own description, and the general consult
guide under it said «Llegá 10 minutos antes.» Two arrival times on one page.
Rule: a one-clause guide line that states a time («<N> minutos antes») which
the service's own text states with another number is the generic default the
service overrides — it is not shown.

J4 (pinamar, c4): Pinamar's castration guide is shared by the dog and the cat
service and its «Qué llevar» held only «Al gato, contenido: …». Rules: on a
service for one species (`especie`), a line whose first clause names the
OTHER species of the guide's own name is not shown; a «Qué llevar» with no
DNI line starts with «Tu DNI» (the owner's ID, the same default the card and
WhatsApp list). The service page, the wizard, the card and the mails read the
guide through the same `prep_model.para_modo(e, modo, servicio)`."""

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

from app.modules.turnos import api_models, prep_model  # noqa: E402,F401
from app.modules.turnos import booking_requests as br  # noqa: E402
from app.notifications import send  # noqa: E402
from app.patient_web import site_preparation  # noqa: E402

CONSULTA = {
    "id": "consulta-medica", "nombre": "Consulta médica",
    "orden": {"opcional": "La orden médica, si te la dieron", "requerida": "La orden médica"},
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
    "id": "castracion-animal", "nombre": "Castración de perro o gato", "animales": True,
    "resumen": "La cirugía es ambulatoria y dura unos 30 minutos.",
    "ayuno": {"required": True, "horas": None, "nota": "Preguntá a Zoonosis cuántas horas de ayuno."},
    "traer": ["Al gato, contenido: en una caja transportadora, una mochila o un bolso con cierre. Nunca en brazos."],
    "antes": ["Se castra desde los 6 meses de edad, aproximadamente; los gatos machos, desde los 8 meses."],
}
PERRO = {"id": "castracion-perro-zoonosis", "nombre": "Castración de perro", "modo": "solicitud",
         "centro": "zoonosis", "especie": "perro",
         "cartel": "Pedí el turno en línea y elegí a tu animal. Se atiende de lunes a viernes de 9 a 13 h."}
GATO = dict(PERRO, id="castracion-gato-zoonosis", nombre="Castración de gato", especie="gato")


class ArrivalTimeTest(unittest.TestCase):
    def test_service_arrival_time_wins_over_the_guide_default(self):
        e = prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN)
        self.assertNotIn("Llegá 10 minutos antes.", prep_model.antes(e))
        self.assertIn("Anotá dos o tres preguntas.", prep_model.antes(e))

    def test_without_a_service_or_its_time_the_guide_line_stays(self):
        self.assertIn("Llegá 10 minutos antes.", prep_model.antes(prep_model.para_modo(CONSULTA, "walkin")))
        otro = dict(GP_WALKIN, descripcion="Atención por orden de llegada.")
        self.assertIn("Llegá 10 minutos antes.", prep_model.antes(prep_model.para_modo(CONSULTA, "walkin", otro)))

    def test_a_longer_instruction_with_a_time_is_never_dropped(self):
        eco = {"antes": ["1 hora antes del turno orina y después tomá 1 litro de agua sin gas, terminando 30 minutos antes."],
               "traer": ["Tu DNI"]}
        svc = dict(GP_WALKIN, descripcion="Llegá 15 minutos antes.")
        self.assertEqual(prep_model.antes(prep_model.para_modo(eco, "solicitud", svc)), eco["antes"])


class SpeciesTest(unittest.TestCase):
    def test_dog_service_drops_the_cat_line_and_lists_the_dni(self):
        e = prep_model.para_modo(CASTRACION, "solicitud", PERRO)
        self.assertEqual(prep_model.traer(e), ["Tu DNI"])
        self.assertEqual(prep_model.antes(e), CASTRACION["antes"])

    def test_cat_service_keeps_the_cat_line_after_the_dni(self):
        e = prep_model.para_modo(CASTRACION, "solicitud", GATO)
        self.assertEqual(prep_model.traer(e), ["Tu DNI"] + CASTRACION["traer"])

    def test_dni_is_never_listed_twice_and_reading_twice_changes_nothing(self):
        una = prep_model.para_modo(CASTRACION, "solicitud", GATO)
        self.assertEqual(prep_model.para_modo(una, "solicitud", GATO), una)
        self.assertEqual(prep_model.traer(prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN))[0], "Tu DNI")
        self.assertEqual(sum("DNI" in x for x in prep_model.traer(prep_model.para_modo(CONSULTA, "walkin", GP_WALKIN))), 1)

    def test_page_card_and_mail_read_the_same_list(self):
        svc = {"castracion-perro-zoonosis": PERRO}
        with mock.patch.object(site_preparation, "prep_for_service", return_value=dict(CASTRACION)), \
                mock.patch("app.patient_web.catalog.service_by_id", side_effect=lambda i: svc.get(i)):
            pagina = site_preparation.service_prep(PERRO)
            tarjeta = br._service_preparation("castracion-perro-zoonosis", animal=True)
            row = {"servicio_id": "castracion-perro-zoonosis", "ai_json": {}}
            llevar = send.bring_items(row, tarjeta, "es")
            mail = "\n".join(send._prep_lines([dict(CASTRACION)], "es", "solicitud", servicio=PERRO))
        self.assertEqual(prep_model.traer(pagina), ["Tu DNI"])
        self.assertEqual(tarjeta, [pagina])
        self.assertEqual(llevar, ["Tu DNI"])
        self.assertNotIn("Al gato", mail)
        self.assertIn("Tu DNI", mail)


if __name__ == "__main__":
    unittest.main()
