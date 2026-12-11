"""test_usability_round27_review.py — the code review of usability round 27 (chat).

What the review found in the round's chat changes, each pinned here:

- A thread that ends with the outage reply hid the whole conversation in the
  widget, and the model still read the outage reply. Only the trailing outage
  exchange (the unanswered message and the reply) is hidden; the model's
  history loses the same reply.
- The slots were put in another order after the model wrote its options, and
  WhatsApp resolved a bare «1» through the stored marker: the list a person
  chooses from is the list they were shown.
- Any word of four letters of a center's name moved its slots first
  («centro», «salud», the town). Only a word no other center of the
  installation has names one, and a sentence that says «no» about it does not.
- The tail of a search (`mas_resultados`) is names only and capped, a service
  is never both a variant of a row and in the tail, and a variant carries its
  age limits, its notice and whether it needs an order.
- «24 hs» and «Las 24 horas, todos los días» are one reading, the same one in
  Python and in the browser (`tests/fixtures/round_the_clock.json`).

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round27_review.py
"""

import json
import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.ai import ai_client, ai_health  # noqa: E402
from app.core import db, db_chat, i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_store, chat_tools, whatsapp_chat  # noqa: E402
from app.patient_web import catalog, site_availability, site_page_service, site_schedule  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_r27_review")
HAVE_DB, DB_SKIP_REASON = False, ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class _Spanish(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)

    def _patch(self, target, attr, **kw):
        p = mock.patch.object(target, attr, **kw)
        p.start()
        self.addCleanup(p.stop)


def _fila(rol, texto, **extra):
    return {"canal": "web", "contenido": dict({"role": rol, "content": texto}, **extra)}


class SoloElIntercambioDeLaCaidaSeOculta(_Spanish):
    """The outage reply at the end of a thread hides itself and the message it
    did not answer, never what was said before."""

    def setUp(self):
        super().setUp()
        self._patch(chat_agent, "_conversation_pairs", return_value=[("web", "ip:1")])
        self._patch(chat_agent, "_split_session", side_effect=lambda filas, _gap: (filas, [], None))
        self._patch(chat_agent, "_autocompactar", side_effect=lambda _u, filas: (None, filas))
        self._patch(ai_client, "available", return_value=True)
        self._patch(ai_health, "available", return_value=True)
        self.caida = chat_agent._outage("es", [], False)[0]

    def _hilo(self, filas):
        self._patch(chat_store, "chat_history_multi", return_value=filas)
        return [(m["rol"], m["texto"]) for m in chat_agent.thread_for_widget(None, "web", "ip:1")]

    def _historial(self, filas):
        self._patch(chat_store, "chat_history_multi", return_value=filas)
        return [(m["role"], m["content"]) for m in chat_agent._load_history(None, "web", "ip:1")]

    def _charla(self):
        return [_fila("user", "Hola, ¿dónde queda el hospital?"),
                _fila("assistant", "En Av. Shaw 255."),
                _fila("user", "¿Qué horarios tiene nutrición?"),
                _fila("assistant", self.caida, outage=True)]

    def test_what_was_said_before_the_outage_stays_in_the_widget(self):
        self.assertEqual(self._hilo(self._charla()), [
            ("user", "Hola, ¿dónde queda el hospital?"), ("assistant", "En Av. Shaw 255.")])

    def test_two_outages_in_a_row_go_together(self):
        filas = self._charla() + [_fila("user", "¿hola?"), _fila("assistant", self.caida, outage=True)]
        self.assertEqual(len(self._hilo(filas)), 2)

    def test_a_tool_exchange_before_the_outage_does_not_keep_the_unanswered_message(self):
        filas = self._charla()
        filas[3:3] = [
            {"canal": "web", "contenido": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "search_services", "arguments": "{}"}}]}},
            {"canal": "web", "contenido": {"role": "tool", "tool_call_id": "c1", "content": "{}"}}]
        self.assertEqual(len(self._hilo(filas)), 2)

    def test_while_the_assistant_is_down_the_whole_thread_stays(self):
        self._patch(ai_health, "available", return_value=False)
        self.assertEqual(len(self._hilo(self._charla())), 4)

    def test_the_model_does_not_read_the_outage_reply(self):
        historial = self._historial(self._charla())
        # the message that got no answer is still the patient's own
        self.assertEqual(historial, [
            ("user", "Hola, ¿dónde queda el hospital?"), ("assistant", "En Av. Shaw 255."),
            ("user", "¿Qué horarios tiene nutrición?")])

    def test_the_model_reads_an_outage_that_is_not_the_last_thing_said(self):
        filas = self._charla() + [_fila("user", "¿y ahora?"), _fila("assistant", "Ahora sí.")]
        self.assertEqual(len(self._historial(filas)), 6)

    def test_a_reply_stored_before_the_mark_is_dropped_by_its_sentence(self):
        filas = self._charla()
        filas[-1] = _fila("assistant", self.caida + "\n\nHorarios publicados en la web:\nNutrición: Martes")
        self.assertEqual(len(self._historial(filas)), 3)
        self.assertEqual(len(self._hilo(filas)), 2)


