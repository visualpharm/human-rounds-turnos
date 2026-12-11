"""test_turno_en_admision.py — a walk-in service whose appointment is handed
out in person by an admission desk, for another day (`turno_en_admision` in
the service's pack record: `true` = the service's own center, a string = the
id of the center whose desk gives it).

It is a wording of the walk-in access, never a booking mode: the list and the
service page say «Pedí el turno en persona en <centro>» instead of «come in today»,
and nothing on the site offers an appointment for it.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")

from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from app.patient_web import (  # noqa: E402
    site_availability, site_base, site_catalog, site_doctors, site_page_doctors,
    site_page_service,
)

_CENTROS = {"centros": [
    {"slug": "centro-a", "name": "Centro A", "address": "Calle 1"},
    {"slug": "centro-b", "name": "Centro B", "address": "Calle 2"},
]}
_AGENDA = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "00:00", "hasta": "23:59", "cada_min": 60}
_SERVICIOS = {"servicios": [
    {"id": "psico", "nombre": "Psicología", "centro": "centro-a", "cluster": "salud-mental",
     "modo": "walkin", "horario": "Lunes a viernes de 8 a 12 h", "turno_en_admision": True},
    {"id": "fono", "nombre": "Fonoaudiología", "centro": "centro-a", "cluster": "fono",
     "modo": "walkin_con_orden", "horario": "Lunes a viernes de 8 a 12 h",
     "turno_en_admision": "centro-b"},
    {"id": "guardia", "nombre": "Guardia", "centro": "centro-a", "cluster": "guardia",
     "modo": "walkin", "horario": "Todos los días"},
    {"id": "enfermeria", "nombre": "Enfermería", "centro": "centro-a", "cluster": "enfermeria",
     "modo": "walkin", "horario": "Lunes a viernes de 8 a 12 h",
     "apertura_mismo_dia": True, "agenda": dict(_AGENDA), "turno_en_admision": True},
    {"id": "cardio", "nombre": "Cardiología", "centro": "centro-a", "cluster": "cardiologia",
     "modo": "solicitud", "agenda": dict(_AGENDA), "turno_en_admision": True},
    {"id": "tipeo", "nombre": "Nutrición", "centro": "centro-a", "cluster": "nutricion",
     "modo": "walkin", "horario": "Lunes de 8 a 12 h", "turno_en_admision": "centro-z"},
    {"id": "eco-desk", "nombre": "Ecografía", "centro": "centro-b", "cluster": "eco",
     "modo": "walkin_con_orden", "horario": "Martes de 8 a 12 h", "turno_en_admision": True},
    {"id": "eco-llegada", "nombre": "Ecografía", "centro": "centro-a", "cluster": "eco",
     "modo": "walkin_con_orden", "horario": "Jueves de 8 a 12 h"},
]}
_MEDICOS = {"medicos": [
    {"id": "med-psi", "nombre": "Ana Ruiz", "especialidad": "Psicología", "centro": "centro-a",
     "cluster": "salud-mental"},
]}


class TurnoEnAdmisionTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="turno-en-admision-")
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", _MEDICOS)):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        # Registered before set_env: cleanups run last-in first-out, so the caches are dropped after the environment is back.
        self.addCleanup(catalog._JSON_CACHE.clear)
        self.addCleanup(catalog.invalidate)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def tearDown(self):
        site_base._CACHE.clear()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _s(self, sid):
        return site_catalog._service_by_id(sid)

    # ---- the one reader --------------------------------------------------

    def test_true_is_the_service_own_center(self):
        self.assertEqual(site_catalog.admission_center(self._s("psico"))["slug"], "centro-a")
        self.assertEqual(site_catalog.admission_label(self._s("psico")),
                         "Pedí el turno en persona en Centro A")

    def test_a_center_id_names_another_desk(self):
        self.assertEqual(site_catalog.admission_center(self._s("fono"))["slug"], "centro-b")
        self.assertEqual(site_catalog.admission_label(self._s("fono")),
                         "Pedí el turno en persona en Centro B")

    def test_a_plain_walkin_has_no_admission_desk(self):
        self.assertIsNone(site_catalog.admission_center(self._s("guardia")))
        self.assertEqual(site_catalog.admission_label(self._s("guardia")), "")

    def test_the_field_means_nothing_outside_walkin(self):
        self.assertIsNone(site_catalog.admission_center(self._s("cardio")))

    def test_same_day_opening_wins(self):
        # A service that opens its list today books here; it cannot also say
        # that the desk gives the appointment.
        self.assertIsNone(site_catalog.admission_center(self._s("enfermeria")))
        self.assertTrue(site_availability._offers_appointments(self._s("enfermeria")))

    # ---- it never offers an appointment -----------------------------------

    def test_it_offers_no_appointment(self):
        for sid in ("psico", "fono"):
            s = self._s(sid)
            self.assertFalse(site_availability._offers_appointments(s), sid)
            self.assertEqual(site_availability._appointments_for_service(s), {}, sid)
            self.assertIsNone(site_availability._next_appointment_best(s), sid)

    # ---- the list cell ------------------------------------------------------

    def test_the_list_cell_names_the_desk_and_carries_no_open_now(self):
        px = site_availability._service_next(self._s("fono"))
        self.assertEqual(px["v"], "Pedí el turno en persona en Centro B")
        self.assertEqual(px["kind"], "walkin")
        self.assertTrue(px["admision"])
        # `horario` is what makes the list draw «open now, walk in»: the
        # cell must not carry it, the hours travel apart.
        self.assertFalse(px.get("horario"))
        self.assertEqual(px["horario_ref"], "Lunes a viernes de 8 a 12 h")

    def test_the_desk_is_a_link_to_its_center(self):
        # Fonoaudiología is seen at one CAPS and handed out at another: the
        # patient needs the desk's page (its address), 2026-11-16.
        s = self._s("fono")
        self.assertEqual(site_catalog.admission_desk(s),
                         ("Pedí el turno en persona en Centro B", "Centro B", "/center/centro-b"))
        self.assertEqual(site_catalog.admission_html(s),
                         'Pedí el turno en persona en <a class="stz-link" href="/center/centro-b">Centro B</a>')
        self.assertEqual(site_catalog.admission_desk(self._s("guardia")), ("", "", ""))
        self.assertEqual(site_catalog.admission_html(self._s("guardia")), "")
        # the twin of listing.mjs admisionText: no link, or a name the
        # sentence does not carry, leaves the escaped sentence
        self.assertEqual(site_catalog.admission_link("A <b> Centro B", "Centro B", ""), "A &lt;b&gt; Centro B")
        self.assertEqual(site_catalog.admission_link("Desk of X", "Centro B", "/center/centro-b"), "Desk of X")
        px = site_availability._service_next(s)
        self.assertEqual(px["admision_centro"], "Centro B")
        self.assertEqual(px["admision_href"], "/center/centro-b")

    def test_a_plain_walkin_cell_is_unchanged(self):
        px = site_availability._service_next(self._s("guardia"))
        self.assertEqual(px["kind"], "walkin")
        self.assertNotIn("admision", px)
        self.assertEqual(px.get("horario"), "Todos los días")

    def test_it_is_not_listed_among_the_walk_in_consultorios(self):
        ids = {s["id"] for s in site_catalog._walkin_services()}
        self.assertIn("guardia", ids)
        self.assertNotIn("psico", ids)

    def test_a_center_id_that_names_no_center_is_ignored(self):
        # never read as the service's own desk: a wrong address is worse
        self.assertIsNone(site_catalog.admission_center(self._s("tipeo")))
        self.assertNotIn("admision", site_availability._service_next(self._s("tipeo")))

    # ---- a study at several centers -----------------------------------------

    def test_a_group_of_desks_names_a_desk(self):
        px = site_availability._group_next([self._s("fono"), self._s("eco-desk")])
        self.assertTrue(px["admision"])
        self.assertEqual(px["v"], "Pedí el turno en persona en Centro B")

    def test_a_mixed_group_talks_like_its_walk_in_member(self):
        px = site_availability._group_next([self._s("psico"), self._s("eco-llegada")])
        self.assertNotIn("admision", px)
        self.assertEqual(px["kind"], "walkin")
        # the hours and the mode come from the member a patient can walk into
        self.assertEqual(px.get("horario"), "Jueves de 8 a 12 h")
        self.assertEqual(px, site_availability._service_next(self._s("eco-llegada")))

    # ---- the doctor ---------------------------------------------------------

    def test_the_doctor_row_and_band_name_the_desk(self):
        m = site_doctors._doctor_by_id("med-psi")
        px = site_availability._doctor_next(m)
        self.assertTrue(px["admision"])
        self.assertEqual(px["v"], "Pedí el turno en persona en Centro A")
        band, script = site_page_doctors._doctor_walkin_band(px, "")
        self.assertIn('Pedí el turno en persona en <a class="stz-link" href="/center/centro-a">Centro A</a>', band)
        # no live «open now» for hours that are not walk-in hours
        self.assertNotIn("mp-band--horario", band)
        self.assertIn("data-semana", band)  # the week the doctor then sees people
        self.assertNotIn(site_page_doctors._BAND_SCHEDULE_JS, script)

    def test_the_doctor_page_says_it_and_offers_nothing(self):
        html = site_page_doctors._page_doctor("med-psi").decode()
        self.assertIn("Pedí el turno en persona en Centro A", html)
        self.assertNotIn("/service/psico/book", html)

    # ---- the service page ---------------------------------------------------

    def test_the_service_page_says_where_the_appointment_is_given(self):
        html = site_page_service._page_service("psico").decode()
        self.assertIn('El turno se pide en persona en la admisión de <a class="stz-link" href="/center/centro-a">Centro A</a>.', html)
        self.assertNotIn("No necesitás turno", html)

    def test_the_service_page_links_the_other_desk(self):
        html = site_page_service._page_service("fono").decode()
        self.assertIn('<a class="stz-link" href="/center/centro-b">Centro B</a>', html)

    def test_a_plain_walkin_page_still_says_no_appointment_needed(self):
        html = site_page_service._page_service("guardia").decode()
        self.assertIn("No necesitás turno", html)
        self.assertNotIn("en persona en", html)

    # ---- the assistant ------------------------------------------------------

    def test_the_assistant_says_the_desk_gives_it(self):
        texto = chat_tools._como_se_atiende(self._s("fono"))
        self.assertIn("admisión de Centro B", texto)
        self.assertIn("orden médica", texto)
        self.assertIn("no se saca por acá", texto)
        self.assertNotIn("orden médica", chat_tools._como_se_atiende(self._s("psico")))
        self.assertEqual(chat_tools._como_se_atiende(self._s("guardia")),
                         chat_tools._MODO_HUMANO["walkin"])

    def test_the_assistant_gets_no_walk_in_hours_for_it(self):
        info = chat_tools._tool_slots(None, {"service_id": "psico"}, None)
        self.assertNotIn("horario", info)
        self.assertIn("admisión de Centro A", info["nota"])
        self.assertNotIn("orden de llegada", info["nota"])
        plano = chat_tools._tool_slots(None, {"service_id": "guardia"}, None)
        self.assertEqual(plano["horario"], "Todos los días")
        self.assertIn("orden de llegada", plano["nota"])

    def test_a_booking_attempt_is_sent_to_the_desk(self):
        r = chat_tools._tool_request(None, {"service_id": "psico"}, None)
        self.assertIn("admisión de Centro A", r["error"])
        self.assertNotIn("horario", r)
        self.assertNotIn("orden de llegada", r["error"])

    def test_the_fallback_hours_leave_it_out(self):
        self.assertEqual(chat_tools.published_hours(["psicología"], lang="es"), [])
        self.assertTrue(chat_tools.published_hours(["guardia"], lang="es"))

    def test_the_sitemap_follows_the_walk_in_page(self):
        self.assertTrue(site_catalog._walkin_services())
        self.assertNotIn("psico", {s["id"] for s in site_catalog._walkin_services()})

    # ---- the validator ------------------------------------------------------

    def _doc(self, **extra):
        doc = {"id": "nuevo", "nombre": "Nuevo", "centro": "centro-a", "cluster": "otras",
               "modo": "walkin", "horario": "Lunes de 8 a 12 h"}
        doc.update(extra)
        return doc

    def test_the_validator_keeps_true_and_a_known_center(self):
        doc, err = catalog._validate_service(self._doc(turno_en_admision=True), True)
        self.assertIsNone(err)
        self.assertIs(doc["turno_en_admision"], True)
        doc, err = catalog._validate_service(self._doc(turno_en_admision=" centro-b "), True)
        self.assertIsNone(err)
        self.assertEqual(doc["turno_en_admision"], "centro-b")

    def test_the_validator_refuses_an_unknown_center_and_other_values(self):
        _, err = catalog._validate_service(self._doc(turno_en_admision="no-existe"), True)
        self.assertIn("no existe", err)
        _, err = catalog._validate_service(self._doc(turno_en_admision=3), True)
        self.assertIn("turno_en_admision", err)

    def test_the_validator_drops_it_when_the_service_books(self):
        doc, err = catalog._validate_service(
            self._doc(modo="solicitud", turno_en_admision=True), True)
        self.assertIsNone(err)
        self.assertNotIn("turno_en_admision", doc)
        doc, err = catalog._validate_service(self._doc(turno_en_admision=False), True)
        self.assertIsNone(err)
        self.assertNotIn("turno_en_admision", doc)


if __name__ == "__main__":
    unittest.main()
