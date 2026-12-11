"""test_usability_round49_guide.py — a guide names the town's office that does the procedure (usability round 49, J4).

The CUD guide (`/certificado-unico-de-discapacidad`, national and provincial
slices) told the patient to find out where to go, and never named or linked
the town's disability office, although that office's own page lists
«Iniciar o renovar tu Certificado Único de Discapacidad (CUD)». The relation
is already in the pack: a centre whose jobs, lede or description name the
guide (its `sitio.json` `info_links` label, the same matcher that links the
centre's bullet to the guide, round 49 J3) is where the guide's procedure is
done here. The guide now opens with «Dónde hacerlo en <city>»: each such
centre, linked to its page, with its address and town. No centre names the
guide, or the guide is not listed in `info_links` → no section.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round49_guide.py
"""
import unittest
from unittest import mock

from app.core import i18n, site_identity
from app.patient_web import info_pages, site_centers

SLUG = "certificado-unico-de-discapacidad"
GUIDES = [{"href": "/" + SLUG, "label": "Certificado único de discapacidad (CUD)"},
          {"href": "/pension-por-discapacidad", "label": "Pensión por discapacidad"}]
OFFICE = {"slug": "oficina-x", "name": "Coordinación de Discapacidad", "address": "Av. del Parque y España",
          "locality": "Ostende",
          "jobs": ["Iniciar o renovar tu Certificado Único de Discapacidad (CUD)", "Pedir asesoramiento"]}
CAPS = {"slug": "caps-x", "name": "CAPS X", "address": "Calle 1", "jobs": ["Sacar turno de clínica"]}
ARTICLE = {"id": "pagina-x", "type": "pagina", "slug": SLUG, "status": "publicado", "title": "CUD",
           "jurisdiction": "nacion",
           "blocks": [{"h2": "Qué es", "paragraphs": ["Un documento."],
                       "source": {"title": "Fuente", "url": "https://example.org/cud",
                                  "verified_at": "2026-10-07"}}]}


def _local(slug=SLUG, guides=GUIDES, centres=(OFFICE, CAPS)):
    with mock.patch.object(site_identity, "info_links", return_value=list(guides)), \
            mock.patch.object(site_centers, "_centers", return_value=[dict(c) for c in centres]), \
            mock.patch.object(site_centers, "_center_pages", return_value={}):
        return info_pages._local_centers_html(slug)


class WhereInTown(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)

    def test_office_naming_the_guide_is_listed_with_address_and_town(self):
        html = _local()
        self.assertIn("Dónde hacerlo en", html)
        self.assertIn('<a class="stz-link" href="/center/oficina-x">Coordinación de Discapacidad</a>', html)
        self.assertIn("Av. del Parque y España, Ostende", html)
        self.assertNotIn("CAPS X", html)

    def test_guide_not_listed_no_section(self):
        self.assertEqual(_local(guides=[GUIDES[1]]), "")

    def test_no_centre_names_it_no_section(self):
        self.assertEqual(_local(centres=(CAPS,)), "")

    def test_other_guide_does_not_borrow_the_office(self):
        self.assertEqual(_local(slug="pension-por-discapacidad"), "")

    def test_page_carries_the_section_after_the_lede(self):
        with mock.patch.object(info_pages, "_articles", return_value=[ARTICLE]), \
                mock.patch.object(site_identity, "info_links", return_value=list(GUIDES)), \
                mock.patch.object(site_centers, "_centers", return_value=[dict(OFFICE)]), \
                mock.patch.object(site_centers, "_center_pages", return_value={}):
            page = info_pages.render(SLUG)
        page = page.decode() if isinstance(page, bytes) else str(page)
        self.assertIn('href="/center/oficina-x"', page)
        self.assertLess(page.index('href="/center/oficina-x"'), page.index("Qué es"))


if __name__ == "__main__":
    unittest.main()
