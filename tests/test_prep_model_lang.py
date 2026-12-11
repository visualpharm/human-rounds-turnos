"""Headings and fasting lines of a preparation come in the visitor's language
(demo walk 2026-11-29: «Antes de venir» / «Ayuno de 8 horas.» on an English
page); with no language asked for the Spanish text stays (mails)."""

import unittest

from app.modules.turnos import prep_model


class PrepModelLang(unittest.TestCase):
    _E = {"id": "lab", "nombre": "Lab", "ayuno": {"required": True, "horas": 8, "agua_permitida": True},
          "antes": ["Llegá temprano"], "traer": ["DNI"]}

    def test_english_headings_and_fasting(self):
        html = prep_model.cuerpo_html(self._E, "", "en")
        self.assertIn("Before you come", html)
        self.assertIn("What to bring", html)
        self.assertIn("Fast for 8 hours. You can drink water.", html)
        self.assertNotIn("Antes de venir", html)
        self.assertNotIn("Ayuno", html)

    def test_no_language_keeps_spanish(self):
        html = prep_model.cuerpo_html(self._E)
        self.assertIn("Antes de venir", html)
        self.assertIn("Ayuno de 8 horas. Podés tomar agua.", html)

    def test_singular_hour(self):
        e = {"id": "x", "nombre": "X", "ayuno": {"required": True, "horas": 1}}
        self.assertEqual(prep_model.ayuno(e, "en")["texto"], "Fast for 1 hour.")
        self.assertEqual(prep_model.ayuno(e)["texto"], "Ayuno de 1 hora.")

    def test_decimal_one_is_singular_and_water_not(self):
        e = {"id": "x", "nombre": "X", "ayuno": {"required": True, "horas": "1.0", "agua_permitida": False}}
        self.assertEqual(prep_model.ayuno(e, "en")["texto"], "Fast for 1.0 hour. Don't drink water either.")

    def test_every_heading_in_english(self):
        e = {"id": "x", "nombre": "X", "avisar": ["a", "b"], "no_hace_falta": ["c"], "despues": ["d"]}
        titulos = [x["titulo"] for x in prep_model.secciones(e, "en")]
        self.assertEqual(titulos, ["Tell us when you arrive if", "Not needed", "Afterward"])


if __name__ == "__main__":
    unittest.main()
