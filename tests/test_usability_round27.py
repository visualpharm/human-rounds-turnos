"""test_usability_round27.py — usability round 27, the chat (J1, J2, J5).

J1: asked for a women's-health check at one center, the assistant searched the
specialty's word, got «Medicina general» there and told the patient that was
the only thing with appointments at that center — «Medicina general - Salud de
la mujer» exists there, under other words. A result row now names the other
services of its group at the same center, a search never cuts matches in
silence, and the rules the code adds to the prompt forbid denying a service
from one search.

J2: the sentence above a list of slots named another center than the slots,
and the slots of the center the patient asked for came after another one's.
The slots of the center the patient's own message names lead.

J5: the chat opened on an old conversation that ended with «Por ahora no
podemos responderte por chat». A thread that ends with that reply is not
restored once the assistant answers again.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round27.py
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

from app.ai import ai_client, ai_health  # noqa: E402
from app.core import i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_store, chat_tools  # noqa: E402
from app.patient_web import catalog  # noqa: E402

_CENTROS = {"caps-ostende": "CAPS Ostende", "caps-valeria": "CAPS Valeria",
            "hospital": "Hospital de Pinamar"}


def _svc(sid, nombre, centro, modo="solicitud", **extra):
    return dict({"id": sid, "nombre": nombre, "centro": centro, "modo": modo}, **extra)


# The shape of the reference pack: the group's head carries the specialty's
# word, the variant does not (the pack takes it out) and has its own.
_CATALOGO = [
    _svc("gine-hospital", "Ginecología", "hospital", palabras=["pap"]),
    _svc("gine-valeria", "Ginecología", "caps-valeria", palabras=["pap"]),
    _svc("mg-ostende", "Medicina general", "caps-ostende", grupo="Medicina general",
         palabras=["ginecología", "pap", "control"]),
    _svc("mg-mujer-ostende", "Medicina general -  Salud de la mujer", "caps-ostende", "walkin",
         grupo="Medicina general", variante="Salud de la mujer", palabras=["pap", "papanicolaou"]),
    _svc("mg-ive-ostende", "Medicina General - IVE-ILE", "caps-ostende", "walkin",
         grupo="Medicina general", variante="IVE-ILE", palabras=["pap"]),
    _svc("mg-valeria", "Medicina general", "caps-valeria", grupo="Medicina general",
         palabras=["ginecología"]),
    _svc("mg-mujer-valeria", "Medicina general - Salud de la mujer", "caps-valeria",
         grupo="Medicina general", variante="Salud de la mujer", palabras=["ginecología", "pap"]),
]


class _Spanish(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)

    def _patch(self, target, attr, **kw):
        p = mock.patch.object(target, attr, **kw)
        p.start()
        self.addCleanup(p.stop)


class UnServicioQueExisteNoSeNiega(_Spanish):
    """J1: what the assistant receives never hides a service of the center."""

    def setUp(self):
        super().setUp()
        self._patch(catalog, "services", return_value=[dict(s) for s in _CATALOGO])
        self._patch(chat_tools, "_centros_nombre", return_value=dict(_CENTROS))
        self._patch(chat_tools, "_paginas_de_la_busqueda", return_value=[])
        self._patch(chat_tools, "_info_servicio", side_effect=lambda s, centros, **_kw: {
            "servicio_id": s["id"], "nombre": s["nombre"], "centro": centros.get(s["centro"]),
            "requiere_orden": False})

    def _buscar(self, consulta):
        return chat_tools._tool_search(None, {"query": consulta}, None)

    def test_the_specialty_word_names_the_variant_of_the_same_center(self):
        out = self._buscar("ginecologia")
        ids = [f["servicio_id"] for f in out["resultados"]]
        # the search itself is unchanged: the variant has no such word
        self.assertNotIn("mg-mujer-ostende", ids)
        fila = next(f for f in out["resultados"] if f["servicio_id"] == "mg-ostende")
        variantes = {v["servicio_id"]: v for v in fila["variantes_en_este_centro"]}
        self.assertEqual(set(variantes), {"mg-mujer-ostende", "mg-ive-ostende"})
        mujer = variantes["mg-mujer-ostende"]
        self.assertEqual(mujer["nombre"], "Medicina general -  Salud de la mujer")
        self.assertEqual(mujer["href"], "/service/mg-mujer-ostende")
        self.assertIn("como_se_atiende", mujer)
        self.assertIn("se_pide_por_aca", mujer)

    def test_a_variant_already_in_the_answer_is_not_repeated(self):
        out = self._buscar("ginecologia")
        fila = next(f for f in out["resultados"] if f["servicio_id"] == "mg-valeria")
        # «Salud de la mujer» of that center matched the word: it is a row of its own
        self.assertIn("mg-mujer-valeria", [f["servicio_id"] for f in out["resultados"]])
        self.assertNotIn("variantes_en_este_centro", fila)

    def test_a_service_of_no_group_carries_no_variants(self):
        out = self._buscar("ginecologia")
        fila = next(f for f in out["resultados"] if f["servicio_id"] == "gine-hospital")
        self.assertNotIn("variantes_en_este_centro", fila)

    def test_matches_beyond_the_first_rows_are_named(self):
        muchos = [_svc(f"a-{i:02d}", f"Atención {i:02d}", "hospital", palabras=["pap"]) for i in range(12)]
        self._patch(catalog, "services", return_value=muchos + [dict(s) for s in _CATALOGO])
        out = self._buscar("pap")
        self.assertEqual(len(out["resultados"]), chat_tools._SEARCH_ROWS)
        nombrados = {f["servicio_id"] for f in out["resultados"]} | {
            f["servicio_id"] for f in out["mas_resultados"]}
        self.assertEqual(out["total"], len(nombrados))
        self.assertIn("mg-mujer-ostende", nombrados)
        fila = next(f for f in out["mas_resultados"] if f["servicio_id"] == "mg-mujer-ostende")
        self.assertEqual(fila["centro"], "CAPS Ostende")
        self.assertEqual(fila["href"], "/service/mg-mujer-ostende")

    def test_a_short_answer_has_no_tail(self):
        self.assertNotIn("mas_resultados", self._buscar("ginecologia"))

    def test_the_rules_the_code_adds_say_how_to_read_it(self):
        reglas = chat_agent._TOOL_DATA_RULES
        self.assertIn("`variantes_en_este_centro`", reglas)
        self.assertIn("`mas_resultados`", reglas)
        self.assertIn("Never say a center does not give a service", reglas)


def _turno(dia, hora, centro, nombre="Medicina general"):
    return {"dia": dia, "hora": hora, "centro": centro, "nombre": nombre,
            "href": f"/service/x/book?slot={dia}T{hora}"}


class ElCentroPedidoVaPrimero(unittest.TestCase):
    """J2: the slots of the center the patient's message names lead."""

    def _turnos(self):
        return [_turno("2030-01-02", "08:00", "Hospital de Pinamar"),
                _turno("2030-01-03", "16:00", "CAPS Ostende"),
                _turno("2030-01-04", "09:00", "Hospital de Pinamar"),
                _turno("2030-01-05", "08:00", "CAPS Ostende")]

    def test_the_named_center_leads_and_each_keeps_its_order(self):
        out = chat_agent._centro_pedido_primero(
            self._turnos(), "Yo necesito en la salita de Ostende, que vivo cerca.")
        self.assertEqual([(t["centro"], t["dia"]) for t in out], [
            ("CAPS Ostende", "2030-01-03"), ("CAPS Ostende", "2030-01-05"),
            ("Hospital de Pinamar", "2030-01-02"), ("Hospital de Pinamar", "2030-01-04")])

    def test_a_message_that_names_no_center_changes_nothing(self):
        turnos = self._turnos()
        self.assertEqual(chat_agent._centro_pedido_primero(turnos, "¿Cuál es el primer turno?"), turnos)

    def test_a_word_both_centers_share_changes_nothing(self):
        turnos = [_turno("2030-01-02", "08:00", "Hospital de Pinamar"),
                  _turno("2030-01-03", "16:00", "CAPS Pinamar")]
        self.assertEqual(chat_agent._centro_pedido_primero(turnos, "Quiero un turno en Pinamar"), turnos)
        # the word only one of them has decides
        out = chat_agent._centro_pedido_primero(turnos, "Quiero en el CAPS de Pinamar")
        self.assertEqual(out[0]["centro"], "CAPS Pinamar")

    def test_one_center_changes_nothing(self):
        turnos = [_turno("2030-01-03", "16:00", "CAPS Ostende")]
        self.assertEqual(chat_agent._centro_pedido_primero(turnos, "en Ostende"), turnos)

    def test_the_rules_say_whose_slots_they_are_and_that_work_hours_are_busy(self):
        reglas = chat_agent._TOOL_DATA_RULES
        self.assertIn("names the service and the center those slots carry", reglas)
        self.assertIn("hours they cannot come", reglas)


