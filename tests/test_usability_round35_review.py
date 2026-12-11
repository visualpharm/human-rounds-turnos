"""Code review of usability round 35: one test per finding.

The chat conversations run through the harness of rounds 31-35
(`chat_agent.chat_full` with a scripted model on a real test database); the
rules that need no conversation are called directly. Every expected day is
computed from today, never a fixed date.
"""
import unittest
from datetime import timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_slot_state, chat_tools  # noqa: E402
from app.patient_web import site_base, site_listing_render, site_page_service  # noqa: E402

_db = r31._db
_semana = r34._semana
_dias = r34._dias


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class _Es(unittest.TestCase):
    """A rule called directly, in Spanish."""

    def setUp(self):
        _lang, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)


# ---- 1: a weekday follow-up is the code's unless it asks the first slot -------------

class F1TheWeekdayFollowUpIsTheCodes(r35._Round35):
    """«¿Tenés turnos el jueves?», «quiero el lunes», «Do you have anything on
    Thursday?» went to the model because a word of them was not one the code
    reads. Only a message asking the FIRST / earliest slot changes what the
    shortcut would answer."""

    def _primero(self, mensaje):
        return self._say_turn(mensaje, _call("available_appointments", service_id="cardiologia-hospital"),
                              _say("Estos son los horarios libres:"))

    def test_tenes_turnos_el_jueves(self):
        self._primero("Quiero turno de cardiología")
        out = self._say_turn("¿Tenés turnos el jueves?")                  # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {3}, out.get("texto"))

    def test_quiero_el_lunes(self):
        self._primero("Quiero turno de cardiología")
        out = self._say_turn("quiero el lunes")                           # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {0}, out.get("texto"))

    def test_anything_on_thursday(self):
        self._say_turn("Hello, I need a cardiology appointment.",
                       _call("available_appointments", service_id="cardiologia-hospital"),
                       _say("Here are the free times:"))
        out = self._say_turn("Do you have anything on Thursday?")         # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {3}, out.get("texto"))


class F1TheFirstIsReadFromTheCatalog(_Es):
    def test_first_and_earliest_are_read(self):
        for mensaje, idioma in (("¿el primero del jueves?", "es"), ("la primera del lunes", "es"),
                                ("¿el más temprano del martes?", "es"),
                                ("Can I have the earliest one on Thursday?", "en"),
                                ("the first one on Monday", "en")):
            self.assertTrue(chat_slot_state.first_asked(mensaje, idioma), mensaje)

    def test_a_plain_weekday_question_is_not(self):
        for mensaje, idioma in (("¿Tenés turnos el jueves?", "es"), ("quiero el lunes", "es"),
                                ("Do you have anything on Thursday?", "en"),
                                ("¿me anotás también otro para el miércoles, así le llevo los análisis?", "es")):
            self.assertFalse(chat_slot_state.first_asked(mensaje, idioma), mensaje)


# ---- 2: «no hay horarios en el período» only from a source filtered by it -----------

class F2EmptyPeriodOnlyFromAFilteredSource(_Es):
    def setUp(self):
        super().setUp()
        self.hoy = chat_tools._hoy_local()
        self.pedido = "necesito turno para la semana que viene"

    def _card(self, sid, dia=None):
        return {"dia": (dia or self.hoy).isoformat(), "hora": "10:00", "servicio_id": sid}

    def test_a_gateway_card_is_no_empty_period(self):
        turnos = [self._card("medicina-general-caps")]
        tools = [("search_services", {"resultados": [], "puerta_de_entrada": {"turnos": turnos}})]
        self.assertIsNone(chat_facts.period_lead("Estos son los horarios:", self.pedido, turnos, "es",
                                                 hoy=self.hoy, tools=tools))

    def test_a_card_of_an_unfiltered_row_is_no_empty_period(self):
        turnos = [self._card("cardiologia-hospital")]
        tools = [("search_services", {"resultados": [{"servicio_id": "cardiologia-hospital",
                                                      "proximos_turnos": turnos}]})]
        self.assertIsNone(chat_facts.period_lead("Estos son los horarios:", self.pedido, turnos, "es",
                                                 hoy=self.hoy, tools=tools))

    def test_a_row_filtered_by_the_period_and_empty_says_it(self):
        turnos = [self._card("cardiologia-hospital")]
        tools = [("search_services", {"resultados": [{
            "servicio_id": "cardiologia-hospital", "proximos_turnos": turnos,
            "periodo_filtrado": "next_week", "periodo_filtrado_vacio": True}]})]
        out = chat_facts.period_lead("Estos son los horarios:", self.pedido, turnos, "es",
                                     hoy=self.hoy, tools=tools)
        self.assertIn("No hay horarios libres la semana que viene", out or "")


