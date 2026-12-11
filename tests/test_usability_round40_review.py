"""Code review of round 40: the findings, each pinned.

1. A service the patient chose on a service page («¿hay turnos de
   nutrición?» on the Traumatología page) was kept only while the slot
   search was fresh (ten minutes), while the cards shown counted as «the
   conversation's service» however old: twelve minutes later «¿y el lunes?»
   on the same page was answered with Traumatología. Cards shown on the page
   the message is written on are no conversation from elsewhere, and the
   choice they show stands with them, without a time limit
   (`chat_page.turn`, `_conversation_services`).
2. «Quiero cancelar mi turno del 9 de diciembre» on a page after a
   conversation about another service was answered with free slots: the
   held-turno guard read weekdays only (`chat_tools.about_a_held_turno`
   reads dates too).
3. A statement naming a weekday («Desde el lunes me duele mucho la
   rodilla.») was answered with slot cards: the code answers the page's day
   only when the message asks for slots — the clause naming the day is a
   question, or the message carries the agent's slot-request signal.
5. A one-word answer clause («No, de lunes a viernes de 8 a 12.») went with
   the hours it led: a yes or a no stays (`chat_facts._cut_hours`).
9. The study page's «Dónde te lo hacés» list had its title and row link
   swapped: the title was Spanish in every language and the row link a
   translated sentence, so a row opened nothing outside Spanish.

Findings 4, 6 and 7 (the home search) are pinned in
tests/usability-round40-review-search.test.mjs; finding 8 in the round-39
D1 tests themselves.
"""
import json
import re
import unittest
from datetime import timedelta
from unittest import mock
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round40_chat as r40  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_facts, chat_tools  # noqa: E402
from app.patient_web import site_catalog, site_studies  # noqa: E402

_db = r40._db
NUTRI, TRAUMA = r40.NUTRI, r40.TRAUMA


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _nombres(out):
    return {t.get("nombre") for t in out.get("turnos") or []}


# ---- 1: a choice made on the page outlives the search ---------------------------------

class F1TheChoiceOnThePageHasNoTimeLimit(r40._Round40):

    def _nutri_on_trauma(self):
        out = self._turn_on({"servicio_id": TRAUMA}, "¿Hay turnos de nutrición?",
                            _call("available_appointments", service_id=NUTRI),
                            _say("Estos son los horarios de Nutrición:"))
        self.assertEqual(_nombres(out), {"Nutrición"}, out)

    def _later(self):
        ahora = chat_tools.clock_time() + 12 * 60
        return patch.object(chat_tools, "clock_time", return_value=ahora)

    def test_twelve_minutes_later_the_page_does_not_take_it_back(self):
        self._nutri_on_trauma()
        with self._later():
            out = self._turn_free({"servicio_id": TRAUMA}, "¿y el lunes?",
                                  _call("available_appointments", service_id=NUTRI),
                                  _say("Estos son los horarios:"))
        self.assertEqual(_nombres(out), {"Nutrición"}, out.get("turnos"))

    def test_a_search_with_no_service_is_still_the_choice(self):
        self._nutri_on_trauma()
        with self._later():
            out = self._turn_on({"servicio_id": TRAUMA}, "¿qué otros turnos hay?",
                                _call("available_appointments"),
                                _say("Estos son los horarios:"))
        self.assertEqual(_nombres(out), {"Nutrición"}, out.get("turnos"))

    def test_cards_shown_on_another_page_still_give_way(self):
        # round 40, J1 unchanged: the cards of the home page are a
        # conversation from elsewhere
        self._nutri_hours_on_home()
        with self._later():
            out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(),
                                  _call("available_appointments", service_id=NUTRI),
                                  _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)


# ---- 2: a date of a turno held -------------------------------------------------------

class F2ADateOfATurnoHeld(r40._Round40):

    def _held(self):
        self._nutri_hours_on_home()
        dias = 9
        self._turno(NUTRI, "caps-norte", dias, "09:00")
        d = (self.hoy + timedelta(days=dias)).date()
        return str(d.day) + " de " + i18n.t("date.month_full." + str(d.month), "es")

    def test_cancel_my_turno_of_a_date_goes_to_the_model(self):
        fecha = self._held()
        out = self._turn_on({"servicio_id": TRAUMA}, "Quiero cancelar mi turno del " + fecha,
                            _say("¿Cuál turno querés cancelar?"))
        self.assertFalse(out.get("turnos"), out.get("turnos"))

    def test_the_date_of_a_turno_held_without_a_possessive(self):
        fecha = self._held()
        out = self._turn_on({"servicio_id": TRAUMA}, "¿Qué tengo que llevar el " + fecha + "?",
                            _say("Llevá tu DNI."))
        self.assertFalse(out.get("turnos"), out.get("turnos"))

    def test_the_guard_reads_the_date(self):
        fecha = self._held()
        self.assertTrue(chat_tools.about_a_held_turno(self.usuario, "Cancelá el turno del " + fecha, TRAUMA))
        self.assertFalse(chat_tools.about_a_held_turno(self.usuario, "¿hay algo el " + fecha + "?", NUTRI))


