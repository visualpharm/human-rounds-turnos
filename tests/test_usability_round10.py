"""test_usability_round10.py — agent usability study 2026-11-28, round 10.

A guide's order line lives in its own `orden` field in every pack, so a service
that attends without an order never lists one as required in «Qué llevar»
(the example pack's diabetes check said «No necesitás orden médica» over
«Orden médica de derivación (original)»). No Postgres needed.
"""

import json
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.turnos import prep_model  # noqa: E402

_PACKS = os.path.join(ROOT, "packs")


def _guides():
    for pack in sorted(os.listdir(_PACKS)):
        path = os.path.join(_PACKS, pack, "estudios-preparacion.json")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            for e in json.load(f).get("estudios", []):
                yield pack, e


class OrderLineLivesInItsField(unittest.TestCase):
    def test_no_guide_lists_the_order_in_what_to_bring(self):
        for pack, e in _guides():
            for item in e.get("traer") or []:
                with self.subTest(pack=pack, guide=e.get("id")):
                    self.assertFalse(prep_model.normalize(item).startswith("orden medica"), item)

    def test_no_guide_repeats_the_order_fasting_line(self):
        # The renderers put «Si tu orden indica otro ayuno, seguí tu orden.»
        # under the fasting hours of a service that takes an order; the same
        # sentence in a guide showed it twice there.
        for pack, e in _guides():
            for sec in ("antes", "traer", "despues"):
                for item in e.get(sec) or []:
                    with self.subTest(pack=pack, guide=e.get("id")):
                        self.assertNotIn("si tu orden indica otro ayuno", prep_model.normalize(str(item)))

    def test_a_walk_in_service_is_not_told_the_order_is_required(self):
        guides = {e.get("id"): e for pack, e in _guides() if pack == "example-town"}
        e = guides["glucemia"] if "glucemia" in guides else next(iter(guides.values()))
        required = prep_model._orden_line(e, True)
        self.assertTrue(required)
        sin = prep_model.para_modo(e, "walkin")["traer"]
        con = prep_model.para_modo(e, "solicitud_con_orden")["traer"]
        self.assertNotIn(required, sin)
        self.assertEqual(con[0], required)


class SoleProfessionalIsNamed(unittest.TestCase):
    """The unnamed grid of a service one person attends names that person
    (ecografía abdominal with Facundo Ledesma said «lo asigna el centro»)."""

    def _run(self, people, preferred=None):
        from app.patient_web import patient_site_router, site_page_service
        grid = {"medicos": [{"dias": [{"dia": "2026-12-01", "turnos": [{"hora": "09:00"}]}]}]}
        with patch.object(site_page_service, "service_doctors", return_value=(people, people)):
            return patient_site_router._with_professionals({"id": "eco"}, grid, preferred=preferred)

    def test_one_person_is_named(self):
        out = self._run([{"id": "fl", "nombre": "FACUNDO LEDESMA"}])
        self.assertEqual(out.get("profesional_unico"), {"id": "fl", "nombre": "Facundo Ledesma"})

    def test_two_people_are_not_named(self):
        out = self._run([{"id": "a", "nombre": "Ana Pérez"}, {"id": "b", "nombre": "Beto Gómez"}])
        self.assertNotIn("profesional_unico", out)

    def test_a_preferred_grid_is_not_renamed(self):
        out = self._run([{"id": "fl", "nombre": "Facundo Ledesma"}], preferred="fl")
        self.assertNotIn("profesional_unico", out)


class CenterLinksDownToItsServices(unittest.TestCase):
    """A long doctors' list on a center page gets a link down to the services
    (on a phone the patient scrolled through every doctor to find them)."""

    def test_a_long_doctors_list_links_to_the_services(self):
        from app.patient_web import site_page_centers as spc
        svs = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        html = spc._services_jump_html(svs, 6)
        self.assertIn('href="#centro-servicios"', html)
        self.assertIn(">3 servicios<", html)
        self.assertEqual(spc._services_jump_html(svs, 5), "")
        self.assertEqual(spc._services_jump_html(svs[:1], 9), "")


class CorrectingAPersonInCare(unittest.TestCase):
    """«Corregir datos» on a person in care: the prefilled form names the DNI
    it was opened for, a corrected DNI replaces that person (a mistyped DNI
    used to leave a second, wrong person in the list), and a DNI that is
    already another person of the account is refused."""

    _BODY = {"nombre": "Mateo", "apellido": "Gómez", "nacimiento": "12/03/2019",
             "sexo": "M", "vinculo": "hijo", "declaracion_jurada": True}

    def _run(self, people, body):
        from app.cuentas import accounts
        saved, deleted = [], []
        store = accounts.store

        def save(holder, dni, *rest):
            saved.append(dni)
            return {"dni": dni, "nombre": rest[0], "apellido": rest[1]}

        with patch.object(store, "get_dependent", side_effect=lambda h, d: d in people), \
                patch.object(store, "save_dependent", side_effect=save), \
                patch.object(store, "delete_dependent", side_effect=lambda h, d: deleted.append(d) or True), \
                patch.object(accounts, "_user_json", side_effect=lambda x: x):
            res = accounts._add_dependent_core({"dni": "33222444"}, dict(self._BODY, **body))
        return res, saved, deleted

    def test_a_corrected_dni_replaces_the_person(self):
        res, saved, deleted = self._run({"50123465"}, {"dni": "50123456", "dni_anterior": "50123465"})
        self.assertEqual(res.status, 200, res.json_body)
        self.assertEqual((saved, deleted), (["50123456"], ["50123465"]))

    def test_the_same_dni_is_saved_in_place(self):
        res, saved, deleted = self._run({"50123456"}, {"dni": "50123456", "dni_anterior": "50123456"})
        self.assertEqual(res.status, 200, res.json_body)
        self.assertEqual((saved, deleted), (["50123456"], []))

    def test_a_dni_of_another_person_of_the_account_is_refused(self):
        res, saved, deleted = self._run({"50123465", "50123456"}, {"dni": "50123456", "dni_anterior": "50123465"})
        self.assertEqual(res.status, 409)
        self.assertEqual((saved, deleted), ([], []))


if __name__ == "__main__":
    unittest.main()
