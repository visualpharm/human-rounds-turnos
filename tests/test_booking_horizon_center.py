"""The booking window per doctor AT a center: doctor-at-center -> doctor -> service -> site."""
import unittest
from datetime import datetime
from unittest.mock import patch

import _clock

from app.admin_panel import admin_content
from app.modules.turnos import booking_horizon as horizon
from app.patient_web import catalog

NOW = datetime(2026, 10, 13, 8)

# «Ecografía infantil» at the Hospital: the hospital asks for 14 days, the
# service says 31, the doctor 7 on their agenda, the site 21.
SERVICE = {"id": "eco-infantil", "centro": "hospital", "dias_anticipacion": 31}
DOCTOR = {
    "id": "doctor",
    "agenda": {"dias_anticipacion": 7},
    "dias_anticipacion": 9,
    "centros": [
        {"centro": "hospital", "dias_anticipacion": 14},
        {"centro": "caps-norte"},
    ],
}


class CenterWindowResolution(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(horizon.config, "get", return_value="21")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pediatric_ultrasound_at_the_hospital_is_14_days(self):
        self.assertEqual(horizon.days_for(SERVICE, DOCTOR), 14)

    def test_center_window_wins_over_every_other_level(self):
        self.assertEqual(horizon.days_for({"centro": "hospital", "dias_anticipacion": 31},
                                          {"centros": [{"centro": "hospital", "dias_anticipacion": 3}],
                                           "dias_anticipacion": 9}), 3)

    def test_a_center_without_a_window_falls_back_to_the_doctor(self):
        service = dict(SERVICE, centro="caps-norte")
        self.assertEqual(horizon.days_for(service, DOCTOR), 7)

    def test_a_center_the_doctor_does_not_attend_falls_back(self):
        service = dict(SERVICE, centro="elsewhere")
        self.assertEqual(horizon.days_for(service, DOCTOR), 7)

    def test_then_the_service_then_the_site(self):
        self.assertEqual(horizon.days_for(SERVICE, {"centros": [{"centro": "hospital"}]}), 31)
        self.assertEqual(horizon.days_for({"centro": "hospital"}, {"centros": [{"centro": "hospital"}]}), 21)

    def test_no_doctor_or_no_service_center_changes_nothing(self):
        self.assertEqual(horizon.days_for(SERVICE, None), 31)
        self.assertEqual(horizon.days_for({"dias_anticipacion": 31}, DOCTOR), 7)

    def test_invalid_center_window_is_ignored_and_big_ones_clamped(self):
        for bad in (0, -1, "", "no", None):
            doctor = {"centros": [{"centro": "hospital", "dias_anticipacion": bad}]}
            self.assertEqual(horizon.days_for(SERVICE, doctor), 31)
        doctor = {"centros": [{"centro": "hospital", "dias_anticipacion": 9999}]}
        self.assertEqual(horizon.days_for(SERVICE, doctor), 365)

    def test_allows_follows_the_center_window(self):
        # Opened the whole day: today + 13 is the last bookable day.
        self.assertTrue(horizon.allows("2026-10-26", SERVICE, DOCTOR, now=NOW))
        self.assertFalse(horizon.allows("2026-10-27", SERVICE, DOCTOR, now=NOW))
        self.assertTrue(horizon.allows("2026-10-27", SERVICE, None, now=NOW))

    def test_desk_still_sees_the_wide_window(self):
        with horizon.staff():
            self.assertEqual(horizon.available_days(SERVICE, DOCTOR, now=NOW), horizon.STAFF_DAYS)

    def test_check_slot_rejects_beyond_the_center_window(self):
        from app.modules.turnos import booking_limits
        from app.patient_web import catalog
        with patch.object(booking_limits, "_service_doc", return_value=SERVICE), \
             patch.object(catalog, "doctor_doc", return_value=DOCTOR):
            self.assertIsNone(horizon.check_slot("eco-infantil", "2026-10-26", "09:00", now=NOW, doctor_id="doctor"))
            rejected = horizon.check_slot("eco-infantil", "2026-10-27", "09:00", now=NOW, doctor_id="doctor")
        self.assertEqual(rejected["error"], "turno_fuera_de_anticipacion")

    def _check(self, hour, now=NOW, nearest=()):
        from app.modules.turnos import booking_limits, remedies
        with patch.object(booking_limits, "_service_doc", return_value=SERVICE), \
             patch.object(catalog, "doctor_doc", return_value=DOCTOR), \
             patch.object(remedies, "slots_for", return_value=list(nearest)):
            return horizon.check_slot("eco-infantil", "2026-10-13", hour, now=now, doctor_id="doctor")

    def test_check_slot_rejects_an_hour_of_today_that_already_passed(self):
        # NOW is 08:00 local: the day is inside the window, the moment decides.
        nearest = [{"dia": "2026-10-13", "hora": "08:20", "cuando": "Martes 13 de octubre, 08:20"}]
        self.assertIsNone(self._check("08:20", nearest=nearest))
        for hour in ("07:40", "08:00"):
            rejected = self._check(hour, nearest=nearest)
            self.assertEqual(rejected["error"], "turno_ya_paso")
            self.assertEqual(rejected["detalle"], "Ese horario ya pasó. El próximo libre: hoy, 08:20.")
            self.assertEqual(rejected["accion"]["url"], "/service/eco-infantil/book?slot=2026-10-13T08:20")
        with horizon.staff():   # the desk records what already happened
            self.assertIsNone(self._check("07:40", nearest=nearest))
        rejected = self._check("07:40")   # nothing free: the grid, never a dead end
        self.assertEqual((rejected["error"], rejected["accion"]["url"]),
                         ("turno_ya_paso", "/service/eco-infantil/book?slots=1"))
        self.assertTrue(rejected["detalle"])

    def test_the_moment_is_read_in_the_installation_timezone(self):
        # 02:30 UTC on the 14th is 23:30 of the 13th in Buenos Aires.
        from datetime import timezone
        utc = datetime(2026, 10, 14, 2, 30, tzinfo=timezone.utc)
        self.assertIsNone(self._check("23:40", now=utc))
        self.assertEqual(self._check("23:20", now=utc)["error"], "turno_ya_paso")

    def _beyond(self, doctor=DOCTOR, nearest=(), place="", offer_next=True):
        from app.modules.turnos import booking_limits, remedies
        from app.patient_web import site_centers
        with patch.object(booking_limits, "_service_doc", return_value=SERVICE), \
             patch.object(catalog, "doctor_doc", return_value=doctor), \
             patch.object(site_centers, "main_center_text", return_value=place), \
             patch.object(remedies, "slots_for", return_value=list(nearest)) as asked:
            out = horizon.check_slot("eco-infantil", "2026-10-27", "09:00", now=NOW,
                                     doctor_id="doctor", offer_next=offer_next)
        return out, asked

    def test_a_day_beyond_the_window_says_when_it_opens_and_the_next_free(self):
        # 14 days at the hospital: the 27th opens on the 14th (27 - 13).
        nearest = [{"dia": "2026-10-13", "hora": "08:20", "cuando": "Martes 13 de octubre, 08:20"}]
        rejected, _ = self._beyond(nearest=nearest, place="Hospital, Calle 1")
        self.assertEqual(rejected["error"], "turno_fuera_de_anticipacion")
        self.assertEqual(rejected["detalle"],
                         "Ese día todavía no se puede pedir: la agenda abre el miércoles 14. "
                         "El próximo libre: hoy, 08:20.")
        self.assertNotIn("otra persona", rejected["detalle"])
        self.assertEqual(rejected["accion"]["url"], "/service/eco-infantil/book?slot=2026-10-13T08:20")

    def test_the_opening_names_its_hour_when_the_agenda_opens_at_one(self):
        doctor = dict(DOCTOR, agenda={"dias_anticipacion": 7, "apertura_turnos": "07:00"})
        rejected, _ = self._beyond(doctor=doctor)
        self.assertTrue(rejected["detalle"].startswith(
            "Ese día todavía no se puede pedir: la agenda abre el miércoles 14 a las 07:00."), rejected)

    def test_nothing_free_keeps_the_grid_link_and_never_the_desk(self):
        rejected, _ = self._beyond(place="Hospital, Calle 1")
        self.assertEqual(rejected["detalle"],
                         "Ese día todavía no se puede pedir: la agenda abre el miércoles 14.")
        self.assertEqual(rejected["accion"]["url"], "/service/eco-infantil/book?slots=1")

    def test_a_reschedule_beyond_the_window_is_not_offered_a_new_request(self):
        rejected, asked = self._beyond(offer_next=False)
        asked.assert_not_called()
        self.assertEqual(rejected["accion"]["url"], "/service/eco-infantil/book?slots=1")

    def test_without_a_day_the_general_text_stays(self):
        from app.patient_web import site_centers
        with patch.object(site_centers, "main_center_text", return_value=""):
            rejected = horizon.rejection({"id": "eco-infantil"})
        self.assertIn("todavía no está habilitado", rejected["detalle"])

    def test_the_desk_is_not_told_the_patient_windows_opening(self):
        # Inside staff() the window is wider: the patient window's opening day
        # would be the wrong date, so the desk gets the general text.
        from app.patient_web import site_centers
        _clock.freeze(self, "2026-10-13T11:00:00Z")
        with patch.object(site_centers, "main_center_text", return_value=""), horizon.staff():
            rejected = horizon.rejection({"id": "eco-infantil"}, "2027-03-01")
        self.assertIn("todavía no está habilitado", rejected["detalle"])

    def test_a_reschedule_is_not_offered_the_link_of_a_new_request(self):
        from app.modules.turnos import remedies
        with patch.object(remedies, "slots_for", side_effect=AssertionError("not asked")):
            rejected = horizon.past_rejection({"id": "eco-infantil"}, offer_next=False)
        self.assertEqual((rejected["error"], rejected["accion"]["url"]),
                         ("turno_ya_paso", "/service/eco-infantil/book?slots=1"))


class OneTestOfAlreadyPassed(unittest.TestCase):
    """Every source of hours drops a passed hour through booking_horizon.elapsed,
    the same test check_slot refuses with; the grid tells how long it stays true."""

    def test_the_agenda_day_drops_the_hour_that_came(self):
        from app.patient_web import site_availability
        franjas = [{"dias": [2], "desde": "07:40", "hasta": "09:00", "cada_min": 20}]
        hours = site_availability._agenda_day_hours(franjas, [], NOW.date(), NOW)
        self.assertEqual(sorted(hours), ["08:20", "08:40"])
        with horizon.staff():   # the desk's grid reads the same clock
            self.assertEqual(sorted(site_availability._agenda_day_hours(franjas, [], NOW.date(), NOW)),
                             ["08:20", "08:40"])

    def test_the_next_slot_of_a_window_and_a_connector_value_agree(self):
        from app.patient_web import site_availability
        self.assertEqual(site_availability._next_in_window(NOW.date(), "07:40", "09:00", 20, NOW), 8 * 60 + 20)
        self.assertFalse(site_availability._is_future_slot("2026-10-13", "08:00", now=NOW))
        self.assertTrue(site_availability._is_future_slot("2026-10-13", "08:20", now=NOW))
        self.assertFalse(site_availability._is_future_slot("2026-10-13", "8h", now=NOW))

    def test_the_chat_offers_no_hour_of_today_that_passed(self):
        from app.modules.chat import chat_tools
        from app.patient_web import site_availability
        data = {"medicos": [{"turnos": [{"dia": "2026-10-13", "hora": "08:00"},
                                        {"dia": "2026-10-13", "hora": "08:20"}]}]}
        _clock.freeze(self, "2026-10-13T11:00:00Z")   # 08:00 in Buenos Aires
        with patch.object(site_availability, "_appointments_for_service", return_value=data):
            self.assertEqual(chat_tools._slots_de({"id": "x"}), [{"dia": "2026-10-13", "hora": "08:20"}])

    def test_a_grid_expires_when_its_earliest_hour_comes(self):
        slots = [{"dia": "2026-10-13", "hora": "09:00"}, {"dia": "2026-10-13", "hora": "08:20"}]
        self.assertEqual(horizon.expires_in(slots, NOW), 20 * 60 + 1)
        self.assertEqual(horizon.expires_in([{"dia": "2026-10-20", "hora": "09:00"}], NOW), horizon.GRID_MAX_AGE)
        self.assertEqual(horizon.expires_in([{"dia": "2026-10-13", "hora": "07:00"}], NOW), 1)
        self.assertIsNone(horizon.expires_in([], NOW))
        self.assertIsNone(horizon.expires_in([{"dia": "x", "hora": "y"}], NOW))

    def test_the_grid_answer_carries_its_shelf_life(self):
        from app.patient_web import patient_site_router as router
        grid = {"medicos": [{"medico": "A", "turnos": [{"dia": "2026-10-13", "hora": "08:20"}]}]}
        _clock.freeze(self, "2026-10-13T11:00:00Z")   # 08:00 in Buenos Aires
        with patch.object(router, "_service_slots_only", return_value=grid):
            out = router._service_slots_sync("eco", None, None, None)
        self.assertEqual(out["refrescar_en"], 20 * 60 + 1)
        self.assertEqual(out["medicos"], grid["medicos"])


class TheNextFreeSlotReadsInsideTheSentence(unittest.TestCase):
    """«El próximo libre: hoy, 17:00» — after the colon the day is lowercase,
    today and tomorrow are named by the installation's clock, the hour is the
    public lists' «09:00»."""

    def _past(self, dia, hora, now=NOW, lang=None):
        from app.core import i18n
        from app.modules.turnos import remedies
        nearest = [{"dia": dia, "hora": hora, "cuando": "Unused"}]
        _, token = i18n.bind_lang(lang or "es")
        try:
            with patch.object(remedies, "slots_for", return_value=nearest):
                return horizon.past_rejection({"id": "eco-infantil"}, now=now)["detalle"]
        finally:
            i18n.unbind(token)

    def test_today_tomorrow_and_a_later_day(self):
        self.assertEqual(self._past("2026-10-13", "17:00"), "Ese horario ya pasó. El próximo libre: hoy, 17:00.")
        self.assertEqual(self._past("2026-10-14", "9:00"),
                         "Ese horario ya pasó. El próximo libre: mañana, miércoles 14, 09:00.")
        # Within six days the weekday names the day; a week out it takes the month.
        self.assertEqual(self._past("2026-10-19", "17:00"),
                         "Ese horario ya pasó. El próximo libre: lunes 19, 17:00.")
        self.assertEqual(self._past("2026-10-20", "17:00"),
                         "Ese horario ya pasó. El próximo libre: martes 20 de octubre, 17:00.")
        self.assertEqual(self._past("2027-01-04", "08:30"),
                         "Ese horario ya pasó. El próximo libre: lunes 4 de enero de 2027, 08:30.")

    def test_today_is_the_installations_day(self):
        # 02:30 UTC on the 14th is still the 13th in Buenos Aires.
        from datetime import timezone
        utc = datetime(2026, 10, 14, 2, 30, tzinfo=timezone.utc)
        self.assertIn("libre: hoy, 23:40.", self._past("2026-10-13", "23:40", now=utc))
        self.assertIn("libre: mañana, miércoles 14, 08:00.", self._past("2026-10-14", "08:00", now=utc))

    def test_english_keeps_the_weekday_capital_and_lowers_today(self):
        self.assertEqual(self._past("2026-10-13", "17:00", lang="en"),
                         "That time has already passed. The next free one: today, 17:00.")
        self.assertIn("The next free one: Monday", self._past("2026-10-19", "17:00", lang="en"))

    def _cuando(self, dia, lang):
        from app.core import i18n
        from app.modules.turnos import remedies
        _, token = i18n.bind_lang(lang)
        try:
            with patch.object(remedies, "slots_for", return_value=[{"dia": dia, "hora": "17:00"}]):
                return horizon.past_rejection({"id": "eco-infantil"}, now=NOW)["proximo"]["cuando"]
        finally:
            i18n.unbind(token)

    def test_each_language_writes_the_weekday_its_own_way(self):
        # German keeps a weekday capital mid-phrase (no article: «am» is not «el»),
        # Russian writes it lowercase (no article at all); today is lowercase in both.
        later, tomorrow, today = "2026-10-19", "2026-10-14", "2026-10-13"
        self.assertTrue(self._cuando(later, "de")[:1].isupper(), self._cuando(later, "de"))
        self.assertTrue(self._cuando(later, "ru")[:1].islower(), self._cuando(later, "ru"))
        self.assertTrue(self._cuando(tomorrow, "ru")[:1].islower(), self._cuando(tomorrow, "ru"))
        for lang in ("de", "ru"):
            self.assertTrue(self._cuando(today, lang)[:1].islower(), self._cuando(today, lang))
            self.assertTrue(self._cuando(today, lang).endswith(", 17:00"), self._cuando(today, lang))

    def test_the_horizon_answer_says_it_the_same_way(self):
        from app.modules.turnos import booking_limits, remedies
        from app.patient_web import site_centers
        nearest = [{"dia": "2026-10-14", "hora": "08:20", "cuando": "Unused"}]
        with patch.object(booking_limits, "_service_doc", return_value=SERVICE), \
             patch.object(catalog, "doctor_doc", return_value=DOCTOR), \
             patch.object(site_centers, "main_center_text", return_value=""), \
             patch.object(remedies, "slots_for", return_value=nearest):
            out = horizon.check_slot("eco-infantil", "2026-10-27", "09:00", now=NOW, doctor_id="doctor")
        self.assertTrue(out["detalle"].endswith("El próximo libre: mañana, miércoles 14, 08:20."), out["detalle"])
        # The wizard's grid usually shows that hour right under the message:
        # the answer keeps the hour apart, and the sentence without it.
        self.assertEqual(out["proximo"], {"dia": "2026-10-14", "hora": "08:20", "cuando": "mañana, miércoles 14, 08:20"})
        self.assertEqual(out["detalle_corto"] + " El próximo libre: mañana, miércoles 14, 08:20.", out["detalle"])
        self.assertIn(out["proximo"]["cuando"], out["detalle"])

    def test_the_passed_answer_keeps_the_hour_apart(self):
        from app.core import i18n
        from app.modules.turnos import remedies
        _, token = i18n.bind_lang("es")
        try:
            with patch.object(remedies, "slots_for", return_value=[{"dia": "2026-10-13", "hora": "17:00"}]):
                out = horizon.past_rejection({"id": "eco-infantil"}, now=NOW)
            with patch.object(remedies, "slots_for", return_value=[]):
                none = horizon.past_rejection({"id": "eco-infantil"}, now=NOW)
        finally:
            i18n.unbind(token)
        self.assertEqual((out["detalle_corto"], out["proximo"]["cuando"]), ("Ese horario ya pasó.", "hoy, 17:00"))
        self.assertEqual(out["accion"]["url"], "/service/eco-infantil/book?slot=2026-10-13T17:00")
        # Nothing free: nothing to drop, nothing to link.
        self.assertNotIn("proximo", none)
        self.assertNotIn("detalle_corto", none)


class CenterWindowValidation(unittest.TestCase):
    CENTERS = {"hospital", "caps-norte"}

    def check(self, **extra):
        return catalog._validate_doctor_center(dict({"centro": "hospital"}, **extra), self.CENTERS)

    def test_accepts_a_number_or_a_numeric_string(self):
        self.assertEqual(self.check(dias_anticipacion=14)[0]["dias_anticipacion"], 14)
        self.assertEqual(self.check(dias_anticipacion="14")[0]["dias_anticipacion"], 14)
        self.assertEqual(self.check(dias_anticipacion=365)[0]["dias_anticipacion"], 365)

    def test_empty_means_inherit_and_stores_nothing(self):
        for empty in (None, "", "  "):
            out, err = self.check(dias_anticipacion=empty)
            self.assertIsNone(err)
            self.assertNotIn("dias_anticipacion", out)
        self.assertNotIn("dias_anticipacion", self.check()[0])

    def test_rejects_outside_1_to_365(self):
        for bad in (0, -1, 366, 9999, "abc", True, 1.5):
            self.assertIsNotNone(self.check(dias_anticipacion=bad)[1], bad)


class DoctorSelfEditKeepsTheAdminWindow(unittest.TestCase):
    def test_stored_window_replaces_whatever_the_doctor_sends(self):
        current = {"centros": [{"centro": "hospital", "dias_anticipacion": 14}, {"centro": "caps-norte"}]}
        body = {"centros": [{"centro": "hospital", "dias_anticipacion": 365},
                            {"centro": "caps-norte", "dias_anticipacion": 2}]}
        admin_content._keep_center_windows(body, current)
        self.assertEqual(body["centros"][0]["dias_anticipacion"], 14)
        self.assertNotIn("dias_anticipacion", body["centros"][1])

    def test_window_is_not_part_of_the_schedule(self):
        a = {"centros": [{"centro": "hospital", "franjas": [], "dias_anticipacion": 14}]}
        b = {"centros": [{"centro": "hospital", "franjas": []}]}
        from app.modules.turnos import schedule_policy
        self.assertEqual(schedule_policy.without_history(a), schedule_policy.without_history(b))
        c = {"centros": [{"centro": "hospital", "franjas": [{"dias": [1]}]}]}
        self.assertNotEqual(schedule_policy.without_history(a), schedule_policy.without_history(c))


if __name__ == "__main__":
    unittest.main()
