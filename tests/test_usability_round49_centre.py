"""test_usability_round49_centre.py — a centre that takes no turnos still says where and when (usability round 49, J3).

The disability office's page (pinamar pack shape: `locality` «Ostende», no
`horario`, a `jtbd` lede, the public hours only in its `description`, no
services of its own) showed neither the town nor the Mon–Fri hours, and its
«Iniciar o renovar tu Certificado Único de Discapacidad (CUD)» bullet was plain
text although the installation has the CUD guide. Now:

- the contact line names the town after the address, unless the address already says it;
- a centre with no services and no `horario` whose description is not the lede
  lists the description's schedule sentences among its facts;
- a bullet that names one of the installation's guides (`sitio.json`
  `info_links` label) links to that guide; no such guide → plain text.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round49_centre.py
"""
import unittest
from unittest import mock

from app.core import site_identity
from app.patient_web import site_catalog, site_page_centers

DESC = ("Inicio de trámites del CUD (Certificado Único de Discapacidad), pensiones, consultas y "
        "asesoramiento. Atención al público de lunes a viernes de 7 a 13:30 h. Centro de Día de "
        "lunes a viernes de 8 a 12 h (entrevista de ingreso).")
JTBD = "La puerta de entrada a tus derechos por discapacidad: CUD, pensiones, asesoramiento y Centro de Día."
CENTRE = {
    "slug": "oficina-x", "name": "Coordinación de Discapacidad y Centro de Día",
    "address": "Av. del Parque y España", "locality": "Ostende", "jtbd": JTBD, "description": DESC,
    "jobs": ["Iniciar o renovar tu Certificado Único de Discapacidad (CUD)",
             "Tramitar una pensión por discapacidad",
             "Pedir asesoramiento y hacer consultas"],
}
GUIDES = [{"href": "/certificado-unico-de-discapacidad", "label": "Certificado único de discapacidad (CUD)"},
          {"href": "/pension-por-discapacidad", "label": "Pensión por discapacidad"}]


def _facts(c, svs=(), guides=GUIDES):
    with mock.patch.object(site_identity, "info_links", return_value=list(guides)):
        links = site_catalog._center_links(list(svs), center=c["slug"])
        lede = c.get("jtbd") or c.get("description") or ""
        return site_page_centers._center_facts_html(c, list(svs), {}, lede, links)


class TownInTheContact(unittest.TestCase):
    def test_locality_follows_the_address(self):
        html = site_page_centers._center_contact_html(CENTRE)
        self.assertIn("Av. del Parque y España, Ostende", html)

    def test_address_that_already_names_the_town_is_unchanged(self):
        c = dict(CENTRE, address="Esparza y Pueyrredón, Ostende")
        html = site_page_centers._center_contact_html(c)
        self.assertIn("Esparza y Pueyrredón, Ostende<", html)
        self.assertNotIn("Ostende, Ostende", html)

    def test_no_locality_no_town(self):
        c = {k: v for k, v in CENTRE.items() if k != "locality"}
        self.assertIn("Av. del Parque y España<", site_page_centers._center_contact_html(c))


class HoursFromTheDescription(unittest.TestCase):
    def test_schedule_sentences_join_the_facts(self):
        html = _facts(CENTRE)
        self.assertIn("Atención al público de lunes a viernes de 7 a 13:30 h.", html)
        self.assertIn("Centro de Día de lunes a viernes de 8 a 12 h (entrevista de ingreso).", html)
        # the sentence without hours stays out: the jobs already say it
        self.assertNotIn("Inicio de trámites", html)

    def test_own_horario_wins(self):
        c = dict(CENTRE, horario="Lunes a viernes de 7 a 13:30")
        html = _facts(c)
        self.assertIn("Lunes a viernes de 7 a 13:30", html)
        self.assertNotIn("Atención al público", html)

    def test_description_as_lede_is_not_repeated(self):
        c = {k: v for k, v in CENTRE.items() if k != "jtbd"}
        self.assertNotIn("Atención al público", _facts(c))

    def test_centre_with_services_keeps_its_service_hours_on_the_rows(self):
        svs = [{"id": "svc-x", "nombre": "Medicina general", "centro": "oficina-x"}]
        self.assertNotIn("Atención al público", _facts(CENTRE, svs))


class GuideLinks(unittest.TestCase):
    def test_bullet_naming_a_guide_links_it(self):
        html = _facts(CENTRE)
        # the whole job opens the guide, as a job naming its service in other
        # words does (code review of round 49, R1: matched in the pack's words)
        self.assertIn('<a href="/certificado-unico-de-discapacidad">'
                      'Iniciar o renovar tu Certificado Único de Discapacidad (CUD)</a>', html)
        self.assertIn('<a href="/pension-por-discapacidad">Tramitar una pensión por discapacidad</a>', html)
        self.assertIn("<li>Pedir asesoramiento y hacer consultas</li>", html)

    def test_no_guide_no_link(self):
        html = _facts(CENTRE, guides=[])
        self.assertIn("Iniciar o renovar tu Certificado Único de Discapacidad (CUD)", html)
        self.assertNotIn("/certificado-unico-de-discapacidad", html)


if __name__ == "__main__":
    unittest.main()
