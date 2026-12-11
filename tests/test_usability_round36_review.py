"""Code review of usability round 36: the ten findings, each pinned.

1/2/10. The walk-in service page names its next window («Próxima atención: …»)
   in the walk-in page itself, from the same reading the listing's cell makes
   (the service's closures and the doctors' leave included), under the week
   with the week block's own note class.
3. «el primero» is a slot request only when it stands for one: «Es la primera
   vez que voy» and «el primero no me sirve» are no first-slot search.
4. The search's own cards read the message's weekday and «el primero» with the
   availability answer's gate: no whole week under a Tuesday or a first slot.
5. Every request service that confirms itself gets the sign's own sentence,
   by the booking's one rule (`site_availability.confirms_itself`).
6. A model's sentence names a day no card shows only by a number read as a
   date, its month and weekday compared too.
7. The topic gate's catalog check matches whole catalog words, not stems.
8. Two groups of a walk-in sign both open now are two windows.
(9 is a CSS rule: tests/usability-round36-review-launcher.test.mjs.)
"""

import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
import test_usability_round35_chat as r35  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import i18n, tz  # noqa: E402

_db = r31._db
_semana = r34._semana
_dias = r34._dias


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _cards(out):
    return {(str(t.get("dia") or "")[:10], str(t.get("hora") or "")[:5]) for t in out.get("turnos") or []}


# ---- findings 1, 2, 10: the walk-in service page ------------------------------------------

_J4_HORARIO = ("Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); "
               "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h")
_J4_CLOSED = frozenset({"2026-12-07", "2026-12-08"})
_CENTROS = {"centros": [{"slug": "caps-ostende", "name": "CAPS Ostende", "address": "Avenida 3 200"}]}
_SERVICIOS = {"servicios": [
    {"id": "odonto-r", "nombre": "Odontología", "centro": "caps-ostende", "modo": "walkin",
     "horario": _J4_HORARIO},
    {"id": "clinica-r", "nombre": "Clínica médica", "centro": "caps-ostende", "modo": "walkin",
     "horario": "Lunes a viernes de 8 a 12 h",
     "excepciones": [{"tipo": "cerrado", "fecha": "2026-12-04"}]},
    {"id": "cerrada-r", "nombre": "Nutrición", "centro": "caps-ostende", "modo": "walkin",
     "horario": "Lunes a viernes de 8 a 12 h",
     "announcement": {"closed": True, "title": "Cerrado", "body": "No se atiende por ahora."}},
]}


def _at(y, m, d, hh, mm=0):
    return datetime.datetime(y, m, d, hh, mm, tzinfo=tz.tzinfo())


class TheWalkInPageNamesItsNextWindow(unittest.TestCase):
    def setUp(self):
        from app.patient_web import catalog, site_base
        self._tmp = tempfile.mkdtemp(prefix="r36-review-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": []})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(site_base._CACHE.clear)
        self.addCleanup(catalog._JSON_CACHE.clear)
        self.addCleanup(catalog.invalidate)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def _page(self, sid, now, closed=frozenset()):
        from app.patient_web import site_base, site_page_service
        from app.patient_web import site_listing_render as R
        with mock.patch.object(site_base, "_now_art", return_value=now), \
                mock.patch.object(R, "closed_days", return_value=closed):
            return site_page_service._page_service(sid).decode()

    @staticmethod
    def _line(page):
        m = re.search(r'<p class="([^"]*)">(Próxima atención:[^<]*)</p>', page)
        return m and (m.group(1), m.group(2))

    def test_finding_1_the_walk_in_page_itself_names_the_next_windows(self):
        page = self._page("odonto-r", _at(2026, 12, 4, 2, 36), _J4_CLOSED)
        linea = self._line(page)
        self.assertTrue(linea, "the walk-in page names no next window")
        self.assertIn("Mié 9 de 8 a 11:30 (odontopediatría)", linea[1])
        # under the week, inside «Dónde se atiende»
        self.assertLess(page.index('class="svc-hours"'), page.index(linea[1]))

    def test_finding_1_a_closed_service_names_no_window(self):
        page = self._page("cerrada-r", _at(2026, 12, 3, 20))
        self.assertFalse(self._line(page))

    def test_finding_2_the_services_closure_is_no_next_window(self):
        # Thursday 3 December, 20:00: the service is closed on Friday 4
        page = self._page("clinica-r", _at(2026, 12, 3, 20))
        linea = self._line(page)
        self.assertTrue(linea, "the walk-in page names no next window")
        # Friday 4 is named closed, never as the next window (round 37, J8:
        # the closed day the next regular window falls on is said first)
        self.assertIn("Mañana, viernes 4 cerrado; Lun 7 de 8 a 12", linea[1])
        self.assertNotIn("viernes 4, de", linea[1])
        self.assertNotIn("Vie 4", linea[1])

    def test_finding_2_the_page_and_the_listing_read_one_state(self):
        from app.patient_web import site_availability, site_base, site_catalog
        from app.patient_web import site_listing_render as R
        s = site_catalog._service_by_id("clinica-r")
        with mock.patch.object(site_base, "_now_art", return_value=_at(2026, 12, 3, 20)), \
                mock.patch.object(R, "closed_days", return_value=frozenset()):
            w = site_availability.walkin_reading(s)
            cell = site_availability._walkin_cell(s)
            listing = R.walkin_state(cell["horario"], off=cell.get("cerrado") or ())
        self.assertEqual(w, listing)

    def test_finding_10_the_line_wears_a_class_the_page_styles(self):
        page = self._page("odonto-r", _at(2026, 12, 4, 2, 36), _J4_CLOSED)
        linea = self._line(page)
        self.assertTrue(linea)
        clase = linea[0].split()[0]
        self.assertRegex(page, r"\." + re.escape(clase) + r"\s*\{")