def _turno(dia, hora, centro, nombre="Medicina general"):
    return {"dia": dia, "hora": hora, "centro": centro, "nombre": nombre,
            "etiqueta": f"{dia} {hora}", "href": f"/service/x/book?slot={dia}T{hora}"}


_CENTROS = {"hospital": "Hospital de Pinamar", "caps-ostende": "CAPS Ostende",
            "caps-valeria": "CAPS Valeria del Mar", "caps-pinamar": "CAPS Pinamar Norte",
            "salud-mental": "Centro de Salud Mental"}


class SoloUnaPalabraPropiaNombraUnCentro(_Spanish):
    """A center is named by a word no other center of the installation has."""

    def setUp(self):
        super().setUp()
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))
        self._patch(chat_agent, "_palabras_de_la_ciudad", return_value={"pinamar"})

    def _orden(self, pedido, centros):
        turnos = [_turno(f"2030-01-{i + 2:02d}", "08:00", c) for i, c in enumerate(centros)]
        return [t["centro"] for t in chat_agent._centro_pedido_primero(turnos, pedido)]

    def test_a_word_only_that_center_has_puts_it_first(self):
        self.assertEqual(
            self._orden("Yo necesito en la salita de Ostende, que vivo cerca.",
                        ["Hospital de Pinamar", "CAPS Ostende"]),
            ["CAPS Ostende", "Hospital de Pinamar"])
        self.assertEqual(
            self._orden("¿Hay en Valeria?", ["Hospital de Pinamar", "CAPS Valeria del Mar"]),
            ["CAPS Valeria del Mar", "Hospital de Pinamar"])

    def test_the_only_hospital_is_named_by_the_word(self):
        self.assertEqual(
            self._orden("prefiero en el hospital", ["CAPS Ostende", "Hospital de Pinamar"]),
            ["Hospital de Pinamar", "CAPS Ostende"])

    def test_a_word_several_centers_have_names_none(self):
        for pedido in ("quiero un turno en el centro de salud",
                       "quiero un turno en un caps",
                       "quiero un turno en Pinamar",
                       "busco algo del lado norte de la ciudad, por la salud de mi mamá"):
            centros = ["Hospital de Pinamar", "Centro de Salud Mental", "CAPS Ostende"]
            self.assertEqual(self._orden(pedido, centros), centros, pedido)

    def test_the_town_names_no_center_even_when_one_name_alone_has_it(self):
        self._patch(chat_tools, "_centros_nombre", return_value={
            "hospital": "Hospital de Pinamar", "caps-ostende": "CAPS Ostende"})
        centros = ["CAPS Ostende", "Hospital de Pinamar"]
        self.assertEqual(self._orden("quiero un turno en Pinamar", centros), centros)

    def test_the_whole_name_names_it(self):
        centros = ["Hospital de Pinamar", "Centro de Salud Mental"]
        self.assertEqual(self._orden("¿hay turno en el Centro de Salud Mental?", centros),
                         ["Centro de Salud Mental", "Hospital de Pinamar"])

    def test_a_sentence_that_says_no_changes_nothing(self):
        centros = ["Hospital de Pinamar", "CAPS Ostende"]
        for pedido in ("No puedo ir a Ostende",
                       "que no sea en Ostende",
                       "cualquiera menos Ostende",
                       "I can't get to Ostende",
                       "not in Ostende please",
                       "no puedo ir al hospital, me queda lejos"):
            self.assertEqual(self._orden(pedido, centros), centros, pedido)

    def test_a_no_about_something_else_does_not_hide_the_center(self):
        self.assertEqual(
            self._orden("No tengo auto, necesito en Ostende", ["Hospital de Pinamar", "CAPS Ostende"]),
            ["CAPS Ostende", "Hospital de Pinamar"])


