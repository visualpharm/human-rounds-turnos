"""Usability round 48, the guide read for one service and one person.

J2 (pinamar c2): the GP walk-in at Ostende says «vení 30 minutos antes» in
its description and its guide said «Llegá 10 minutos antes.». The service's
own minutes win whatever verb its text uses: the clause the service states
counts when a word of the same root as the guide's verb («llegada») is in
the same sentence of the service's text as its number. Review R5 holds: a
time of another sentence never touches a guide line.

J5 (demo c6): the Mis turnos card of a turno for a son said «Qué llevar: Tu
DNI». A turno for another person names whose DNI: «DNI de Benjamín y el
tuyo» on the card, in WhatsApp and in the mail (one whole-phrase key, the
name a variable). The holder's own turno still says «Tu DNI».

J6 (pinamar c4): /preparation/<id> drew the guide with no service, so the
order line was the optional «La orden médica, si te la dieron» while every
service it lists turns a patient away without the original order. When
every service of the page asks for an order the line is the required one,
first."""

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
from app.notifications import send  # noqa: E402
from app.patient_web import site_catalog, site_listing, site_preparation, site_shell  # noqa: E402

CONSULTA = {
    "id": "consulta-medica", "nombre": "Consulta médica",
    "traer": ["Estudios anteriores"],
    "antes": ["Anotá dos o tres preguntas.", "Llegá 10 minutos antes."],
    "ayuno": {"required": False},
}
# the pinamar pack's description of the walk-in of case c2
C2 = {
    "id": "medicina-general-centro-cultural-ostende", "nombre": "Medicina general - Demanda espontánea",
    "modo": "walkin",
    "descripcion": ("Atención por orden de llegada: vení 30 minutos antes y anotate en la admisión del "
                    "CAPS Ostende. Consulta de medicina general para adultos."),
}


def _antes(e, svc, modo="walkin"):
    return prep_model.antes(prep_model.para_modo(e, modo, svc))


class J2ServiceMinutesWinTest(unittest.TestCase):
    def test_the_c2_description_wins_over_the_guide(self):
        antes = _antes(CONSULTA, C2)
        self.assertIn("Llegá 30 minutos antes.", antes)
        self.assertNotIn("Llegá 10 minutos antes.", antes)
        # only the conflicting clause changes
        self.assertIn("Anotá dos o tres preguntas.", antes)

    def test_reading_twice_changes_nothing(self):
        una = prep_model.para_modo(CONSULTA, "walkin", C2)
        self.assertEqual(prep_model.para_modo(una, "walkin", C2), una)

    def test_a_time_of_another_sentence_is_not_the_arrival_time(self):
        svc = dict(C2, descripcion="Atención por orden de llegada. Turnos cada 20 minutos de lunes a viernes.")
        self.assertEqual(_antes({"antes": ["Llegá 15 minutos de anticipación."]}, svc),
                         ["Llegá 15 minutos de anticipación."])

    def test_the_same_sentence_stating_the_guide_number_too_leaves_it(self):
        svc = dict(C2, descripcion="Por orden de llegada: vení 30 minutos antes, o 10 minutos antes si ya tenés número.")
        self.assertEqual(_antes({"antes": ["Llegá 10 minutos antes."]}, svc), ["Llegá 10 minutos antes."])

    def test_the_water_hours_still_are_not_the_fasting_hours(self):
        svc = dict(C2, descripcion="", nota="Podés tomar agua 2 horas antes")
        self.assertEqual(_antes({"antes": ["Ayuná 8 horas antes."]}, svc, "solicitud"), ["Ayuná 8 horas antes."])


def _row(**kw):
    base = {"id": 7, "servicio_id": "fonoaudiologia", "estado": "pendiente", "dni": "90000002",
            "solicitante_dni": "90000001", "nombre": "Hijo", "apellido": "Prueba", "ai_json": {}}
    base.update(kw)
    return base


class J5WhoseDniTest(unittest.TestCase):
    def test_the_card_names_the_person_the_turno_is_for(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            llevar = send.bring_items(_row(), [], "es")
        self.assertEqual(llevar, ["DNI de Hijo y el tuyo"])

    def test_the_holders_own_turno_says_tu_dni(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            self.assertEqual(send.bring_items(_row(solicitante_dni="90000002"), [], "es"), ["Tu DNI"])
            self.assertEqual(send.bring_items(_row(solicitante_dni=None), [], "es"), ["Tu DNI"])

    def test_the_guide_dni_is_not_a_second_item(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            llevar = send.bring_items(_row(), [{"traer": ["Tu DNI", "Estudios anteriores"]}], "es")
        self.assertEqual(llevar, ["DNI de Hijo y el tuyo", "estudios anteriores"])

    def test_whatsapp_and_the_mail_say_it_too(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            self.assertEqual(send._wa_bring(_row(), [], "es"), "DNI de Hijo y el tuyo")
        svc = {"id": "fonoaudiologia", "nombre": "Fonoaudiología", "modo": "solicitud"}
        mail = "\n".join(send._prep_lines([dict(CONSULTA)], "es", "solicitud", servicio=svc, para="Hijo"))
        self.assertIn("DNI de Hijo y el tuyo", mail)
        self.assertNotIn("Tu DNI", mail)
        propio = "\n".join(send._prep_lines([dict(CONSULTA)], "es", "solicitud", servicio=svc))
        self.assertIn("Tu DNI", propio)

    def test_english_is_a_whole_phrase_too(self):
        with mock.patch.object(send, "_service_mode", return_value="solicitud"):
            llevar = send.bring_items(_row(), [], "en")
        self.assertEqual(len(llevar), 1)
        self.assertIn("Hijo", llevar[0])
        self.assertIn("DNI", llevar[0])


ECO = {
    "id": "ecografia-r48", "nombre": "Ecografía",
    "traer": ["Estudios anteriores"],
    "orden": {"opcional": "La orden médica, si te la dieron", "requerida": "Orden médica de derivación (original)"},
}


def _page(servicios):
    with mock.patch.object(site_preparation, "_prep_page_ids", return_value={ECO["id"]: servicios}), \
            mock.patch.object(site_catalog, "_preparations", return_value=[dict(ECO)]), \
            mock.patch.object(site_catalog, "_announcements", return_value=[]), \
            mock.patch.object(site_listing, "_service_center_row", return_value={}), \
            mock.patch.object(site_listing, "_listing_block", return_value=""), \
            mock.patch.object(site_shell, "_shell", side_effect=lambda _t, _s, body, *a, **k: body):
        _, token = i18n.bind_lang("es")
        try:
            return site_preparation._page_preparation(ECO["id"])
        finally:
            i18n.unbind(token)


class J6RequiredOrderOnTheGuidePageTest(unittest.TestCase):
    def test_every_service_asks_for_an_order_so_the_line_is_required(self):
        page = _page([{"id": "ecografia-hospital", "modo": "solicitud_con_orden"},
                      {"id": "ecografia-infantil-hospital", "modo": "solicitud_con_orden"}])
        self.assertIn("Orden médica de derivación (original)", page)
        self.assertNotIn("si te la dieron", page)
        self.assertLess(page.index("Orden médica de derivación"), page.index("Estudios anteriores"))

    def test_a_service_without_an_order_keeps_the_optional_line(self):
        page = _page([{"id": "ecografia-hospital", "modo": "solicitud_con_orden"},
                      {"id": "ecografia-ostende", "modo": "walkin"}])
        self.assertIn("La orden médica, si te la dieron", page)
        self.assertNotIn("(original)", page)


if __name__ == "__main__":
    unittest.main()
