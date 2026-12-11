"""«Turnos por día» (daily_cap.py): a day that holds its N appointments closes to the web.

The head of imaging, 2026-12-01: mammography at 5 a day without reshaping the hours.
Resolution doctor → service → site, no cap by default; the patient's grid, the band,
the hold/submit check and the chat read a full day as closed; the desk books over it.
"""
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
from app.modules.turnos import booking_horizon, daily_cap, site_holidays  # noqa: E402
from app.patient_web import catalog, site_availability  # noqa: E402
import _env  # noqa: E402

# Monday 2026-11-16, before the first hour.
NOW = datetime(2026, 11, 16, 9, 0)
AGENDA = {"franjas": [{"dias": [1, 2, 3], "desde": "12:00", "hasta": "13:30", "cada_min": 15}]}
MONDAY = "2026-11-16"
SERVICE = {"id": "mamografia", "nombre": "Mamografía", "turnos_por_dia": 5}
DOCTOR = {"id": "dra-ana", "nombre": "Ana"}


def _days(slots):
    return sorted({t["dia"] for t in slots})


class _Pinned(unittest.TestCase):
    def setUp(self):
        self.addCleanup(config._reset_cache_para_tests)
        _env.set_env(self, MAX_APPOINTMENTS_PER_DAY=None)
        config._reset_cache_para_tests()
        for patcher in (mock.patch.object(site_holidays, "by_date", return_value={}),
                        mock.patch.object(config, "_db_overrides", return_value={})):
            patcher.start()
            self.addCleanup(patcher.stop)
        daily_cap.invalidate()
        self.addCleanup(daily_cap.invalidate)

    def counts(self, mapping):
        patcher = mock.patch.object(daily_cap, "counts", return_value=mapping)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestResolution(_Pinned):
    def test_no_cap_by_default(self):
        self.assertEqual(daily_cap.cap_for(None, None), (None, None))
        self.assertEqual(daily_cap.cap_for({"id": "s"}, {"id": "d"}), (None, None))

    def test_service_cap(self):
        self.assertEqual(daily_cap.cap_for(SERVICE, None), (5, "service"))

    def test_doctor_beats_service(self):
        self.assertEqual(daily_cap.cap_for(SERVICE, dict(DOCTOR, turnos_por_dia=3)), (3, "doctor"))

    def test_doctor_without_cap_inherits_the_service(self):
        self.assertEqual(daily_cap.cap_for(SERVICE, DOCTOR), (5, "service"))

    def test_site_default_is_the_last_resort(self):
        _env.set_env(self, MAX_APPOINTMENTS_PER_DAY="8")
        config._reset_cache_para_tests()
        self.assertEqual(daily_cap.cap_for({"id": "s"}, None), (8, "service"))
        self.assertEqual(daily_cap.cap_for(SERVICE, None), (5, "service"))

    def test_invalid_values_mean_no_cap(self):
        for bad in (0, -2, "", "muchos", None, 1.5 - 2):
            self.assertEqual(daily_cap.cap_for({"id": "s", "turnos_por_dia": bad}, None), (None, None), bad)


class TestCatalogNormalization(unittest.TestCase):
    def test_number_is_stored_as_number(self):
        doc, err = catalog._normalizar_turnos_por_dia({"turnos_por_dia": "5"})
        self.assertIsNone(err)
        self.assertEqual(doc["turnos_por_dia"], 5)

    def test_empty_is_dropped(self):
        for empty in ("", "  ", None):
            doc, err = catalog._normalizar_turnos_por_dia({"turnos_por_dia": empty})
            self.assertIsNone(err)
            self.assertNotIn("turnos_por_dia", doc)

    def test_bad_values_are_refused(self):
        for bad in ("0", "-1", "muchos", "9999"):
            doc, err = catalog._normalizar_turnos_por_dia({"turnos_por_dia": bad})
            self.assertIsNone(doc, bad)
            self.assertIn("turnos_por_dia", err)


