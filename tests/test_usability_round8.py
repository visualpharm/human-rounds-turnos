"""test_usability_round8.py — agent usability study 2026-11-28, round 8.

A moved request keeps the professional she chose (J103); the mails say the
order's own fasting wins (J104); a study's person is found by the study's
name (J105); the limit refusal names the turno that holds it and moves that
one (J106); an information page links only from the services it is about
(J113). No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.turnos import booking_create, booking_patient  # noqa: E402
from app.notifications import send  # noqa: E402
from app.patient_web import info_pages  # noqa: E402


class MovedRequestKeepsTheChosenDoctor(unittest.TestCase):
    def test_the_new_pick_wins_then_the_old_one(self):
        ok = lambda _s, _c, medico: None if medico in ("ana", "beto") else (400, {})  # noqa: E731
        with patch.object(booking_create, "_check_catalog_refs", side_effect=ok):
            self.assertEqual(booking_patient._kept_doctor("eco", "ana", "beto"), "ana")
            self.assertEqual(booking_patient._kept_doctor("eco", None, "beto"), "beto")
            self.assertEqual(booking_patient._kept_doctor("eco", "otro", "beto"), "beto")
            self.assertIsNone(booking_patient._kept_doctor("eco", "otro", None))

    def test_no_catalog_keeps_nobody(self):
        with patch.object(booking_create, "_check_catalog_refs", side_effect=RuntimeError):
            self.assertIsNone(booking_patient._kept_doctor("eco", "ana", "beto"))


class MailSaysTheOrderFastingWins(unittest.TestCase):
    _PREP = [{"id": "lab", "nombre": "Análisis de sangre", "ayuno": {"required": True, "horas": 8}}]

    def test_only_with_an_order(self):
        line = "Si tu orden indica otro ayuno, seguí tu orden."
        con = "\n".join(send._prep_lines(self._PREP, "es", orden=True))
        sin = "\n".join(send._prep_lines(self._PREP, "es"))
        self.assertIn(line, con)
        self.assertNotIn(line, sin)
        self.assertTrue(send._has_order({"orden_path": "/x.pdf"}))
        self.assertFalse(send._has_order({}))

    def test_two_fasting_studies_say_it_once(self):
        line = "Si tu orden indica otro ayuno, seguí tu orden."
        dos = self._PREP + [{"id": "eco", "nombre": "Ecografía", "ayuno": {"required": True, "horas": 6}}]
        self.assertEqual("\n".join(send._prep_lines(dos, "es", orden=True)).count(line), 1)
        textos = [i for b in send._prep_blocks(dos, "es", orden=True) for i in (b.get("items") or [])]
        self.assertEqual(textos.count(line), 1)


class LimitRefusalNamesTheHeldTurno(unittest.TestCase):
    def test_held_turno_is_named_and_moved(self):
        held = {"id": "s9", "pedido": False, "cuando": "martes 2 de diciembre, 10:00", "medico": "Ana Ruiz"}
        with patch.object(booking_create, "_held_turno", return_value=held):
            out = booking_create._limit_reached_response(1, 1, "pediatria", "Pediatría", dni="1")
        self.assertEqual(out["detalle"],
                         "Ya tenés tu turno de Pediatría: martes 2 de diciembre, 10:00, con Ana Ruiz. Se puede tener uno por vez.")
        self.assertEqual(out["accion"]["url"], "/service/pediatria/book?slots=1&change=s9")

    def test_a_request_says_what_was_asked(self):
        held = {"id": "s4", "pedido": True, "cuando": "jueves 3, 08:00", "medico": ""}
        self.assertEqual(booking_create._held_sentence(held, "Pediatría"),
                         "Ya pediste un turno de Pediatría: jueves 3, 08:00. Se puede tener uno por vez.")

    def test_a_pending_row_is_read_by_its_requested_minute(self):
        from datetime import datetime, timezone
        from app.core import db_booking
        pedida = datetime(2026, 12, 3, 11, 0, tzinfo=timezone.utc)
        rows = [{"id": "s4", "servicio_id": "pediatria", "estado": "pendiente", "turno_dt": None,
                 "requested_at": pedida, "slot_medico_id": None},
                {"id": "s1", "servicio_id": "otra", "estado": "pendiente", "requested_at": pedida}]
        with patch.object(db_booking, "requests_of_patient", return_value=rows):
            held = booking_create._held_turno("1", "pediatria")
        self.assertEqual((held["id"], held["pedido"], held["medico"]), ("s4", True, ""))
        self.assertTrue(held["cuando"])

    def test_a_failing_catalog_keeps_the_generic_refusal(self):
        from app.core import db_booking
        from app.patient_web import catalog
        rows = [{"id": "s4", "servicio_id": "pediatria", "estado": "pendiente",
                 "requested_at": "2026-12-03T11:00:00-03:00", "slot_medico_id": "ana"}]
        with patch.object(db_booking, "requests_of_patient", return_value=rows), \
                patch.object(catalog, "doctor_doc", side_effect=RuntimeError):
            self.assertIsNone(booking_create._held_turno("1", "pediatria"))

    def test_unknown_turno_keeps_the_generic_refusal(self):
        with patch.object(booking_create, "_held_turno", return_value=None):
            out = booking_create._limit_reached_response(1, 1, "pediatria", "Pediatría", dni="1")
        self.assertNotIn("change=", (out.get("accion") or {}).get("url", ""))


class PreferredGridKeepsTheOthers(unittest.TestCase):
    """J108: «Más horarios» opened one doctor's grid and the choice was gone."""

    def test_a_named_grid_still_offers_the_others_when_one_was_preferred(self):
        from app.patient_web import patient_site_router, site_availability, site_page_service
        people = [{"id": "ana", "nombre": "Ana Pérez"}, {"id": "beto", "nombre": "Beto Gómez"}]
        grid = {"medicos": [{"medico": "Ana Pérez", "medico_id": "ana", "dias": []}]}
        own = lambda _sv, ref, exclude_token=None: {"medicos": [{"medico_id": ref, "turnos": [{"dia": "2026-12-01"}]}]}  # noqa: E731
        with patch.object(site_page_service, "service_doctors", return_value=(people, people)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=own):
            con = patient_site_router._with_professionals({"id": "eco"}, grid, preferred="ana")
            sin = patient_site_router._with_professionals({"id": "eco"}, grid)
        self.assertEqual([p["id"] for p in con.get("profesionales") or []], ["ana", "beto"])
        self.assertNotIn("profesionales", sin)


