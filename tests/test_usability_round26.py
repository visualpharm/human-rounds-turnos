"""test_usability_round26.py — usability round 26, J1 and J2.

J1: with the assistant down, the chat printed the pack's raw hours («Nutrición —
CAPS Ostende: Martes de 13Hs») while the service page said «Martes, 13:00 –
15:30. Además, el martes 22 de diciembre, 08:00 – 12:00». The chat now reads the
hours from the one function that words what the page prints
(`site_page_service.service_hours_text`).

J2: a service whose page opens with a notice («Vacuna antirrábica temporalmente
no disponible») still read «Hoy de 9 a 13 — sin turno, por llegada» in every
list. A notice has no «unavailable» flag — it is a title and a text — so the
row says its hours AND the notice's own title, and the chat hands the notice
over and says it before the hours. One helper decides which rows carry it
(`site_availability.with_notice`), and a cell that offers a real appointment
(same-day booking) is never one of them.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round26.py
"""

import datetime
import os
import re
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_tools  # noqa: E402
from app.modules.turnos import doctor_windows  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from app.patient_web import site_availability, site_catalog, site_listing  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402
from app.patient_web import site_page_centers, site_preparation  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402

_TODAY = datetime.date.today()
# the first Tuesday at least ten days ahead
_EXTRA_DAY = _TODAY + datetime.timedelta(days=10 + (1 - (_TODAY + datetime.timedelta(days=10)).weekday()) % 7)
_RAW = "Martes de 13Hs"
_WEEKLY = "Martes de 13 a 15.30 h"
_SVC = {"id": "nutri", "nombre": "Nutrición", "centro": "ostende", "modo": "solicitud", "horario": _RAW}
_DOC = {"id": "d1", "nombre": "Doc Uno"}
_SRC = {"centro": "ostende", "servicio": "nutri",
        "franjas": [{"dias": [2], "desde": "13:00", "hasta": "15:30"}],
        "excepciones": [{"tipo": "extra", "fecha": _EXTRA_DAY.isoformat(), "desde": "08:00", "hasta": "12:00"}]}
_CENTROS = {"ostende": "CAPS Ostende", "zoo": "Zoonosis"}


class _Spanish(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)

    def _patch(self, target, attr, **kw):
        p = mock.patch.object(target, attr, **kw)
        p.start()
        self.addCleanup(p.stop)


class LasHorasDeLaPagina(_Spanish):
    """J1: one text for the hours, the page's."""

    def setUp(self):
        super().setUp()
        self._patch(P, "service_doctors", return_value=([_DOC], [_DOC]))
        self._patch(doctor_windows, "for_service", return_value=[_SRC])
        self._patch(site_availability, "_offers_appointments", return_value=True)
        self._patch(site_availability, "_opens_same_day", return_value=False)
        self._patch(site_catalog, "_service_by_id", return_value=dict(_SVC))
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))
        self._patch(chat_tools, "_slots_de", return_value=[])

    def test_the_text_is_what_the_page_prints(self):
        texto = P.service_hours_text(_SVC)
        self.assertNotIn("13Hs", texto)
        self.assertTrue(texto.startswith(_WEEKLY), texto)
        # the weekly line of the page (the grid's own text) and every dated line under it
        semana = site_listing._week_markup(P.shown_hours(_SVC), "Cuándo se atiende")
        self.assertIn(_WEEKLY, semana)
        extra = P._service_extra_dates_html(_SVC)
        dias = re.findall(r'<span class="mp-ag-d">([^<]+)</span>', extra)
        horas = re.findall(r'<span class="mp-ag-h">([^<]+)</span>', extra)
        self.assertEqual(len(dias), 1)
        self.assertTrue(dias[0].startswith("Además, el martes "), dias[0])
        self.assertEqual(texto, f"{_WEEKLY}. {dias[0]}, {horas[0]}")
        self.assertRegex(horas[0], r"8.*12")

    def test_a_service_without_dated_openings_is_the_weekly_line(self):
        self._patch(doctor_windows, "for_service", return_value=[dict(_SRC, excepciones=[])])
        self.assertEqual(P.service_hours_text(_SVC), _WEEKLY)

    def test_the_tool_row_carries_that_text(self):
        info = chat_tools._info_servicio(dict(_SVC), _CENTROS)
        self.assertEqual(info["horario"], P.service_hours_text(_SVC))
        self.assertNotIn("13Hs", info["horario"])

    def test_available_appointments_carries_it_too(self):
        info = chat_tools._tool_slots(None, {"service_id": "nutri"}, None)
        self.assertEqual(info["horario"], P.service_hours_text(_SVC))

    def test_the_outage_reply_says_what_the_page_says(self):
        self._patch(catalog, "services", return_value=[dict(_SVC)])
        self._patch(catalog, "specialties", return_value=[])
        texto, _enlaces, tools = chat_agent._outage("es", ["¿Qué horarios tiene nutrición?"], False)
        self.assertIn("Nutrición — CAPS Ostende: " + P.service_hours_text(_SVC), texto)
        self.assertNotIn("13Hs", texto)
        self.assertEqual(tools[0][1]["resultados"][0]["horario"], P.service_hours_text(_SVC))

    def test_in_english_the_days_are_english(self):
        info = chat_tools._info_servicio(dict(_SVC), _CENTROS, lang="en")
        self.assertIn("Tuesday", info["horario"])
        self.assertNotIn("Martes", info["horario"])
        self.assertNotIn("Además", info["horario"])


