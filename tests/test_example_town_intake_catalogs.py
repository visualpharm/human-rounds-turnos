"""The demo serves packs/example-town ALONE (single-directory mode, no chain):
an intake catalog that lives only in packs/global/ does not exist there, and
the visit screen silently loses its prescriptions, referrals and its English
wording. The pack carries its own copy of each; this holds the copies equal
and the English wording complete for the pack's own catalogs."""
import json
import os
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COPIES = ("intake-medicamentos.json", "intake-derivaciones.json", "intake-en.json")
_OWN = (("intake-diagnosticos.json", "diagnosticos"), ("intake-estudios.json", "estudios"),
        ("intake-medicamentos.json", "medicamentos"), ("intake-derivaciones.json", "derivaciones"))


def _read(pack, fname):
    with open(os.path.join(_ROOT, "packs", pack, fname), encoding="utf-8") as fh:
        return json.load(fh)


class TestExampleTownIntakeCatalogs(unittest.TestCase):
    def test_copies_match_the_global_catalogs(self):
        for fname in _COPIES:
            with self.subTest(fname=fname):
                self.assertEqual(_read("example-town", fname), _read("global", fname))

    def test_english_wording_covers_every_entry_of_the_pack(self):
        wording = _read("example-town", "intake-en.json")
        for fname, key in _OWN:
            with self.subTest(fname=fname):
                ids = [e["id"] for e in _read("example-town", fname)[key]]
                self.assertTrue(ids)
                self.assertEqual([i for i in ids if i not in (wording.get(key) or {})], [])


class TestDemoDayCases(unittest.TestCase):
    """The demo doctor's patients of the day (scripts/seed_demo_clinica.py):
    every id a case names exists in the pack, so the visit screen shows a
    diagnosis by its name and never a bare id, and no case is half empty."""

    def setUp(self):
        import scripts.seed_demo_clinica as clinica
        self.clinica = clinica
        self.dx = {e["id"] for e in _read("example-town", "intake-diagnosticos.json")["diagnosticos"]}
        self.estudios = {e["id"] for e in _read("example-town", "intake-estudios.json")["estudios"]}

    def test_every_case_names_catalog_entries(self):
        casos = list(enumerate(self.clinica.CASOS)) + list(self.clinica.VITRINA.items())
        for n, caso in casos:
            with self.subTest(caso=n):
                self.assertEqual([i for i, _p in caso["dif"] if i not in self.dx], [])
                self.assertEqual([i for i in caso["sug"] if i not in self.estudios], [])
                self.assertEqual([i for i in caso.get("dx", ()) if i not in self.dx], [])
                self.assertAlmostEqual(sum(p for _i, p in caso["dif"]), 1.0, places=2)

    def test_every_case_is_a_whole_visit(self):
        catalogo = [{"id": i, "label": i, "codigo": "X"} for i in sorted(self.dx)]
        vistos = set()
        for n, caso in enumerate(self.clinica.CASOS):
            with self.subTest(caso=n):
                self.assertGreaterEqual(len(caso["mas"]), 2)
                self.assertGreaterEqual(len(caso["puntos"]), 3)
                visita = self.clinica.visit(caso, catalogo, [], [])
                self.assertTrue(visita["diagnosticos"])
                self.assertTrue(visita["examen"])
                self.assertTrue(visita["notas"])
                self.assertTrue(visita["medicacion"] or visita["estudios"] or visita["derivaciones"])
                for med in visita["medicacion"]:
                    self.assertTrue(med["nombre"] and med["dosis"] and med["frecuencia"], med)
                vistos.add(visita["examen"])
        self.assertEqual(len(vistos), len(self.clinica.CASOS), "each patient has their own examination")


if __name__ == "__main__":
    unittest.main()