def _svc(sid, nombre, centro, modo="solicitud", **extra):
    return dict({"id": sid, "nombre": nombre, "centro": centro, "modo": modo}, **extra)


class LaColaDeUnaBusqueda(_Spanish):
    """`mas_resultados` names, it does not describe; nobody is named twice."""

    def setUp(self):
        super().setUp()
        self._patch(chat_tools, "_centros_nombre", return_value={"hospital": "Hospital", "caps": "CAPS Uno"})
        self._patch(chat_tools, "_paginas_de_la_busqueda", return_value=[])
        self._patch(chat_tools, "_info_servicio", side_effect=lambda s, centros, **_kw: {
            "servicio_id": s["id"], "nombre": s["nombre"], "centro": centros.get(s["centro"]),
            "requiere_orden": False})

    def _buscar(self, catalogo, consulta="pap"):
        self._patch(catalog, "services", return_value=[dict(s) for s in catalogo])
        return chat_tools._tool_search(None, {"query": consulta}, None)

    def test_the_tail_is_capped_and_counts_the_rest(self):
        muchos = [_svc(f"a-{i:03d}", f"Atención {i:03d}", "hospital", palabras=["pap"]) for i in range(60)]
        out = self._buscar(muchos)
        self.assertEqual(out["total"], 60)
        self.assertEqual(len(out["resultados"]), chat_tools._SEARCH_ROWS)
        self.assertEqual(len(out["mas_resultados"]), chat_tools._SEARCH_TAIL)
        self.assertEqual(chat_tools._SEARCH_TAIL, 15)
        self.assertEqual(out["mas_resultados_sin_nombrar"], 60 - chat_tools._SEARCH_ROWS - 15)
        # names only
        self.assertEqual(set(out["mas_resultados"][0]), {"servicio_id", "nombre", "centro", "href"})

    def test_a_tail_that_fits_has_no_count(self):
        muchos = [_svc(f"a-{i:03d}", f"Atención {i:03d}", "hospital", palabras=["pap"]) for i in range(14)]
        out = self._buscar(muchos)
        self.assertEqual(len(out["mas_resultados"]), 4)
        self.assertNotIn("mas_resultados_sin_nombrar", out)

    def test_the_tail_computes_nothing_about_each_service(self):
        muchos = [_svc(f"a-{i:03d}", f"Atención {i:03d}", "hospital", palabras=["pap"]) for i in range(60)]
        with mock.patch.object(chat_tools, "_como_se_atiende") as como, \
                mock.patch.object(site_availability, "_offers_appointments") as ofrece, \
                mock.patch.object(chat_tools, "_aviso_de") as aviso:
            self._buscar(muchos)
        self.assertEqual((como.call_count, ofrece.call_count, aviso.call_count), (0, 0, 0))

    def _con_hermano_en_la_cola(self):
        # ten rows named before «Medicina general - …» fill the answer with the
        # group's head; its sibling of the same center matches too and falls in the tail
        cabeza = _svc("mg", "Atención 000 general", "caps", grupo="Medicina general", palabras=["pap"])
        relleno = [_svc(f"a-{i:03d}", f"Atención {i:03d}", "hospital", palabras=["pap"]) for i in range(1, 10)]
        hermano = _svc("mg-mujer", "Medicina general - Salud de la mujer", "caps", "walkin_con_orden",
                       grupo="Medicina general", palabras=["pap"], edad={"min": 14, "max": None})
        otro = _svc("zz", "Zona de vacunas", "hospital", palabras=["pap"])
        return [cabeza] + relleno + [hermano, otro]

    def test_a_sibling_is_not_both_a_variant_and_in_the_tail(self):
        out = self._buscar(self._con_hermano_en_la_cola())
        fila = next(f for f in out["resultados"] if f["servicio_id"] == "mg")
        self.assertEqual([v["servicio_id"] for v in fila["variantes_en_este_centro"]], ["mg-mujer"])
        self.assertEqual([f["servicio_id"] for f in out["mas_resultados"]], ["zz"])
        self.assertEqual(out["total"], 12)

    def test_a_variant_carries_its_age_its_notice_and_its_order(self):
        self._patch(chat_tools, "_aviso_de", side_effect=lambda s: (
            {"titulo": "Esta semana no se atiende", "texto": "Vuelve el lunes."} if s["id"] == "mg-mujer" else None))
        out = self._buscar(self._con_hermano_en_la_cola())
        fila = next(f for f in out["resultados"] if f["servicio_id"] == "mg")
        variante = fila["variantes_en_este_centro"][0]
        self.assertEqual(variante["edad"], {"min": 14, "max": None})
        self.assertEqual(variante["aviso"], {"titulo": "Esta semana no se atiende"})
        self.assertIs(variante["requiere_orden"], True)

    def test_a_variant_with_no_limits_says_nothing_of_them(self):
        catalogo = [_svc("mg", "Medicina general", "caps", grupo="Medicina general", palabras=["pap"]),
                    _svc("mg-b", "Medicina general - Controles", "caps", grupo="Medicina general")]
        self._patch(chat_tools, "_aviso_de", return_value=None)
        out = self._buscar(catalogo)
        variante = out["resultados"][0]["variantes_en_este_centro"][0]
        self.assertNotIn("edad", variante)
        self.assertNotIn("aviso", variante)
        self.assertIs(variante["requiere_orden"], False)

    def test_the_rules_say_the_tail_may_be_counted(self):
        self.assertIn("`mas_resultados_sin_nombrar`", chat_agent._TOOL_DATA_RULES)


