"""Code review of round 39: the findings, each pinned.

1. A patient who, on a service page, asked for ANOTHER service («¿y
   cardiología el jueves 10?» on the Kinesiología page) was sent back to the
   page's service on the next message that named none: the slot search was
   on Cardiología, so «the conversation's service» equalled the model's and
   the page won again. The choice made on the page is kept with the search
   (`chat_slot_state`, the page it was made on) and the page stops
   redirecting after it; the model is told so.
2. The code's own search for a fixed service — the next times of a
   confirmed time that is gone (`slot_gone_remedy`) — was redirected to the
   page's service: such a call names its service and is never redirected.
4. An extra date that cannot be told to one service (an untagged extra in an
   agenda whose bands carry two services) read «El <día> <who> no atiende.»:
   now it says nothing.
5. The cancel answer named an approved turno already past.
6. Each window of each day read the whole catalog again: one id → service
   map per call.
7. A weekday the person works elsewhere that is a site holiday read «no hay
   turnos para pedir»: it says it is a holiday, as the own agenda's days do.
8. The cancel answer named a person in their care by the raw first word of
   the name (a shouted «MATEO»): written as the rest of the site writes it.
9. The no-order line ended with an action link («Sacar turno con Medicina
   General») after the sentence: the destination's name in the sentence is
   the link.
"""
import datetime
import re
import unittest
from unittest import mock

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round39_calendar as r39cal  # noqa: E402
import test_usability_round39_chat as r39c  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_slots, i18n, pack_l10n  # noqa: E402
from app.modules.chat import chat_page, chat_slot_state, chat_tools  # noqa: E402
from app.modules.turnos import site_holidays  # noqa: E402
from app.patient_web import site_availability, site_catalog, site_page_service, site_slot_lines  # noqa: E402

_db = r31._db
CARDIO, KINE = r39c.CARDIO, r39c.KINE


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


# ---- 1, 2: the page and the service the patient chose ------------------------------

