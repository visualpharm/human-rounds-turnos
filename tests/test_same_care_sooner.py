"""Usability round 21, J3: a slotless service page names the other services
that do the same and have a turno, with their first free time (the Pap page
said «No hay turnos disponibles» and nothing else, while Salud de la mujer
had turnos)."""
import unittest
from unittest import mock

from app.patient_web import site_availability, site_catalog, site_centers, site_listing, site_studies

PAP = ["papanicolaou", "pap", "control ginecológico", "flujo vaginal", "menopausia", "diu"]


def _svc(sid, nombre, palabras, modo="solicitud", centro="hospital", edad=None):
    s = {"id": sid, "nombre": nombre, "palabras": palabras, "modo": modo, "centro": centro}
    if edad:
        s["edad"] = edad
    return s


class TestSameCareSooner(unittest.TestCase):
    def setUp(self):
        self.gine = _svc("gine", "Ginecología", PAP)
        self.mujer = _svc("mujer", "Salud de la mujer", PAP[:4] + ["embarazo"], centro="caps")
        self.gine_caps = _svc("gine-caps", "Ginecología", ["pap"], centro="caps")
        self.walkin = _svc("anti", "Anticoncepción", PAP, modo="walkin")
        self.ninos = _svc("adol", "Ginecología infanto-juvenil", PAP, edad={"min": 0, "max": 14})
        self.lejos = _svc("derma", "Dermatología", ["acné", "lunares", "pap"])
        self.sin_turno = _svc("clin", "Medicina general", PAP, centro="caps")
        servicios = [self.gine, self.mujer, self.gine_caps, self.walkin, self.ninos, self.lejos, self.sin_turno]
        nexts = {
            "mujer": {"kind": "turno", "dia": "2026-12-09", "hora": "10:00"},
            "gine-caps": {"kind": "turno", "dia": "2026-12-02", "hora": "08:00"},
            "anti": {"kind": "turno", "dia": "2026-12-01", "hora": "08:00"},
            "adol": {"kind": "turno", "dia": "2026-12-01", "hora": "09:00"},
            "derma": {"kind": "turno", "dia": "2026-12-01", "hora": "09:00"},
            "clin": {"kind": "solicitud", "habilita": {"estado": "sin_fechas"}},
        }
        self.gine["edad"] = {"min": 15, "max": None}
        for p in (
            mock.patch.object(site_catalog, "_services", return_value=servicios),
            mock.patch.object(site_availability, "_service_next", side_effect=lambda o: dict(nexts.get(o["id"], {}))),
            mock.patch.object(site_centers, "_centers_by_slug",
                              return_value={"hospital": {"name": "Hospital"}, "caps": {"name": "CAPS Valeria"}}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_the_same_care_with_a_turno_comes_soonest_first(self):
        otros = site_listing._same_care_sooner(self.gine)
        self.assertEqual([o["nombre"] for o in otros], ["Ginecología", "Salud de la mujer"])
        self.assertEqual(otros[0]["centro"], "CAPS Valeria")
        self.assertEqual(otros[0]["href"], "/service/gine-caps/book?slot=2026-12-02T08:00")

    def test_walk_in_other_ages_other_care_and_slotless_never_come(self):
        ids = {o["href"].split("/")[2] for o in site_listing._same_care_sooner(self.gine)}
        self.assertFalse(ids & {"anti", "adol", "derma", "clin"}, ids)

    def test_the_band_links_each_one_by_its_name_and_center(self):
        otros = site_listing._same_care_sooner(self.gine)
        html = site_studies._habilita_band({"estado": "sin_fechas"}, "/service/gine/book?slots=1",
                                           otros=otros, nombre_propio="Ginecología")
        self.assertIn('href="/service/gine-caps/book?slot=2026-12-02T08:00">Hay turno en CAPS Valeria ', html)
        self.assertIn('>Hay turno de Salud de la mujer en CAPS Valeria ', html)
        self.assertIn("Contanos tu caso", html)

    def test_an_animals_service_never_stands_in_for_a_persons(self):
        from app.patient_web import catalog
        with mock.patch.object(catalog, "animal_center_slugs", return_value={"caps"}):
            self.assertEqual(site_listing._same_care_sooner(self.gine), [])

    def test_few_words_match_only_by_name(self):
        corto = _svc("x", "Otra cosa", ["pap", "diu"])
        self.assertEqual(site_listing._same_care_sooner(corto), [])


if __name__ == "__main__":
    unittest.main()