# ---- 3: only a message that asks for slots -------------------------------------------

class F3OnlyAQuestionForSlots(r40._Round40):

    def test_a_statement_of_symptoms_goes_to_the_model(self):
        # the review's own sentence opens with «Desde», an hours word
        # (`asks_something_else_that_day`) that already sent it to the model;
        # the same statement without it did not
        for texto in ("Desde el lunes me duele mucho la rodilla.",
                      "El lunes me caí y me duele mucho la rodilla."):
            with self.subTest(texto=texto):
                self.clave = "r40-review-" + str(len(texto))
                self._nutri_hours_on_home()
                out = self._turn_on({"servicio_id": TRAUMA}, texto,
                                    _say("¿Te golpeaste? Contame un poco más."))
                self.assertFalse(out.get("turnos"), out.get("turnos"))

    def test_a_request_for_a_turno_that_day_is_answered_by_the_code(self):
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": TRAUMA},
                              "Quiero un turno para el miércoles " + str(self.miercoles.day),
                              _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)
        self.assertEqual(len(self.model.guion), 1, "the model was asked")

    def test_a_question_naming_the_day_is_answered_by_the_code(self):
        self._nutri_hours_on_home()
        out = self._turn_free({"servicio_id": TRAUMA}, self._pregunta(), _say("Estos son los horarios:"))
        self._assert_trauma_that_day(out)
        self.assertEqual(len(self.model.guion), 1, "the model was asked")


# ---- 5: a yes or a no stays ----------------------------------------------------------

class F5AYesOrANoStays(unittest.TestCase):

    def test_a_no_stays(self):
        self.assertEqual(chat_facts._cut_hours("No, de lunes a viernes de 8 a 12.", False), "No.")

    def test_a_yes_stays(self):
        self.assertEqual(chat_facts._cut_hours("Sí, los lunes de 8 a 12.", False), "Sí.")
        self.assertEqual(chat_facts._cut_hours("Yes, on Mondays from 8 to 12.", False), "Yes.")

    def test_a_connector_still_goes(self):
        self.assertEqual(chat_facts._cut_hours("Además, el lunes 21 de diciembre, de 8 a 12.", False), "")


# ---- 9: the study page's list --------------------------------------------------------

def _payload(html):
    html = html.decode() if isinstance(html, bytes) else html
    (m,) = re.findall(r'<script type="application/json" class="lst-data">(.*?)</script>', html, re.S)
    return json.loads(m)


class F9TheStudysListLinksItsRows(unittest.TestCase):

    def _page(self, lang):
        s = {"id": "eco-a", "nombre": "Ecografía", "cluster": "diagnostico", "centro": "hospital", "modo": "solicitud"}
        _lang, token = i18n.bind_lang(lang)
        self.addCleanup(i18n.unbind, token)
        with mock.patch.object(site_catalog, "_cluster_by_id", return_value={"id": "diagnostico", "nombre": "Estudios"}), \
                mock.patch.object(site_catalog, "_services", return_value=[s]):
            return _payload(site_studies._page_study("diagnostico", "ecografia"))["options"]

    def test_in_english_and_italian_the_rows_link_and_the_title_is_translated(self):
        for lang in ("en", "it"):
            opts = self._page(lang)
            self.assertEqual(opts["rowHref"], "href", lang)
            self.assertEqual(opts["title"], i18n.t("page.study.where", lang), lang)
            self.assertNotEqual(opts["title"], "Dónde te lo hacés", lang)

    def test_in_spanish_the_title_is_the_sentence(self):
        opts = self._page("es")
        self.assertEqual(opts["rowHref"], "href")
        self.assertEqual(opts["title"], "Dónde te lo hacés")

    def test_the_service_pages_doctors_rank_by_popularity_in_every_language(self):
        # the same swap one list over: «Quién atiende» read its ranking mode
        # through a translation, so outside Spanish it ranked nothing
        from app.patient_web import site_listing, site_page_service
        for lang in ("en", "it", "es"):
            _lang, token = i18n.bind_lang(lang)
            try:
                with mock.patch.object(site_page_service, "service_doctors", return_value=([{"id": "d1"}], [])), \
                        mock.patch.object(site_listing, "canonical_doctors", return_value={}), \
                        mock.patch.object(site_listing, "_doctor_listing_row",
                                          return_value={"nombre": "Uno", "href": "/doctor/d1"}):
                    html, _script = site_page_service._service_request_doctors_html({"id": "s-" + lang})
            finally:
                i18n.unbind(token)
            self.assertEqual(_payload(html)["options"]["rank"], "popularidad", lang)


if __name__ == "__main__":
    unittest.main()