_WALKIN = {"id": "enf", "nombre": "Enfermería", "centro": "ostende", "modo": "walkin", "horario": _RAW}
_NURSE = {"id": "n1", "nombre": "Enf Uno", "centros": [
    {"centro": "ostende", "franjas": [{"dias": [2], "desde": "13:00", "hasta": "15:30", "servicio": "enf"}]}]}


class LasHorasDeUnServicioPorLlegada(_Spanish):
    """J1: the walk-in paths read the same text, and «ahora» is computed from it."""

    def setUp(self):
        super().setUp()
        self._patch(site_catalog, "_doctors", return_value=[_NURSE])
        self._patch(site_catalog, "_service_by_id", return_value=dict(_WALKIN))
        self._patch(catalog, "center_animals", return_value=False)
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))

    def test_the_row_says_the_hours_with_their_closing(self):
        self.assertEqual(P.service_hours_text(_WALKIN), _WEEKLY)
        with mock.patch.object(chat_tools, "_estado_sin_turno", return_value={}) as estado:
            info = chat_tools._info_servicio(dict(_WALKIN), _CENTROS)
        self.assertEqual(info["horario"], _WEEKLY)
        # the sign «now» is read from the same hours, in the pack's language (it is parsed)
        self.assertEqual(estado.call_args[0][0], _WEEKLY)

    def test_a_booking_attempt_answers_with_them(self):
        out = chat_tools._tool_request(None, {"service_id": "enf"}, None)
        self.assertIn("orden de llegada", out["error"])
        self.assertEqual(out["horario"], _WEEKLY)


_TITLE = "Vacuna antirrábica temporalmente no disponible"
_BODY = "Consultá por WhatsApp antes de acercarte."
_HOURS = "Lunes a viernes de 9 a 13 h"
_RABIA = {"id": "rabia", "nombre": "Vacuna antirrábica", "centro": "zoo", "cluster": "zoonosis",
          "modo": "walkin", "horario": _HOURS}
_NOTICE = {"title": _TITLE, "body": _BODY, "service_ids": ["rabia"]}
_VET = {"id": "v1", "nombre": "Vet Uno", "centro": "zoo", "centros": [
    {"centro": "zoo", "franjas": [{"dias": [1, 2, 3, 4, 5], "desde": "09:00", "hasta": "13:00",
                                   "servicio": "rabia"}]}]}


