"""«Los médicos editan su agenda» (core/doctor_schedule_edit.py, 2026-11-29).

On (the default): a doctor changes their OWN schedule through the write the desk
uses - the hours when they are the doctor's, the days off when a service sets
the hours. Never another doctor's. Off: as before the switch existed - hours of
the doctor's own and the profile still save, only those days off are closed."""
from contextlib import ExitStack, nullcontext
import unittest
from unittest.mock import patch

from app.admin_panel import admin_content, doctor_workspace, settings_admin
from app.auth import admin_auth
from app.core import db_catalog
from app.core import db_operators
from app.core import doctor_schedule_edit

POOL = {"id": "study", "nombre": "Study", "centro": "hospital", "cluster": "c", "modo": "solicitud",
        "agenda": {"dias": list(range(7)), "desde": "09:00", "hasta": "12:00", "cada_min": 20}}
# Her hours are the service's: what she owns is her days off.
POOLED = {"id": "pooled", "nombre": "Ana Pool", "especialidad": "Study", "centro": "hospital", "cluster": "c",
          "centros": [{"centro": "hospital", "franjas": [dict(POOL["agenda"])]}]}
# No service sets his hours: they are his own.
OWN = {"id": "own", "nombre": "Luis Own", "especialidad": "Clinic", "centro": "caps", "cluster": "k",
       "centros": [{"centro": "caps", "franjas": [{"dias": [1, 3], "desde": "08:00", "hasta": "12:00", "cada_min": 20}]}]}
DOCTORS = {"pooled": POOLED, "own": OWN}
LEAVE = {"desde_fecha": "2026-12-21", "hasta_fecha": "2026-12-28", "tipo": "cerrado", "motivo": "Vacaciones"}
MOVED = [{"centro": "caps", "franjas": [{"dias": [2], "desde": "14:00", "hasta": "18:00", "cada_min": 20}]}]


def who(doctor_id):
    return {"rol": "medico", "usuario": "user-" + doctor_id}


