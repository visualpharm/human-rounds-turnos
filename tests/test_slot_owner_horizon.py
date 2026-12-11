"""Two doctors of one service share a window; each opens its own number of days.

Salud, Ecografía at the Hospital (2026-11-18): two professionals see on
Thursday 14:00-15:40, one opens 31 days ahead, the other 14. The wizard offered
a Thursday three weeks out (the 31-day doctor's), and the check on submit gave
that minute to the 14-day doctor and answered «Ese día todavía no está
habilitado». The minute a patient may take belongs to a doctor whose window
reaches it — the grid, the hold and the submit ask the same question.
"""
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from app import connectors

from app.modules.turnos import booking_horizon, booking_limits, booking_requests, remedies, slot_holds
from app.patient_web import catalog, site_availability, site_base, site_catalog, site_centers

# Friday 2026-10-16, 08:00: Thursday 2026-11-05 is 20 days ahead.
NOW = datetime(2026, 10, 16, 8)
DAY_20 = "2026-11-05"
DAY_34 = "2026-11-19"   # beyond both windows
SERVICE = {"id": "eco", "nombre": "Ecografía", "modo": "solicitud", "cluster": "diagnostico",
           "centro": "hospital"}
THURSDAY = {"dias": [4], "desde": "14:00", "hasta": "15:40", "cada_min": 20}


def _doctor(did, days):
    return {"id": did, "nombre": "Doctor " + did, "cluster": "diagnostico", "centro": "hospital",
            "especialidad": "Ecografía",
            "centros": [{"centro": "hospital", "dias_anticipacion": days, "franjas": [dict(THURSDAY)]}]}


# The 14-day doctor comes first in the catalog: the first agenda holding the
# minute is not the one whose window reaches it.
SHORT, LONG = _doctor("short", 14), _doctor("long", 31)
DOCTORS = [SHORT, LONG]


