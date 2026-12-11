"""test_specialty_hints.py — the one-line hint under a confusable specialty
(front desk, 2026-12-01): Medicina general «Todas las edades», Pediatría
«Niños: consultas y control del niño sano», Puericultura «Crianza y
desarrollo del niño sano». Pinned on the rendered lists (services, doctors),
the home search data and the matcher; the specialties are never renamed."""
import pathlib
import unittest

from app.core import i18n
from app.patient_web import site_base, site_listing, site_listing_render


def _row(**kw):
    base = {"proximo": {"v": "Te confirma el centro", "kind": "solicitud", "sort": "2"},
            "href": "/x", "turno_href": "", "info_href": "/x", "horas": 0, "orden": False}
    base.update(kw)
    return base


class TestSpecialtyHint(unittest.TestCase):
    def test_texts(self):
        self.assertEqual(site_listing.specialty_hint(["Puericultura"]), "Crianza y desarrollo del niño sano")
        self.assertEqual(site_listing.specialty_hint(["Pediatría"]), "Niños: consultas y control del niño sano")
        self.assertEqual(site_listing.specialty_hint(["Medicina general"]), "Todas las edades")

    def test_general_with_pediatrics_is_all_ages(self):
        self.assertEqual(site_listing.specialty_hint(["Medicina general", "Pediatría"]), "Todas las edades")
        self.assertEqual(site_listing.specialty_hint(["Medicina general y Pediatría"]), "Todas las edades")

    def test_other_names_get_none(self):
        for n in ("Cardiología", "Medicina General - Anticoncepción", "Ginecología", "", None):
            self.assertEqual(site_listing.specialty_hint([n]), "", n)

    def test_service_row_and_doctor_list_render_the_hint(self):
        cols = site_listing._cols("servicio", "centro", "proximo")
        rows = [_row(nombre="Puericultura", nombre_sub=site_listing.specialty_hint(["Puericultura"]),
                     centro="CAPS", centro_href="/c")]
        html = site_listing_render.Listing(cols, rows, {}).html()
        self.assertIn("Crianza y desarrollo del niño sano", html)
        self.assertIn('class="lst-under"', html)
        docs = site_listing._cols("medico", "especialidad", "centro", "proximo")
        rows = [_row(nombre="Ana Pérez", especialidad="Medicina general · Pediatría",
                     pista=site_listing.specialty_hint(["Medicina general", "Pediatría"]),
                     centro="CAPS", centro_href="/c")]
        html = site_listing_render.Listing(docs, rows, {}).html()
        self.assertIn('<span class="lst-person-hint">Todas las edades</span>', html)

    def test_service_row_builders_carry_the_hint(self):
        s = {"id": "pu", "nombre": "Puericultura", "centro": "x", "modo": "solicitud", "cluster": "pediatria"}
        self.assertEqual(site_listing._service_hint(s), "Crianza y desarrollo del niño sano")
        self.assertEqual(site_listing._service_hint(dict(s, nombre="Cardiología")), "")

    def test_listing_client_draws_it(self):
        def read(p):
            return pathlib.Path(p).read_text(encoding="utf-8")
        self.assertIn("lst-person-hint", read("static/platform/listing.mjs"))
        self.assertIn("row.nombre_sub = s.pista", read("static/platform/search.mjs"))
        # the card's «name, center» comma is dropped when the name has its hint line
        # (the comma is the following piece's ::before since 2026-12-02)
        self.assertIn("td.lst-col-nombre:has(.lst-linkcell--ico,.lst-under) ~ :is(td.lst-td-sub,td.lst-col-orden)",
                      read("static/platform/listing.css"))
        self.assertIn('"pista": specialty_hint', read("app/patient_web/site_listing.py"))


if __name__ == "__main__":
    unittest.main()
