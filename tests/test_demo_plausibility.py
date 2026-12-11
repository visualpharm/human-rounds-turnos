"""The demo's clinical values fit the person they are shown for (2026-11-30:
a 28-year-old with a prior history that weighed 24 kg).

Two sources, both without a database: the day cases of the demo doctor
(`scripts/seed_demo_clinica.py`: who each case can be, a child's doses) and
the sample prior history of the two legacy archives (the template a person
gets, by age and sex)."""
import json
import os
import re
import unittest

import scripts.seed_demo_clinica as clinica
from app.connectors.legacy_history import LegacySystem
from app.core import clock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ANIO_DE_HOY = clock.today().year


def _con_o_sin_receta(plantilla):
    """A template's prescriptions are on file for half of the people only (by
    DNI, d31781ee4): the entries a person gets are the template whole, or
    without its entries that name a medicine."""
    return [list(plantilla), [e for e in plantilla if not e.get("medicamentos")]]


def _peso_posible(edad):
    """(lightest, heaviest) kg a person of `edad` whole years can show."""
    if edad >= 18:
        return 45, 130
    if edad >= 13:
        return 32, 95
    medio = 2 * edad + 8  # the usual estimate for a child of 1 to 12
    return medio * 0.7, medio * 1.6


class TestDayCasesFitThePerson(unittest.TestCase):
    def test_every_age_and_sex_of_the_demo_gets_a_case_that_fits(self):
        for edad in range(3, 86):
            for sexo in ("F", "M"):
                for n0 in range(len(clinica.CASOS)):
                    n = clinica.case_for(n0, edad, sexo)
                    self.assertTrue(clinica.fits(n, edad, sexo), (edad, sexo, n0, n))

    def test_a_child_has_enough_different_cases_for_one_day(self):
        for edad in (4, 5, 9, 12):
            usados = set()
            for k in range(6):
                usados.add(clinica.case_for(k * 5, edad, "F", usados))
            self.assertEqual(len(usados), 6, edad)

    def test_a_child_never_gets_a_fixed_adult_dose_by_mouth(self):
        """Up to 12 a dose by mouth goes by weight or is a child's own; a
        tablet's milligrams (500 mg, 400 mg) are an adult's."""
        for n in range(len(clinica.CASOS)):
            if not clinica.fits(n, 8):
                continue
            caso = clinica.for_age(n, 8)
            for nombre, dosis, _frec, _dur in caso["med"]:
                mg = [int(x) for x in re.findall(r"(\d+) mg(?!/kg)", dosis)]
                self.assertFalse([x for x in mg if x >= 100], (n, nombre, dosis))
            self.assertNotRegex(caso["examen"], r"BP \d", n)  # an adult's vital signs

    def test_an_adult_keeps_the_case_as_written(self):
        for n in range(len(clinica.CASOS)):
            self.assertIs(clinica.for_age(n, 40), clinica.CASOS[n])

    def test_a_sex_bound_case_goes_only_to_that_sex(self):
        for n, sexo in clinica.SOLO.items():
            otro = "M" if sexo == "F" else "F"
            self.assertFalse(clinica.fits(n, 40, otro))
            self.assertTrue(clinica.fits(n, 40, sexo))

    def test_the_suggested_medication_of_a_case_is_the_medication_it_issues(self):
        """The visit offers as rows to tick exactly what the case prescribes,
        with a dose, a schedule and a duration; a child's row is the child's."""
        for n in range(len(clinica.CASOS)):
            for edad in (8, 40):
                if not clinica.fits(n, edad):
                    continue
                caso = clinica.for_age(n, edad)
                dif = clinica.differential(caso)
                self.assertTrue(dif, n)
                filas = dif[0].get("medicacion", [])
                self.assertEqual([(f["nombre"], f["dosis"], f["frecuencia"], f["duracion"]) for f in filas],
                                 list(caso["med"]), (n, edad))
                for f in filas:
                    self.assertTrue(all(str(f[k]).strip() for k in ("nombre", "dosis", "frecuencia", "duracion")), (n, f))
                self.assertFalse([d for d in dif[1:] if "medicacion" in d], n)

    def test_every_showcase_patient_with_medication_gets_it_suggested(self):
        con = [v for v in clinica.VITRINA.values() if v.get("med")]
        self.assertGreaterEqual(len(con), 5)
        for v in con:
            filas = clinica.differential(v)[0]["medicacion"]
            self.assertEqual(len(filas), len(v["med"]))

    def test_blood_pressure_and_pulse_of_every_case_are_possible(self):
        for n, caso in enumerate(clinica.CASOS):
            for sis, dia in re.findall(r"BP (\d+)/(\d+)", caso["examen"]):
                self.assertTrue(85 <= int(sis) <= 190 and 50 <= int(dia) <= 110 and int(sis) > int(dia),
                                (n, sis, dia))
            for hr in re.findall(r"HR (\d+)", caso["examen"]):
                self.assertTrue(48 <= int(hr) <= 130, (n, hr))
            for t in re.findall(r"[Tt]emp (\d+\.\d)", caso["examen"]):
                self.assertTrue(35.5 <= float(t) <= 40.5, (n, t))


