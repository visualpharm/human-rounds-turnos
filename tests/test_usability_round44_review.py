"""Code review of usability round 44: the chat.

Review 2: a service that needs a medical order, with no free slot and an
agenda that opens later, told the model when turnos open but dropped «requiere
orden médica» from the note — the `habilita` branch replaced it. The order
requirement now stays in that answer.

Review 6 (nit/perf): every row of a search carried `preparacion` — a larger
model input and a preparation lookup per row. The guide now rides only on the
row the model answers about: the single-service answer
(`available_appointments`) and the first row of a search.

Review 3 («the opening date is service-wide»): not real — one service entry
is one centre (every agenda of it is at the service's centre,
`schedule_policy.doctor_own_agendas`), and the chat's slot list is
service-wide too, so the sentence is the page's any-doctor block; pinned
below so it cannot drift from the page.

Every day is computed from today, never a fixed date.
"""
import unittest
from unittest import mock

import _env  # noqa: E402,F401
import test_usability_round44_chat as r44  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import site_catalog  # noqa: E402

setUpModule = r44.setUpModule
tearDownModule = r44.tearDownModule

GINE = r44.GINE
INFANTO = "ginecologia-infanto-juvenil-riverside"


class Review2_TheOrderStaysWithTheOpening(r44._Round44):

    def setUp(self):
        super().setUp()
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud_con_orden",
                    "agenda": {"dias": [r44._agenda_day(self.dia)], "desde": "08:00", "hasta": "12:00",
                               "cada_min": 20, "dias_anticipacion": 1}})

    def test_the_no_slots_answer_keeps_the_order_requirement(self):
        out = chat_tools._tool_slots(self.usuario, {"service_id": GINE}, chat_tools.ToolInvocation(language="es"))
        self.assertIn("se habilitan", out.get("habilita") or "", out)
        self.assertTrue(out.get("requiere_orden"), out)
        self.assertIn("orden médica", out.get("nota") or "", out)

    def test_the_model_sees_both(self):
        self._say_turn(r44.C4_PEDIDO, _call("available_appointments", service_id=GINE),
                       _say("Ginecología no tiene horarios libres por ahora."))
        visto = self.model.vistos[-1]
        self.assertIn("se habilitan", visto)
        self.assertIn("orden médica", visto)


class Review6_TheGuideRidesOnlyOnTheRowAnswered(r44._Round44):

    def setUp(self):
        super().setUp()
        agenda = {"dias": [r44._agenda_day(self.dia)], "desde": "08:00", "hasta": "12:00",
                  "cada_min": 20, "dias_anticipacion": 1}
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud",
                    "agenda": agenda},
                   {"id": INFANTO, "nombre": "Ginecología infanto juvenil", "centro": "riverside",
                    "modo": "solicitud", "agenda": agenda})

    def _buscar(self):
        return chat_tools._tool_search(self.usuario, {"query": "ginecología"},
                                       chat_tools.ToolInvocation(language="es"))

    def test_only_the_first_row_of_a_search_carries_it(self):
        filas = self._buscar()["resultados"]
        self.assertGreaterEqual(len(filas), 2, filas)
        self.assertIn("preparacion", filas[0])
        self.assertTrue(all("preparacion" not in f for f in filas[1:]), filas)

    def test_one_lookup_per_search(self):
        real = chat_tools._preparacion_de
        with mock.patch.object(chat_tools, "_preparacion_de", side_effect=real) as visto:
            self._buscar()
        self.assertEqual(visto.call_count, 1)

    def test_the_single_service_answer_carries_it(self):
        out = chat_tools._tool_slots(self.usuario, {"service_id": INFANTO},
                                     chat_tools.ToolInvocation(language="es"))
        self.assertIn("preparacion", out)


class Review3_TheOpeningIsThePagesAnyDoctorBlock(r44._Round44):

    def test_the_chat_sentence_is_the_any_doctor_blocks(self):
        from app.modules.chat import chat_opening
        from app.patient_web import site_slot_lines
        s = site_catalog._service_by_id(GINE)
        linea = site_slot_lines._next_day_line(s, {"medico_id": None, "turnos": []})
        self.assertTrue(linea, "the page's any-doctor block names the opening")
        self.assertEqual(chat_opening.service_opens(s, "es"), linea["abre"])


if __name__ == "__main__":
    unittest.main()