class ElAvisoEnLasListas(_Spanish):
    """J2 and its review: the row of a walk-in service under a notice says its
    hours AND the notice. A notice is a title and a text with no field that
    says the service is not given, so it never takes the hours away."""

    def setUp(self):
        super().setUp()
        self._patch(site_catalog, "_doctors", return_value=[])
        self._notices([_NOTICE])

    def _notices(self, rows):
        self._patch(site_catalog, "_announcements", return_value=rows)

    def test_the_cell_keeps_its_hours_and_carries_the_notice_title(self):
        px = site_availability._service_next(_RABIA)
        self.assertEqual(px.get("kind"), "walkin")
        self.assertEqual(px.get("horario"), _HOURS)
        self.assertEqual(px.get("aviso"), _TITLE)

    def test_without_a_notice_the_cell_is_what_it_was(self):
        con = site_availability._service_next(_RABIA)
        self._notices([])
        sin = site_availability._service_next(_RABIA)
        self.assertNotIn("aviso", sin)
        self.assertEqual({k: v for k, v in con.items() if k != "aviso"}, sin)

    def test_a_cluster_notice_reaches_the_row_as_it_reaches_the_page(self):
        self._notices([{"title": _TITLE, "body": _BODY, "cluster_ids": ["zoonosis"]}])
        self.assertEqual(site_availability._service_next(_RABIA).get("aviso"), _TITLE)
        self.assertIn(_TITLE, site_preparation._service_announcements_html(_RABIA))

    def test_the_services_own_notice_and_its_title_fallback(self):
        self._notices([])
        propio = dict(_RABIA, announcement={"active": True, "title": "", "body": _BODY})
        self.assertEqual(site_availability._service_next(propio)["aviso"], "Aviso importante")
        self.assertIn("<h2>Aviso importante</h2>", site_preparation._service_announcements_html(propio))
        apagado = dict(_RABIA, announcement={"active": False, "title": _TITLE, "body": _BODY})
        self.assertNotIn("aviso", site_availability._service_next(apagado))
        # a notice with no text is not printed on the page, so it is not in the row
        self._notices([{"title": _TITLE, "body": "", "service_ids": ["rabia"]}])
        self.assertNotIn("aviso", site_availability._service_next(_RABIA))

    def test_a_service_that_books_is_not_touched(self):
        self._notices([{"title": _TITLE, "body": _BODY, "service_ids": ["nutri"]}])
        with mock.patch.object(site_availability, "_next_appointment_best", return_value=None):
            self.assertNotIn("aviso", site_availability._service_next(dict(_SVC)))

    def test_every_row_builder_carries_it(self):
        for px in (site_listing._service_center_row(_RABIA)["proximo"],
                   site_listing._service_area_row(_RABIA)["proximo"],
                   site_availability._group_next([_RABIA])):
            self.assertEqual((px.get("aviso"), px.get("horario")), (_TITLE, _HOURS))
        with mock.patch.object(site_catalog, "_services", return_value=[_RABIA]):
            px = site_listing._services_enriched()[0]["proximo"]
        self.assertEqual((px.get("aviso"), px.get("horario")), (_TITLE, _HOURS))

    def test_a_study_says_a_notice_only_when_every_door_is_under_one(self):
        otro = dict(_RABIA, id="rabia-2", horario="Sábados de 9 a 12 h")
        px = site_availability._group_next([_RABIA, otro])
        self.assertNotIn("aviso", px)
        self.assertTrue(px.get("horario"))

    def test_the_doctors_row_keeps_the_doctors_hours_and_carries_it(self):
        row = site_listing._doctor_listing_row(_VET, servicio=_RABIA, alternatives=False)
        self.assertEqual(row["proximo"].get("aviso"), _TITLE)
        self.assertEqual(row["proximo"].get("kind"), "walkin")
        self.assertTrue(row["proximo"].get("horario"))

    def test_same_day_booking_with_a_free_slot_keeps_the_slot_on_every_row(self):
        # the review: the doctor's row asked the notice BEFORE the slot, the
        # service's row after it. One helper decides both.
        mismo_dia = dict(_RABIA, apertura_mismo_dia=True)
        slot = {"v": "Hoy, 10:00", "kind": "turno", "sort": "0", "dia": _TODAY.isoformat(), "hora": "10:00"}
        self._patch(site_availability, "_opens_same_day", return_value=True)
        self._patch(site_availability, "_next_appointment_best", return_value=(_TODAY.isoformat(), "10:00"))
        px = site_availability._service_next(mismo_dia)
        self.assertEqual(px.get("dia"), _TODAY.isoformat())
        self.assertNotIn("aviso", px)
        with mock.patch.object(site_availability, "_doctor_next", return_value=dict(slot)):
            row = site_listing._doctor_listing_row(_VET, servicio=mismo_dia, alternatives=False)
        self.assertEqual(row["proximo"], slot)
        # and the helper itself: a cell with a day is an appointment, left alone
        self.assertEqual(site_availability.with_notice(dict(slot), mismo_dia), slot)
        self.assertEqual(site_availability.with_notice({"kind": "walkin"}, mismo_dia).get("aviso"), _TITLE)

    def test_the_walk_in_page_says_the_hours_and_the_notice(self):
        with mock.patch.object(site_catalog, "_walkin_services", return_value=[_RABIA]):
            html = site_page_centers._page_walkin({"id": "de", "nombre": "Demanda espontánea",
                                                   "kind": "walkin"}).decode()
        # the notice first since round 27 (tests/test_usability_round27_rows.py)
        self.assertIn(f'<span class="wk-when wk-notice">{_TITLE}</span>'
                      f'<span class="wk-when">{_HOURS}</span>', html)

    def test_the_server_engine_prints_the_walk_in_cell_and_the_notice(self):
        cols = [{"key": "nombre", "t": "text"}, {"key": "prox", "t": "proximo"}]
        px = site_availability._service_next(_RABIA)
        rows = [{"nombre": "Vacuna antirrábica", "href": "/service/rabia", "prox": dict(px)}]
        html = R.slot_html(cols, rows, {"search": False})
        sin = R.slot_html(cols, [dict(rows[0], prox={k: v for k, v in px.items() if k != "aviso"})],
                          {"search": False})
        marca = f'<span class="lst-notice">{_TITLE}</span>'
        self.assertEqual(html.count(marca), 1)
        # the notice is ADDED: without it the table is the same table
        self.assertEqual(html.replace(marca, ""), sin)
        self.assertTrue(R.walkin_cell(dict(px)))
        self.assertNotIn("aviso", R._KIND)

    def test_a_listing_reads_the_notices_file_once(self):
        # the review: each row, and each door of a study twice, read the file again
        doors = [dict(_RABIA, id=f"rabia-{i}") for i in range(5)]
        with mock.patch.object(site_catalog, "_announcements", return_value=[_NOTICE]) as leer:
            site_availability._group_next(doors)
            self.assertEqual(leer.call_count, 1)
            leer.reset_mock()
            with mock.patch.object(site_catalog, "_services", return_value=doors):
                site_listing._services_enriched()
            self.assertEqual(leer.call_count, 1)
        # and outside such a piece of work nothing is kept: a new notice is read
        self._notices([])
        self.assertNotIn("aviso", site_availability._service_next(_RABIA))