class OneOwnerForAnOfferedMinute(unittest.TestCase):
    def setUp(self):
        by_id = {d["id"]: d for d in DOCTORS}
        for target, name, value in (
                (booking_requests, "_service_full", SERVICE),
                (booking_limits, "_service_doc", SERVICE),
                (catalog, "doctors", DOCTORS),
                (site_catalog, "_doctors", DOCTORS),
                (site_availability, "_slot_source_info", {}),
                (connectors, "adapter_for", None),
                (site_availability, "_place_of", {}),
                (site_base, "_now_art", NOW),
                (booking_horizon, "_local_now", NOW),
                (slot_holds, "taken", set()),
                (site_centers, "main_center_text", "Hospital, Calle 1")):
            patcher = patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(catalog, "doctor_doc", side_effect=by_id.get)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _grid(self):
        data = site_availability._appointments_for_service(SERVICE)
        return {(t["dia"], t["hora"]) for m in data.get("medicos") or [] for t in m["turnos"]}

    def test_the_wizard_offers_the_long_window_thursday(self):
        self.assertIn((DAY_20, "14:20"), self._grid())
        self.assertNotIn((DAY_34, "14:20"), self._grid())

    def test_the_offered_minute_belongs_to_the_doctor_whose_window_reaches_it(self):
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", DAY_20, "14:20"), "long")
        # Inside both windows the catalog order still decides, as before.
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", "2026-10-22", "14:20"), "short")

    def test_every_offered_minute_passes_the_submit_check(self):
        refused = [(d, h) for d, h in sorted(self._grid())
                   if booking_horizon.check_slot("eco", d, h, now=NOW,
                       doctor_id=booking_requests._resolve_slot_doctor("eco", d, h))]
        self.assertEqual(refused, [])

    def test_the_hold_takes_the_offered_minute(self):
        self.assertIsNone(booking_horizon.check_slot("eco", DAY_20, "14:20", now=NOW))

    def test_the_queue_names_the_doctor_of_the_moment_the_request_was_sent(self):
        from app.modules.turnos import booking_queue
        later = datetime(2026, 10, 24, 8)   # the 14-day window reaches the 5th too
        picked = {"dia": DAY_20, "hora": "14:20"}
        with patch.object(booking_horizon, "_local_now", side_effect=lambda now: now or later), \
             patch.object(catalog, "doctor_by_id", side_effect={d["id"]: d for d in DOCTORS}.get):
            sent = booking_queue._requested_doctor_name({"servicio_id": "eco", "created": NOW.isoformat()}, picked)
            unknown = booking_queue._requested_doctor_name({"servicio_id": "eco"}, picked)
        self.assertEqual(sent.lower(), "doctor long")
        self.assertEqual(unknown.lower(), "doctor short")

    def test_the_doctor_the_patient_pinned_owns_the_minute_he_holds(self):
        # A doctor's own page offers his window: the check reads that one, not the union's.
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", "2026-10-22", "14:20", prefer="long"), "long")
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", DAY_20, "14:20", prefer="short"), "short")
        # A client-sent id only picks among real holders, never adds one.
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", "2026-10-22", "14:20", prefer="ghost"), "short")
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", "2026-10-22", "14:30", prefer="long"), None)

    def test_a_connector_minute_is_checked_against_its_doctors_window(self):
        # Mi Salud Digital offers 14:30, a minute no local agenda holds; the grid
        # passes it through the block's doctor window (31 days), so the submit must too.
        service = dict(SERVICE, dias_anticipacion=14)
        adapter = Mock()
        adapter.slots_for_service.return_value = {"medicos": [
            {"medico": "Doctor long", "turnos": [{"dia": DAY_20, "hora": "14:30"}]}]}
        from app.patient_web import site_doctors
        with patch.object(booking_requests, "_service_full", return_value=service), \
             patch.object(booking_limits, "_service_doc", return_value=service), \
             patch.object(connectors, "adapter_for", return_value=adapter), \
             patch.object(site_doctors, "_doctor_catalog_by_name",
                          side_effect=lambda name, s=None: LONG if "long" in str(name) else None):
            self.assertTrue(booking_horizon.allows(DAY_20, service, LONG, NOW))   # what the grid asks
            self.assertEqual(booking_requests._resolve_slot_doctor("eco", DAY_20, "14:30"), "long")
            self.assertIsNone(booking_horizon.check_slot("eco", DAY_20, "14:30", now=NOW))

    def test_the_queue_suggests_the_doctor_the_submit_check_gave_the_minute_to(self):
        from app.modules.turnos import booking_queue
        # Inside both windows the catalog order gives the minute to «short»;
        # the alphabet alone would suggest «long».
        row = {"servicio_id": "eco", "created": NOW.isoformat()}
        suggested = booking_queue._suggested_doctor(row, {}, pedido={"dia": "2026-10-22", "hora": "14:20"})
        self.assertEqual((suggested["nombre"], suggested["pedido"]), ("Doctor short", True))
        pinned = booking_queue._suggested_doctor(dict(row, slot_medico_id="long"), {},
                                                 pedido={"dia": "2026-10-22", "hora": "14:20"})
        self.assertEqual(pinned["nombre"], "Doctor long")

    def test_the_queue_never_waits_on_the_connector(self):
        # A live connector read says nothing about when the request was sent,
        # and one per row would make the desk's queue wait on a third party.
        from app.modules.turnos import booking_queue
        adapter = Mock()
        row = {"servicio_id": "eco", "created": NOW.isoformat()}
        picked = {"dia": "2026-10-22", "hora": "14:20"}
        with patch.object(connectors, "adapter_for", return_value=adapter), \
             patch.object(catalog, "doctor_by_id", side_effect={d["id"]: d for d in DOCTORS}.get):
            self.assertEqual(booking_queue._suggested_doctor(row, {}, pedido=picked)["nombre"], "Doctor short")
            self.assertEqual(booking_queue._requested_doctor_name(row, picked).lower(), "doctor short")
        adapter.slots_for_service.assert_not_called()

    def test_an_unreadable_appointment_time_skips_its_row_not_the_queue(self):
        from app.modules.turnos import booking_queue, booking_requests_store
        rows = [{"medico_asignado_id": "long", "turno_dt": "not a date"},
                {"medico_asignado_id": "long", "turno_dt": datetime(2026, 11, 5, 17, 20)}]
        with patch.object(booking_requests_store, "list_approved_future", return_value=rows):
            self.assertEqual(booking_queue._approved_by_doctor_art(), {"id:long": {(DAY_20, "14:20")}})

    def test_a_naive_sent_time_is_utc_as_everywhere_in_the_queue(self):
        from app.modules.turnos import booking_queue
        # 02:00 UTC on the 23rd is 23:00 of the 22nd in Pinamar: the 14-day window
        # reaches the 5th only at midnight, so the minute was still the 31-day doctor's.
        later = datetime(2026, 10, 24, 8)
        with patch.object(booking_horizon, "_local_now", side_effect=lambda now: now or later), \
             patch.object(booking_horizon, "opens_for", return_value="00:00"), \
             patch.object(catalog, "doctor_by_id", side_effect={d["id"]: d for d in DOCTORS}.get):
            sent = booking_queue._requested_doctor_name({"servicio_id": "eco", "created": "2026-10-23T02:00:00"},
                                                        {"dia": DAY_20, "hora": "14:20"})
        self.assertEqual(sent.lower(), "doctor long")
        self.assertEqual(booking_queue._art_wall("2026-10-23T02:00:00"), datetime(2026, 10, 22, 23))
        self.assertEqual(booking_queue._art_wall("2026-10-23T02:00:00+00:00"), datetime(2026, 10, 22, 23))
        self.assertIsNone(booking_queue._art_wall("not a date"))

    def test_beyond_every_window_the_answer_is_the_next_free_hour_not_the_desk(self):
        out = booking_horizon.check_slot("eco", DAY_34, "14:20", now=NOW)
        self.assertEqual(out["error"], "turno_fuera_de_anticipacion")
        self.assertNotIn("admisión", out["detalle"])
        # The day opens with the 31-day window (19 - 30 = the 20th), not the 14-day one.
        self.assertEqual(booking_requests._resolve_slot_doctor("eco", DAY_34, "14:20"), "long")
        self.assertEqual(out["detalle_corto"], "Ese día todavía no se puede pedir: la agenda abre el martes 20.")
        self.assertEqual(out["proximo"], {"dia": "2026-10-22", "hora": "14:00",
                                          "cuando": "jueves 22, 14:00"})
        self.assertEqual(out["accion"]["url"], "/service/eco/book?slot=2026-10-22T14:00")


