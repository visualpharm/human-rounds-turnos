"""Function rows («Técnico/a», «Enfermería») hand their hours to the service itself."""
import unittest

from app.modules.turnos import functional_staff as fs

BAND = {"dias": [1, 3], "desde": "08:00", "hasta": "12:00", "cada_min": 15, "cupos": {"web": 1}}


def service(**kw):
    return dict({"id": "ecg-hospital", "nombre": "Electrocardiograma", "centro": "hospital",
                 "cluster": "diagnostico"}, **kw)


class TestIsFunctional(unittest.TestCase):
    def test_role_rows_and_bare_function_names(self):
        for doc in ({"id": "x", "nombre": "Cualquier cosa", "rol": True}, {"id": "t", "nombre": "Técnico/a"},
                    {"id": "t", "nombre": "Técnica"}, {"id": "e", "nombre": "Enfermería"},
                    {"id": "a", "nombre": "Administrativo."}):
            self.assertTrue(fs.is_functional(doc), doc)

    def test_a_person_with_a_function_in_the_name_stays(self):
        self.assertFalse(fs.is_functional({"id": "e", "nombre": "Enfermera Ana López"}))
        self.assertFalse(fs.is_functional({"id": "m", "nombre": "Técnica", "apellido": "Pérez"}))
        self.assertFalse(fs.is_functional({"id": "d", "nombre": "Técnico", "demo": True}))
        self.assertFalse(fs.is_functional({"id": "r", "nombre_pila": "Ana", "apellido": "López", "rol": True}))


class TestPlan(unittest.TestCase):
    def tech(self, **kw):
        return dict({"id": "tecnica", "nombre": "Técnica", "centro": "hospital", "cluster": "diagnostico",
                     "especialidad": "Electrocardiograma", "agenda": {"franjas": [dict(BAND)]}}, **kw)

    def test_windows_move_to_the_service_without_the_tag(self):
        out = fs.plan([self.tech()], [service()])
        self.assertEqual(len(out), 1)
        doctor, moves, complete = out[0]
        self.assertTrue(complete)
        self.assertEqual(moves["ecg-hospital"]["franjas"][0]["dias"], [1, 3])
        self.assertNotIn("servicio", moves["ecg-hospital"]["franjas"][0])

    def test_days_off_travel_with_the_windows(self):
        tech = self.tech(centros=[{"centro": "hospital", "franjas": [], "excepciones": [{"fecha": "2026-12-25"}]}])
        agenda = fs.plan([tech], [service()])[0][1]["ecg-hospital"]
        self.assertEqual(agenda["excepciones"], [{"fecha": "2026-12-25"}])

    def test_a_service_that_already_has_hours_leaves_the_row_in_place(self):
        svc = service(agenda={"franjas": [dict(BAND, desde="14:00")]})
        _doctor, moves, complete = fs.plan([self.tech()], [svc])[0]
        self.assertEqual(moves, {})
        self.assertFalse(complete)

    def test_a_window_tagged_for_another_service_is_not_taken(self):
        tech = self.tech(agenda={"franjas": [dict(BAND, servicio="otro")]})
        _doctor, moves, complete = fs.plan([tech], [service()])[0]
        self.assertEqual(moves, {})
        self.assertFalse(complete)

    def test_an_untagged_window_is_not_copied_to_every_service_of_the_cluster(self):
        two = [service(cluster="enfermeria"), service(id="espiro-hospital", nombre="Espirometría", cluster="enfermeria")]
        _doctor, moves, complete = fs.plan([self.tech(cluster="enfermeria")], two)[0]
        self.assertEqual(moves, {})
        self.assertFalse(complete)

    def test_a_tagged_window_goes_to_its_service_among_several(self):
        tech = self.tech(agenda={"franjas": [dict(BAND, servicio="ecg-hospital")]})
        two = [service(cluster="enfermeria"), service(id="espiro-hospital", nombre="Espirometría", cluster="enfermeria")]
        tech["cluster"] = "enfermeria"
        _doctor, moves, complete = fs.plan([tech], two)[0]
        self.assertEqual(list(moves), ["ecg-hospital"])
        self.assertTrue(complete)

    def test_people_are_not_touched(self):
        person = self.tech(nombre="Ana López")
        self.assertEqual(fs.plan([person], [service()]), [])


if __name__ == "__main__":
    unittest.main()