class ElAvisoEnElChat(_Spanish):
    """J2: the tool row carries the notice, and the lines the code writes say
    it first and then the hours."""

    def setUp(self):
        super().setUp()
        self._patch(site_catalog, "_doctors", return_value=[])
        self._patch(site_catalog, "_announcements", return_value=[_NOTICE])
        self._patch(site_catalog, "_service_by_id", return_value=dict(_RABIA))
        self._patch(catalog, "center_animals", return_value=False)
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))

    def test_the_row_has_the_notice_and_its_hours(self):
        with mock.patch.object(chat_tools, "_estado_sin_turno", return_value={"ahora": "Atiende ahora"}):
            info = chat_tools._info_servicio(dict(_RABIA), _CENTROS)
        self.assertEqual(info["aviso"], {"titulo": _TITLE, "texto": _BODY})
        self.assertEqual(info["horario"], P.service_hours_text(_RABIA))
        # the notice hides nothing: the sign «now» is read as for any walk-in service
        self.assertEqual(info["ahora"], "Atiende ahora")
        self.assertEqual(chat_tools.linea_de_horario(info), f"{_TITLE}. {_HOURS} (Atiende ahora)")

    def test_without_a_notice_nothing_is_added(self):
        with mock.patch.object(site_catalog, "_announcements", return_value=[]):
            info = chat_tools._info_servicio(dict(_RABIA), _CENTROS)
        self.assertNotIn("aviso", info)
        self.assertEqual(info["horario"], _RABIA["horario"])

    def test_available_appointments_carries_it(self):
        info = chat_tools._tool_slots(None, {"service_id": "rabia"}, None)
        self.assertEqual(info["aviso"]["titulo"], _TITLE)

    def test_a_booking_attempt_answers_with_the_notice(self):
        out = chat_tools._tool_request(None, {"service_id": "rabia"}, None)
        self.assertEqual(out["aviso"], {"titulo": _TITLE, "texto": _BODY})

    def test_the_outage_reply_says_the_notice_and_then_the_hours(self):
        self._patch(catalog, "services", return_value=[dict(_RABIA)])
        self._patch(catalog, "specialties", return_value=[])
        self._patch(chat_tools, "_estado_sin_turno", return_value={})
        texto, _enlaces, tools = chat_agent._outage("es", ["vacuna antirrábica"], False)
        self.assertIn(f"Vacuna antirrábica — Zoonosis: {_TITLE}. {_HOURS}", texto)
        self.assertEqual(tools[0][1]["resultados"][0]["aviso"]["titulo"], _TITLE)

    def test_the_first_step_reply_says_both_too(self):
        mg = dict(_RABIA, id="mg", nombre="Medicina general")
        with mock.patch.object(site_catalog, "_announcements",
                               return_value=[dict(_NOTICE, service_ids=["mg"])]):
            entry = chat_tools._general_medicine_entry_path([mg], _CENTROS)
        self.assertEqual(entry["sin_turno"][0]["aviso"]["titulo"], _TITLE)
        texto = chat_agent._routing_response(
            {"puerta_de_entrada": entry, "resultados": [{"nombre": "Cardiología"}]}, "es")
        self.assertIn(f"- Zoonosis: {_TITLE}. ", texto)
        self.assertIn("9 a 13", texto)

    def test_a_service_that_books_keeps_its_hours_alone_in_the_lines(self):
        fila = {"aviso": {"titulo": _TITLE, "texto": _BODY}, "se_pide_por_aca": True,
                "horario": "Lunes de 8 a 12 h"}
        self.assertEqual(chat_tools.linea_de_horario(fila), "Lunes de 8 a 12 h")
        self.assertEqual(chat_tools.linea_de_horario({"horario": "Lunes de 8 a 12 h", "ahora": "Atiende ahora"}),
                         "Lunes de 8 a 12 h (Atiende ahora)")
        # a notice whose title already ends a sentence takes no second full stop
        self.assertEqual(chat_tools.linea_de_horario({"aviso": {"titulo": "Cerrado por obras."},
                                                      "horario": "Lunes de 8 a 12 h"}),
                         "Cerrado por obras. Lunes de 8 a 12 h")
        self.assertEqual(chat_tools.linea_de_horario({"aviso": {"titulo": _TITLE}}), _TITLE)

    def test_the_assistant_is_told_how_to_read_it(self):
        self.assertIn("`aviso`", chat_agent._TOOL_DATA_RULES)
        self.assertIn("then its hours", chat_agent._TOOL_DATA_RULES)


