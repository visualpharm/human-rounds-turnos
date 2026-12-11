"""Zoonosis and the hospital are separate worlds (2026-11-26): each side
neither lists nor manages the other's accounts, and Zoonosis staff do not
reach the hospital's screens. Since 2026-11-27 the hospital's staff have no animals
(menu, routes), the veterinarian is on no general list of the hospital's doctors, and
neither side counts the other's no-shows. Pure-logic tests with the center lookups patched."""
import unittest
from types import SimpleNamespace
from unittest import mock

import _env
from app.admin_panel import admin_users
from app.admin_panel.native_json import ApiError
from app.auth import admin_auth
from app.core import permissions

ZOO = {"zoonosis"}
HOSPITAL = {"hospital", "caps-1"}


def _ident(usuario):
    return {"usuario": usuario, "rol": "admisionista"}


def _scope_of(table):
    def fake(identity):
        return table.get(identity.get("usuario"))
    return fake


class ZoonosisIsolation(unittest.TestCase):
    def setUp(self):
        table = {"vet-admin": {"zoonosis"}, "hosp-admin": HOSPITAL | {""}, "owner": None}
        patches = [
            mock.patch.object(admin_auth, "zoonosis_center_ids", lambda: set(ZOO)),
            mock.patch.object(admin_auth, "centros_permitidos", _scope_of(table)),
            mock.patch.object(admin_auth, "owner_usuario", lambda: "owner"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_worlds(self):
        self.assertEqual(admin_users._zoo_world(_ident("vet-admin")), ("zoo", {"zoonosis"}))
        self.assertEqual(admin_users._zoo_world(_ident("hosp-admin")), ("hospital", ZOO))
        self.assertIsNone(admin_users._zoo_world(_ident("owner")))

    def test_accounts_stay_in_their_world(self):
        zoo = admin_users._zoo_world(_ident("vet-admin"))
        hosp = admin_users._zoo_world(_ident("hosp-admin"))
        self.assertTrue(admin_users._in_world(zoo, ["zoonosis"]))
        self.assertFalse(admin_users._in_world(zoo, []))
        self.assertFalse(admin_users._in_world(zoo, ["hospital"]))
        self.assertTrue(admin_users._in_world(hosp, ["hospital"]))
        self.assertTrue(admin_users._in_world(hosp, []))
        self.assertFalse(admin_users._in_world(hosp, ["zoonosis"]))

    def test_roles_offered(self):
        zoo = admin_users._zoo_world(_ident("vet-admin"))
        hosp = admin_users._zoo_world(_ident("hosp-admin"))
        self.assertTrue(admin_users._role_in_world(zoo, "zoonosis_mesa"))
        self.assertTrue(admin_users._role_in_world(zoo, "medico"))
        self.assertFalse(admin_users._role_in_world(zoo, "admin"))
        self.assertFalse(admin_users._role_in_world(hosp, "zoonosis_admin"))
        self.assertTrue(admin_users._role_in_world(hosp, "admisionista"))

    def test_guard_target_other_world_is_404(self):
        with mock.patch.object(admin_users.db_operators, "operator_get",
                               lambda u: {"centros": ["hospital"]}):
            with self.assertRaises(ApiError) as ctx:
                admin_users._guard_target("someone", _ident("vet-admin"))
        self.assertEqual(ctx.exception.status, 404)

    def test_zoonosis_paths(self):
        vet = _ident("vet-admin")
        for path in ("/admin/hsi", "/api/admin/hsi-sync", "/admin/settings", "/admin/pacientes",
                     "/api/admin/reports/funnel", "/admin/system"):
            self.assertTrue(admin_auth.zoo_path_denied(vet, path), path)
        for path in ("/admin/cola", "/admin/solicitudes", "/api/admin/reports/desk-count",
                     "/api/admin/users"):
            self.assertFalse(admin_auth.zoo_path_denied(vet, path), path)
        self.assertFalse(admin_auth.zoo_path_denied(_ident("hosp-admin"), "/admin/hsi"))

    def test_presets_have_no_hospital_permissions(self):
        for slug in ("zoonosis_admin", "zoonosis_mesa"):
            held = set(permissions.BUILTIN_ROLES[slug]["permissions"])
            self.assertFalse(held & {"pacientes", "hsi", "sistema", "configuracion",
                                     "asistente", "apariencia", "legal", "historia_clinica"})

    # --- the hospital's staff have no animals (2026-11-27) -------------------------------------

    def test_animals_are_hidden_from_the_hospitals_world_only(self):
        self.assertTrue(admin_auth.animals_hidden(_ident("hosp-admin")))
        self.assertFalse(admin_auth.animals_hidden(_ident("vet-admin")))
        self.assertFalse(admin_auth.animals_hidden(_ident("owner")))
        with mock.patch.object(admin_auth, "zoonosis_center_ids", lambda: set()):
            # an installation with no animal center: nothing to hide, whoever asks
            self.assertFalse(admin_auth.animals_hidden(_ident("hosp-admin")))

    def _gate(self, usuario, rol, path, method="GET"):
        _env.set_env(self, TURNOS_ADMIN_SECRET="test-only" + "-zoonosis-isolation-key",
                     TURNOS_ADMIN_USER="owner", TURNOS_ADMIN_TOTP_SECRET="")
        full = {"slug": rol, "state": "ok", "permissions": permissions.ALL}
        with mock.patch.object(permissions, "access_for", lambda u, r: full):
            return admin_auth.evaluate_admin_gate(admin_auth._mint_token(usuario, rol), method, path,
                                                  route=path)

    def test_the_animal_routes_answer_403_to_the_hospitals_admin(self):
        """Even holding every permission: the role says `animales`, the world takes it away."""
        for path in ("/api/admin/animal-questions", "/api/admin/animals", "/admin/animales"):
            gate = self._gate("hosp-admin", "admin", path)
            self.assertEqual((gate.ok, gate.status), (False, 403), path)
            ok = self._gate("vet-admin", "admin", path)
            self.assertTrue(ok.ok, (path, ok.status, ok.body))
            self.assertIn("animales", ok.permissions)
        gate = self._gate("hosp-admin", "admin", "/api/admin/animal-questions", method="PUT")
        self.assertEqual(gate.status, 403)
        # the rest of the hospital's panel is untouched
        resto = self._gate("hosp-admin", "admin", "/admin/cola")
        self.assertTrue(resto.ok, (resto.status, resto.body))
        self.assertNotIn("animales", resto.permissions)
        self.assertEqual(set(permissions.ALL) - set(resto.permissions), {"animales"})

    def test_the_menu_of_the_hospitals_admin_has_no_animales(self):
        from app.core import screen_nav
        con = [i.get("id") for i in screen_nav.nav_items("admin", permissions=permissions.ALL)]
        self.assertIn("animales", con)   # the entry exists; it is the gate's permissions that drop it
        held = self._gate("hosp-admin", "admin", "/admin/cola").permissions
        self.assertNotIn("animales", [i.get("id") for i in screen_nav.nav_items("admin", permissions=held)])
        # the landing after login follows the same rule (admin_navigation.resolve_target)
        from app.admin_panel import admin_navigation
        full = {"slug": "admin", "state": "ok", "permissions": permissions.ALL}
        with mock.patch.object(permissions, "access_for", lambda u, r: full):
            destino = admin_navigation.resolve_target({"usuario": "hosp-admin", "rol": "admin"},
                                                      "/admin/animales")
        self.assertNotEqual(destino, "/admin/animales")

    def test_the_zoonosis_menu_lists_no_screen_its_gate_refuses(self):
        """The menu goes through the same path rule as the gate: whatever the role holds
        (`servicios` opens Centros and «Como prepararse», `usuarios` opens Roles), a screen
        that answers 404 to a Zoonosis account is not offered to it."""
        from app.admin_panel import admin_navigation
        from app.core import screen_nav

        def menu(usuario):
            held = self._gate(usuario, "admin", "/admin/cola").permissions
            ident = {"usuario": usuario, "rol": "admin"}
            with mock.patch.object(admin_auth, "active_role", lambda: "admin"), \
                    mock.patch.object(admin_auth, "active_identity", lambda: ident):
                return {i["href"] for i in screen_nav.nav_items("admin", permissions=held)}

        zoo, hosp = menu("vet-admin"), menu("hosp-admin")
        for href in sorted(zoo):
            gate = self._gate("vet-admin", "admin", href)
            self.assertTrue(gate.ok, (href, gate.status))
        self.assertTrue({"/admin/centers", "/admin/preparations", "/admin/roles"} <= hosp, hosp)
        self.assertFalse({"/admin/centers", "/admin/preparations", "/admin/roles", "/admin/hsi",
                          "/admin/settings", "/admin/pacientes"} & zoo, zoo)
        self.assertTrue({"/admin/cola", "/admin/solicitudes", "/admin/animales"} <= zoo, zoo)
        # a stored or supplied screen of the hospital's is not the landing either
        full = {"slug": "admin", "state": "ok", "permissions": permissions.ALL}
        with mock.patch.object(permissions, "access_for", lambda u, r: full):
            destino = admin_navigation.resolve_target({"usuario": "vet-admin", "rol": "admin"},
                                                      "/admin/centers")
            # ...nor is the role's own default when it is one: the first open screen instead
            with mock.patch.object(admin_navigation, "default_path_for_role", lambda r, p=None: "/admin/centers"):
                por_defecto = admin_navigation.resolve_target({"usuario": "vet-admin", "rol": "admin"},
                                                              "/admin/centers")
        self.assertNotEqual(destino, "/admin/centers")
        self.assertTrue(self._gate("vet-admin", "admin", destino).ok, destino)
        self.assertNotEqual(por_defecto, "/admin/centers")
        self.assertTrue(self._gate("vet-admin", "admin", por_defecto).ok, por_defecto)


_CENTERS = [{"slug": "hospital", "nombre": "Hospital"}, {"slug": "caps-1", "nombre": "CAPS 1"},
            {"slug": "zoonosis", "nombre": "Zoonosis", "animales": True}]
_VET = {"id": "vet", "nombre": "Laura Mendez", "especialidad": "Veterinaria", "centro": "zoonosis",
        "centros": [{"centro": "zoonosis"}]}
_CARDIO = {"id": "cardio", "nombre": "Ana Gomez", "especialidad": "Cardiologia", "centro": "hospital",
           "centros": [{"centro": "hospital"}, {"centro": "caps-1"}]}
_BOTH = {"id": "both", "nombre": "Eva Ruiz", "especialidad": "Clinica", "centro": "hospital",
         "centros": [{"centro": "hospital"}, {"centro": "zoonosis"}]}


class TheVeterinarianIsOnNoHospitalList(unittest.TestCase):
    """She works only at the center that sees animals: the Zoonosis pages show her, the general
    lists of the hospital's doctors (/doctors and its specialty filter, the home search, the chat's
    doctor search) do not (2026-11-27)."""

    def setUp(self):
        from app.patient_web import catalog, site_catalog
        self.catalog, self.site_catalog = catalog, site_catalog
        docs = [_CARDIO, _VET, _BOTH]
        for obj, name, value in ((catalog, "centers", lambda: list(_CENTERS)),
                                 (catalog, "doctors", lambda: list(docs)),
                                 (catalog, "public_doctors", lambda: list(docs)),
                                 (site_catalog, "_professionals", lambda: list(docs))):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_who_is_an_animal_doctor(self):
        c = self.catalog
        self.assertEqual(c.animal_center_slugs(), {"zoonosis"})
        self.assertTrue(c.is_animal_doctor(_VET))
        self.assertFalse(c.is_animal_doctor(_CARDIO))
        # somebody who also works at the hospital stays a doctor of the hospital
        self.assertFalse(c.is_animal_doctor(_BOTH))
        # no center at all, or not a doctor: never taken for one
        self.assertFalse(c.is_animal_doctor({"id": "x", "nombre": "Sin centro"}))
        self.assertFalse(c.is_animal_doctor(None))

    def test_the_general_lists_leave_her_out(self):
        ids = lambda rows: [m["id"] for m in rows]   # noqa: E731
        self.assertEqual(ids(self.catalog.hospital_doctors()), ["cardio", "both"])       # chat search
        self.assertEqual(ids(self.site_catalog._hospital_professionals()), ["cardio", "both"])  # /doctors, home
        # the specialty filter of /doctors is built from that same list
        self.assertNotIn("Veterinaria",
                         {m["especialidad"] for m in self.site_catalog._hospital_professionals()})
        # the Zoonosis pages read the full list: she is still there
        self.assertIn("vet", ids(self.site_catalog._professionals()))

    def test_the_readers_of_the_general_lists_go_through_the_filter(self):
        """The call sites: a new general list of doctors must use the hospital's list too."""
        import inspect
        from app.modules.chat import chat_tools
        from app.patient_web import site_listing, site_page_doctors
        self.assertIn("_hospital_professionals()", inspect.getsource(site_listing._doctors_enriched))
        self.assertIn("_hospital_professionals()", inspect.getsource(site_listing._directory_data))
        self.assertIn("_hospital_professionals()", inspect.getsource(site_page_doctors))
        self.assertIn("catalog.hospital_doctors()", inspect.getsource(chat_tools))

    def test_an_installation_with_no_animal_center_lists_everybody(self):
        with mock.patch.object(self.catalog, "centers", lambda: _CENTERS[:2]):
            self.assertEqual(len(self.catalog.hospital_doctors()), 3)
            self.assertEqual(len(self.site_catalog._hospital_professionals()), 3)


class NoShowsStayInTheirWorld(unittest.TestCase):
    """A missed castration never closes the hospital's web booking, and the hospital's no-shows
    never close Zoonosis' (2026-11-27). The SQL side of the split: tests/test_asistencia.py."""

    def setUp(self):
        from app.patient_web import catalog
        p = mock.patch.object(catalog, "centers", lambda: list(_CENTERS))
        p.start()
        self.addCleanup(p.stop)

    def test_the_world_of_a_center(self):
        from app.modules.turnos import booking_requests_store as store
        self.assertEqual(store.attendance_world("zoonosis"), ("zoo", ("zoonosis",)))
        self.assertEqual(store.attendance_world("hospital"), ("hospital", ("zoonosis",)))
        self.assertEqual(store.attendance_world(None), ("hospital", ("zoonosis",)))
        from app.patient_web import catalog
        with mock.patch.object(catalog, "centers", lambda: _CENTERS[:2]):
            self.assertIsNone(store.attendance_world("hospital"))   # one world, as before

    def _asked(self, centro, blocked_in):
        """The no-show step for a service of `centro`, for a person blocked only in `blocked_in`."""
        from app.modules.turnos import booking_create
        seen = []

        def summary(dni, limite, mundo=None):
            seen.append(mundo)
            return {"bloqueado_web": bool(mundo) and mundo[0] == blocked_in, "faltas": 3}
        b = SimpleNamespace(dni="30111222", body={"servicio_id": "svc"}, lang="es", handler=None)
        with mock.patch.object(booking_create.bkr, "_service_full", lambda sid: {"id": sid, "centro": centro}), \
                mock.patch.object(booking_create.store, "attendance_summary_dni", summary):
            try:
                res = booking_create._step_no_show(b)
            except Exception:  # noqa: BLE001 — the refusal's body needs the site; the count was already asked
                res = "blocked"
        return seen, res

    def test_the_web_block_counts_only_the_world_of_the_service_asked_for(self):
        seen, res = self._asked("zoonosis", blocked_in="hospital")
        self.assertEqual(seen, [("zoo", ("zoonosis",))])
        self.assertIsNone(res)     # three no-shows at the hospital: the castration is still bookable
        seen, res = self._asked("hospital", blocked_in="zoo")
        self.assertEqual(seen, [("hospital", ("zoonosis",))])
        self.assertIsNone(res)     # three missed castrations: the hospital is still bookable
        _seen, res = self._asked("zoonosis", blocked_in="zoo")
        self.assertIsNotNone(res)  # each side still blocks its own

    def _fields(self, centro, sent=""):
        from app.modules.turnos import booking_create
        b = SimpleNamespace(body={"servicio_id": "svc", "centro_slug": sent}, u={})
        with mock.patch.object(booking_create.bkr, "_service_full", lambda sid: {"id": sid, "centro": centro}), \
                mock.patch.object(booking_create, "_check_catalog_refs", lambda *a: None):
            self.assertIsNone(booking_create._step_fields(b))
        return b.centro_slug

    def test_a_request_for_an_animal_service_always_carries_its_center(self):
        # Without it the row would be stored with no center and count as the hospital's.
        self.assertEqual(self._fields("zoonosis"), "zoonosis")
        self.assertEqual(self._fields("hospital"), "")          # the hospital's stays as it was sent
        self.assertEqual(self._fields("hospital", sent="caps-ostende"), "caps-ostende")


if __name__ == "__main__":
    unittest.main()
