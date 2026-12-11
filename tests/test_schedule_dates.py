"""Hours with a start date (usability I5, 2026-11-27): «from 1 Dec: Tuesdays 8-12».

A band may carry `vigente_desde` / `vigente_hasta`; a band without them holds always, so every
schedule stored before reads as before. Pinned here, with a synthetic catalog and no database:
- the merge the save runs (`schedule_policy.merge_bands` / `apply_dates`): old hours until the day
  before, new ones from it, a no-op save stores the same list, a scheduled change can be cancelled;
- every reader of «which hours on day D» answers by the date (public slots, the desk's check of a
  named turno, the doctor's windows) and the weekly summaries show today's hours;
- what tells a turno the new hours left outside (`left_outside`) from one that never was inside.
"""
import unittest
from datetime import date, datetime
from unittest.mock import patch

import _clock

from contextlib import nullcontext

from app.admin_panel import admin_content
from app.core import db_catalog, tz
from app.modules.turnos import booking_capacity, booking_requests as bkr
from app.modules.turnos import doctor_windows, schedule_policy as sp, slot_holds
from app.patient_web import catalog, site_availability, site_base, site_catalog

TODAY = "2026-11-27"                      # a Friday
OLD = {"dias": [2], "desde": "14:00", "hasta": "18:00", "cada_min": 20}
NEW = {"dias": [2], "desde": "08:00", "hasta": "12:00", "cada_min": 20}


