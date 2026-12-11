"""test_chat_day_hours.py — the chat knows the hours of the day it offers.

Usability round 25 (J1): the chat said «los martes desde las 13 h» and under
it offered Tuesday 22 at 08:00 — a dated extra opening the doctor's page names
and the tools never handed over. The assistant got only the pack's weekly
`horario`. Now every offered slot carries the hours of its own day, a dated
opening is flagged and listed, the weekly text is the one the service page
shows, and the proposal the code writes says the hours of a day opened outside
the usual ones before it asks to confirm.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_chat_day_hours.py
"""

import datetime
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
from app.modules.turnos import doctor_windows  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402

_NOW = datetime.datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
# the first Tuesday at least ten days ahead, and the Tuesday after it
_EXTRA_DAY = _NOW.date() + datetime.timedelta(days=10 + (1 - (_NOW.date() + datetime.timedelta(days=10)).weekday()) % 7)
_REGULAR_DAY = _EXTRA_DAY + datetime.timedelta(days=7)
_SVC = {"id": "nutri", "nombre": "Nutrición", "centro": "ostende", "modo": "solicitud",
        "horario": "Martes desde las 13 hs"}
_DOC = {"id": "d1", "nombre": "Doc Uno"}
_SRC = {"centro": "ostende", "servicio": "nutri",
        "franjas": [{"dias": [2], "desde": "13:00", "hasta": "15:30"}],
        "excepciones": [{"tipo": "extra", "fecha": _EXTRA_DAY.isoformat(), "desde": "08:00", "hasta": "12:00"}]}
_SLOTS = [{"dia": _EXTRA_DAY.isoformat(), "hora": "08:00"}, {"dia": _EXTRA_DAY.isoformat(), "hora": "15:20"},
          {"dia": _REGULAR_DAY.isoformat(), "hora": "13:00"}, {"dia": _REGULAR_DAY.isoformat(), "hora": "15:00"}]


def _catalog(sources=None):
    return (mock.patch.object(P, "service_doctors", return_value=([_DOC], [_DOC])),
            mock.patch.object(doctor_windows, "for_service", return_value=sources or [_SRC]))


class HorasDelDia(unittest.TestCase):
    def _hours(self, day):
        a, b = _catalog()
        with a, b:
            return P.service_day_hours(_SVC, day.isoformat())

    def test_a_day_with_a_dated_opening_has_both_spans_and_names_the_extra(self):
        self.assertEqual(self._hours(_EXTRA_DAY),
                         {"tramos": [("08:00", "12:00"), ("13:00", "15:30")], "extra": [("08:00", "12:00")]})

    def test_a_regular_day_has_only_its_weekly_span(self):
        self.assertEqual(self._hours(_REGULAR_DAY), {"tramos": [("13:00", "15:30")], "extra": []})

    def test_a_day_that_is_not_a_date_reads_empty(self):
        self.assertEqual(self._hours(datetime.date(2000, 1, 1))["extra"], [])
        a, b = _catalog()
        with a, b:
            self.assertEqual(P.service_day_hours(_SVC, "nope"), {"tramos": [], "extra": []})


