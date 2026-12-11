"""Usability round 50, J2: the blood-donation page said «Consultá el horario»
while the pack already knew where and when. The installation's donation
service is its own centre whose text names the page («Donar sangre es …»,
«… recibe donantes de lunes a viernes de 8:00 a 11:00 horas …»), but the
link carried no `lugar` and no `horario`, so the page fell back to the main
centre and a note.

The page now finds the centre the pack relates to it — the one centre whose
jobs, jtbd or description name the link's own `nombre`, in the pack's words
— links it (its page carries the email) and says its hours from the
sentences of that text the hours parser reads, in the weekly card's words.
A `lugar` or `horario` of the link still wins; two centres naming it, or
none, keep the main centre.
"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.patient_web import site_centers, site_news  # noqa: E402

LINK = {"id": "donar-sangre", "nombre": "Donar sangre",
        "palabras": ["donar sangre", "donante", "hemoterapia"],
        "pagina": {"lede": "L", "nota": "Consultá el horario y cualquier duda antes de ir.",
                   "cta_href": "https://wa.me/5492200000000"}}

BANK = {"slug": "blood-bank", "name": "Blood Bank Service", "address": "Main Rd. 123",
        "email": "bank@example.org",
        "jobs": ["Donación voluntaria de sangre."],
        "jtbd": ("Donar sangre es una forma de cuidar a la comunidad. El servicio recibe "
                 "donantes voluntarios, de lunes a viernes de 8:00 a 11:00 horas, y "
                 "contribuye a la disponibilidad de sangre.")}

_REAL_CENTERS = site_centers._centers


def _centers_with(*extra):
    def fake(localize=True):
        return list(_REAL_CENTERS(localize)) + [dict(c) for c in extra]
    return fake


def _page(link=LINK, *extra):
    with mock.patch.object(site_centers, "_links", lambda localize=True: [link]), \
            mock.patch.object(site_centers, "_centers", _centers_with(*extra)):
        return site_news._page_blood_donation().decode()


def _where(html):
    start = html.index("Dónde y cuándo donar")
    return html[start:html.index("</section>", start)]


class TestBloodDonationCentre(unittest.TestCase):
    def test_the_centre_that_names_the_page_is_linked(self):
        where = _where(_page(LINK, BANK))
        self.assertIn('href="/center/blood-bank"', where)
        self.assertIn("Blood Bank Service", where)

    def test_its_hours_replace_the_note(self):
        where = _where(_page(LINK, BANK))
        self.assertNotIn("Consultá el horario", where)
        self.assertIn("Lunes a viernes, de 8 a 11", where)

    def test_the_links_own_place_and_hours_still_win(self):
        link = dict(LINK, pagina=dict(LINK["pagina"], lugar="sampleton-hospital",
                                      horario="Martes de 9 a 10"))
        where = _where(_page(link, BANK))
        self.assertNotIn("blood-bank", where)
        self.assertIn("Martes de 9 a 10", where)
        self.assertNotIn("Lunes a viernes", where)

    def test_two_centres_naming_it_keep_the_main_centre(self):
        other = dict(BANK, slug="blood-bank-2", name="Second Bank")
        where = _where(_page(LINK, BANK, other))
        self.assertNotIn("blood-bank", where)
        self.assertIn("Consultá el horario", where)

    def test_a_centre_without_readable_hours_is_linked_and_keeps_the_note(self):
        bank = dict(BANK, jtbd="Donar sangre es una forma de cuidar a la comunidad.")
        where = _where(_page(LINK, bank))
        self.assertIn('href="/center/blood-bank"', where)
        self.assertIn("Consultá el horario", where)

    def test_the_centres_own_hours_field_is_used(self):
        bank = dict(BANK, jtbd="Donar sangre.", horario="Lunes a viernes de 7 a 10")
        where = _where(_page(LINK, bank))
        self.assertIn("Lunes a viernes, de 7 a 10", where)
        self.assertNotIn("Consultá el horario", where)


if __name__ == "__main__":
    unittest.main()