class LaListaQueSeVioEsLaQueSeElige(_Spanish):
    """WhatsApp: a bare «1» is the first line of the list the person was sent."""

    CLAVE = "tel:5492254000001"

    def setUp(self):
        super().setUp()
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("TRUNCATE chat_messages RESTART IDENTITY")
        self._patch(chat_tools, "_centros_nombre", return_value={
            "hospital": "Hospital de Pinamar", "caps-ostende": "CAPS Ostende"})

    def _responder(self, pedido, crudo, tools):
        """One turn as `_run_turn` leaves it: the raw reply stored, then the
        text WhatsApp sends."""
        def turno(_usuario, texto, clave, canal):
            chat_agent._save(canal, clave, {"role": "user", "content": texto})
            chat_agent._save(canal, clave, {"role": "assistant", "content": crudo})
            return {"texto": crudo, "tools": tools, "fuentes": [], "idioma": "es"}
        with mock.patch.object(chat_agent, "_run_turn", side_effect=turno):
            return chat_agent.chat(None, pedido, self.CLAVE, "whatsapp")

    @staticmethod
    def _numeradas(texto):
        return [linea.split(". ", 1)[1] for linea in texto.splitlines()
                if linea[:1].isdigit() and ". " in linea]

    def _tools(self):
        return [("available_appointments", {
                    "servicio_id": "mg-hospital", "nombre": "Medicina general", "centro": "Hospital de Pinamar",
                    "turnos": [_turno("2030-01-02", "08:00", "Hospital de Pinamar")]}),
                ("available_appointments", {
                    "servicio_id": "mg-ostende", "nombre": "Medicina general", "centro": "CAPS Ostende",
                    "turnos": [_turno("2030-01-03", "16:00", "CAPS Ostende")]})]

    def test_a_bare_number_is_the_line_that_was_shown(self):
        enviado = self._responder(
            "Necesito en la salita de Ostende",
            "Estos son los primeros turnos de Medicina general. [opciones: Subí tu orden | Mis turnos]",
            self._tools())
        lineas = self._numeradas(enviado)
        # the center asked for leads, then the other one, then the model's own options
        self.assertEqual(lineas, ["2030-01-03 16:00 — CAPS Ostende", "2030-01-02 08:00 — Hospital de Pinamar",
                                  "Subí tu orden", "Mis turnos"])
        ofrecidas = whatsapp_chat._ultimas_opciones(self.CLAVE)
        self.assertEqual(ofrecidas, lineas)
        for n, linea in enumerate(lineas, 1):
            self.assertEqual(whatsapp_chat._mapear_opcion(str(n), ofrecidas), linea)

    def test_a_reply_with_no_list_leaves_nothing_to_choose(self):
        self._responder("Necesito en la salita de Ostende",
                        "Estos son los turnos. [opciones: Mis turnos]", self._tools())
        self._responder("gracias", "De nada.", [])
        self.assertEqual(whatsapp_chat._ultimas_opciones(self.CLAVE), [])

    def test_a_later_reply_that_did_not_go_through_the_engine_is_read_by_its_own_marker(self):
        self._responder("Necesito en la salita de Ostende",
                        "Estos son los turnos. [opciones: Mis turnos]", self._tools())
        chat_agent.record_exchange(self.CLAVE, "whatsapp", "sí", "Anotado. [opciones: Ver mi turno | Cancelar]")
        self.assertEqual(whatsapp_chat._ultimas_opciones(self.CLAVE), ["Ver mi turno", "Cancelar"])

    def test_the_list_never_reaches_the_model_or_the_widget(self):
        self._responder("Necesito en la salita de Ostende",
                        "Estos son los turnos. [opciones: Mis turnos]", self._tools())
        roles = [m.get("role") for m in db_chat.chat_history("whatsapp", self.CLAVE, 20)]
        self.assertEqual(roles, ["user", "assistant"])