def _fila(rol, texto, **extra):
    return {"canal": "web", "contenido": dict({"role": rol, "content": texto}, **extra)}


class UnaCharlaQueTerminoEnLaCaida(_Spanish):
    """J5: a thread that ends with the outage reply is not what the chat opens on."""

    def setUp(self):
        super().setUp()
        self._patch(chat_agent, "_conversation_pairs", return_value=[("web", "ip:1")])
        self._patch(chat_agent, "_split_session", side_effect=lambda filas, _gap: (filas, [], None))
        self._patch(ai_client, "available", return_value=True)
        self._patch(ai_health, "available", return_value=True)

    def _hilo(self, filas):
        self._patch(chat_store, "chat_history_multi", return_value=filas)
        return chat_agent.thread_for_widget(None, "web", "ip:1")

    def test_the_outage_reply_is_saved_as_one(self):
        guardados = []
        self._patch(chat_agent, "_save", side_effect=lambda _c, _k, m: guardados.append(m))
        self._patch(chat_tools, "published_hours", return_value=[])
        turno = chat_agent._degraded_turn("web", "ip:1", "es", ["hola"], False, [])
        self.assertIn("Por ahora no podemos responderte por chat", turno["texto"])
        self.assertTrue(guardados[0].get("outage"))

    def test_a_thread_ending_in_the_outage_opens_empty(self):
        caida = chat_agent._outage("es", [], False)[0]
        self.assertEqual(self._hilo([
            _fila("user", "¿Qué horarios tiene nutrición?"),
            _fila("assistant", caida, outage=True)]), [])

    def test_a_reply_stored_before_the_mark_is_recognised_by_its_sentence(self):
        caida = chat_agent._outage("es", [], False)[0]
        self.assertEqual(self._hilo([
            _fila("user", "¿Qué horarios tiene nutrición?"),
            _fila("assistant", caida + "\n\nHorarios publicados en la web:\nNutrición: Martes")]), [])

    def test_an_outage_in_the_middle_keeps_the_thread(self):
        caida = chat_agent._outage("es", [], False)[0]
        hilo = self._hilo([
            _fila("user", "hola"), _fila("assistant", caida, outage=True),
            _fila("user", "¿y ahora?"), _fila("assistant", "Ahora sí: decime qué necesitás.")])
        self.assertEqual(len(hilo), 4)

    def test_while_the_assistant_is_still_down_the_thread_stays(self):
        self._patch(ai_health, "available", return_value=False)
        caida = chat_agent._outage("es", [], False)[0]
        hilo = self._hilo([_fila("user", "hola"), _fila("assistant", caida, outage=True)])
        self.assertEqual(len(hilo), 2)

    def test_the_mark_never_reaches_the_model(self):
        caida = chat_agent._outage("es", [], False)[0]
        self._patch(chat_store, "chat_history_multi", return_value=[
            _fila("user", "hola"), _fila("assistant", caida, outage=True),
            _fila("user", "¿y ahora?"), _fila("assistant", "Ahora sí: decime qué necesitás.")])
        self._patch(chat_agent, "_autocompactar", side_effect=lambda _u, filas: (None, filas))
        historial = chat_agent._load_history(None, "web", "ip:1")
        # an outage the talk went on after stays in the history, without its mark
        # (the one the thread ENDS on is dropped: test_usability_round27_review)
        self.assertEqual(len(historial), 4)
        self.assertNotIn("outage", historial[1])


if __name__ == "__main__":
    unittest.main()