# ---- finding 5: the sign of a request service that confirms itself ------------------------

_J8_CARTEL = "Pedí tu turno acá y el hospital te lo confirma. Se atiende: con turno, según agenda."


class EveryServiceThatConfirmsItselfSaysSo(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def test_a_referral_request_that_confirms_itself(self):
        from app.patient_web import site_page_service as P
        s = {"id": "eco-r", "nombre": "Ecografía", "centro": "hospital", "modo": "solicitud_con_orden",
             "cartel": _J8_CARTEL, "auto_confirmar": True}
        texto = P.cartel_text(s, semanal="")
        self.assertIn("queda confirmado", texto)
        self.assertNotIn("te lo confirma", texto)

    def test_the_page_and_the_booking_ask_one_rule(self):
        from app.modules.turnos import booking_create
        from app.patient_web import site_availability
        for s in ({"modo": "solicitud", "auto_confirmar": True}, {"modo": "solicitud"},
                  {"modo": "walkin", "apertura_mismo_dia": True}, {"modo": "walkin"}, {}):
            self.assertEqual(site_availability.confirms_itself(s), booking_create._confirms_itself(s), s)


# ---- finding 6: a day no card shows, read as a date ---------------------------------------

class ADayNoCardShowsIsADate(unittest.TestCase):
    CARDS = {datetime.date(2026, 12, 4), datetime.date(2026, 12, 7)}

    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def _named(self, frase):
        from app.modules.chat import chat_facts
        return chat_facts._names_a_day_not_shown(frase, self.CARDS)

    def test_another_month_is_another_day(self):
        self.assertTrue(self._named("El 4 de enero hay a las 9."))
        self.assertFalse(self._named("El 4 de diciembre hay a las 9."))

    def test_a_number_that_is_no_date_names_no_day(self):
        self.assertFalse(self._named("Llegá 15 minutos antes."))

    def test_a_weekday_and_its_number(self):
        self.assertTrue(self._named("Hay el martes 15."))
        self.assertFalse(self._named("Hay el lunes 7."))
        self.assertTrue(self._named("Hay el lunes 4."))      # the 4th the cards show is a Friday


# ---- finding 7: the topic gate's catalog words are whole words ----------------------------

class TheCatalogIsNamedByWholeWords(unittest.TestCase):
    ROWS = [{"id": "prog", "nombre": "Programa de salud sexual"}]

    def setUp(self):
        from app.modules.chat import chat_tools
        from app.patient_web import site_catalog
        for p in (mock.patch.object(site_catalog, "_services", side_effect=lambda localize=True: list(self.ROWS)),
                  mock.patch.object(chat_tools, "_centros_nombre", return_value={})):
            p.start()
            self.addCleanup(p.stop)

    def test_a_stem_is_no_service(self):
        from app.modules.chat import chat_agent
        self.assertTrue(chat_agent._out_of_scope("ayudame a programar un bot en python"))

    def test_the_services_word_is(self):
        from app.modules.chat import chat_tools
        self.assertTrue(chat_tools.names_the_catalog("busco el programa de salud sexual"))
        self.assertTrue(chat_tools.names_the_catalog("¿qué programas tienen?"))
        self.assertFalse(chat_tools.names_the_catalog("quiero programar en python"))


# ---- finding 8: two groups open now are two windows ---------------------------------------

class TwoOpenGroupsAreTwoWindows(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def test_the_childrens_window_open_now_stays(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state("Viernes de 8 a 12 h; Viernes de 9 a 11 h (odontopediatría)",
                           _at(2026, 12, 4, 10), frozenset())
        self.assertTrue(w["open"])
        self.assertIn("(odontopediatría)", w["texto"])

    def test_the_same_window_is_said_once(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state("Viernes de 8 a 12 h; Viernes de 8 a 12 h (odontopediatría)",
                           _at(2026, 12, 4, 10), frozenset())
        self.assertNotIn("(odontopediatría)", w["texto"])


# ---- finding 3: «el primero» only when it stands for a slot -------------------------------

class TheFirstStandsForASlot(unittest.TestCase):
    def test_a_first_visit_is_no_first_slot(self):
        from app.modules.chat import chat_slot_state as st
        self.assertFalse(st.first_named(
            "Es la primera vez que voy, ¿qué turnos hay la semana que viene a la tarde?", "es"))
        self.assertFalse(st.first_named("es la primera consulta que tengo", "es"))
        self.assertFalse(st.first_named("It is the first time I go, what is there next week?", "en"))

    def test_a_rejected_first_is_no_first_slot(self):
        from app.modules.chat import chat_slot_state as st
        self.assertFalse(st.first_named("el primero no me sirve, ¿hay otro?", "es"))
        self.assertFalse(st.first_named("The first one doesn't work for me", "en"))

    def test_the_first_slot_still_is(self):
        from app.modules.chat import chat_slot_state as st
        for frase in ("bueno dame el primero de la tarde del jueves", "¿la primera del jueves?",
                      "dame el primero", "el primero de la semana que viene", "no, dame el primero"):
            self.assertTrue(st.first_named(frase, "es"), frase)
        self.assertTrue(st.first_named("Can I have the earliest one on Thursday?", "en"))
        self.assertFalse(st.first_named("¿hay algo más temprano?", "es"))


# ---- findings 3 and 4 replayed: c5, Spanish, signed in --------------------------------------

_MAR_JUE_SAB = {"dias": [2, 4, 6], "desde": "08:30", "hasta": "11:30", "cada_min": 20}


class C5TheFirstAndTheTuesdayReplayed(r35._Round35):
    clave = "r36-review-conv"

    def setUp(self):
        super().setUp()
        self._centros([{"slug": "maternity", "name": "Maternity Center", "address": "Calle 2 200",
                        "phone": "011 4000-0003"}])
        self._solo({"id": "fono-maternity", "nombre": "Fonoaudiología", "centro": "maternity",
                    "modo": "solicitud", "agenda": _MAR_JUE_SAB})
        desde, _hasta = _semana("next_week")
        self.martes, self.jueves, self.sabado = (desde + timedelta(days=n) for n in (1, 3, 5))

    # finding 3
    def test_a_first_visit_lists_the_week(self):
        out = self._say_turn(
            "Es la primera vez que voy, ¿qué turnos hay la semana que viene a la tarde?",
            _call("available_appointments", service_id="fono-maternity"),
            _say("Estos son los horarios libres:"))
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertGreater(len(_dias(out)), 1, out.get("turnos"))

    def test_a_rejected_first_is_never_offered_again(self):
        out = self._say_turn("dame el primero de la semana que viene",
                             _call("available_appointments", service_id="fono-maternity"),
                             _say("El primero es el martes a las 08:30. ¿Te lo reservo?"))
        rechazado = (self.martes.isoformat(), "08:30")
        self.assertIn("slot=" + self.martes.isoformat() + "T08%3A30", out.get("human_confirmation") or "", out)
        out = self._say_turn("el primero no me sirve, ¿hay otro?",
                             _call("available_appointments", service_id="fono-maternity", otros=True),
                             _say("Estos son otros horarios:"))
        self.assertNotIn("slot=" + self.martes.isoformat() + "T08%3A30", out.get("human_confirmation") or "", out)
        self.assertNotIn(rechazado, _cards(out))
        self.assertTrue(out.get("turnos"), out)

    # finding 4
    def test_the_search_cards_answer_the_tuesday(self):
        out = self._say_turn("¿Hay turno el martes de la semana que viene?",
                             _call("search_services", query="fonoaudiología"),
                             _say("Estos son los horarios del martes:"))
        self.assertEqual(_dias(out), {self.martes}, out.get("turnos"))

    def test_the_search_cards_answer_the_first(self):
        out = self._say_turn("el primero de la semana que viene",
                             _call("search_services", query="fonoaudiología"),
                             _say("Este es el primer horario libre:"))
        self.assertEqual(_cards(out), {(self.martes.isoformat(), "08:30")}, out.get("turnos"))


if __name__ == "__main__":
    unittest.main()