class TestGrid(_Pinned):
    def test_a_full_day_is_not_offered_to_the_patient(self):
        self.counts({("mamografia", None, MONDAY): 5})
        days = _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE))
        self.assertNotIn(MONDAY, days)
        self.assertEqual(days[0], "2026-11-17")

    def test_a_day_below_the_cap_is_offered(self):
        self.counts({("mamografia", None, MONDAY): 4})
        self.assertIn(MONDAY, _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE)))

    def test_pending_and_approved_of_other_doctors_count_for_the_service(self):
        self.counts({("mamografia", "dra-ana", MONDAY): 3, ("mamografia", "dr-luis", MONDAY): 2})
        self.assertNotIn(MONDAY, _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE)))

    def test_the_cut_of_six_days_skips_the_full_day(self):
        self.counts({("mamografia", None, MONDAY): 9})
        self.assertEqual(len(_days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE))), 6)

    def test_the_desk_still_sees_the_full_day(self):
        self.counts({("mamografia", None, MONDAY): 9})
        with booking_horizon.staff():
            self.assertIn(MONDAY, _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE)))
        self.assertTrue(daily_cap.reached(MONDAY, SERVICE, None))

    def test_doctor_cap_counts_the_doctor_across_services(self):
        doc = dict(DOCTOR, turnos_por_dia=2)
        self.counts({("eco", "dra-ana", MONDAY): 1, ("mamografia", "dra-ana", MONDAY): 1,
                     ("mamografia", "dr-luis", MONDAY): 4})
        self.assertNotIn(MONDAY, _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE, doctor=doc)))
        # another doctor of the same service follows the service cap (5): 4 + 1 + 1 = 6 here
        self.assertNotIn(MONDAY, _days(site_availability._agenda_slots(
            AGENDA, now=NOW, service=SERVICE, doctor={"id": "dr-luis"})))
        self.counts({("mamografia", "dra-ana", MONDAY): 1, ("mamografia", "dr-luis", MONDAY): 1})
        self.assertIn(MONDAY, _days(site_availability._agenda_slots(AGENDA, now=NOW, service=SERVICE, doctor=doc)))


class TestBand(_Pinned):
    def test_the_first_free_slot_skips_the_full_day(self):
        service = {"id": "mamografia", "nombre": "Mamografía", "modo": "solicitud", "turnos_por_dia": 5,
                   "centro": "hospital", "agenda": AGENDA}
        self.counts({("mamografia", None, MONDAY): 5})
        with mock.patch.object(site_availability.site_base, "_now_art", return_value=NOW), \
                mock.patch.object(site_availability.site_base, "_today_art", return_value=NOW.date()):
            best = site_availability._next_appointment_best(service, ocupados=set())
        self.assertIsNotNone(best)
        self.assertEqual(best[0], "2026-11-17")
        self.assertTrue(booking_horizon.allows(best[0], service, None, NOW))


