"""Usability round 39, D5: the reference page of a service booked with a
referral (`solicitud_con_orden`) did not say what to do without one. The path
(a General Medicine doctor gives the referral, and the link to book them) was
only in the wizard, after «No tengo la orden todavía». The page's «Cómo
funciona» block now carries it: one phrase and the wizard's own link, from
one source (`site_page_service.referral_doctors_href`)."""

import re
import unittest

from app.core import i18n
from app.patient_web import site_availability, site_catalog, site_page_service
import _dbtest

_db = _dbtest.PerModuleDb("sana_turnos_test_r39_service_page")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _svc(modo):
    return next((s for s in site_catalog._services()
                 if s.get("modo") == modo and not site_availability._is_clinical(s)), None)


def _how_it_works(html):
    m = re.search(r'<div class="cartel">.*?</div></div>', html, re.S)
    return m.group(0) if m else ""


class TheOrderPageSaysHowToGetTheOrder(unittest.TestCase):
    def _page(self, sid, lang="es"):
        _, token = i18n.bind_lang(lang)
        try:
            return site_page_service._page_service(sid).decode()
        finally:
            i18n.unbind(token)

    def test_the_how_it_works_block_names_the_path_and_links_it(self):
        s = _svc("solicitud_con_orden")
        self.assertIsNotNone(s)
        href = site_page_service.referral_doctors_href(s)
        self.assertTrue(href)
        bloque = _how_it_works(self._page(s["id"]))
        self.assertIn("Cómo funciona", bloque)
        self.assertIn("Medicina General", bloque)
        self.assertIn(f'href="{href}"', bloque)
        self.assertIn(">Medicina General</a>", bloque)

    def test_the_wizard_links_the_same_place(self):
        s = _svc("solicitud_con_orden")
        _, token = i18n.bind_lang("es")
        try:
            page = site_page_service._page_service_appointment(s["id"])
        finally:
            i18n.unbind(token)
        html = page.decode() if isinstance(page, bytes) else str(page)
        href = site_page_service.referral_doctors_href(s)
        self.assertIn(f'"clinico_href": "{href}"'.replace(": ", ":"), html.replace(": ", ":"))

    def test_a_service_without_an_order_says_nothing_of_it(self):
        s = _svc("solicitud")
        self.assertIsNotNone(s)
        self.assertNotIn("Todavía no tenés la orden", _how_it_works(self._page(s["id"])))

    def test_the_english_page_reads_english(self):
        s = _svc("solicitud_con_orden")
        self.assertIn(">General Medicine</a>", _how_it_works(self._page(s["id"], "en")))


if __name__ == "__main__":
    unittest.main()