# ---- 3: «el próximo se puede pedir después de esa consulta» only over one held ------

class F3TheNextAfterOnlyOverOneHeld(r35._Round35):
    def test_a_limit_of_two_says_cancel_one_and_nothing_after(self):
        self._servicios({"id": "kinesio-hospital", "nombre": "Kinesiología", "centro": "hospital",
                         "modo": "solicitud", "agenda": r31._TODOS, "turnos_activos_max": 2})
        self._turno("kinesio-hospital", "hospital", 2, "09:00")
        self._turno("kinesio-hospital", "hospital", 3, "09:00")
        limite = chat_tools._limit_of(self.usuario, "kinesio-hospital")
        self.assertTrue(limite and limite.get("detalle"), limite)
        self.assertNotIn("después de esa consulta", limite["detalle"])

    def test_one_held_still_says_it(self):
        self._turno("cardiologia-hospital", "hospital", 2, "09:00")
        limite = chat_tools._limit_of(self.usuario, "cardiologia-hospital")
        self.assertIn("después de esa consulta", (limite or {}).get("detalle") or "")


# ---- 4: a variant is a service named by whole words of another, plus more -----------

class F4VariantsByWholeWords(_Es):
    @staticmethod
    def _nombres(turnos):
        return {t["nombre"] for t in turnos}

    @staticmethod
    def _cards(*nombres):
        return [{"nombre": n, "dia": "2030-01-0" + str(i + 1), "hora": "09:00"} for i, n in enumerate(nombres)]

    def test_desnutricion_is_no_variant_of_nutricion(self):
        turnos = self._cards("Nutrición", "Desnutrición infantil")
        out = chat_agent._without_unasked_variants(turnos, "quiero turno de nutrición", "")
        self.assertEqual(self._nombres(out), {"Nutrición", "Desnutrición infantil"})

    def test_urgencia_odontologica_keeps_the_urgencias_cards(self):
        turnos = self._cards("Odontología", "Odontología - Urgencias")
        out = chat_agent._without_unasked_variants(turnos, "tengo una urgencia odontológica", "")
        self.assertIn("Odontología - Urgencias", self._nombres(out))

    def test_a_variant_nobody_named_still_goes(self):
        turnos = self._cards("Ginecología", "Ginecología - Pre y postoperatorio")
        out = chat_agent._without_unasked_variants(turnos, "quiero un turno con la ginecóloga", "")
        self.assertEqual(self._nombres(out), {"Ginecología"})


# ---- 5: «no hay a la mañana» only when the part of the day was really empty --------

class F5PartEmptyOnlyWhenItWas(_Es):
    def setUp(self):
        super().setUp()
        desde, hasta = _semana("next_week")
        self.jueves_despues = desde + timedelta(days=3 + 7)      # a Thursday after the period
        self.lista = [{"dia": self.jueves_despues.isoformat(), "hora": "09:00"},
                      {"dia": self.jueves_despues.isoformat(), "hora": "15:00"}]

    def test_a_morning_found_outside_the_period_is_no_empty_morning(self):
        salida, vacio, sin_franja, *resto = chat_tools.slots_of_the_request(
            self.lista, "next_week", "morning", 3)
        self.assertEqual([t["hora"] for t in salida], ["09:00"])
        self.assertFalse(sin_franja)
        self.assertFalse(vacio)
        self.assertTrue(resto and resto[0], "the day outside the period is reported")

    def test_the_answer_says_the_period_and_not_the_morning(self):
        libres = {"nombre": "Cardiología", "turnos": [dict(self.lista[0])], "dia_semana_pedido": 3,
                  "periodo": "next_week", "franja": "morning", "dia_fuera_del_periodo": True}
        texto = chat_tools.slot_answer_line(libres, "es")
        self.assertIn("la semana que viene", texto)
        self.assertNotIn("no tiene horarios libres a la mañana", texto)


# ---- 6: a bare weekday follow-up keeps the part of the day -------------------------