class TheRefusalNeverSendsToTheDesk(unittest.TestCase):
    """«Acercate a la admisión» sent patients to a desk that answers «solo por
    la web» (salud, 2026-11-18): the remedy is the next open hour or the grid."""

    def _rejection(self, day, nearest=()):
        service = {"id": "eco", "dias_anticipacion": 14}
        with patch.object(site_centers, "main_center_text", return_value="Hospital, Calle 1"), \
             patch.object(remedies, "slots_for", return_value=list(nearest)):
            return booking_horizon.rejection(service, day, None, now=NOW)

    def test_nothing_free_keeps_the_grid_link_and_no_desk(self):
        out = self._rejection(DAY_34)
        self.assertEqual(out["detalle"], "Ese día todavía no se puede pedir: la agenda abre el viernes 6 de noviembre.")
        self.assertEqual(out["accion"]["url"], "/service/eco/book?slots=1")

    def test_the_general_text_names_the_next_free_hour(self):
        out = self._rejection(None, [{"dia": "2026-10-22", "hora": "14:00"}])
        self.assertEqual(out["detalle"], "Ese día todavía no está habilitado. El próximo libre: jueves 22, 14:00.")
        self.assertEqual(out["accion"]["url"], "/service/eco/book?slot=2026-10-22T14:00")

    def test_the_general_text_without_a_free_hour_points_at_the_grid(self):
        out = self._rejection(None)
        self.assertEqual(out["detalle"],
                         "Ese día todavía no está habilitado. Elegí un horario disponible en la agenda del servicio.")
        self.assertEqual(out["accion"]["url"], "/service/eco/book?slots=1")


if __name__ == "__main__":
    unittest.main()