class F1AServiceChosenOnThePageIsKept(r39c._Round39):

    def _cardio_on_kine(self):
        out = self._turn_on({"servicio_id": KINE},
                            "¿y cardiología el jueves " + str(self.jueves.day) + "?",
                            _call("available_appointments", service_id=CARDIO),
                            _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_the_next_message_without_a_service_stays_on_the_chosen_one(self):
        self._cardio_on_kine()
        out = self._turn_on({"servicio_id": KINE}, "¿y el jueves " + str(self.jueves.day) + " a la mañana?",
                            _call("available_appointments", service_id=CARDIO),
                            _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_a_call_without_a_service_is_the_chosen_one(self):
        self._cardio_on_kine()
        out = self._turn_on({"servicio_id": KINE}, "¿y el jueves " + str(self.jueves.day) + " a la mañana?",
                            _call("available_appointments"),
                            _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_the_model_is_told_the_choice(self):
        self._cardio_on_kine()
        self._turn_on({"servicio_id": KINE}, "¿y el jueves " + str(self.jueves.day) + " a la mañana?",
                      _call("available_appointments", service_id=CARDIO),
                      _say("Estos son los horarios:"))
        visto = self.model.vistos[-2]
        self.assertNotIn("even when the conversation so far was about another one", visto)
        self.assertIn("service_id " + CARDIO, visto)

    def test_a_conversation_from_elsewhere_still_gives_way_to_the_page(self):
        # round 39, D1 unchanged: the session's service was not chosen on this
        # page. A message with no day, so the model's call is what
        # `chat_page.subject` redirects (code review of round 40, 8)
        self._cardio_first()
        with mock.patch.object(chat_page, "subject", wraps=chat_page.subject) as espia:
            out = self._turn_on({"servicio_id": KINE}, "¿qué turnos hay?",
                                _call("available_appointments", service_id=CARDIO),
                                _say("Estos son los horarios:"))
        self.assertTrue(espia.called)
        self.assertEqual({t.get("nombre") for t in out.get("turnos") or []}, {"Kinesiología"}, out)


class F2TheCodesOwnFixedServiceIsNotRedirected(r39c._Round39):

    def test_the_next_times_of_a_gone_confirmed_time_are_of_its_service(self):
        self._cardio_first()
        gone = {"service_id": CARDIO, "dia": self.jueves.isoformat(), "hora": "07:00"}
        with chat_page.turn({"servicio_id": KINE}), \
                chat_slot_state.turn("sí", "web", self.clave):
            _texto, libres = chat_tools.slot_gone_remedy(self.usuario, gone, "es")
        self.assertTrue((libres or {}).get("turnos"), libres)
        self.assertEqual(libres.get("nombre"), "Cardiología", libres)
        self.assertTrue(all("/service/" + CARDIO + "/" in t["href"] for t in libres["turnos"]))


# ---- 5, 8: the cancel answer ---------------------------------------------------------

class F5F8TheCancelAnswer(r39c._Round39):

    def test_a_past_approved_turno_is_not_named(self):
        rid = self._turno(CARDIO, "hospital", -2, "09:40")
        out = self._say_turn("Cancelá el turno", _call("cancel_request", id=rid))
        self.assertNotIn("Cardiología", out["texto"])
        self.assertNotIn("09:40", out["texto"])

    def test_a_shouted_name_in_their_care_is_written_properly(self):
        hijo = dict(r31.CHILD, nombre="MATEO JOSÉ", apellido="RONDA")
        db_slots.save_dependent(self.usuario["dni"], hijo["dni"], hijo["nombre"], hijo["apellido"],
                                hijo["nacimiento"], hijo["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, self.usuario["dni"], hijo["dni"])
        rid = self._turno(KINE, "caps-norte", 9, "08:30", quien=hijo, solicitante=self.usuario["dni"])
        out = self._say_turn("Cancelá el turno de mi hijo", _call("cancel_request", id=rid))
        self.assertIn("el turno de Mateo de Kinesiología", out["texto"])
        self.assertNotIn("MATEO", out["texto"])


# ---- 4, 6, 7: the calendar's days of a named person --------------------------------

_SVC_Z = {"id": "nutricion-y", "nombre": "Nutrición", "centro": "hospital-y", "modo": "turno"}


def _doctor_two_tags():
    """Ana Ruiz's agenda at the hospital carries two services' bands, and an
    untagged extra Monday that cannot be told to either."""
    doc = r39cal._doctor()
    doc["servicios"] = doc["servicios"] + ["nutricion-y"]
    doc["centros"][1]["franjas"].append({"dias": [2], "desde": "08:00", "hasta": "10:00",
                                         "cada_min": 20, "servicio": "nutricion-y"})
    return doc


class _Calendar(r39cal._Bound):
    def setUp(self):
        super().setUp()
        servicios = [dict(s) for s in (r39cal._SVC_X, r39cal._SVC_Y, _SVC_Z)]
        por_id = {s["id"]: s for s in servicios}
        for target, name, kw in ((site_catalog, "_services", {"return_value": servicios}),
                                 (site_catalog, "_service_by_id", {"side_effect": por_id.get})):
            patcher = mock.patch.object(target, name, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)


class F4AnUnattributedExtraDateSaysNothing(_Calendar):
    doctor = _doctor_two_tags()

    def test_no_no_atiende_on_the_unattributed_extra_monday(self):
        dias = self.dias()
        self.assertNotIn(r39cal._day(7), dias, dias.get(r39cal._day(7)))

    def test_a_tagged_day_still_says_where(self):
        self.assertIn("Ana Ruiz atiende Nutrición en Hospital Y", self.dias()[r39cal._day(1)]["texto"])


class F7AHolidayOfAWeekdayWorkedElsewhere(_Calendar):

    def test_it_says_holiday(self):
        viernes = r39cal._day(4)
        patcher = mock.patch.object(site_holidays, "by_date", return_value={viernes: "Día de prueba"})
        patcher.start()
        self.addCleanup(patcher.stop)
        dia = self.dias()[viernes]
        self.assertEqual(dia["estado"], "feriado", dia)
        self.assertIn("es feriado", dia["texto"])


class F6TheCatalogIsReadOncePerPerson(unittest.TestCase):

    def test_one_catalog_read(self):
        servicios = [dict(s) for s in (r39cal._SVC_X, r39cal._SVC_Y, _SVC_Z)]
        with mock.patch.object(site_availability, "_doctor_for_ref", return_value=_doctor_two_tags()), \
                mock.patch.object(site_holidays, "by_date", return_value={}), \
                mock.patch.object(pack_l10n, "center_name",
                                  side_effect=lambda slug, lang=None: r39cal._CENTROS.get(slug, "")), \
                mock.patch.object(site_catalog, "_services", return_value=servicios) as leido:
            hoy = r39cal._LUNES.date()
            out = site_slot_lines._person_week(dict(r39cal._SVC_X), "ana-ruiz", hoy,
                                               (hoy + datetime.timedelta(days=21)).isoformat())
        self.assertTrue(out["otro"])
        self.assertEqual(leido.call_count, 1)


# ---- 9: the no-order line links the destination's name -----------------------------

def _svc_con_orden():
    return next((s for s in site_catalog._services()
                 if s.get("modo") == "solicitud_con_orden" and not site_availability._is_clinical(s)), None)


def _how_it_works(html):
    m = re.search(r'<div class="cartel">.*?</div></div>', html, re.S)
    return m.group(0) if m else ""


class F9TheNoOrderLineLinksTheName(unittest.TestCase):
    def _block(self, lang):
        s = _svc_con_orden()
        self.assertIsNotNone(s)
        _, token = i18n.bind_lang(lang)
        try:
            return _how_it_works(site_page_service._page_service(s["id"]).decode()), \
                site_page_service.referral_doctors_href(s)
        finally:
            i18n.unbind(token)

    def test_spanish(self):
        bloque, href = self._block("es")
        self.assertIn(f'Te la da un médico de <a href="{href}">Medicina General</a>.', bloque)
        self.assertNotIn("Sacar turno con", bloque)

    def test_english(self):
        bloque, href = self._block("en")
        self.assertIn(f'<a href="{href}">General Medicine</a>', bloque)
        self.assertNotIn("Book with", bloque)


if __name__ == "__main__":
    unittest.main()
