"""test_closed_notice.py — a notice flagged `closed` stops every surface from saying
the service is being given (usability round 28).

A notice used to be only a title and a text, so «Vacuna antirrábica temporalmente
no disponible» still sat next to «Atiende ahora» / «Hoy de 9 a 13, sin turno» and
a free slot. The pack's notice (and the service's own inline one, edited in the
panel) now carries `closed: true`: the service has no hours, no «now», no slot, no
«Sacar turno» anywhere — only the notice.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_closed_notice.py
"""

import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import catalog, site_availability, site_catalog, site_listing  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402
from app.patient_web import site_page_centers  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402

_TITLE = "Vacuna antirrábica temporalmente no disponible"
_BODY = "Consultá por WhatsApp antes de acercarte."
_HOURS = "Lunes a viernes de 9 a 13 h"
_RABIA = {"id": "rabia", "nombre": "Vacuna antirrábica", "centro": "zoo", "cluster": "zoonosis",
          "modo": "walkin", "horario": _HOURS}
_VAC = {"id": "vac", "nombre": "Vacunas", "centro": "zoo", "cluster": "vacunas", "modo": "solicitud"}
_CLOSED = {"title": _TITLE, "body": _BODY, "service_ids": ["rabia", "vac"], "closed": True}
_INFO = {"title": _TITLE, "body": _BODY, "service_ids": ["rabia", "vac"]}
_CENTROS = {"zoo": "Zoonosis"}


class _Spanish(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)
        self._patch(site_catalog, "_doctors", return_value=[])

    def _patch(self, target, attr, **kw):
        p = mock.patch.object(target, attr, **kw)
        p.start()
        self.addCleanup(p.stop)

    def _notices(self, *rows):
        self._patch(site_catalog, "_announcements", return_value=list(rows))


class TheFlagIsStructured(_Spanish):
    def test_only_the_flag_closes_never_the_wording(self):
        self._notices(_INFO)
        self.assertIsNone(site_catalog.service_closure(_RABIA))
        self._notices(_CLOSED)
        self.assertEqual(site_catalog.service_closure(_RABIA), {"titulo": _TITLE, "texto": _BODY})

    def test_the_services_own_inline_notice_can_close_it(self):
        self._notices()
        propio = dict(_RABIA, announcement={"active": True, "closed": True, "title": _TITLE, "body": _BODY})
        self.assertEqual(site_catalog.service_closure(propio)["titulo"], _TITLE)
        apagado = dict(propio, announcement={"active": False, "closed": True, "title": _TITLE, "body": _BODY})
        self.assertIsNone(site_catalog.service_closure(apagado))
        self.assertIsNone(site_catalog.service_closure(dict(_RABIA, announcement={"active": True, "body": _BODY})))

    def test_the_closure_is_for_the_patient_not_for_the_desk_or_hsi(self):
        self._notices(_CLOSED)
        self.assertFalse(site_availability._offers_appointments(_VAC))
        self.assertTrue(site_availability._books_by_mode(_VAC))
        self.assertFalse(site_availability._books_by_mode(_RABIA))

    def test_the_chat_says_the_closing_notice_and_never_walk_in_hours(self):
        otro = {"title": "Otro aviso", "body": "Texto", "service_ids": ["vac"]}
        self._notices(otro, _CLOSED)
        nota = chat_tools._nota_sin_reserva(_VAC)
        self.assertIn(_TITLE, nota)
        self.assertNotIn("orden de llegada", nota)
        info = chat_tools._info_servicio(_VAC, _CENTROS)
        self.assertEqual(info["aviso"]["titulo"], _TITLE)

    def test_a_cluster_notice_closes_too(self):
        self._notices({"title": _TITLE, "body": _BODY, "cluster_ids": ["zoonosis"], "closed": True})
        self.assertIsNotNone(site_catalog.service_closure(_RABIA))