class TestSubmit(_Pinned):
    def test_allows_and_check_slot_refuse_a_full_day(self):
        self.counts({("mamografia", None, MONDAY): 5})
        self.assertFalse(booking_horizon.allows(MONDAY, SERVICE, None, NOW))
        self.assertTrue(booking_horizon.allows(MONDAY, SERVICE, None, NOW, cap=False))
        with mock.patch("app.modules.turnos.booking_limits._service_doc", return_value=SERVICE), \
                mock.patch("app.modules.turnos.booking_requests._resolve_slot_doctor", return_value=None), \
                mock.patch("app.modules.turnos.remedies.slots_for", return_value=[]):
            error = booking_horizon.check_slot("mamografia", MONDAY, "12:00", NOW)
            self.assertEqual(error["error"], "turno_dia_completo")
            self.assertEqual(error["href"], "/service/mamografia")
            self.assertIsNone(booking_horizon.check_slot("mamografia", "2026-11-17", "12:00", NOW))

    def test_the_desk_books_over_the_cap(self):
        self.counts({("mamografia", None, MONDAY): 5})
        with booking_horizon.staff(), \
                mock.patch("app.modules.turnos.booking_limits._service_doc", return_value=SERVICE), \
                mock.patch("app.modules.turnos.booking_requests._resolve_slot_doctor", return_value=None):
            self.assertIsNone(booking_horizon.check_slot("mamografia", MONDAY, "12:00", NOW))
            self.assertTrue(booking_horizon.allows(MONDAY, SERVICE, None, NOW))

    def test_a_move_inside_its_own_full_day_is_not_refused(self):
        self.counts({("mamografia", None, MONDAY): 5})
        with mock.patch("app.modules.turnos.booking_limits._service_doc", return_value=SERVICE), \
                mock.patch("app.modules.turnos.booking_requests._resolve_slot_doctor", return_value=None), \
                mock.patch("app.modules.turnos.remedies.slots_for", side_effect=AssertionError("no lookup")):
            self.assertIsNone(booking_horizon.check_slot("mamografia", MONDAY, "12:00", NOW,
                                                         offer_next=False, cap=False))
            error = booking_horizon.check_slot("mamografia", MONDAY, "12:00", NOW, offer_next=False)
            self.assertEqual(error["error"], "turno_dia_completo")

    def test_the_refusal_names_the_next_free_slot(self):
        self.counts({("mamografia", None, MONDAY): 5})
        next_slot = [{"dia": "2026-11-17", "hora": "12:00"}]
        with mock.patch("app.modules.turnos.remedies.slots_for", return_value=next_slot):
            error = daily_cap.rejection(SERVICE, NOW)
        self.assertEqual(error["proximo"]["dia"], "2026-11-17")
        self.assertIn("2026-11-17", error["accion"]["url"])


class TestDeskScreen(_Pinned):
    """«Crear turno» keeps every day and says which ones the web has closed (`topes`)."""

    def _slots(self):
        from app.admin_panel import admin_appointments
        data = {"medicos": [{"medico": "", "turnos": [{"dia": MONDAY, "hora": "12:00"},
                                                       {"dia": "2026-11-17", "hora": "12:00"}]}]}
        with mock.patch.object(admin_appointments, "_service", return_value=SERVICE), \
                mock.patch.object(admin_appointments, "_desk_slots_by_doctor", return_value=None), \
                mock.patch.object(admin_appointments, "_overbookings", return_value=[]), \
                mock.patch.object(admin_appointments, "_minus_doctor_busy", side_effect=lambda libres: libres), \
                mock.patch.object(site_availability, "_offers_appointments", return_value=True), \
                mock.patch.object(site_availability, "_appointments_for_service", return_value=data), \
                mock.patch("app.modules.turnos.booking_requests._is_lab", return_value=True), \
                mock.patch.object(admin_appointments.catalog, "doctors", return_value=[]):
            return admin_appointments.slots_data({"rol": "admin"}, {"servicio_id": ["mamografia"], "calendario": ["1"]})

    def test_the_full_day_is_listed_and_marked(self):
        self.counts({("mamografia", None, MONDAY): 5})
        out = self._slots()
        self.assertEqual(sorted({t["dia"] for t in out["libres"]}), [MONDAY, "2026-11-17"])
        self.assertEqual(out["topes"], [MONDAY])

    def test_no_mark_below_the_cap(self):
        self.counts({("mamografia", None, MONDAY): 4})
        self.assertNotIn("topes", self._slots())


class TestUnreadableDatabase(_Pinned):
    def test_a_database_that_fails_never_closes_a_day(self):
        with mock.patch("app.core.db_slots.day_counts", side_effect=RuntimeError("down")):
            self.assertEqual(daily_cap.counts(), {})
            self.assertFalse(daily_cap.full(MONDAY, SERVICE, None))


if __name__ == "__main__":
    unittest.main()