class F6TheWeekdayKeepsTheMorning(r35._Round35):
    def test_morning_then_monday(self):
        self._say_turn("Quiero turno de cardiología",
                       _call("available_appointments", service_id="cardiologia-hospital"),
                       _say("Estos son los horarios libres:"))
        out = self._say_turn("¿Hay algo a la mañana?",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios libres:"))
        self.assertTrue(all(t["hora"] < "13:00" for t in out["turnos"]), out["turnos"])
        out = self._say_turn("¿y el lunes?")                              # the code answers
        self.assertEqual({d.weekday() for d in _dias(out)}, {0}, out.get("texto"))
        self.assertTrue(all(t["hora"] < "13:00" for t in out["turnos"]), out["turnos"])


# ---- 7: tomorrow's walk-in window with no hour ends at its number -------------------

class F7WalkinDayWithoutHour(_Es):
    def test_no_trailing_separator(self):
        now = site_base._now_art()
        manana = (now + timedelta(days=1)).date()
        estado = {"abierto": False, "dia": (manana.weekday() + 1) % 7, "off": 1, "min": None,
                  "fecha": manana.isoformat()}
        with patch.object(site_listing_render.hours_parse, "estado", return_value=estado):
            out = site_listing_render.walkin_state("lunes a viernes", now=now, closed=frozenset())
        self.assertTrue(out["texto"].startswith("Mañana, "), out)
        self.assertFalse(out["texto"].rstrip().endswith(","), out["texto"])
        self.assertTrue(out["texto"].endswith(str(manana.day)), out["texto"])


# ---- 8: a waiting proposal stays when the first slot cannot be proposed ------------

class F8TheWaitingProposalSurvivesAFailedFirst(r35._Round35):
    def test_failed_first_keeps_the_proposal(self):
        self._proponer(hora="10:20", dias=2)
        antes = chat_agent._proposal_waiting("web", self.clave)
        self.assertTrue(antes)
        dia = (self.hoy + timedelta(days=3)).date().isoformat()
        turno = {"texto": "El primero es a las 11:00.", "idioma": "es", "tools": [
            ("available_appointments", {"primero": True, "servicio_id": "cardiologia-hospital",
                                        "turnos": [{"dia": dia, "hora": "11:00",
                                                    "servicio_id": "cardiologia-hospital"}]})]}
        with patch.object(chat_agent, "_propose", return_value=None):
            out = chat_agent._first_as_proposal(self.usuario, "web", self.clave, turno, "es", antes)
        self.assertIsNone(out)
        self.assertTrue(chat_agent._same_proposal(chat_agent._proposal_waiting("web", self.clave), antes))


# ---- 9: only the sentence stating the service's own hours leaves the sign ----------

class F9OnlyTheHoursSentenceLeavesTheSign(_Es):
    def test_a_phone_sentence_with_hours_stays(self):
        s = {"cartel": "Los turnos se dan por teléfono de lunes a viernes de 8 a 12. "
                       "Se atiende: martes de 8 a 12 h.",
             "horario": "Martes de 8 a 12 h"}
        out = site_page_service.cartel_text(s, "Martes de 8 a 12 h")
        self.assertIn("Los turnos se dan por teléfono de lunes a viernes de 8 a 12.", out)
        self.assertNotIn("Se atiende", out)


# ---- 10: an availability answer drops only its own service's search cards ----------

class F10SearchCardsOfAnotherServiceStay(_Es):
    def test_another_services_search_cards_stay(self):
        tools = [
            ("available_appointments", {"servicio_id": "a", "nombre": "A", "turnos": [
                {"dia": "2030-01-02", "hora": "09:00", "href": "/service/a/book?slot=2030-01-02T09:00"}]}),
            ("search_services", {"resultados": [
                {"servicio_id": "a", "nombre": "A", "href": "/service/a", "proximos_turnos": [
                    {"dia": "2030-01-03", "hora": "09:00", "href": "/service/a/book?slot=2030-01-03T09:00"}]},
                {"servicio_id": "b", "nombre": "B", "href": "/service/b", "proximos_turnos": [
                    {"dia": "2030-01-04", "hora": "10:00", "href": "/service/b/book?slot=2030-01-04T10:00"}]}]}),
        ]
        turnos, _mas = chat_agent._slots_de_las_tools(tools)
        hrefs = {t["href"] for t in turnos}
        self.assertIn("/service/b/book?slot=2030-01-04T10:00", hrefs)
        self.assertNotIn("/service/a/book?slot=2030-01-03T09:00", hrefs)


if __name__ == "__main__":
    unittest.main()
