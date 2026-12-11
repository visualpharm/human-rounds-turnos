"""The «Centro» of a public list row is a hierarchy, never one long line
joined by «·» (product owner, 2026-11-24, search «endocrinólogo» on salud):
the place a patient walks to, and under it the unit it hosts or the venue."""
import unittest
from unittest import mock

from app.patient_web import site_centers

_HOSP = {"slug": "hospital-pinamar", "name": "Hospital de Pinamar", "address": "Av. Shaw 255"}
_ONCO = {"slug": "oncologia", "name": "Servicio de Oncología - Hospital de Día",
         "address": "Av. Shaw 255, Hospital de Pinamar"}
_CAPS = {"slug": "caps-ostende", "name": "CAPS Ostende", "address": "Biarritz 1000"}
_BY_SLUG = {c["slug"]: c for c in (_HOSP, _ONCO, _CAPS)}


def _identity(key, default=None):
    return "hospital-pinamar" if key == "main_center" else default


class CenterCellTest(unittest.TestCase):
    def setUp(self):
        for target, value in ((site_centers, "_centers_by_slug"), (site_centers.site_identity, "get")):
            p = mock.patch.object(target, value, _identity if value == "get" else (lambda: _BY_SLUG))
            p.start()
            self.addCleanup(p.stop)

    def test_hosted_unit_reads_under_the_hospital(self):
        cell = site_centers.center_cell(_ONCO)
        self.assertEqual(cell["centro"], "Hospital de Pinamar")
        self.assertEqual(cell["centro_href"], "/center/hospital-pinamar")
        self.assertEqual(cell["centro_sub"], "Oncolog\u00eda, Hospital de\u00a0D\u00eda")
        self.assertEqual(cell["centro_sub_href"], "/center/oncologia")
        self.assertNotIn("·", cell["centro"] + cell["centro_sub"])

    def test_venue_goes_on_the_second_line(self):
        cell = site_centers.center_cell(_CAPS, "Desarrollo Infantil")
        self.assertEqual(cell["centro"], "CAPS Ostende")
        self.assertEqual(cell["centro_sub"], "Desarrollo Infantil")
        self.assertNotIn("centro_sub_href", cell)

    def test_main_center_alone_has_no_second_line(self):
        self.assertEqual(site_centers.center_cell(_HOSP),
                         {"centro": "Hospital de Pinamar", "centro_href": "/center/hospital-pinamar"})

    def test_sub_line_markup(self):
        html = site_centers.center_sub_html(site_centers.center_cell(_ONCO))
        self.assertIn('href="/center/oncologia"', html)
        self.assertEqual(site_centers.center_sub_html(site_centers.center_cell(_HOSP)), "")


class CenterContactLineTest(unittest.TestCase):
    """The contact line under a center's title: each contact its own span and the gap between them its own (no sign), so on a
    phone (where they stack) no row ends in a lone sign (salud review 2026-11-24)."""

    def test_each_contact_is_a_bit_and_the_dot_is_a_separate_span(self):
        from app.patient_web import site_page_centers
        html = site_page_centers._center_contact_html(
            {"address": "Av. Shaw 255", "whatsapp": "2254602222", "email": "info@example.org"})
        self.assertEqual(html.count('<span class="c-bit">'), 3)
        self.assertEqual(html.count('<span class="c-sep" aria-hidden="true"> </span>'), 2)
        self.assertNotIn("</a> · <", html)
        self.assertEqual(site_page_centers._center_contact_html({}), "")


if __name__ == "__main__":
    unittest.main()