class LasVeinticuatroHorasSeLeenIgual(unittest.TestCase):
    """One list of cases for Python and for the browser's twin (`search.mjs`
    `todoElDia`, tests/usability-round27-review-search.test.mjs)."""

    def test_the_fixture_reads_as_it_says(self):
        with open(os.path.join(TEST_DIR, "fixtures", "round_the_clock.json"), encoding="utf-8") as fh:
            casos = json.load(fh)
        self.assertTrue(casos["yes"] and casos["no"])
        for texto in casos["yes"]:
            self.assertTrue(site_schedule.round_the_clock(texto), texto)
        for texto in casos["no"]:
            self.assertFalse(site_schedule.round_the_clock(texto), texto)


class ElDiaYSuHoraSonUnaFrase(_Spanish):
    """«Martes, a las 13:00» is one catalog phrase with its day and its hour as
    placeholders (`date.day_at`), the key the weekly card reads
    (tests/usability-round27-review-hours.test.mjs); the sentence comes from
    the per-day grouping the doctor's card uses, a week of both kinds included."""

    def _otra_frase(self, frase):
        real = i18n.t_or

        def t_or(key, default, lang=None, **kw):
            if key == "date.day_at":
                return frase.format(**kw)
            return real(key, default, lang, **kw)
        self._patch(i18n, "t_or", side_effect=t_or)

    def test_a_language_that_says_the_hour_first_moves_both_pieces(self):
        self.assertEqual(site_schedule.week_card_text("Martes de 13Hs"), "Martes, a las 13:00")
        self._otra_frase("{time} — {day}")
        self.assertEqual(site_schedule.week_card_text("Martes de 13Hs"), "13:00 — Martes")
        self.assertEqual(site_schedule.week_card_text("Lunes 10Hs ,  Miércoles 12Hs"),
                         "10:00 — Lunes; 12:00 — miércoles")

    def test_a_week_of_both_kinds_is_said_as_the_card_prints_it(self):
        self.assertEqual(site_schedule.week_card_text("Martes de 8 a 12 h y jueves 14Hs"),
                         "Martes, de 8 a 12; jueves, a las 14:00")
        s = {"id": "nutricion-caps-x", "nombre": "Nutrición", "centro": "caps-x",
             "modo": "solicitud", "horario": "Martes de 8 a 12 h y jueves 14Hs"}
        self._patch(site_page_service, "_horario_de_agenda", return_value="")
        self._patch(site_page_service, "_service_extra_dates", return_value=[])
        self.assertEqual(site_page_service.service_hours_text(s), "Martes, de 8 a 12; jueves, a las 14:00")

    def test_the_doctors_card_says_one_hour_with_the_same_phrase(self):
        html = site_schedule._week_lines_html([{"dias": [2], "desde": "13:00", "hasta": None}], None)
        self.assertIn('<span class="mp-ag-d">Martes</span>, a las <span class="mp-ag-h">13:00</span>', html)
        self._otra_frase("{time} <b> {day}")
        html = site_schedule._week_lines_html([{"dias": [2], "desde": "13:00", "hasta": None}], None)
        self.assertIn('<span class="mp-ag-h">13:00</span> &lt;b&gt; <span class="mp-ag-d">Martes</span>', html)

    def test_no_word_is_glued_to_an_hour_and_the_capital_twin_is_gone(self):
        root = os.path.dirname(TEST_DIR)
        for lang in ("es", "en"):
            with open(os.path.join(root, "locales", lang, "date.json"), encoding="utf-8") as fh:
                cat = json.load(fh)
            self.assertNotIn("date.at_cap", cat, lang)
            self.assertIn("{day}", cat["date.day_at"], lang)
            self.assertIn("{time}", cat["date.day_at"], lang)


if __name__ == "__main__":
    unittest.main()
