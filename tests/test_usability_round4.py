"""test_usability_round4.py — agent usability study 2026-11-28, round 4.

The server side of the fixes the judge ordered (J48, J50, J53, J59): the
wizard's hours line, the chat's slots and centers, the fasting note's water
rule and the order a chat turn carries to the wizard. No Postgres needed.
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402,F401

from app.modules.chat import chat_agent, chat_api  # noqa: E402
from app.modules.turnos import prep_model  # noqa: E402
from app.patient_web import catalog, site_page_service  # noqa: E402


class WizardHoursLine(unittest.TestCase):
    def test_declared_days_and_hours_are_one_line(self):
        line = site_page_service._wizard_hours_line({"horario": "Lunes a viernes de 8 a 12 h"})
        self.assertIn("8", line)
        self.assertIn("12", line)

    def test_no_hours_or_by_agenda_draws_nothing(self):
        for horario in ("", "Según agenda del profesional", "Consultar en el centro"):
            self.assertEqual(site_page_service._wizard_hours_line({"horario": horario}), "", horario)
        self.assertEqual(site_page_service._wizard_hours_line(None), "")


class FastingWater(unittest.TestCase):
    def test_note_with_its_own_water_rule_wins(self):
        e = {"ayuno": {"required": True, "horas": 8, "agua_permitida": True,
                       "nota": "Agua, hasta 2 horas antes."}}
        self.assertNotIn("Podés tomar agua", prep_model.ayuno(e)["texto"])

    def test_note_in_another_language_wins_too(self):
        for nota in ("Water up to 2 hours before.", "\u0412\u043e\u0434\u0443 \u043c\u043e\u0436\u043d\u043e.",
                     "\u6c34\u306f2\u6642\u9593\u524d\u307e\u3067", "L'eau jusqu'à 2 heures avant.", "Aguas claras."):
            e = {"ayuno": {"required": True, "horas": 8, "agua_permitida": True, "nota": nota}}
            self.assertNotIn("Podés tomar agua", prep_model.ayuno(e)["texto"], nota)

    def test_a_word_that_only_contains_water_is_not_a_water_rule(self):
        # ru "is carried out in the morning", ja "Wednesday", fr "a lot", es "wait"
        for nota in ("\u0418\u0441\u0441\u043b\u0435\u0434\u043e\u0432\u0430\u043d\u0438\u0435 "
                     "\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0441\u044f \u0443\u0442\u0440\u043e\u043c.",
                     "\u6c34\u66dc\u65e5\u306b\u6765\u3066\u304f\u3060\u3055\u3044", "Beaucoup de patience.",
                     "Aguardar en la sala."):
            self.assertFalse(prep_model._mentions_water(nota), nota)
            e = {"ayuno": {"required": True, "horas": 8, "agua_permitida": True, "nota": nota}}
            self.assertIn("Podés tomar agua", prep_model.ayuno(e)["texto"], nota)

    def test_without_note_the_water_line_stays(self):
        e = {"ayuno": {"required": True, "horas": 8, "agua_permitida": True}}
        self.assertIn("Podés tomar agua", prep_model.ayuno(e)["texto"])


class ChatSlots(unittest.TestCase):
    def test_gateway_rows_get_a_friendly_day_label(self):
        tools = [("search_services", {"puerta_de_entrada": {"turnos": [
            {"servicio_id": "medicina-general-x", "nombre": "Medicina general",
             "dia": "2026-12-01", "hora": "08:00", "href": "/service/medicina-general-x"}]}})]
        turnos, _ = chat_agent._slots_de_las_tools(tools)
        self.assertEqual(len(turnos), 1)
        etiqueta = turnos[0].get("fecha_etiqueta") or ""
        self.assertTrue(etiqueta)
        self.assertNotIn("2026-12-01", etiqueta)

    def _two_services(self):
        tools = [("search_services", {
            "resultados": [{"nombre": "Ecografía", "servicio_id": "eco"}],
            "puerta_de_entrada": {"turnos": [
                {"servicio_id": "mg", "nombre": "Medicina general",
                 "dia": "2026-12-01", "hora": "08:00", "href": "/service/mg"}]}}),
            ("available_appointments", {"nombre": "Ecografía", "servicio_id": "eco", "turnos": [
                {"dia": "2026-12-02", "hora": "09:00", "href": "/service/eco/book?slot=a"}]})]
        turnos, _ = chat_agent._slots_de_las_tools(tools)
        return turnos, tools

    def test_reply_about_one_service_keeps_only_its_slots(self):
        turnos, tools = self._two_services()
        out = chat_agent._turnos_del_servicio_nombrado(
            turnos, "Para la ecografía, estos son los primeros turnos:", tools)
        self.assertEqual([t["nombre"] for t in out], ["Ecografía"])

    def test_reply_naming_no_service_keeps_every_slot(self):
        turnos, tools = self._two_services()
        out = chat_agent._turnos_del_servicio_nombrado(turnos, "Estos son los turnos:", tools)
        self.assertEqual(len(out), 2)

    def test_a_shortened_name_still_names_its_service(self):
        turnos = [{"dia": "2026-12-01", "hora": "08:00", "href": "/a", "nombre": "Fonoaudiología infantil (lenguaje)"},
                  {"dia": "2026-12-01", "hora": "09:00", "href": "/b", "nombre": "Fonoaudiología"},
                  {"dia": "2026-12-01", "hora": "10:00", "href": "/c", "nombre": "Medicina general"}]
        out = chat_agent._turnos_del_servicio_nombrado(turnos, "Para fonoaudiología infantil, estos turnos:", [])
        self.assertEqual([t["hora"] for t in out], ["08:00"])
        out = chat_agent._turnos_del_servicio_nombrado(turnos, "Para fonoaudiología, estos turnos:", [])
        self.assertEqual([t["hora"] for t in out], ["08:00", "09:00"])

    def test_slot_without_a_service_name_stays(self):
        turnos = [{"dia": "2026-12-01", "hora": "08:00", "href": "/x"},
                  {"dia": "2026-12-01", "hora": "09:00", "href": "/y", "nombre": "Kinesiología"},
                  {"dia": "2026-12-01", "hora": "10:00", "href": "/z", "nombre": "Ecografía"}]
        out = chat_agent._turnos_del_servicio_nombrado(turnos, "Para la ecografía:", [])
        self.assertEqual([t["hora"] for t in out], ["08:00", "10:00"])


class ChatCenters(unittest.TestCase):
    def test_every_center_goes_with_its_address(self):
        centros = [{"name": "CAPS Ostende", "address": "Av. Biarritz 100"}, {"name": "Hospital"}, {}]
        with patch.object(catalog, "centers", return_value=centros):
            ctx = chat_agent._centers_context()
        self.assertIn("CAPS Ostende (Av. Biarritz 100)", ctx)
        self.assertIn("Hospital", ctx)
        self.assertIn("closest", ctx)

    def test_no_centers_adds_nothing(self):
        with patch.object(catalog, "centers", return_value=[]):
            self.assertEqual(chat_agent._centers_context(), "")


class ChatCarriesOrder(unittest.TestCase):
    def _salida(self):
        return {"turnos": [{"href": "/service/eco/book?slot=2026-12-02T09:00"},
                           {"href": "/service/eco"}],
                "mas_horarios_href": "/service/eco/book?slots=1"}

    def test_booking_links_carry_the_token(self):
        salida = self._salida()
        chat_api._carry_order(salida, {"ok": True, "orden_token": "Abc_def-12345678",
                                       "veredicto": "ok", "campos": {"x": 1}})
        self.assertTrue(salida["turnos"][0]["href"].endswith("&order=Abc_def-12345678"))
        self.assertEqual(salida["turnos"][1]["href"], "/service/eco")
        self.assertTrue(salida["mas_horarios_href"].endswith("&order=Abc_def-12345678"))
        self.assertEqual(salida["orden"]["token"], "Abc_def-12345678")
        self.assertEqual(salida["orden"]["ai"]["verdict"], "ok")

    def test_preparation_travels_with_the_order(self):
        salida = self._salida()
        chat_api._carry_order(salida, {"ok": True, "orden_token": "Abc_def-12345678",
                                       "preparacion": ["Vejiga llena"]})
        self.assertEqual(salida["orden"]["ai"]["preparacion"], ["Vejiga llena"])

    def test_two_services_carry_nothing(self):
        salida = {"turnos": [{"href": "/service/eco/book?slot=a"},
                             {"href": "/service/mg/book?slot=b"}]}
        chat_api._carry_order(salida, {"ok": True, "orden_token": "Abc_def-12345678"})
        self.assertNotIn("orden", salida)
        self.assertNotIn("order=", salida["turnos"][0]["href"])

    def test_no_reading_or_odd_token_carries_nothing(self):
        for resultado in ({"ok": False, "orden_token": "Abc_def-12345678"},
                          {"ok": True, "orden_token": "short"},
                          {"ok": True, "orden_token": "bad/token&x=1234"},
                          None):
            salida = self._salida()
            chat_api._carry_order(salida, resultado)
            self.assertNotIn("orden", salida, resultado)
            self.assertNotIn("order=", salida["turnos"][0]["href"])


if __name__ == "__main__":
    unittest.main()