class TestSamplePriorHistoryFitsThePerson(unittest.TestCase):
    def _datos(self, sistema):
        with open(os.path.join(ROOT, "app", "connectors", sistema, "sample_historias.json"),
                  encoding="utf-8") as f:
            return json.load(f)

    def test_no_weight_on_file_is_impossible_for_the_person_at_that_date(self):
        """24 kg in the history of a 28-year-old is red: every weight of the
        history a person gets is possible at the age they had that year."""
        for sistema in ("alepo", "marqui"):
            datos = self._datos(sistema)
            for edad in range(5, 86):
                for sexo in ("F", "M", None):
                    for dni in ("30000000", "30000137", "30004110", "31111111"):
                        for e in LegacySystem._template_for(dni, datos, person=(edad, sexo)):
                            peso = (e.get("valores") or {}).get("peso_kg")
                            if peso is None:
                                continue
                            entonces = edad - (_ANIO_DE_HOY - int(e["fecha"][:4]))
                            lo, hi = _peso_posible(max(entonces, 0)) if entonces >= 1 else (2.5, 12)
                            self.assertTrue(lo <= peso <= hi,
                                            (sistema, edad, sexo, e["fecha"], peso, entonces))

    def test_an_adult_gets_the_history_of_their_sex_from_adulthood_on(self):
        for sistema in ("alepo", "marqui"):
            datos = self._datos(sistema)
            menor = datos["plantillas"]["menor"]
            desde, hasta = datos["plantillas_nacido"]["menor"]
            for edad in (18, 28, 45, 82):
                if desde <= _ANIO_DE_HOY - edad <= hasta:
                    continue
                for sexo, clave in (("F", "adulto_f"), ("M", "adulto_m")):
                    filas = LegacySystem._template_for("30000137", datos, person=(edad, sexo))
                    self.assertTrue(all(f in datos["plantillas"][clave] for f in filas), (sistema, edad))
                    self.assertFalse(any(f in menor for f in filas), (sistema, edad))
                    for f in filas:
                        self.assertGreaterEqual(int(f["fecha"][:4]), _ANIO_DE_HOY - edad + 18)

    def test_a_minor_outside_the_template_band_has_nothing_on_file(self):
        for sistema in ("alepo", "marqui"):
            datos = self._datos(sistema)
            desde, hasta = datos["plantillas_nacido"]["menor"]
            for edad in range(1, 18):
                filas = LegacySystem._template_for("30000137", datos, person=(edad, "M"))
                if desde <= _ANIO_DE_HOY - edad <= hasta:
                    self.assertIn(filas, _con_o_sin_receta(datos["plantillas"]["menor"]))
                else:
                    self.assertEqual(filas, [], (sistema, edad))

    def test_a_showcase_patient_with_a_history_of_their_own_is_that_person(self):
        """The demo's named patients have a birth date in the seed: the
        history the sample file keeps under their DNI is theirs — its weights
        at the age they had, the age a note states, no paediatric visit of an
        adult (2026-11-30: a woman of 34 with a child's check-ups)."""
        import scripts.seed_demo_all as sd
        vistos = 0
        for sistema in ("alepo", "marqui"):
            datos = self._datos(sistema)
            for caso in (sd.DEMO_PATIENT,) + tuple(sd.PACIENTES_TRIAJE):
                nacio = caso["nacimiento"]
                for e in datos["pacientes"].get(caso["dni"]) or []:
                    vistos += 1
                    y, m, d = (int(x) for x in e["fecha"].split("-"))
                    entonces = y - nacio.year - ((m, d) < (nacio.month, nacio.day))
                    donde = (sistema, caso["dni"], e["fecha"])
                    peso = (e.get("valores") or {}).get("peso_kg")
                    if peso is not None:
                        lo, hi = _peso_posible(entonces)
                        self.assertTrue(lo <= peso <= hi, donde + (peso, entonces))
                    for dicho in re.findall(r"(\d+) años", e.get("texto") or ""):
                        self.assertLessEqual(abs(int(dicho) - entonces), 1, donde)
                    if entonces >= 18:
                        self.assertNotIn("Pediatr", e.get("servicio") or "", donde)
                    if caso["sexo"] == "M":
                        self.assertNotIn("Ginec", e.get("servicio") or "", donde)
        self.assertGreater(vistos, 20)

    def test_the_band_of_the_minor_template_goes_by_the_birth_year(self):
        """Before this year's birthday the whole years are one short: the
        year of birth, when the caller has it, decides the band."""
        datos = self._datos("alepo")
        desde, _hasta = datos["plantillas_nacido"]["menor"]
        edad = _ANIO_DE_HOY - desde - 1  # born in `desde`, birthday still to come
        self.assertIn(LegacySystem._template_for("30000137", datos, person=(edad, "M", desde)),
                      _con_o_sin_receta(datos["plantillas"]["menor"]))

    def test_an_unknown_person_keeps_the_pick_by_hash(self):
        datos = self._datos("alepo")
        una = LegacySystem._template_for("999999999", datos, person=(None, None))
        self.assertTrue(any(una in _con_o_sin_receta(t) for t in datos["plantillas"].values()))
        self.assertEqual(una, LegacySystem._template_for("999999999", datos, person=(None, None)))


if __name__ == "__main__":
    unittest.main()