class TheListsAndTheHome(_Spanish):
    def test_a_closed_walk_in_cell_has_no_hours_and_no_now(self):
        self._notices(_CLOSED)
        px = site_availability._service_next(_RABIA)
        self.assertEqual(px["v"], _TITLE)
        self.assertEqual(px["kind"], "cerrado")
        for k in ("horario", "open", "abre", "dia", "aviso", "nota"):
            self.assertNotIn(k, px)
        self.assertFalse(R.walkin_cell(px))

    def test_an_informational_notice_keeps_the_hours(self):
        self._notices(_INFO)
        px = site_availability._service_next(_RABIA)
        self.assertEqual((px["kind"], px["horario"], px["aviso"]), ("walkin", _HOURS, _TITLE))

    def test_a_closed_service_that_books_offers_no_slot_and_no_button(self):
        self._notices(_CLOSED)
        with mock.patch.object(site_availability, "_agenda_slots", return_value=[
                {"dia": "2099-01-05", "hora": "10:00"}]):
            self.assertFalse(site_availability._offers_appointments(_VAC))
            px = site_availability._service_next(_VAC)
        self.assertEqual((px["kind"], px["v"]), ("cerrado", _TITLE))
        self.assertNotIn("dia", px)

    def test_the_row_builders_agree(self):
        self._notices(_CLOSED)
        for px in (site_listing._service_center_row(_RABIA)["proximo"],
                   site_listing._service_area_row(_RABIA)["proximo"]):
            self.assertEqual((px["kind"], px.get("horario")), ("cerrado", None))
        with mock.patch.object(site_catalog, "_services", return_value=[_RABIA]):
            self.assertEqual(site_listing._services_enriched()[0]["proximo"]["kind"], "cerrado")

    def test_the_server_engine_prints_the_notice_and_never_now(self):
        self._notices(_CLOSED)
        cols = [{"key": "nombre", "t": "text"}, {"key": "prox", "t": "proximo"}]
        rows = [{"nombre": "x", "href": "/service/rabia", "prox": site_availability._service_next(_RABIA)}]
        html = R.slot_html(cols, rows, {"search": False})
        self.assertIn(_TITLE, html)
        self.assertNotIn("Atiende ahora", html)
        self.assertNotIn("por llegada", html)

    def test_a_doctor_of_a_closed_service_has_no_slot_either(self):
        self._notices(_CLOSED)
        doc = {"id": "d1", "nombre": "Doc", "centro": "zoo", "agenda": {"dias": {}}}
        px = site_availability._doctor_next(doc, _VAC)
        self.assertEqual(px["kind"], "cerrado")

    def test_a_study_is_closed_only_when_every_door_is(self):
        self._notices(_CLOSED)
        self.assertEqual(site_availability._group_next([_RABIA])["kind"], "cerrado")
        otra = dict(_RABIA, id="otra", horario="Sábados de 9 a 12 h")
        px = site_availability._group_next([_RABIA, otra])
        self.assertNotEqual(px["kind"], "cerrado")


class ThePages(_Spanish):
    def test_the_walk_in_service_page_has_no_hours_grid_and_no_no_appointment_line(self):
        self._notices(_CLOSED)
        self._patch(site_catalog, "_service_by_id", return_value=dict(_RABIA))
        html = P._page_service_body("rabia", None)
        html = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn(_TITLE, html)
        self.assertNotIn("No necesitás turno", html)
        self.assertNotIn('<div class="svc-hours">', html)

    def test_a_closed_service_with_nothing_to_require_has_no_empty_requirements_card(self):
        # a center that sees animals never says «No necesitás orden médica»: with the
        # «No necesitás turno» line gone the list is empty, and so is the card
        self._notices(_CLOSED)
        self._patch(site_catalog, "_service_by_id", return_value=dict(_RABIA))
        self._patch(P.site_centers, "sees_animals", return_value=True)
        html = P._page_service_body("rabia", None)
        html = html.decode() if isinstance(html, bytes) else str(html)
        self.assertNotIn('id="svc-req-title"', html)
        self.assertNotIn('<ul class="svc-req"></ul>', html)

    def test_an_informational_notice_keeps_the_requirements_card(self):
        self._notices(_INFO)
        self._patch(site_catalog, "_service_by_id", return_value=dict(_RABIA))
        self._patch(P.site_centers, "sees_animals", return_value=True)
        html = P._page_service_body("rabia", None)
        html = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn('id="svc-req-title"', html)

    def test_an_informational_notice_leaves_the_page_as_it_was(self):
        self._notices(_INFO)
        self._patch(site_catalog, "_service_by_id", return_value=dict(_RABIA))
        html = P._page_service_body("rabia", None)
        html = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn("No necesitás turno", html)
        self.assertIn("svc-hours", html)

    def test_the_request_page_has_no_booking_band(self):
        self._notices(_CLOSED)
        self.assertEqual(P._service_request_band(dict(_VAC), "/service/vac/book"), "")

    def test_the_walk_in_center_list_says_only_the_notice(self):
        self._notices(_CLOSED)
        with mock.patch.object(site_catalog, "_walkin_services", return_value=[_RABIA]):
            html = site_page_centers._page_walkin({"id": "de", "nombre": "Demanda", "kind": "walkin"}).decode()
        self.assertIn(f'<span class="wk-when wk-notice">{_TITLE}</span>', html)
        self.assertNotIn(_HOURS, html)
        self.assertNotIn("Sin turno, por llegada", html)


class TheChat(_Spanish):
    def setUp(self):
        super().setUp()
        self._patch(catalog, "center_animals", return_value=False)
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))

    def test_a_closed_service_row_has_no_hours_no_now_and_no_booking(self):
        self._notices(_CLOSED)
        with mock.patch.object(chat_tools, "_estado_sin_turno", return_value={"ahora": "Atiende ahora"}):
            info = chat_tools._info_servicio(dict(_RABIA), _CENTROS)
        self.assertTrue(info["cerrado"])
        self.assertEqual(info["aviso"]["titulo"], _TITLE)
        for k in ("horario", "ahora", "turno_href"):
            self.assertNotIn(k, info)
        self.assertFalse(info["se_pide_por_aca"])
        self.assertEqual(chat_tools.linea_de_horario(info), _TITLE)

    def test_an_informational_notice_keeps_the_hours_and_now(self):
        self._notices(_INFO)
        with mock.patch.object(chat_tools, "_estado_sin_turno", return_value={"ahora": "Atiende ahora"}):
            info = chat_tools._info_servicio(dict(_RABIA), _CENTROS)
        self.assertNotIn("cerrado", info)
        self.assertEqual(info["ahora"], "Atiende ahora")


if __name__ == "__main__":
    unittest.main()
