"""A service whose «¿Cuándo?» text contradicts its posted schedule gets a
WARNING from the pack check, never a validation failure (round 22, owner
approved). Fixtures mirror the three Pinamar workshops found by the agent
patients; the pack itself is not touched."""
import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from app.patient_web import catalog

CAIDAS = {
    "id": "prevencion-de-caidas",
    "horario": "Miércoles de 12Hs.",
    "cartel": "¿Cómo participar? Acercate al CAPS.\n¿Cuándo? Miércoles de 13:00 a 14:00",
    "descripcion": "¿Cómo participar? Acercate al CAPS. ¿Cuándo? Miércoles de 13:00 a 14:00",
}
COGNITIVA = {
    "id": "estimulacion-cognitiva",
    "horario": "Miércoles de 11 a 12hs",
    "cartel": "¿Cómo participar? Acercate.\n¿Cuándo? Miércoles de 14:00 a 15:00",
}
ESCRITURA = {
    "id": "taller-escritura",
    "horario": "Viernes de 11 a 13 h",
    "cartel": "Ingreso abierto.\n¿Cuándo? Miércoles de 08:00 a 10:00",
}
CONSISTENTE = {
    "id": "yoga",
    "horario": "Lunes y miércoles de 9 a 11 h",
    "cartel": "¿Cuándo? Lunes y miércoles de 09:30 a 10:30",
}


class ServiceScheduleWarnings(unittest.TestCase):
    def test_a_start_hour_outside_the_said_hours_warns(self):
        found = catalog.service_warnings(CAIDAS)
        self.assertEqual(len(found), 1, found)  # cartel and descripcion say it once
        self.assertIn("hours don't overlap", found[0])

    def test_hours_that_do_not_overlap_warn(self):
        found = catalog.service_warnings(COGNITIVA)
        self.assertEqual(len(found), 1, found)
        self.assertIn("hours don't overlap", found[0])

    def test_another_weekday_warns(self):
        found = catalog.service_warnings(ESCRITURA)
        self.assertEqual(len(found), 1, found)
        self.assertIn("weekday differs", found[0])

    def test_a_consistent_service_says_nothing(self):
        self.assertEqual(catalog.service_warnings(CONSISTENTE), [])
        self.assertEqual(catalog.service_warnings(dict(CAIDAS, cartel="¿Cuándo? Miércoles de 12:00 a 13:00",
                                                       descripcion="")), [])

    def test_unreadable_text_says_nothing(self):
        self.assertEqual(catalog.service_warnings({"horario": "A coordinar", "cartel": "¿Cuándo? Miércoles 8 h"}), [])
        self.assertEqual(catalog.service_warnings({"horario": "Lunes de 8 a 9", "cartel": "¿Cuándo? Consultar"}), [])
        self.assertEqual(catalog.service_warnings({"horario": "Lunes de 8 a 9"}), [])

    def test_it_is_a_warning_not_a_validation_error(self):
        doc = {"nombre": "Prevención de caídas", "centro": "caps-ostende", "modo": "walkin", **CAIDAS}
        with mock.patch.object(catalog, "known_ids", return_value={"caps-ostende"}):
            _, err = catalog.validate("servicios", dict(doc), is_new=False)
        self.assertNotIn("Cuándo", err or "")

    def test_the_pack_check_lists_them_and_exits_zero(self):
        from app import manage
        with mock.patch.object(catalog, "services", return_value=[CAIDAS, COGNITIVA, ESCRITURA, CONSISTENTE]):
            self.assertEqual(sorted(catalog.pack_warnings()),
                             ["estimulacion-cognitiva", "prevencion-de-caidas", "taller-escritura"])
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = manage.cmd_pack_warnings(None)
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().count("WARNING "), 3)


if __name__ == "__main__":
    unittest.main()