class StudyRowIsFoundByTheStudy(unittest.TestCase):
    """J105: a doctor booking a study with no tagged service is found by the study's name."""

    def test_only_a_study_lends_its_name(self):
        from app.patient_web import site_doctors, site_listing
        m = {"id": "greco", "nombre": "Greco", "especialidad": "Ecografía", "palabras": ["abdomen"]}
        with patch.object(site_doctors, "_doctor_tagged_services", return_value=[]):
            estudio = site_listing._doctor_listing_row(m, {"nombre": "Ecografía", "cluster": "diagnostico"})
            consulta = site_listing._doctor_listing_row(m, {"nombre": "Medicina general", "cluster": "clinica"})
        self.assertEqual(estudio["palabras"], ["abdomen", "Ecografía"])
        self.assertEqual(consulta["palabras"], ["abdomen"])


class InfoPageOnlyWhereItIsAbout(unittest.TestCase):
    _ARTS = [{"tags": ["vacunacion", "vacunas", "calendario", "vacunatorio"]}]

    def _link(self, service):
        with patch.object(info_pages, "slugs", return_value=["vacunacion"]), \
                patch.object(info_pages, "_articles", return_value=self._ARTS), \
                patch.object(info_pages, "_meta", return_value={"related_clusters": ["vacunas-prevencion"],
                                                                "h1": "Vacunación"}):
            return info_pages.related_page_for_service(service)

    def test_hiv_test_gets_no_vaccination_page(self):
        self.assertIsNone(self._link({"cluster": "vacunas-prevencion", "nombre": "Test rápido de VIH y sífilis"}))

    def test_vaccination_keeps_it(self):
        self.assertEqual(self._link({"cluster": "vacunas-prevencion", "nombre": "Vacunatorio"}),
                         ("vacunacion", "Vacunación"))
        self.assertEqual(self._link({"cluster": "vacunas-prevencion", "nombre": "Enfermería",
                                     "palabras": ["vacunas antigripal"]}), ("vacunacion", "Vacunación"))

    def test_a_word_meets_its_plural_and_a_tag_of_two_words_needs_both(self):
        self.assertEqual(self._link({"cluster": "vacunas-prevencion", "nombre": "Enfermería",
                                     "palabras": ["vacuna"]}), ("vacunacion", "Vacunación"))
        self.assertTrue(info_pages._word_meets("vacunas", {"vacuna"}))
        self.assertFalse(info_pages._word_meets("test", {"testeo"}))
        arts = [{"tags": ["salud sexual"]}]
        with patch.object(info_pages, "slugs", return_value=["x"]), \
                patch.object(info_pages, "_articles", return_value=arts), \
                patch.object(info_pages, "_meta", return_value={"related_clusters": ["c"], "h1": "X"}):
            self.assertIsNone(info_pages.related_page_for_service({"cluster": "c", "nombre": "Salud mental"}))
            self.assertEqual(info_pages.related_page_for_service(
                {"cluster": "c", "nombre": "Consejería en salud sexual"}), ("x", "X"))

    def test_page_without_tags_links_by_cluster(self):
        with patch.object(info_pages, "slugs", return_value=["x"]), \
                patch.object(info_pages, "_articles", return_value=[{}]), \
                patch.object(info_pages, "_meta", return_value={"related_clusters": ["c"], "h1": "X"}):
            self.assertEqual(info_pages.related_page_for_service({"cluster": "c", "nombre": "Lo que sea"}), ("x", "X"))


if __name__ == "__main__":
    unittest.main()
