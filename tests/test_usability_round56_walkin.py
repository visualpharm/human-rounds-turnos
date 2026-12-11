"""Usability round 56, J1: a walk-in with no posted hours says when to go.

A walk-in service with no `horario` of its own (and no doctor window tagged on
it) said only «Vení en el día» in search, «Sin turno, por llegada» on the
walk-in page and nothing at all on its own page: a mother did not know when to
go. Every surface now falls back to the centre's opening hours
(`site_centers.opening_hours`) and, with none there either, to one line naming
the centre's WhatsApp or phone (`site_centers.ask_hours`, `walkin_ask`).

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round56_walkin.py
"""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _env  # noqa: E402

from app.patient_web import catalog  # noqa: E402
from app.patient_web import (site_availability, site_base, site_centers, site_listing_render,  # noqa: E402
                             site_page_centers, site_page_service)

_NOW = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=site_base._ART)

_CENTROS = {"centros": [
    {"slug": "caps-norte", "name": "CAPS Norte", "address": "Calle 1",
     "horario": "Lunes a viernes de 8 a 12"},
    {"slug": "caps-sur", "name": "CAPS Sur", "address": "Calle 2", "whatsapp": "2254 60-2222"},
    {"slug": "caps-este", "name": "CAPS Este", "address": "Calle 3", "phone": "2254 49-1111"},
    {"slug": "caps-oeste", "name": "CAPS Oeste", "address": "Calle 4"},
]}
_SERVICIOS = {"servicios": [
    {"id": "clinica-norte", "nombre": "Clínica en el día", "centro": "caps-norte",
     "categoria": "clinica", "modo": "walkin"},
    {"id": "clinica-sur", "nombre": "Puericultura", "centro": "caps-sur",
     "categoria": "clinica", "modo": "walkin"},
    {"id": "clinica-este", "nombre": "Enfermería", "centro": "caps-este",
     "categoria": "clinica", "modo": "walkin"},
    {"id": "clinica-oeste", "nombre": "Vacunación", "centro": "caps-oeste",
     "categoria": "clinica", "modo": "walkin"},
    {"id": "clinica-propia", "nombre": "Curaciones", "centro": "caps-sur",
     "categoria": "clinica", "modo": "walkin", "horario": "Martes de 9 a 11"},
]}


class _Pack(unittest.TestCase):
    """A throwaway pack (`CENTROS`, `SERVICIOS`) with the clock and overlay pinned."""
    CENTROS, SERVICIOS = _CENTROS, _SERVICIOS

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="r56-walkin-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", self.CENTROS), ("servicios.json", self.SERVICIOS),
                          ("medicos.json", {"medicos": []})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(self._clear_caches)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir, TURNOS_FAKE_AI="1")
        self._clear_caches()
        for target, attr, value in ((site_base, "_now_art", lambda: _NOW),
                                    (site_base, "_with_overlay", lambda tipo, base: base)):
            p = mock.patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def _clear_caches():
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    @classmethod
    def _svc(cls, sid):
        return next(s for s in cls.SERVICIOS["servicios"] if s["id"] == sid)

    @staticmethod
    def _text(html):
        return html.decode("utf-8") if isinstance(html, bytes) else html


class WalkinWithoutHours(_Pack):
    # -- the search row and the centre's list (one cell, two engines) -------------

    def test_the_cell_reads_the_centres_hours_when_the_service_posts_none(self):
        px = site_availability._walkin_cell(self._svc("clinica-norte"))
        self.assertEqual(px.get("horario"), "Lunes a viernes de 8 a 12")
        self.assertNotIn("pregunta", px)

    def test_with_no_hours_anywhere_the_cell_names_the_centres_whatsapp(self):
        px = site_availability._walkin_cell(self._svc("clinica-sur"))
        self.assertFalse(px.get("horario"))
        self.assertIn("WhatsApp", px.get("pregunta") or "")
        self.assertIn("2254", px["pregunta"])
        self.assertTrue(px["pregunta_href"].startswith("https://wa.me/"), px["pregunta_href"])

    def test_a_centre_with_only_a_phone_is_asked_by_phone(self):
        px = site_availability._walkin_cell(self._svc("clinica-este"))
        self.assertNotIn("WhatsApp", px.get("pregunta") or "")
        self.assertIn("2254", px.get("pregunta") or "")
        self.assertTrue(px["pregunta_href"].startswith("tel:"), px["pregunta_href"])

    def test_a_centre_with_no_number_keeps_the_plain_cell(self):
        px = site_availability._walkin_cell(self._svc("clinica-oeste"))
        self.assertNotIn("pregunta", px)

    def test_a_service_with_its_own_hours_is_untouched(self):
        px = site_availability._walkin_cell(self._svc("clinica-propia"))
        self.assertEqual(px.get("horario"), "Martes de 9 a 11")
        self.assertNotIn("pregunta", px)

    def test_the_server_table_engine_prints_the_ask_line_as_a_link(self):
        px = site_availability._walkin_cell(self._svc("clinica-sur"))
        html = site_listing_render.when_or_ask(px)
        self.assertIn('class="lst-when', html)
        self.assertIn('class="lst-time-note"><a href="https://wa.me/', html)
        self.assertIn("Preguntá el horario por WhatsApp", html)

    def test_the_catalog_api_documents_the_ask_line(self):
        # the home search builds its rows from the catalog API's `proximo`:
        # the documented cell names the two new fields
        from app.patient_web import api_models
        self.assertIn("pregunta", api_models.NextAvailability.model_fields)
        self.assertIn("pregunta_href", api_models.NextAvailability.model_fields)

    # -- the service's own page ----------------------------------------------------

    def test_the_service_page_prints_the_centres_week(self):
        html = self._text(site_page_service._page_service_body("clinica-norte", None))
        self.assertIn('class="svc-hours"', html)
        self.assertNotIn("svc-hours-ask", html)

    def test_the_service_page_with_no_hours_anywhere_says_whom_to_ask(self):
        html = self._text(site_page_service._page_service_body("clinica-sur", None))
        self.assertNotIn('class="svc-hours"', html)
        self.assertIn("svc-hours-ask", html)
        self.assertIn("Preguntá el horario por WhatsApp", html)
        self.assertIn('href="https://wa.me/', html)

    # -- the walk-in page (/d/<cluster>) -----------------------------------------------

    def _walkin_page(self):
        return self._text(site_page_centers._page_walkin(
            {"id": "de", "nombre": "Demanda espontánea", "kind": "walkin"}))

    def test_the_walkin_page_says_the_centres_hours_and_whom_to_ask(self):
        html = self._walkin_page()
        self.assertIn("Preguntá el horario por WhatsApp", html)
        self.assertIn("Preguntá el horario al", html)
        norte = html[html.find("CAPS Norte"):]
        norte = norte[:norte.find("</section>")]
        self.assertNotIn("Sin turno, por llegada", norte)
        # the centre with no number at all keeps the old line
        oeste = html[html.find("CAPS Oeste"):]
        self.assertIn("Sin turno, por llegada", oeste[:oeste.find("</section>")])


