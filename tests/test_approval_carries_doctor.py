"""test_approval_carries_doctor.py — a confirmed turno never has an owner-less
minute: when the desk approves a request without naming a doctor, the doctor
whose agenda holds that minute goes onto the turno (the reception, 2026-12-01:
a confirmed Ginecología turno that showed no doctor anywhere, with patients
told «no hay ginecólogo»). A minute no doctor holds stays without one — the
card and the queue say so, nobody is invented.

Pure tests: no database — the store is mocked at its boundary.

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_approval_carries_doctor.py
"""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")

from app.modules.turnos import booking_decisions, booking_requests_store as store_mod  # noqa: E402
from app.patient_web import catalog, site_base  # noqa: E402

ART = datetime.timezone(datetime.timedelta(hours=-3))
# Martes 15/12/2026 09:20, hora de pared de Buenos Aires.
MARTES_0920 = datetime.datetime(2026, 12, 15, 9, 20, tzinfo=ART)
MARTES_1500 = datetime.datetime(2026, 12, 15, 15, 0, tzinfo=ART)

_CENTROS = {"centros": [{"slug": "hospital", "name": "Hospital", "address": "C1"}]}
_SERVICIOS = {"servicios": [
    {"id": "gine", "nombre": "Ginecología", "centro": "hospital",
     "cluster": "gineco", "modo": "solicitud", "auto_confirmar": True},
    # servicio con agenda propia: el dueño del horario es el servicio
    {"id": "eco", "nombre": "Ecografía", "centro": "hospital",
     "cluster": "diagnostico", "modo": "solicitud",
     "agenda": {"dias": [2], "desde": "09:00", "hasta": "12:00", "cada_min": 20}},
]}
_MEDICOS = {"medicos": [
    {"id": "rojas-julia", "nombre": "Julia Rojas", "especialidad": "Ginecología",
     "cluster": "gineco", "centro": "hospital",
     "centros": [{"centro": "hospital", "excepciones": [], "franjas": [
         {"dias": [2], "desde": "08:00", "hasta": "09:30", "cada_min": 10,
          "servicio": "gine"}]}]},
]}


class ApprovalCarriesDoctorTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="approval-doc-")
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS),
                          ("servicios.json", _SERVICIOS),
                          ("medicos.json", _MEDICOS)):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(self._restore)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir, TURNOS_SKIP_HSI="1")
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        holidays = patch("app.modules.turnos.site_holidays.by_date", return_value={})
        holidays.start()
        self.addCleanup(holidays.stop)

    def _restore(self):
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _row(self, **kw):
        return dict({"id": 71, "servicio_id": "gine", "centro_slug": "hospital",
                     "estado": "pendiente", "dni": "", "nombre": "Ana",
                     "apellido": "López"}, **kw)

    def _persist(self, when, row=None, **kw):
        calls = []

        def fake_approve(sid, turno_dt, hsi_result, **akw):
            calls.append(akw)
            return dict(row or self._row(), estado="aprobada", turno_dt=turno_dt,
                        medico_asignado=akw.get("medico_asignado"),
                        medico_asignado_id=akw.get("medico_asignado_id"))

        with patch.object(store_mod, "get_booking_request", return_value=row or self._row()), \
             patch.object(store_mod, "approve", side_effect=fake_approve):
            booking_decisions._persist_approval(71, when, servicio_id="gine", **kw)
        return calls[0]

    def test_desk_approval_without_doctor_takes_the_owner_of_the_minute(self):
        kw = self._persist(MARTES_0920)
        self.assertEqual(kw["medico_asignado_id"], "rojas-julia")
        self.assertEqual(kw["medico_asignado"], "Julia Rojas")

    def test_minute_nobody_holds_stays_without_doctor(self):
        kw = self._persist(MARTES_1500)
        self.assertFalse(kw["medico_asignado_id"])
        self.assertFalse(kw["medico_asignado"])

    def test_named_doctor_is_never_overridden(self):
        kw = self._persist(MARTES_0920, medico="Julia Rojas", medico_id="rojas-julia")
        self.assertEqual(kw["medico_asignado_id"], "rojas-julia")

    def test_row_that_already_names_a_doctor_keeps_it(self):
        row = self._row(medico_asignado="Otra Persona", medico_asignado_id="otra")
        kw = self._persist(MARTES_0920, row=row)
        self.assertFalse(kw["medico_asignado_id"])  # the store keeps the stored pair

    def test_self_confirming_service_with_doctors_expects_an_owner(self):
        from app.modules.turnos import booking_create
        self.assertTrue(booking_create._owner_expected("gine"))
        # own agenda: the service owns the clock, no doctor is expected
        self.assertFalse(booking_create._owner_expected("eco"))
        self.assertFalse(booking_create._owner_expected("no-existe"))

    def test_web_confirmation_of_an_ownerless_minute_stays_pending(self):
        from app.modules.turnos import booking_create
        from types import SimpleNamespace
        b = SimpleNamespace(sid=71, ai_json=None, servicio_id="gine",
                            allow_auto_confirmation=True, slot_dt=MARTES_1500,
                            limite_medico_id=None)
        with patch.object(booking_decisions, "_persist_approval") as persist:
            self.assertIsNone(booking_create._step_auto_confirmation(b))
            persist.assert_not_called()
            # the minute of Rojas's window confirms, carrying her
            b.slot_dt, b.limite_medico_id = MARTES_0920, "rojas-julia"
            persist.return_value = {"estado": "aprobada"}
            booking_create._step_auto_confirmation(b)
            self.assertEqual(persist.call_args.kwargs["medico_id"], "rojas-julia")


if __name__ == "__main__":
    unittest.main()
