"""The day queue marks a turno of a walk-in service as `demanda`: the desk's
HSI extension offers «Solo demanda espontánea» from it (docs/decisions/2026-11.md,
HSI Humanizador 0.8.0). A normal service, or none, is never marked."""
import unittest
from datetime import datetime, timezone
from unittest import mock

import _env  # noqa: F401  (puts app on sys.path like its neighbours)
from app.modules.turnos import doctor_appointments


ROW = {
    "id": 7, "estado": "aprobada",
    "turno_dt": datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc),
    "nombre": "Ana", "apellido": "Prueba", "dni": "30111222",
    "servicio_id": "guardia",
}


class TestDemandaFlag(unittest.TestCase):
    def _public(self, svc):
        with mock.patch.object(doctor_appointments, "_service_of", return_value=svc):
            return doctor_appointments._appointment_public(dict(ROW))

    def test_walkin_services_are_demanda(self):
        self.assertTrue(self._public({"nombre": "Guardia", "modo": "walkin"})["demanda"])
        self.assertTrue(self._public({"nombre": "Guardia", "modo": "walkin_con_orden"})["demanda"])

    def test_booked_services_and_unknown_services_are_not(self):
        self.assertFalse(self._public({"nombre": "Clinica", "modo": "solicitud"})["demanda"])
        self.assertFalse(self._public({"nombre": "Clinica"})["demanda"])
        self.assertFalse(self._public(None)["demanda"])


class TestSexoProbable(unittest.TestCase):
    """The name-based sex travels as its own marked field, only where none is stored."""

    def _public(self, **extra):
        row = dict(ROW, **extra)
        with mock.patch.object(doctor_appointments, "_service_of", return_value=None):
            return doctor_appointments._appointment_public(row)

    def test_guess_is_sent_when_nothing_is_stored(self):
        out = self._public(nombre="Ana")
        self.assertIsNone(out["sexo"])
        self.assertEqual(out["sexo_probable"], "F")

    def test_stored_sex_wins_and_no_guess_is_sent(self):
        out = self._public(nombre="Ana", sexo="M")
        self.assertEqual(out["sexo"], "M")
        self.assertIsNone(out["sexo_probable"])

    def test_desk_booking_without_sex_reaches_hsi_as_a_guess(self):
        # A desk booking whose ficha has no sex stores none (admin_appointments._booking_person)
        # and so the queue marks the guess: the extension retries with the other sex on a miss.
        from app.admin_panel import admin_appointments
        persona = admin_appointments._booking_person({"nombre": "Ana", "apellido": "Paz"}, "30111222", "")
        self.assertIsNone(persona["sexo"])
        out = self._public(nombre="Ana", sexo=persona["sexo"])
        self.assertIsNone(out["sexo"])
        self.assertEqual(out["sexo_probable"], "F")

    def test_unknown_name_gives_no_guess(self):
        self.assertIsNone(self._public(nombre="Zzqx")["sexo_probable"])


if __name__ == "__main__":
    unittest.main()