class DosProfesionales(unittest.TestCase):
    """«Extra» is said of the SERVICE: outside the hours it usually books that
    weekday, whoever attends (review of round 25)."""

    _B = {"centro": "ostende", "servicio": "nutri",
          "franjas": [{"dias": [2], "desde": "08:00", "hasta": "12:00"}]}

    def _with(self, sources, fn):
        with mock.patch.object(P, "service_doctors", return_value=([_DOC], [_DOC])), \
             mock.patch.object(doctor_windows, "for_service", return_value=sources):
            return fn()

    def _a(self, *windows):
        return dict(_SRC, excepciones=[
            {"tipo": "extra", "fecha": _EXTRA_DAY.isoformat(), "desde": a, "hasta": b} for a, b in windows])

    def test_an_opening_inside_a_colleagues_usual_hours_is_not_extra(self):
        horas = self._with([self._a(("08:00", "12:00")), self._B],
                           lambda: P.service_day_hours(_SVC, _EXTRA_DAY.isoformat()))
        self.assertEqual(horas, {"tramos": [("08:00", "12:00"), ("13:00", "15:30")], "extra": []})
        self.assertEqual(self._with([self._a(("08:00", "12:00")), self._B],
                                    lambda: P._service_extra_dates(_SVC, now=_NOW)), [])

    def test_only_the_part_outside_the_usual_hours_is_extra(self):
        horas = self._with([self._a(("07:00", "10:00")), self._B],
                           lambda: P.service_day_hours(_SVC, _EXTRA_DAY.isoformat()))
        self.assertEqual(horas, {"tramos": [("07:00", "12:00"), ("13:00", "15:30")],
                                 "extra": [("07:00", "08:00")]})
        # the page keeps naming the dated opening as the doctor gave it
        self.assertEqual(self._with([self._a(("07:00", "10:00")), self._B],
                                    lambda: P._service_extra_dates(_SVC, now=_NOW)),
                         [{"fecha": _EXTRA_DAY.isoformat(), "desde": "07:00", "hasta": "10:00"}])

    def test_a_colleague_closed_that_day_still_counts_as_the_usual_hours(self):
        cerrado = dict(self._B, excepciones=[{"tipo": "cerrado", "fecha": _EXTRA_DAY.isoformat()}])
        horas = self._with([self._a(("09:00", "11:00")), cerrado],
                           lambda: P.service_day_hours(_SVC, _EXTRA_DAY.isoformat()))
        self.assertEqual(horas, {"tramos": [("09:00", "11:00"), ("13:00", "15:30")], "extra": []})

    def test_the_older_flat_agenda_is_read_as_a_band(self):
        from app.patient_web import site_doctor_schedule
        plana = {"centro": "ostende", "dias": [2], "desde": "08:00", "hasta": "12:00",
                 "excepciones": [{"tipo": "extra", "fecha": _EXTRA_DAY.isoformat(),
                                  "desde": "08:00", "hasta": "12:00"}]}
        self.assertEqual(site_doctor_schedule._extra_windows([plana], _EXTRA_DAY), set())
        horas = self._with([plana], lambda: P.service_day_hours(_SVC, _EXTRA_DAY.isoformat()))
        self.assertEqual(horas, {"tramos": [("08:00", "12:00")], "extra": []})


class LoQueRecibeElAsistente(unittest.TestCase):
    def _tool(self, fn, *args):
        a, b = _catalog()
        token = i18n._ACTIVE.set("es")
        try:
            with a, b, \
                 mock.patch("app.patient_web.site_catalog._service_by_id", return_value=dict(_SVC)), \
                 mock.patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
                 mock.patch("app.patient_web.site_availability._opens_same_day", return_value=False), \
                 mock.patch.object(chat_tools, "_centros_nombre", return_value={"ostende": "CAPS Ostende"}), \
                 mock.patch.object(chat_tools, "_slots_de", return_value=[dict(t) for t in _SLOTS]):
                return fn(*args)
        finally:
            i18n._ACTIVE.reset(token)

    def test_every_offered_slot_carries_the_hours_of_its_day(self):
        info = self._tool(chat_tools._tool_slots, {}, {"service_id": "nutri"}, None)
        por_hora = {(t["dia"], t["hora"]): t for t in info["turnos"]}
        extra = por_hora[(_EXTRA_DAY.isoformat(), "08:00")]
        self.assertEqual(extra["horario_del_dia"], "08:00 a 12:00 y 13:00 a 15:30")
        self.assertTrue(extra["fecha_extra"])
        # the afternoon slot of the same day is inside the usual hours
        self.assertNotIn("fecha_extra", por_hora[(_EXTRA_DAY.isoformat(), "15:20")])
        regular = por_hora[(_REGULAR_DAY.isoformat(), "13:00")]
        self.assertEqual(regular["horario_del_dia"], "13:00 a 15:30")
        self.assertNotIn("fecha_extra", regular)

    def test_the_dated_openings_are_listed_with_the_service(self):
        info = self._tool(chat_tools._tool_slots, {}, {"service_id": "nutri"}, None)
        self.assertEqual([(f["fecha"], f["horario"]) for f in info["fechas_extra"]],
                         [(_EXTRA_DAY.isoformat(), "08:00 a 12:00")])
        self.assertTrue(info["fechas_extra"][0]["etiqueta"])

    def test_the_search_result_carries_them_too(self):
        info = self._tool(chat_tools._info_servicio, dict(_SVC), {"ostende": "CAPS Ostende"}, True)
        self.assertTrue(info["fechas_extra"])
        self.assertTrue(all(t.get("horario_del_dia") for t in info["proximos_turnos"]))

    def test_the_weekly_hours_of_the_appointments_go_with_the_posted_text(self):
        info = self._tool(chat_tools._info_servicio, dict(_SVC), {"ostende": "CAPS Ostende"}, True)
        self.assertEqual(info["horario_de_turnos"], "Martes de 13 a 15.30 h")


