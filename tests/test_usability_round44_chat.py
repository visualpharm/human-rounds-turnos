"""Usability round 44: the chat, replayed turn by turn (the harness of rounds 31-38).

E (c4): «control ginecológico … un viernes temprano» over a service with no
free slot whose agenda opens on Thursday. The chat offered to file the
request, the patient said yes, and the answer was «Elegí y confirmá el turno
en la página del servicio» over a page that said «No hay turnos disponibles ·
Se habilitan desde …». Now the search tells the model when turnos open and no
request offer; a request with no time over such a service is answered by the
code with the calendar's own sentence and the page's «Contanos tu caso» —
nothing is filed, nothing is promised.

F (c4): «¿qué tengo que llevar?» got «no tengo esa información» while the
service page listed «Qué llevar». The rows the chat reads now carry the very
guide the page renders (`site_preparation.service_prep`).

Every day is computed from today, never a fixed date.
"""
import json
import os
import unittest
from datetime import date, timedelta

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round37_chat as r37  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import clock as core_clock  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import catalog, site_base, site_catalog, site_preparation  # noqa: E402
from app.modules.turnos import slot_holds  # noqa: E402

_db = r31._db

GINE = "ginecologia-riverside"
C4_PEDIDO = ("Buenos días. Necesito un turno para mi control ginecológico anual en Valeria del Mar. "
             "Trabajo allí y me vendría bien un viernes temprano. ¿Podrían ofrecerme un horario, por favor?")
C4_SI = "Sí, por favor, pídalo para un viernes temprano."
C4_LLEVAR = ("Muchas gracias. Para el control ginecológico, ¿qué tengo que llevar? ¿Hay alguna "
             "preparación especial o tengo que ir de alguna manera en particular?")

GUIA = {"estudios": [{
    "id": "ginecologia", "nombre": "Ginecología",
    "match": ["ginecologia", "ginecologica", "ginecologico"],
    "resumen": "Anotá la fecha de tu última menstruación.",
    "ayuno": {"required": False, "horas": None, "agua_permitida": True, "nota": None},
    "traer": ["DNI", "Estudios ginecológicos anteriores"],
    "antes": ["Vení con ropa cómoda de dos piezas."],
    "no_preparation_needed": True}]}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _agenda_day(d):
    """The agenda's weekday number of date `d` (the agenda counts Sunday as 0)."""
    return (d.weekday() + 1) % 7


class _Round44(r37._Round37):
    clave = "r44-conv"

    def setUp(self):
        super().setUp()
        # one weekday four days ahead, a window of one day: no free slot
        # today, the agenda opens on a known date
        self.dia = core_clock.today() + timedelta(days=4)
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud",
                    "agenda": {"dias": [_agenda_day(self.dia)], "desde": "08:00", "hasta": "12:00",
                               "cada_min": 20, "dias_anticipacion": 1}})
        with open(os.path.join(self._tmp, "webdata", "estudios-preparacion.json"), "w", encoding="utf-8") as f:
            json.dump(GUIA, f)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        slot_holds.invalidate()

    def _filed(self):
        return [r for r in db_booking.list_by_dni(r31.PATIENT["dni"]) or []
                if str((r or {}).get("servicio_id")) == GINE]


# ---- E: no free slot, an agenda that opens later ---------------------------------------

class E_TheChatSaysWhenTurnosOpen(_Round44):

    def _buscar(self):
        return self._say_turn(C4_PEDIDO, _call("available_appointments", service_id=GINE),
                              _say("Ginecología no tiene horarios libres por ahora."))

    def test_the_search_carries_the_calendars_date_and_no_request_offer(self):
        self._buscar()
        visto = self.model.vistos[-1]
        self.assertIn("se habilitan", visto)
        self.assertIn(f"{self.dia.day} de", visto)
        self.assertNotIn("pedí el turno igual", visto)

    def test_a_request_with_no_time_gets_the_date_and_the_pages_way(self):
        self._buscar()
        out = self._say_turn(C4_SI, _call("request_appointment", service_id=GINE,
                                          preference="viernes temprano"))
        self.assertIn("se habilitan", out["texto"])
        self.assertIn(f"{self.dia.day} de", out["texto"])
        self.assertNotIn("Elegí y confirmá", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)
        enlaces = {e.get("label"): e.get("href") for e in out.get("enlaces") or []}
        self.assertEqual(enlaces.get("Contanos tu caso"), f"/service/{GINE}/book?slots=1", enlaces)
        # nothing was filed
        self.assertEqual(self._filed(), [], "no request is filed")

    def test_the_sentence_is_the_calendars(self):
        from app.modules.chat import chat_opening
        from app.patient_web import site_availability, site_slot_lines
        s = site_catalog._service_by_id(GINE)
        ap = site_availability._next_opening(s, None, None, with_day=True)
        self.assertEqual(ap.get("estado"), "fecha", ap)
        self.assertEqual(chat_opening.service_opens(s, "es"),
                         site_slot_lines._opens_text(ap["para"], ap["dia"], ap.get("hora") or None))

    def test_a_service_with_free_slots_keeps_its_proposal(self):
        self._solo({"id": GINE, "nombre": "Ginecología", "centro": "riverside", "modo": "solicitud",
                    "agenda": r37._TODA_LA_SEMANA})
        out = chat_tools._tool_request(self.usuario, {"service_id": GINE, "preference": "viernes"},
                                       chat_tools.ToolInvocation(language="es"))
        self.assertNotIn("habilita", out)
        self.assertTrue(out.get("confirmation_required"), out)


# ---- F: what to bring is the page's guide ----------------------------------------------

class F_WhatToBringIsThePagesGuide(_Round44):

    def test_the_row_carries_the_pages_que_llevar(self):
        s = site_catalog._service_by_id(GINE)
        prep = site_preparation.service_prep(s)
        self.assertEqual(prep["traer"], ["DNI", "Estudios ginecológicos anteriores"])
        info = chat_tools._info_servicio(s, {}, lang="es")
        secciones = {x["titulo"]: x["items"] for x in info["preparacion"]["secciones"]}
        self.assertEqual(secciones.get("Qué llevar"), prep["traer"])
        self.assertEqual(secciones.get("Antes de venir"), ["Vení con ropa cómoda de dos piezas."])
        self.assertEqual(info["preparacion"].get("resumen"), "Anotá la fecha de tu última menstruación.")

    def test_the_model_sees_it_when_asked(self):
        self._say_turn(C4_LLEVAR, _call("search_services", query="ginecología"),
                       _say("Para el control llevá tu DNI."))
        visto = self.model.vistos[-1]
        self.assertIn("Qué llevar", visto)
        self.assertIn("Estudios ginecológicos anteriores", visto)

    def test_in_english_the_titles_are_english(self):
        s = site_catalog._service_by_id(GINE)
        info = chat_tools._info_servicio(s, {}, lang="en")
        titulos = [x["titulo"] for x in info["preparacion"]["secciones"]]
        self.assertIn("What to bring", titulos)

    def test_a_service_with_no_guide_has_none(self):
        s = dict(site_catalog._service_by_id(GINE), id="otro", nombre="Kinesiología")
        self.assertNotIn("preparacion", chat_tools._info_servicio(s, {}, lang="es"))


if __name__ == "__main__":
    unittest.main()