# -- review of round 56 -------------------------------------------------------------

_CENTROS_R = {"centros": _CENTROS["centros"] + [
    {"slug": "hospital-x", "name": "Hospital X", "address": "Calle 5",
     "description": "Guardia las 24 horas. Lunes a viernes de 8 a 14."},
    {"slug": "hospital-y", "name": "Hospital Y", "address": "Calle 6",
     "description": "Guardia de lunes a domingo de 8 a 20.", "whatsapp": "2254 60-3333"},
]}
_SERVICIOS_R = {"servicios": [
    # R2: appointment handed out at an admission desk, no hours of its own,
    # in a centre WITH hours (norte) and in one with only a WhatsApp (sur)
    {"id": "fono-norte", "nombre": "Fonoaudiología", "centro": "caps-norte",
     "categoria": "clinica", "modo": "walkin", "turno_en_admision": True},
    {"id": "fono-sur", "nombre": "Psicopedagogía", "centro": "caps-sur",
     "categoria": "clinica", "modo": "walkin", "turno_en_admision": True},
    # R3: walk-ins at a hospital whose text names the Guardia's hours
    {"id": "enfermeria-x", "nombre": "Enfermería", "centro": "hospital-x",
     "categoria": "clinica", "modo": "walkin"},
    {"id": "enfermeria-y", "nombre": "Curaciones", "centro": "hospital-y",
     "categoria": "clinica", "modo": "walkin"},
]}


class ReviewOfRound56(_Pack):
    """R2: a desk-handed walk-in never borrows its centre's hours nor the ask
    line, on any surface (one check in `_walkin_read` / `walkin_ask`).
    R3: a Guardia / round-the-clock sentence is never a walk-in's hours."""
    CENTROS, SERVICIOS = _CENTROS_R, _SERVICIOS_R

    def test_r2_the_desk_handed_service_never_reads_the_centres_hours(self):
        for sid in ("fono-norte", "fono-sur"):
            s = self._svc(sid)
            self.assertEqual(site_availability._walkin_hours(s), "", sid)
            self.assertEqual(site_availability.walkin_ask(s), ("", ""), sid)
            px = site_availability._walkin_cell(s)
            self.assertTrue(px.get("admision"), sid)
            self.assertFalse(px.get("horario_ref"), sid)
            self.assertNotIn("pregunta", px)

    def test_r2_its_page_prints_neither_a_week_nor_the_ask_line(self):
        for sid in ("fono-norte", "fono-sur"):
            html = self._text(site_page_service._page_service_body(sid, None))
            # (the centre's own card may still print the centre's hours as the
            # centre's: what must not appear is the service's «Horarios» week)
            for marca in ('class="svc-hours"', "svc-hours-ask", "Preguntá el horario"):
                self.assertFalse(marca in html, f"{sid}: {marca}")

    def test_r2_the_centre_page_list_does_not_borrow_hours_either(self):
        html = self._text(site_page_centers._page_walkin(
            {"id": "de", "nombre": "Demanda espontánea", "kind": "walkin"}))
        for nombre in ("Fonoaudiología", "Psicopedagogía"):
            i = html.find(nombre)
            if i == -1:
                continue  # a desk-handed row is not listed «por llegada» at all
            fila = html[i:html.find("</li>", i)]
            self.assertNotIn("Lunes a viernes", fila, nombre)
            self.assertNotIn("Preguntá el horario", fila, nombre)

    def test_r3_a_guardia_sentence_is_skipped_for_the_next_one(self):
        c = {"slug": "nowhere", "name": "Z",
             "description": "Guardia las 24 horas. Lunes a viernes de 8 a 14."}
        self.assertEqual(site_centers.opening_hours(c), "Lunes a viernes de 8 a 14.")

    def test_r3_a_guardia_week_is_never_a_walkins_hours(self):
        # «Guardia de lunes a domingo de 8 a 20» parses as a week: skipped
        c = {"slug": "nowhere", "name": "Z", "description": "Guardia de lunes a domingo de 8 a 20."}
        self.assertEqual(site_centers.opening_hours(c), "")
        self.assertEqual(site_availability._walkin_hours(self._svc("enfermeria-x")), "Lunes a viernes de 8 a 14.")
        y = site_availability._walkin_cell(self._svc("enfermeria-y"))
        self.assertFalse(y.get("horario"))
        self.assertIn("WhatsApp", y.get("pregunta") or "")


if __name__ == "__main__":
    unittest.main()
