"""A doctor's closed days and vacations close their walk-in hours too.

The walk-in cell of a doctor (and the service row built from the doctors tagged
on it) read the weekly windows only, so a doctor on leave was still offered
«Hoy de 8 a 10» and a patient walked in on a day nobody was there
(list-wording review, 2026-12-01). The cell now carries `cerrado`: the days in
the next weeks on which every window it reads is closed, from the same day
resolution the booked slots use (`site_availability._day_exceptions`). The
sign itself reads them like a Sunday read: nothing that day, the next open day
given.

No database, no network: a synthetic catalog patched in.
"""
import datetime
import unittest
from unittest import mock

from app.core import hours_parse
from app.patient_web import (
    site_availability,
    site_base,
    site_catalog,
    site_listing_render,
)

# Tuesday 2026-12-01, 08:30 in the installation: inside the morning window.
_NOW = datetime.datetime(2026, 12, 1, 8, 30)

_WALKIN = {"id": "espontanea", "nombre": "Demanda espontánea", "cluster": "clinica",
           "centro": "caps", "modo": "walkin", "horario": "Martes y jueves de 8Hs"}
_SERVICES = [_WALKIN]


def _band(dias, desde, hasta):
    return {"dias": dias, "desde": desde, "hasta": hasta, "cada_min": 20, "servicio": "espontanea"}


def _doctor(mid, franjas, excepciones=()):
    return {"id": mid, "nombre": mid.title(), "especialidad": "Medicina general", "cluster": "clinica",
            "centro": "caps",
            "centros": [{"centro": "caps", "franjas": franjas, "excepciones": list(excepciones)}]}


_VACATION = {"tipo": "cerrado", "desde_fecha": "2026-12-01", "hasta_fecha": "2026-12-05"}
_THURSDAY = {"tipo": "cerrado", "fecha": "2026-12-03"}
_FIRST = _doctor("primero", [_band([2, 4], "08:00", "10:00")], [_VACATION])
_SECOND = _doctor("segundo", [_band([4], "08:00", "10:00")], [_THURSDAY])
_FREE = _doctor("libre", [_band([2, 4], "08:00", "10:00")])


class _Catalog(unittest.TestCase):
    def setUp(self):
        self.doctors = [_FIRST, _SECOND, _FREE]
        for owner, name, value in (
                (site_catalog, "_services", lambda localize=True: _SERVICES),
                (site_catalog, "_doctors", lambda localize=True: self.doctors),
                (site_base, "_now_art", lambda: _NOW),
                (site_listing_render, "closed_days", lambda: frozenset())):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _state(self, px, now=_NOW):
        return site_listing_render.walkin_state(px["horario"], now, frozenset(), px.get("cerrado"))


class TestADoctorOnLeaveIsNotOffered(_Catalog):
    def test_the_cell_names_the_closed_days_of_the_doctor(self):
        px = site_availability._doctor_next(_FIRST, _WALKIN)
        self.assertEqual(px["horario"], "Martes y jueves de 8 a 10 h")
        self.assertIn("2026-12-01", px["cerrado"])
        self.assertIn("2026-12-03", px["cerrado"])
        # the next Tuesday is open again
        self.assertNotIn("2026-12-08", px["cerrado"])

    def test_today_closed_is_not_open_now_and_the_next_open_day_is_given(self):
        px = site_availability._doctor_next(_FIRST, _WALKIN)
        w = self._state(px)
        self.assertFalse(w["open"])
        self.assertEqual(w["iso"], "2026-12-08")
        # the same text without the closure said «Atiende ahora»
        self.assertTrue(site_listing_render.walkin_state(px["horario"], _NOW, frozenset())["open"])

    def test_a_doctor_with_no_closure_has_no_closed_days(self):
        px = site_availability._doctor_next(_FREE, _WALKIN)
        self.assertFalse(px.get("cerrado"))
        self.assertTrue(self._state(px)["open"])

    def test_a_closure_on_a_day_without_hours_is_not_listed(self):
        px = site_availability._doctor_next(_FIRST, _WALKIN)
        self.assertNotIn("2026-12-02", px["cerrado"])  # Wednesday: no walk-in window anyway

    def test_a_closed_day_is_nothing_even_when_the_sign_names_sundays(self):
        # a site holiday keeps the sign's Sunday hours; a doctor's leave keeps none
        e = hours_parse.estado("Martes de 8 a 10 h y domingos de 9 a 12 h",
                               datetime.datetime(2026, 12, 1, 7, 0), (), ["2026-12-01"])
        self.assertEqual((e["off"], e["min"]), (5, 9 * 60))

    def test_the_listing_cell_the_server_draws_skips_the_closed_day(self):
        px = site_availability._doctor_next(_FIRST, _WALKIN)
        cols, rows = [{"key": "prox", "t": "proximo"}], [{"prox": px}]
        cell = site_listing_render.enrich_walkins(cols, rows)[0]["prox"]
        self.assertNotIn("open", cell)
        self.assertEqual(cell["abre"]["off"], 7)


class TestTheServiceRowClosesOnlyWhenEveryoneIsOff(_Catalog):
    def test_a_day_one_doctor_still_works_stays_open(self):
        px = site_availability._service_next(_WALKIN)
        self.assertEqual(px["horario"], "Martes y jueves de 8 a 10 h")
        # all three off on no day: «libre» works every Tuesday and Thursday
        self.assertFalse(px.get("cerrado"))

    def test_the_day_all_the_doctors_are_off_is_closed(self):
        self.doctors = [_FIRST, _SECOND]
        px = site_availability._service_next(_WALKIN)
        self.assertIn("2026-12-01", px["cerrado"])  # Tuesday: the only doctor of it is on leave
        self.assertIn("2026-12-03", px["cerrado"])  # Thursday: both off
        self.assertEqual(self._state(px)["iso"], "2026-12-08")

    def test_a_text_a_person_wrote_is_kept_and_closes_nothing(self):
        svc = dict(_WALKIN, horario="Martes de 8Hs (traer libreta)")
        self.doctors = [_FIRST]
        with mock.patch.object(site_catalog, "_services", lambda localize=True: [svc]):
            px = site_availability._service_next(svc)
        self.assertEqual(px["horario"], svc["horario"])
        self.assertFalse(px.get("cerrado"))


if __name__ == "__main__":
    unittest.main()
