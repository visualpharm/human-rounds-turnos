"""test_usability_round26_age.py — usability round 26, J9: one year is «1 año».

A service for babies up to one year read «Hasta los 1 años» on its page. Every
phrase that prints an age limit to a patient picks its singular through the
plural keys (`i18n.tn_or`, `<key>_one`), keyed on the number the word «año»
follows: the service page (`site_centers._age_text`), a workshop's tile
(`site_page_centers._age_workshop`) and the refusal of a booking
(`booking_create._age_rejection`).

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round26_age.py
"""

import json
import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TEST_DIR)
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.turnos import booking_create  # noqa: E402
from app.patient_web import site_centers, site_page_centers  # noqa: E402


def _catalog(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return json.load(fh)


class _In(unittest.TestCase):
    lang = "es"

    def setUp(self):
        token = i18n._ACTIVE.set(self.lang)
        self.addCleanup(i18n._ACTIVE.reset, token)


class ServicePageAgeTest(_In):
    def test_one_year_is_singular(self):
        age = site_centers._age_text
        self.assertEqual(age({"edad": {"max": 1}}), "Hasta 1 año")
        self.assertEqual(age({"edad": {"min": 0, "max": 1}}), "Hasta 1 año")  # a minimum of 0 is no minimum
        self.assertEqual(age({"edad": {"min": 1}}), "Desde 1 año")
        self.assertEqual(age({"edad": {"min": 1, "max": 1}}), "De 1 a 1 año")

    def test_many_years_read_as_before(self):
        age = site_centers._age_text
        self.assertEqual(age({"edad": {"max": 14}}), "Hasta los 14 años")
        self.assertEqual(age({"edad": {"min": 18}}), "Desde los 18 años")
        self.assertEqual(age({"edad": {"min": 1, "max": 5}}), "De 1 a 5 años")
        self.assertEqual(age({"edad": {"min": 13, "max": 17}}), "De 13 a 17 años")
        self.assertEqual(age({"edad": {"max": 21}}), "Hasta los 21 años")
        self.assertEqual(age({}), "")


class WorkshopAgeTest(_In):
    def test_one_year_is_singular(self):
        age = site_page_centers._age_workshop
        self.assertEqual(age({"edad": {"max": 1}}), "Hasta 1 año")
        self.assertEqual(age({"edad": {"min": 0, "max": 1}}), "De 0 a 1 año")

    def test_many_years_read_as_before(self):
        age = site_page_centers._age_workshop
        self.assertEqual(age({"edad": {"max": 12}}), "Hasta 12 años")
        self.assertEqual(age({"edad": {"min": 13, "max": 17}}), "De 13 a 17 años")
        self.assertEqual(age({"edad": {"min": 60}}), "Para mayores de 60")
        self.assertEqual(age({"edad": {"min": 18}}), "")


class RejectionAgeTest(_In):
    def _range(self, edad):
        with mock.patch.object(site_centers, "main_center_text", return_value=""):
            return booking_create._age_rejection(edad)["detalle"].split(". ")[0] + "."

    def test_one_year_is_singular(self):
        self.assertEqual(self._range({"max": 1}), "Este servicio atiende hasta 1 año.")
        self.assertEqual(self._range({"min": 1}), "Este servicio atiende desde 1 año.")
        self.assertEqual(self._range({"min": 0, "max": 1}), "Este servicio atiende de 0 a 1 año.")

    def test_many_years_read_as_before(self):
        self.assertEqual(self._range({"max": 17}), "Este servicio atiende hasta los 17 años.")
        self.assertEqual(self._range({"min": 60}), "Este servicio atiende desde los 60 años.")
        self.assertEqual(self._range({"min": 60, "max": 99}), "Este servicio atiende de 60 a 99 años.")


class EnglishAgeTest(_In):
    lang = "en"

    def test_english_never_falls_back_to_spanish_for_one(self):
        self.assertEqual(site_centers._age_text({"edad": {"max": 1}}), "Up to age 1")
        self.assertEqual(site_centers._age_text({"edad": {"min": 1}}), "From age 1")
        self.assertEqual(site_centers._age_text({"edad": {"max": 14}}), "Up to age 14")
        self.assertEqual(site_page_centers._age_workshop({"edad": {"max": 1}}), "Up to age 1")
        self.assertEqual(site_page_centers._age_workshop({"edad": {"min": 0, "max": 1}}), "Ages 0 to 1")
        with mock.patch.object(site_centers, "main_center_text", return_value=""):
            self.assertTrue(booking_create._age_rejection({"max": 1})["detalle"]
                            .startswith("This service sees patients up to age 1."))


class CatalogTest(unittest.TestCase):
    KEYS = {
        ("locales", "page.json"): ("page.age.between", "page.age.from", "page.age.upto",
                                   "page.workshop.age_between", "page.workshop.age_upto"),
        ("app", "modules", "turnos", "locales", "booking.json"): (
            "booking.error.age_range_both", "booking.error.age_range_min", "booking.error.age_range_max"),
    }

    def test_every_age_phrase_has_its_singular_in_spanish_and_english(self):
        for path, keys in self.KEYS.items():
            for lang in ("es", "en"):
                cat = _catalog(*path[:-1], lang, path[-1])
                for key in keys:
                    with self.subTest(lang=lang, key=key):
                        self.assertIn(key + "_one", cat)
                        if lang == "es":
                            self.assertTrue(cat[key + "_one"].rstrip(".").endswith(" año"))
                            self.assertTrue(cat[key].rstrip(".").endswith(" años"))

    def test_the_interview_reason_says_one_year(self):
        cat = _catalog("app", "modules", "intake", "locales", "es", "intake.json")
        self.assertEqual(cat["intake.age.min_or_more_one"], "es para personas de {n} año o más")
        self.assertEqual(cat["intake.age.max_up_to_one"], "es para chicos de hasta {n} año")


if __name__ == "__main__":
    unittest.main()