class SelfEdit(unittest.TestCase):
    def save(self, doctor_id, body, identity=None, on=True, demo=False, extra=()):
        """`admin_content.edit_item` over a two-doctor catalog; returns what was written."""
        doctors = list(DOCTORS.values()) + list(extra)
        with ExitStack() as stack:
            for mocked in (
                    patch.object(doctor_schedule_edit, "enabled", return_value=on),
                    patch.object(admin_auth, "_demo_read_only", return_value=demo),
                    patch.object(admin_content.catalog, "admin_list",
                                 side_effect=lambda tipo: doctors if tipo == "medicos" else [POOL]),
                    patch.object(admin_content.catalog, "services", return_value=[POOL]),
                    patch.object(admin_content.catalog, "centers", return_value=[{"slug": "hospital"}, {"slug": "caps"}]),
                    patch.object(admin_content.catalog, "validate", side_effect=lambda tipo, doc, **kw: (dict(doc), None)),
                    patch.object(admin_content.catalog, "invalidate"),
                    patch.object(admin_content.schedule_policy, "apply_dates"),
                    patch.object(admin_content, "_check_schedule"),
                    patch.object(db_catalog, "catalog_schedule_lock", return_value=nullcontext("transaction")),
                    patch.object(db_catalog, "catalog_get", return_value=None),
                    patch.object(db_operators, "operator_doctor_id",
                                 side_effect=lambda usuario: str(usuario or "")[len("user-"):] or None),
                    patch("app.modules.turnos.doctor_appointments.compatible_services_data",
                          return_value={"items": []})):
                stack.enter_context(mocked)
            write = stack.enter_context(patch.object(db_catalog, "catalog_upsert"))
            result = admin_content.edit_item("medicos", doctor_id, body, identity or who(doctor_id))
            return write.call_args.args[2] if write.call_args else None, result

    def refused(self, *args, **kwargs):
        with self.assertRaises(admin_content.ContentError) as caught:
            self.save(*args, **kwargs)
        return caught.exception.status, caught.exception.payload["error"]

    # -- on: own schedule, yes --------------------------------------------
    def test_a_doctor_with_hours_of_their_own_changes_them(self):
        saved, result = self.save("own", {"centros": MOVED})
        self.assertEqual(saved["centros"][0]["franjas"][0]["desde"], "14:00")
        self.assertNotIn("_agenda_solo_lectura", result["item"])

    def test_a_doctor_under_a_service_schedule_saves_their_days_off(self):
        saved, _ = self.save("pooled", {"_agenda_sin_cambios": True, "_cierres": {"hospital": [LEAVE]}})
        center = saved["centros"][0]
        self.assertEqual(center["franjas"], POOLED["centros"][0]["franjas"], "the service's hours stay")
        self.assertEqual([(e["desde_fecha"], e["hasta_fecha"], e["tipo"]) for e in center["excepciones"]],
                         [("2026-12-21", "2026-12-28", "cerrado")])
        self.assertNotIn("_cierres", saved)

    def test_days_off_only_land_on_the_centers_a_service_manages(self):
        saved, _ = self.save("pooled", {"_agenda_sin_cambios": True,
                                        "_cierres": {"hospital": [LEAVE], "caps": [LEAVE]}})
        self.assertEqual([c["centro"] for c in saved["centros"]], ["hospital"])

    def test_the_hours_a_service_sets_stay_the_administrators(self):
        self.assertEqual(self.refused("pooled", {"centros": MOVED}), (409, "agenda_servicio_aplica"))

    # -- another doctor's: never ------------------------------------------
    def test_another_doctors_schedule_is_not_found(self):
        for body in ({"centros": MOVED}, {"_agenda_sin_cambios": True, "_cierres": {"hospital": [LEAVE]}}):
            with self.subTest(body=sorted(body)):
                self.assertEqual(self.refused("pooled", body, identity=who("own")), (404, "no_encontrado"))
                self.assertEqual(self.refused("own", body, identity=who("pooled")), (404, "no_encontrado"))
        self.assertEqual(self.refused("own", {"centros": MOVED}, identity={"rol": "medico", "usuario": ""}),
                         (404, "no_encontrado"))

    # -- off: as before the switch existed ---------------------------------
    def test_switched_off_a_doctor_with_hours_of_their_own_still_changes_them_and_the_profile(self):
        saved, result = self.save("own", {"centros": MOVED, "telefono": "2254 41-2233"}, on=False)
        self.assertEqual(saved["centros"][0]["franjas"][0]["desde"], "14:00")
        self.assertEqual(saved["telefono"], "2254 41-2233")
        self.assertNotIn("_agenda_solo_lectura", result["item"])
        self.assertNotIn("_edita_cierres", result["item"])

    def test_switched_off_a_doctor_under_a_service_schedule_loads_no_days_off(self):
        self.assertEqual(self.refused("pooled", {"_agenda_sin_cambios": True, "_cierres": {"hospital": [LEAVE]}},
                                      on=False), (403, "agenda_solo_lectura"))
        self.assertEqual(self.refused("pooled", {"centros": MOVED}, on=False), (409, "agenda_servicio_aplica"))
        # the profile of that doctor saves as it always did, and no day off rides along
        saved, result = self.save("pooled", {"telefono": "2254 41-2233", "_agenda_sin_cambios": True}, on=False)
        self.assertEqual((saved["telefono"], saved["centros"]), ("2254 41-2233", POOLED["centros"]))
        self.assertNotIn("_edita_cierres", result["item"])

    def test_the_desk_is_never_held_by_the_switch(self):
        saved, _ = self.save("own", dict(OWN, centros=MOVED), identity={"rol": "admin", "usuario": "boss"}, on=False)
        self.assertEqual(saved["centros"][0]["franjas"][0]["desde"], "14:00")

    # -- what the screens are told ----------------------------------------
    def test_flags_for_the_form_and_mis_agendas(self):
        cases = ((POOLED, True, {"closures": True}),
                 (POOLED, False, {"closures": False}),
                 (OWN, True, {"closures": False}),
                 (OWN, False, {"closures": False}))
        for doctor, on, expected in cases:
            with self.subTest(doctor=doctor["id"], on=on), \
                    patch.object(doctor_schedule_edit, "enabled", return_value=on):
                self.assertEqual(admin_content.self_edit_flags(doctor, [POOL]), expected)

    def test_mis_agendas_rows_of_own_hours_stay_editable_whatever_the_switch(self):
        centers = [{"slug": "caps", "name": "CAPS"}]
        for on in (True, False):
            with self.subTest(on=on), patch.object(doctor_schedule_edit, "enabled", return_value=on):
                rows = doctor_workspace.schedule_rows(OWN, [POOL], centers)
                self.assertTrue(rows and all(row["editable"] and not row["message"] for row in rows))

    def test_mis_agendas_shows_the_doctors_own_days_off_under_a_service_schedule(self):
        on_leave = dict(POOLED, centros=[dict(POOLED["centros"][0], excepciones=[LEAVE])])
        twin = dict(POOL, id="study-2", nombre="Study 2")
        rows = doctor_workspace.schedule_rows(on_leave, [POOL, twin], [{"slug": "hospital", "name": "Hospital"}])
        lines = [line for row in rows for line in row["closures"]]
        self.assertEqual(len(lines), 1, "said once per center, not under every service")
        self.assertIn("Vacaciones", lines[0])

    # -- the demo's read-only doctor: the schedule and nothing else --------
    def test_the_demo_doctors_one_write_carries_the_schedule_only(self):
        body = {"nombre_pila": "Mallory", "apellido": "Changed", "telefono": "1", "especialidad": "Other",
                "_agenda_sin_cambios": True, "_cierres": {"hospital": [LEAVE]}}
        saved, _ = self.save("pooled", body, demo=True)
        self.assertEqual(saved["nombre"], POOLED["nombre"])
        self.assertNotIn("telefono", saved)
        self.assertEqual(saved["especialidad"], "Study")
        self.assertEqual(len(saved["centros"][0]["excepciones"]), 1)
        # an ordinary doctor's own save still carries the profile fields
        saved, _ = self.save("pooled", body)
        self.assertEqual(saved["telefono"], "1")


class Switch(unittest.TestCase):
    def test_default_is_on_and_only_zero_turns_it_off(self):
        from app.core import config
        for stored, expected in ((None, True), ("1", True), ("0", False), ("", True)):
            with self.subTest(stored=stored), \
                    patch.object(config, "get", side_effect=lambda key, default=None, s=stored: default if s is None else s):
                self.assertEqual(doctor_schedule_edit.enabled(), expected)

    def test_settings_show_it_and_refuse_anything_but_a_switch(self):
        with patch.object(doctor_schedule_edit, "enabled", return_value=False):
            self.assertIs(settings_admin._turnos_payload()["medicos_editan_agenda"], False)
        from app.core import config
        with patch.object(config, "guardar") as write, \
                patch.object(settings_admin, "_turnos_payload", return_value={}):
            for value in ("0", "1"):
                _, error = settings_admin._guardar_turnos({doctor_schedule_edit.KEY: value})
                self.assertIsNone(error)
                self.assertEqual(write.call_args.args[0], {doctor_schedule_edit.KEY: value})
            write.reset_mock()
            out, error = settings_admin._guardar_turnos({doctor_schedule_edit.KEY: "yes"})
            self.assertIsNone(out)
            self.assertTrue(error)
            write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