class MergeBands(unittest.TestCase):
    def setUp(self):
        _clock.freeze(self, TODAY + "T15:00:00Z")

    def test_undated_bands_hold_always(self):
        self.assertEqual(sp.bands_for_day([OLD], date(2020, 1, 7)), [OLD])
        self.assertEqual(sp.bands_for_day([OLD], date(2031, 1, 7)), [OLD])
        self.assertEqual(sp.current([OLD]), [OLD])
        self.assertEqual(sp.scheduled_changes([OLD]), [])

    def test_change_from_a_future_day_keeps_the_old_hours_until_the_day_before(self):
        stored = sp.merge_bands([OLD], [NEW], "2026-12-01")
        self.assertEqual(stored, [dict(OLD, vigente_hasta="2026-11-30"), dict(NEW, vigente_desde="2026-12-01")])
        self.assertEqual(sp.bands_for_day(stored, date(2026, 11, 24)), [stored[0]])   # the last old Tuesday
        self.assertEqual(sp.bands_for_day(stored, date(2026, 12, 1)), [stored[1]])    # the first new one
        self.assertEqual(sp.current(stored), [OLD])
        self.assertEqual(sp.scheduled_changes(stored), [{"desde": "2026-12-01", "franjas": [NEW]}])

    def test_change_without_a_day_holds_from_today_and_remembers_what_ended(self):
        stored = sp.merge_bands([OLD], [NEW])
        self.assertEqual(stored, [dict(OLD, vigente_hasta="2026-11-26"), NEW])
        self.assertEqual(sp.current(stored), [NEW])
        self.assertEqual(sp.live(stored), [NEW])
        self.assertEqual(sp.scheduled_changes(stored), [])

    def test_a_day_in_the_past_is_today(self):
        self.assertEqual(sp.merge_bands([OLD], [NEW], "2026-01-01"), sp.merge_bands([OLD], [NEW]))

    def test_saving_the_same_hours_stores_the_same_list(self):
        self.assertEqual(sp.merge_bands([OLD], [dict(OLD)]), [OLD])
        # The editor's own defaults and day order are not a change either.
        resent = dict(OLD, cupos={"web": 1, "reservado": 0, "sobreturnos": 0})
        self.assertEqual(sp.merge_bands([OLD], [resent]), [OLD])
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-01")
        # The panel shows (and sends back) today's hours; the stored list sent back whole is the same.
        self.assertEqual(sp.merge_bands(scheduled, sp.current(scheduled)), scheduled)
        self.assertEqual(sp.merge_bands(scheduled, scheduled), scheduled)

    def test_editing_today_keeps_the_change_already_scheduled(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-01")
        other = {"dias": [4], "desde": "09:00", "hasta": "11:00", "cada_min": 20}
        stored = sp.merge_bands(scheduled, [other])
        self.assertEqual(sp.current(stored), [other])
        self.assertEqual(sp.scheduled_changes(stored), [{"desde": "2026-12-01", "franjas": [NEW]}])
        self.assertEqual(sp.bands_for_day(stored, date(2026, 12, 3)), [])              # Thursday: NEW has none

    def test_a_second_change_before_the_first_ends_where_the_first_starts(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-08")
        middle = {"dias": [2], "desde": "10:00", "hasta": "11:00", "cada_min": 20}
        stored = sp.merge_bands(scheduled, [middle], "2026-12-01")
        self.assertEqual([c["desde"] for c in sp.scheduled_changes(stored)], ["2026-12-01", "2026-12-08"])
        self.assertEqual(sp.current(stored, "2026-12-01"), [middle])
        self.assertEqual(sp.current(stored, "2026-12-08"), [NEW])
        self.assertEqual(sp.current(stored), [OLD])

    def test_cancelling_a_scheduled_change_restores_the_stored_list(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-01")
        cancelled = sp.cancel_change(scheduled, "2026-12-01")
        self.assertEqual(sp.live(cancelled), [OLD])
        self.assertEqual(sp.current(cancelled, "2026-12-01"), [OLD])
        self.assertEqual(sp.scheduled_changes(cancelled), [])
        # A day nothing is scheduled for changes nothing.
        self.assertEqual(sp.cancel_change(scheduled, "2026-12-05"), scheduled)

    def test_a_cancelled_change_still_names_the_turnos_booked_into_it(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-01")
        cancelled = sp.cancel_change(scheduled, "2026-12-01")
        # Patients could already book 1 Dec 09:00 while the change stood: the wizard must find them.
        self.assertTrue(sp.left_outside(cancelled, date(2026, 12, 1), "09:00"))
        self.assertFalse(sp.left_outside(cancelled, date(2026, 12, 1), "15:00"))   # the hours that go on
        self.assertEqual(sp.bands_for_day(cancelled, date(2026, 12, 1)), [OLD])
        self.assertTrue(sp.has_schedule({"agenda": {"franjas": cancelled}}))
        self.assertFalse(sp.has_hours({"franjas": [b for b in cancelled if b not in sp.live(cancelled)]}))
        # What is left of the cancelled hours is not a schedule: the next save stores the same list.
        self.assertEqual(sp.merge_bands(cancelled, [dict(OLD)]), cancelled)
        self.assertTrue(sp.agenda_unchanged({"franjas": cancelled}, {"franjas": [OLD]}))

    def test_replacing_a_scheduled_change_names_the_turnos_of_the_replaced_hours(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-01")
        other = {"dias": [2], "desde": "10:00", "hasta": "11:00", "cada_min": 20}
        stored = sp.merge_bands(scheduled, [other], "2026-12-01")
        self.assertEqual(sp.scheduled_changes(stored), [{"desde": "2026-12-01", "franjas": [other]}])
        self.assertTrue(sp.left_outside(stored, date(2026, 12, 1), "08:00"))
        # Saving the same change again keeps one copy of everything.
        self.assertEqual(sp.merge_bands(stored, [other], "2026-12-01"), stored)

    def test_hours_whose_day_arrived_are_the_same_schedule_as_undated_ones(self):
        began = [dict(OLD, vigente_hasta="2026-11-20"), dict(NEW, vigente_desde="2026-11-21")]
        self.assertTrue(sp.agenda_unchanged({"franjas": began}, {"franjas": [NEW]}))
        self.assertEqual(sp.without_history({"agenda": {"franjas": began}}),
                         sp.without_history({"agenda": {"franjas": [NEW]}}))

    def test_cancelling_the_first_of_two_changes_keeps_the_second(self):
        scheduled = sp.merge_bands([OLD], [NEW], "2026-12-08")
        middle = {"dias": [2], "desde": "10:00", "hasta": "11:00", "cada_min": 20}
        both = sp.merge_bands(scheduled, [middle], "2026-12-01")
        cancelled = sp.cancel_change(both, "2026-12-01")
        self.assertEqual(sp.live(cancelled), scheduled)
        self.assertEqual(sp.scheduled_changes(cancelled), sp.scheduled_changes(scheduled))

    def test_removing_all_hours_from_a_day(self):
        stored = sp.merge_bands([OLD], [], "2026-12-01")
        self.assertEqual(stored, [dict(OLD, vigente_hasta="2026-11-30")])
        self.assertEqual(sp.scheduled_changes(stored), [{"desde": "2026-12-01", "franjas": []}])
        self.assertEqual(sp.cancel_change(stored, "2026-12-01"), [OLD])

    def test_old_history_ages_out_of_the_list(self):
        ancient = dict(OLD, vigente_hasta="2026-01-31")
        self.assertEqual(sp.merge_bands([ancient, NEW], [NEW]), [NEW])

    def test_left_outside_names_only_turnos_of_hours_that_ended(self):
        stored = sp.merge_bands([OLD], [NEW], "2026-12-01")
        self.assertTrue(sp.left_outside(stored, date(2026, 12, 1), "15:00"))    # was inside the old hours
        self.assertFalse(sp.left_outside(stored, date(2026, 11, 24), "15:00"))  # the old hours still hold
        self.assertFalse(sp.left_outside(stored, date(2026, 12, 1), "19:00"))   # never inside any
        self.assertFalse(sp.left_outside(stored, date(2026, 12, 2), "15:00"))   # a Wednesday
        self.assertFalse(sp.left_outside([OLD], date(2026, 12, 1), "19:00"))    # old data: no dates at all


class ApplyDates(unittest.TestCase):
    def setUp(self):
        _clock.freeze(self, TODAY + "T15:00:00Z")

    def test_a_save_without_dates_leaves_the_document_as_the_editor_sent_it(self):
        sent = {"agenda": {"franjas": [dict(OLD, cupos={"web": 1})], "excepciones": []}}
        doc = sp.apply_dates("servicios", dict(sent), {"agenda": dict(OLD)})
        self.assertEqual(doc, sent)

    def test_service_hours_from_a_day(self):
        doc = sp.apply_dates("servicios", {"agenda": {"franjas": [NEW], "excepciones": [{"fecha": "2026-12-25"}]}},
                             {"agenda": dict(OLD)}, since="2026-12-01")
        self.assertEqual(doc["agenda"]["franjas"],
                         [dict(OLD, vigente_hasta="2026-11-30"), dict(NEW, vigente_desde="2026-12-01")])
        self.assertEqual(doc["agenda"]["excepciones"], [{"fecha": "2026-12-25"}])
        self.assertTrue(sp.has_schedule(doc))

    def test_a_service_saved_without_a_schedule_is_left_alone(self):
        doc = sp.apply_dates("servicios", {"nombre": "X"}, {"agenda": dict(OLD)}, since="2026-12-01")
        self.assertEqual(doc, {"nombre": "X"})

    def test_doctor_centers_merge_each_with_its_own_and_the_flat_agenda_follows_the_first(self):
        stored = {"centro": "a", "centros": [{"centro": "a", "franjas": [OLD], "excepciones": []},
                                              {"centro": "b", "franjas": [OLD], "excepciones": []}]}
        doc = {"centro": "a", "agenda": {"franjas": [NEW], "excepciones": []},
               "centros": [{"centro": "a", "franjas": [NEW], "excepciones": []},
                           {"centro": "b", "franjas": [dict(OLD)], "excepciones": []}]}
        sp.apply_dates("medicos", doc, stored, since="2026-12-01")
        self.assertEqual(sp.current(doc["centros"][0]["franjas"]), [OLD])
        self.assertEqual(sp.scheduled_changes(doc["centros"][0]["franjas"]),
                         [{"desde": "2026-12-01", "franjas": [NEW]}])
        self.assertEqual(doc["centros"][1]["franjas"], [OLD])                 # untouched center: no dates
        self.assertEqual(doc["agenda"]["franjas"], doc["centros"][0]["franjas"])

    def test_a_center_the_desk_did_not_edit_keeps_its_own_scheduled_change(self):
        """One start day travels for the whole doctor. Center a already changes on the 1st; the desk
        edits only b, from the 15th: a's change must not end on the 14th."""
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        stored = {"centro": "a", "centros": [{"centro": "a", "franjas": dated, "excepciones": []},
                                              {"centro": "b", "franjas": [OLD], "excepciones": []}]}
        doc = {"centro": "a", "centros": [{"centro": "a", "franjas": [dict(OLD)], "excepciones": []},
                                           {"centro": "b", "franjas": [NEW], "excepciones": []}]}
        sp.apply_dates("medicos", doc, stored, since="2026-12-15")
        self.assertEqual(doc["centros"][0]["franjas"], dated)
        self.assertEqual(sp.scheduled_changes(doc["centros"][0]["franjas"]),
                         [{"desde": "2026-12-01", "franjas": [NEW]}])
        self.assertEqual(sp.scheduled_changes(doc["centros"][1]["franjas"]),
                         [{"desde": "2026-12-15", "franjas": [NEW]}])
        # Nothing edited anywhere: the day itself is the change, and a goes back to today's hours on it.
        again = {"centro": "a", "centros": [{"centro": "a", "franjas": [dict(OLD)], "excepciones": []},
                                             {"centro": "b", "franjas": [dict(OLD)], "excepciones": []}]}
        sp.apply_dates("medicos", again, stored, since="2026-12-15")
        self.assertEqual([c["desde"] for c in sp.scheduled_changes(again["centros"][0]["franjas"])],
                         ["2026-12-01", "2026-12-15"])

    def test_cancel_drops_the_change_of_one_center_and_ignores_the_hours_sent(self):
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        stored = {"centro": "a", "centros": [{"centro": "a", "franjas": dated, "excepciones": []},
                                              {"centro": "b", "franjas": dated, "excepciones": []}]}
        doc = {"centro": "a", "centros": [{"centro": "a", "franjas": [NEW], "excepciones": []},
                                           {"centro": "b", "franjas": [NEW], "excepciones": []}]}
        sp.apply_dates("medicos", doc, stored, cancel="2026-12-01", cancel_center="a")
        self.assertEqual(sp.live(doc["centros"][0]["franjas"]), [OLD])
        self.assertEqual(doc["centros"][1]["franjas"], dated)

    def test_a_service_without_hours_takes_its_first_schedule_at_once(self):
        doc = sp.apply_dates("servicios", {"agenda": {"franjas": [NEW], "excepciones": []}},
                             {"id": "s"}, since="2026-12-01")
        self.assertEqual(doc["agenda"]["franjas"], [NEW])
        self.assertTrue(sp.has_schedule(doc))

    def test_the_legacy_flat_agenda_is_one_band_without_its_closures(self):
        stored = {"agenda": dict(OLD, excepciones=[{"fecha": "2026-12-25", "tipo": "cerrado"}], dias_anticipacion=7)}
        doc = sp.apply_dates("servicios", {"agenda": {"franjas": [NEW], "excepciones": []}}, stored,
                             since="2026-12-01")
        self.assertEqual(doc["agenda"]["franjas"],
                         [dict(OLD, vigente_hasta="2026-11-30"), dict(NEW, vigente_desde="2026-12-01")])

    def test_panel_view_shows_today_and_carries_the_change_apart(self):
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        service = sp.panel_view({"id": "s", "agenda": {"franjas": dated, "excepciones": []}})
        self.assertEqual(service["agenda"]["franjas"], [OLD])
        self.assertEqual(service["_cambios_horario"], [{"desde": "2026-12-01", "franjas": [NEW]}])
        doctor = sp.panel_view({"id": "d", "centro": "a", "agenda": {"franjas": dated, "excepciones": []},
                                "centros": [{"centro": "a", "franjas": dated, "excepciones": []}]})
        self.assertEqual(doctor["centros"][0]["franjas"], [OLD])
        self.assertEqual(doctor["centros"][0]["_cambios_horario"], [{"desde": "2026-12-01", "franjas": [NEW]}])
        self.assertNotIn("_cambios_horario", doctor)
        self.assertEqual(sp.panel_view({"id": "s", "agenda": dict(OLD)}), {"id": "s", "agenda": OLD})

    def test_history_aging_out_is_not_a_schedule_change(self):
        ended = dict(OLD, vigente_hasta="2026-11-01")
        with_history = {"agenda": {"franjas": [ended, NEW]}, "centros": [{"centro": "a", "franjas": [ended, NEW]}]}
        without = {"agenda": {"franjas": [NEW]}, "centros": [{"centro": "a", "franjas": [NEW]}]}
        self.assertEqual(sp.without_history(with_history), sp.without_history(without))
        self.assertTrue(sp.agenda_unchanged(with_history["agenda"], without["agenda"]))
        self.assertFalse(sp.agenda_unchanged({"franjas": sp.merge_bands([OLD], [NEW], "2026-12-01")},
                                             {"franjas": [OLD]}))


class Validator(unittest.TestCase):
    def test_dates_survive_validation_and_a_day_that_does_not_exist_is_refused(self):
        band = dict(NEW, vigente_desde="2026-12-01", vigente_hasta="2026-12-31")
        norm, err = catalog._validate_schedule(band)
        self.assertIsNone(err)
        self.assertEqual((norm["vigente_desde"], norm["vigente_hasta"]), ("2026-12-01", "2026-12-31"))
        self.assertIsNotNone(catalog._validate_schedule(dict(NEW, vigente_desde="2026-02-30"))[1])
        self.assertIsNotNone(catalog._validate_schedule(
            dict(NEW, vigente_desde="2026-12-31", vigente_hasta="2026-12-01"))[1])
        self.assertNotIn("vigente_desde", catalog._validate_schedule(dict(NEW))[0])


SERVICE = {"id": "study", "nombre": "Study", "modo": "solicitud", "cluster": "c", "centro": "hospital",
           "dias_anticipacion": 4,
           "agenda": {"franjas": [
               {"dias": list(range(7)), "desde": "09:00", "hasta": "10:00", "cada_min": 20,
                "vigente_hasta": "2026-10-14"},
               {"dias": list(range(7)), "desde": "15:00", "hasta": "16:00", "cada_min": 20,
                "vigente_desde": "2026-10-15"}], "excepciones": []}}
NOW = datetime(2026, 10, 13, 8)


class SlotsAtTheBoundary(unittest.TestCase):
    def test_public_slots_follow_the_hours_of_each_day(self):
        _clock.freeze(self, "2026-10-13T11:00:00Z")
        with patch.object(site_catalog, "_doctors", return_value=[]), \
             patch.object(site_availability, "_slot_source_info", return_value={}), \
             patch.object(site_base, "_now_art", return_value=NOW), \
             patch.object(site_availability, "_place_of", return_value={}), \
             patch.object(slot_holds, "taken", return_value=set()):
            result = site_availability._appointments_for_service(SERVICE)
        by_day = {}
        for block in result["medicos"]:
            for turno in block["turnos"]:
                by_day.setdefault(turno["dia"], set()).add(turno["hora"])
        self.assertEqual(sorted(by_day), ["2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16"])
        self.assertEqual(by_day["2026-10-14"], {"09:00", "09:20", "09:40"})     # the last day of the old hours
        self.assertEqual(by_day["2026-10-15"], {"15:00", "15:20", "15:40"})     # the first day of the new ones

    def test_the_day_reader_and_the_doctor_windows_agree(self):
        bands = SERVICE["agenda"]["franjas"]
        self.assertEqual(site_availability._agenda_day_hours(bands, [], date(2026, 10, 14), NOW),
                         {"09:00", "09:20", "09:40"})
        self.assertEqual(site_availability._agenda_day_hours(bands, [], date(2026, 10, 15), NOW),
                         {"15:00", "15:20", "15:40"})
        source = [{"franjas": bands, "excepciones": []}]
        self.assertEqual([w["desde"] for w in doctor_windows.windows_of_day(source, "2026-10-14")], ["09:00"])
        self.assertEqual([w["desde"] for w in doctor_windows.windows_of_day(source, "2026-10-15")], ["15:00"])


class TheDeskAndTheWizard(unittest.TestCase):
    """The desk's check of a named turno and what the group wizard asks, on the real resolution."""

    def setUp(self):
        _clock.freeze(self, TODAY + "T15:00:00Z")
        doctor = {"id": "dr-a", "nombre": "Dra Ana Paz", "centro": "hospital",
                  "centros": [{"centro": "hospital", "excepciones": [],
                               "franjas": sp.merge_bands([OLD], [NEW], "2026-12-01")}]}
        for target, name, value in ((catalog, "doctors", [doctor]),
                                    (bkr, "_service_full", {"id": "s", "centro": "hospital"})):
            patcher = patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _ask(self, day, hour):
        when = datetime.fromisoformat(day + "T" + hour + ":00").replace(tzinfo=tz.tzinfo())
        row = {"servicio_id": "s", "centro_slug": "hospital"}
        _, reason = booking_capacity._doctor_appointment_in_schedule("Dra Ana Paz", when, row, "dr-a")
        return reason, booking_capacity.left_by_schedule_change("Dra Ana Paz", when, row, "dr-a")

    def test_before_the_day_the_old_hours_hold(self):
        self.assertEqual(self._ask("2026-11-24", "15:00"), (None, False))
        self.assertEqual(self._ask("2026-11-24", "09:00")[0], "turno_medico_fuera_de_agenda")

    def test_from_the_day_the_new_hours_hold_and_the_old_turno_is_left_outside(self):
        self.assertEqual(self._ask("2026-12-01", "09:00"), (None, False))
        self.assertEqual(self._ask("2026-12-01", "15:00"), ("turno_medico_fuera_de_agenda", True))
        self.assertEqual(self._ask("2026-12-01", "19:00"), ("turno_medico_fuera_de_agenda", False))


class TheSave(unittest.TestCase):
    """`admin_content.edit_item` with «rigen desde» / «cancelar cambio»: what reaches the catalog."""

    def setUp(self):
        _clock.freeze(self, TODAY + "T15:00:00Z")

    def _edit(self, tipo, stored, body, identity=None):
        writes = []
        with patch.object(db_catalog, "catalog_schedule_lock", return_value=nullcontext(None)), \
             patch.object(admin_content.catalog, "invalidate"), \
             patch.object(admin_content.catalog, "validate", side_effect=lambda tipo, doc, **kw: (dict(doc), None)), \
             patch.object(admin_content.catalog, "admin_list",
                          side_effect=lambda t: [dict(stored)] if t == tipo else []), \
             patch.object(admin_content.catalog, "doctors", return_value=[]), \
             patch.object(admin_content.catalog, "services", return_value=[]), \
             patch.object(db_catalog, "catalog_get", return_value=None), \
             patch.object(db_catalog, "catalog_upsert",
                          side_effect=lambda tipo, id_, doc, **kw: writes.append(doc)):
            result = admin_content.edit_item(tipo, stored["id"], body,
                                             identity or {"rol": "admin", "usuario": "mesa"})
        return result, writes

    def test_a_service_saved_with_a_day_stores_both_hours(self):
        stored = {"id": "study", "nombre": "Study", "centro": "hospital",
                  "agenda": {"franjas": [OLD], "excepciones": []}}
        body = dict(stored, agenda={"franjas": [NEW], "excepciones": []}, horario_desde="2026-12-01")
        result, writes = self._edit("servicios", stored, body)
        self.assertTrue(result["ok"])
        self.assertEqual(writes[-1]["agenda"]["franjas"],
                         [dict(OLD, vigente_hasta="2026-11-30"), dict(NEW, vigente_desde="2026-12-01")])
        self.assertNotIn("horario_desde", writes[-1])

    def test_a_service_cancels_its_scheduled_change(self):
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        stored = {"id": "study", "nombre": "Study", "centro": "hospital",
                  "agenda": {"franjas": dated, "excepciones": []}}
        body = dict(stored, agenda={"franjas": [OLD], "excepciones": []}, horario_cancelar="2026-12-01")
        _, writes = self._edit("servicios", stored, body)
        self.assertEqual(sp.live(writes[-1]["agenda"]["franjas"]), [OLD])
        self.assertEqual(sp.scheduled_changes(writes[-1]["agenda"]["franjas"]), [])

    def test_cancelling_a_change_saves_the_schedule_and_nothing_else(self):
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        stored = {"id": "study", "nombre": "Study", "centro": "hospital",
                  "agenda": {"franjas": dated, "excepciones": []}}
        body = {"nombre": "Typed and never saved", "agenda": {"franjas": [NEW], "excepciones": []},
                "horario_cancelar": "2026-12-01"}
        _, writes = self._edit("servicios", stored, body)
        self.assertEqual(writes[-1]["nombre"], "Study")
        self.assertEqual(sp.live(writes[-1]["agenda"]["franjas"]), [OLD])

    def test_a_doctor_saving_its_own_hours_changes_them_at_once(self):
        stored = {"id": "doctor", "nombre": "Dra Ana Paz", "centro": "hospital",
                  "agenda": {"franjas": [OLD], "excepciones": []},
                  "centros": [{"centro": "hospital", "franjas": [OLD], "excepciones": []}]}
        body = dict(stored, centros=[{"centro": "hospital", "franjas": [NEW], "excepciones": []}],
                    agenda={"franjas": [NEW], "excepciones": []}, horario_desde="2026-12-01")
        with patch.object(admin_content.db_operators, "operator_doctor_id", return_value="doctor"):
            _, writes = self._edit("medicos", stored, body, {"rol": "medico", "usuario": "ana"})
        self.assertEqual(sp.current(writes[-1]["centros"][0]["franjas"]), [NEW])
        self.assertEqual(sp.scheduled_changes(writes[-1]["centros"][0]["franjas"]), [])
        self.assertNotIn("horario_desde", writes[-1])

    def test_the_doctor_screen_names_the_change_of_a_one_center_record_and_of_a_service(self):
        from app.admin_panel import doctor_workspace
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        centers = [{"slug": "hospital", "name": "Hospital"}]
        flat = {"id": "doctor", "nombre": "Dra Ana Paz", "centro": "hospital",
                "agenda": {"franjas": dated, "excepciones": []}}
        rows = doctor_workspace.schedule_rows(flat, [], centers)
        self.assertEqual([c["desde"] for c in rows[0]["cambios"]], ["2026-12-01"])
        self.assertEqual(len(rows[0]["changes"]), 1)

    def test_a_doctor_saved_with_a_day_stores_both_hours_in_the_center(self):
        stored = {"id": "doctor", "nombre": "Dra Ana Paz", "centro": "hospital",
                  "agenda": {"franjas": [OLD], "excepciones": []},
                  "centros": [{"centro": "hospital", "franjas": [OLD], "excepciones": []}]}
        body = dict(stored, centros=[{"centro": "hospital", "franjas": [NEW], "excepciones": []}],
                    agenda={"franjas": [NEW], "excepciones": []}, horario_desde="2026-12-01")
        _, writes = self._edit("medicos", stored, body)
        saved = writes[-1]
        self.assertEqual(sp.scheduled_changes(saved["centros"][0]["franjas"]),
                         [{"desde": "2026-12-01", "franjas": [NEW]}])
        self.assertEqual(sp.current(saved["centros"][0]["franjas"]), [OLD])
        self.assertEqual(saved["agenda"]["franjas"], saved["centros"][0]["franjas"])

    def test_the_panel_view_of_a_scheduled_change_is_never_stored(self):
        dated = sp.merge_bands([OLD], [NEW], "2026-12-01")
        stored = {"id": "doctor", "nombre": "Dra Ana Paz", "centro": "hospital",
                  "agenda": {"franjas": dated, "excepciones": []},
                  "centros": [{"centro": "hospital", "franjas": dated, "excepciones": []}]}
        shown = sp.panel_view(stored)
        self.assertIn(sp.CHANGES, shown["centros"][0])
        _, writes = self._edit("medicos", stored, dict(shown))
        self.assertNotIn(sp.CHANGES, writes[-1]["centros"][0])
        self.assertEqual(writes[-1]["centros"][0]["franjas"], dated)

    def test_a_day_that_does_not_exist_is_refused(self):
        stored = {"id": "study", "nombre": "Study", "centro": "hospital",
                  "agenda": {"franjas": [OLD], "excepciones": []}}
        with self.assertRaises(admin_content.ContentError) as raised:
            self._edit("servicios", stored, dict(stored, horario_desde="2026-02-30"))
        self.assertEqual(str(raised.exception), "horario_desde_invalido")


if __name__ == "__main__":
    unittest.main()
