"""Logic that must branch on the pack's own value, never on translated text:
a doctor's audience/sex (site_listing) and a preparation's group (preparation)
give the same answer in English as in Spanish."""
import unittest
from unittest import mock

from app.core import i18n
from app.modules.turnos import preparation
from app.patient_web import site_listing

_CANON_DOCTORS = [
    {"id": "d1", "nombre": "A", "especialidad": "Ginecología"},
    {"id": "d2", "nombre": "B", "especialidad": "Pediatría", "especialidad_2": "Clínica"},
    {"id": "d3", "nombre": "C", "especialidad": "Obstetricia"},
]
_CANON_PREPS = [{"id": "p1", "nombre": "Glucemia"}, {"id": "p2", "nombre": "Ecografía"}]


def _canonical(kind):
    return {"medicos": _CANON_DOCTORS, "preparaciones": _CANON_PREPS}.get(kind, [])


class TestDoctorAudienceReadsPackLanguage(unittest.TestCase):
    def _row(self, translated, doc_id, lang):
        m = {"id": doc_id, "nombre": "X", "especialidad": translated}
        _l, token = i18n.bind_lang(lang)
        try:
            with mock.patch.object(site_listing.site_catalog, "canonical_rows", side_effect=_canonical):
                return site_listing._doctor_listing_row(m)
        finally:
            i18n.unbind(token)

    def test_gynecology_is_for_women_on_the_english_page(self):
        es = self._row("Ginecología", "d1", "es")
        en = self._row("Gynecology", "d1", "en")
        self.assertEqual((es["sexo"], es["publico"]), ("F", "todos"))
        self.assertEqual((en["sexo"], en["publico"]), (es["sexo"], es["publico"]))

    def test_obstetrics_is_for_women_on_the_english_page(self):
        self.assertEqual(self._row("Obstetrics", "d3", "en")["sexo"], "F")

    def test_two_specialties_that_disagree_stay_unrestricted(self):
        en = self._row("Pediatrics", "d2", "en")
        self.assertEqual((en["sexo"], en["publico"]), (None, "todos"))


class TestServiceRowAliasReadsPackLanguage(unittest.TestCase):
    def test_general_medicine_keeps_its_search_alias_on_the_english_page(self):
        s = {"id": "cm", "nombre": "General practice", "cluster": "clinica", "centro": "h"}
        _l, token = i18n.bind_lang("en")
        try:
            with mock.patch.object(site_listing.site_catalog, "canonical_rows",
                                   return_value=[{"id": "cm", "nombre": "Clínica médica"}]):
                row = site_listing._service_area_row(s)
        finally:
            i18n.unbind(token)
        self.assertIn("Medicina general", row["palabras"])


class TestShortNameInSearchReadsPackLanguage(unittest.TestCase):
    def test_general_practice_group_is_recognized_on_the_english_page(self):
        s = {"id": "cm1", "nombre": "General medicine - Women's health", "grupo": "General medicine"}
        _l, token = i18n.bind_lang("en")
        try:
            with mock.patch.object(site_listing.site_catalog, "canonical_rows",
                                   return_value=[{"id": "cm1", "grupo": "Medicina general"}]):
                self.assertTrue(site_listing._short_in_search(s, "Women's health"))
        finally:
            i18n.unbind(token)

    def test_a_specialty_group_still_is_not(self):
        s = {"id": "g1", "nombre": "Gynecology - Pre-op", "grupo": "Gynecology"}
        with mock.patch.object(site_listing.site_catalog, "canonical_rows",
                               return_value=[{"id": "g1", "grupo": "Ginecología"}]):
            self.assertFalse(site_listing._short_in_search(s, "Pre-op"))


class TestCareHrefReadsPackLanguage(unittest.TestCase):
    def test_lab_group_is_found_with_an_english_name(self):
        _l, token = i18n.bind_lang("en")
        try:
            with mock.patch.object(preparation.site_catalog, "canonical_rows", side_effect=_canonical):
                self.assertEqual(preparation._care_href([{"id": "p1", "nombre": "Blood glucose"}]),
                                 "/?q=laboratorio")
        finally:
            i18n.unbind(token)


if __name__ == "__main__":
    unittest.main()
