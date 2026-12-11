"""The sex-from-name rule (app/core/given_names.py): the dictionary, the reading rule, its mirror
in static/platform/given-names.mjs, and the places the server applies it."""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import given_names  # noqa: E402


def _json(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return json.load(fh)


CASES = _json("tests", "given_names_cases.json")["cases"]


class TestRule(unittest.TestCase):
    def test_shared_cases(self):
        for nombre, esperado in CASES:
            self.assertEqual(given_names.sex_for(nombre) or "", esperado, nombre)

    def test_none_when_nothing_recognised(self):
        self.assertIsNone(given_names.sex_for("Xyzqw"))
        self.assertIsNone(given_names.sex_for(None))
        self.assertIsNone(given_names.sex_for("Andrea"))

    def test_first_recognised_name_decides(self):
        self.assertEqual(given_names.sex_for("José María"), "M")
        self.assertEqual(given_names.sex_for("María José"), "F")
        # an ambiguous or unknown first word is skipped, the next recognised one decides
        self.assertEqual(given_names.sex_for("Andrea Pablo"), "M")
        self.assertEqual(given_names.sex_for("Xyzqw Laura"), "F")


class TestDictionary(unittest.TestCase):
    def setUp(self):
        raw = _json("app", "core", "given_names.json")
        self.raw = raw
        self.f, self.m, self.x = (set(raw[k].split()) for k in "fmx")

    def test_disjoint_and_normalised(self):
        self.assertFalse(self.f & self.m)
        self.assertFalse((self.f | self.m) & self.x)
        for n in self.f | self.m | self.x:
            self.assertRegex(n, r"^[a-z0-9]+$")

    def test_size_and_ambiguous_names_are_not_decided(self):
        self.assertGreater(len(self.f), 1000)
        self.assertGreater(len(self.m), 500)
        for n in ("andrea", "trinidad", "ariel", "alexis", "noel", "rosario", "cruz"):
            self.assertIn(n, self.x)

    def test_renaper_exceptions_to_the_endings(self):
        for n in ("luca", "bautista", "nicola"):
            self.assertIn(n, self.m)
        for n in ("rocio", "milagro", "consuelo"):
            self.assertIn(n, self.f)

    def test_browser_copy_carries_the_same_data(self):
        with open(os.path.join(ROOT, "static", "platform", "given-names.mjs"), encoding="utf-8") as fh:
            src = fh.read()
        data = re.search(r"var DATA = (\{.*?\});\n", src, re.S).group(1)
        self.assertEqual(json.loads(data), self.raw)


class TestDoctorTitle(unittest.TestCase):
    def test_guess_sex_keeps_its_answers(self):
        from app.patient_web import site_doctors
        for nombre, esperado in (("Julian Luna", "m"), ("Laura Diana Uriarte", "f"), ("Hugo Montes", "m"),
                                 ("Andrea Figueroa", "f"), ("Matias Arias", "m"), ("Hernan Gallo", "m"),
                                 ("Ines Campos", "f"), ("", None), ("Xyz Qwe", None)):
            self.assertEqual(site_doctors._guess_sex(nombre), esperado, nombre)


class TestServerFills(unittest.TestCase):
    def test_booking_person_never_stores_the_name_guess_as_the_sex(self):
        # The guess travels apart (day queue `sexo_probable`) so HSI's search can retry with
        # the other sex; a stored sex is only what the desk or the ficha said.
        from app.admin_panel import admin_appointments
        vacio = admin_appointments._booking_person({"nombre": "Laura", "apellido": "Gomez"}, "30111222", "")
        self.assertIsNone(vacio["sexo"])
        guardado = admin_appointments._booking_person({"nombre": "Laura", "apellido": "Gomez", "sexo": "M"}, "30111222", "")
        self.assertEqual(guardado["sexo"], "M")
        desconocido = admin_appointments._booking_person({"nombre": "Xyzqw", "apellido": "Gomez"}, "30111222", "")
        self.assertIsNone(desconocido["sexo"])


if __name__ == "__main__":
    unittest.main()