class UnaLecturaPorLlamada(_Spanish):
    """The review: a search result re-read the notices file and walked the
    whole roster three times. One read of each per row, the notices once per call."""

    def setUp(self):
        super().setUp()
        self._patch(doctor_windows, "for_service", return_value=[_SRC])
        self._patch(site_availability, "_offers_appointments", return_value=True)
        self._patch(site_availability, "_opens_same_day", return_value=False)
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))
        self._patch(chat_tools, "_slots_de", return_value=[
            {"dia": _EXTRA_DAY.isoformat(), "hora": "08:00"}])

    def test_a_result_row_walks_the_roster_once(self):
        with mock.patch.object(P, "service_doctors", return_value=([_DOC], [_DOC])) as roster:
            info = chat_tools._info_servicio(dict(_SVC), _CENTROS, con_slots=True)
        self.assertEqual(roster.call_count, 1)
        # and says what it said: the page's hours, the slot's own day, the dated opening
        self._patch(P, "service_doctors", return_value=([_DOC], [_DOC]))
        self.assertEqual(info["horario"], P.service_hours_text(_SVC))
        self.assertTrue(info["proximos_turnos"][0].get("fecha_extra"))
        self.assertEqual(info["horario_de_turnos"], _WEEKLY)
        self.assertEqual(len(info["fechas_extra"]), 1)

    def test_a_search_reads_the_notices_once_and_answers_in_its_language(self):
        varios = [dict(_SVC, id=f"nutri-{i}") for i in range(4)]
        self._patch(P, "service_doctors", return_value=([_DOC], [_DOC]))
        self._patch(catalog, "services", return_value=varios)
        self._patch(chat_tools, "_paginas_de_la_busqueda", return_value=[])
        self._patch(chat_tools, "_idioma_activo", return_value="en")
        with mock.patch.object(site_catalog, "_announcements", return_value=[]) as leer:
            out = chat_tools._tool_search(None, {"query": "nutricion"}, None)
        self.assertEqual(len(out["resultados"]), 4)
        self.assertEqual(leer.call_count, 1)
        # the review: the search knew the language and did not hand it to the rows
        for fila in out["resultados"]:
            self.assertIn("Tuesday", fila["horario"])
            self.assertNotIn("Martes", fila["horario"])

    def test_available_appointments_answers_in_the_conversations_language(self):
        self._patch(P, "service_doctors", return_value=([_DOC], [_DOC]))
        self._patch(site_catalog, "_service_by_id", return_value=dict(_SVC))
        self._patch(chat_tools, "_idioma_activo", return_value="en")
        info = chat_tools._tool_slots(None, {"service_id": "nutri"}, None)
        self.assertIn("Tuesday", info["horario"])
        self.assertNotIn("Martes", info["horario"])


if __name__ == "__main__":
    unittest.main()