class LaPropuesta(unittest.TestCase):
    def _proposal(self, day, hour, lang="es", sources=None):
        a, b = _catalog(sources)
        saved = []
        token = i18n._ACTIVE.set(lang)
        try:
            with a, b, \
                 mock.patch("app.patient_web.site_catalog._service_by_id", return_value=dict(_SVC)), \
                 mock.patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
                 mock.patch("app.patient_web.catalog.center_animals", return_value=False), \
                 mock.patch.object(chat_tools.chat_store, "get_user",
                                   return_value={"nombre": "Ana", "apellido": "Prueba"}), \
                 mock.patch.object(chat_tools.chat_store, "chat_save_message",
                                   side_effect=lambda *x: saved.append(x)):
                out = chat_tools._tool_request(
                    {"dni": "99000001"}, {"service_id": "nutri", "date": day.isoformat(), "time": hour},
                    chat_tools.ToolInvocation(channel="web", conversation_key="k", language=lang))
        finally:
            i18n._ACTIVE.reset(token)
        self.assertTrue(out["confirmation_required"])
        self.assertTrue(saved)
        return out["nota"]

    def test_a_dated_opening_says_its_hours_before_asking(self):
        nota = self._proposal(_EXTRA_DAY, "08:00")
        self.assertIn("08:00", nota)
        self.assertIn("12:00", nota)
        self.assertIn("fuera del horario habitual", nota)
        self.assertLess(nota.index("12:00"), nota.index("Confirmar"))
        self.assertLess(nota.index("fuera del horario habitual"), nota.index("¿"))

    def test_an_hour_inside_the_usual_ones_asks_as_before(self):
        for day, hour in ((_EXTRA_DAY, "15:20"), (_REGULAR_DAY, "13:00")):
            with self.subTest(day=day, hour=hour):
                self.assertNotIn("fuera del horario habitual", self._proposal(day, hour))

    def test_in_english_the_sentence_is_english(self):
        nota = self._proposal(_EXTRA_DAY, "08:00", lang="en")
        self.assertNotIn("fuera del horario habitual", nota)
        self.assertIn(i18n.t_or("ai.booking.proposal_extra_day", "", "en",
                                hours="08:00–12:00, 13:00–15:30"), nota)

    def test_the_hours_said_are_the_whole_days(self):
        # two dated openings and the weekly band: all three, not the first one
        dos = dict(_SRC, excepciones=[
            {"tipo": "extra", "fecha": _EXTRA_DAY.isoformat(), "desde": a, "hasta": b}
            for a, b in (("08:00", "10:00"), ("17:00", "19:00"))])
        nota = self._proposal(_EXTRA_DAY, "17:20", sources=[dos])
        self.assertIn("08:00–10:00, 13:00–15:30, 17:00–19:00", nota)


class LasReglasDelAsistente(unittest.TestCase):
    """The two rules of round 25 are code, not editable prose: an installation
    whose staff rewrote the assistant's instructions still gets them."""

    CAMPOS = ("horario_del_dia", "fecha_extra", "fechas_extra", "horario_de_turnos")

    def _prompt(self, overrides):
        from app.ai import prompts
        from app.modules.chat import chat_agent
        with mock.patch.object(prompts, "_overrides", return_value=overrides):
            try:
                return chat_agent._system_prompt({"dni": "1"})
            finally:
                prompts.invalidate_cache()

    def test_the_shipped_prompt_tells_to_say_the_days_hours_and_answer_first(self):
        texto = self._prompt({})
        for campo in self.CAMPOS:
            self.assertIn(campo, texto)
        self.assertIn("leaves nothing unanswered", texto)

    def test_a_staff_edited_prompt_keeps_both_rules(self):
        texto = self._prompt({"chat_sistema": {
            "clave": "chat_sistema", "texto_en": "Be kind and brief.",
            "texto_es": "Sé amable y breve.", "editado": True}})
        self.assertIn("Be kind and brief.", texto)
        for campo in self.CAMPOS:
            self.assertIn(campo, texto)
        self.assertIn("leaves nothing unanswered", texto)

    def test_the_rules_are_said_once_not_also_in_the_editable_text(self):
        from app.ai import prompts
        self.assertNotIn("horario_del_dia", prompts._EN_CHAT_SYSTEM)
        self.assertEqual(self._prompt({}).count("leaves nothing unanswered"), 1)


if __name__ == "__main__":
    unittest.main()
