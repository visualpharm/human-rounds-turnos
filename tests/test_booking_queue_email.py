"""El email de la cuenta viaja con la solicitud que lee la tarjeta del turno (GET /api/admin/requests/<id> y la
cola): `booking_queue._add_emails`. Vacío o sin cuenta: la fila no lleva `email`."""
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import _env  # noqa: E402
_env.process_set(TURNOS_ENV_FILE="/dev/null")
_env.process_defaults(DATABASE_URL="")

from app.modules.turnos import booking_queue  # noqa: E402


class TestAddEmails(unittest.TestCase):
    def test_pone_el_email_de_la_cuenta_y_omite_el_vacio(self):
        filas = [{"dni": "111", "contacto": "11 5555"}, {"dni": "222"}, {"dni": "333"}]
        cuentas = {"111": {"email": " ana@ejemplo.com "}, "222": {"email": ""}}
        with mock.patch("app.core.db_clinical.users_by_dnis", return_value=cuentas):
            booking_queue._add_emails(filas)
        self.assertEqual(filas[0]["email"], "ana@ejemplo.com")
        self.assertNotIn("email", filas[1])
        self.assertNotIn("email", filas[2])

    def test_un_fallo_de_lectura_no_tira_la_cola(self):
        filas = [{"dni": "111"}]
        with mock.patch("app.core.db_clinical.users_by_dnis", side_effect=RuntimeError("x")):
            booking_queue._add_emails(filas)
        self.assertNotIn("email", filas[0])


if __name__ == "__main__":
    unittest.main()
