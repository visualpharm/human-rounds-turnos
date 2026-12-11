"""Walk-in hours belong to the doctor who has them (a hospital report from the
live installation, 2026-12-01): one walk-in service, three doctors, each with
their own days and hours; two of them also book appointments in another
service, one of those has a closure that already ended.

The search listed a single doctor, under hours that were a colleague's (the
service's posted text names every opening of the three), and the two who
also book appointments showed their appointment button alone.

No database, no network: a synthetic catalog patched in.
"""
import datetime
import unittest
from unittest import mock

from app.patient_web import (
    site_availability,
    site_base,
    site_catalog,
    site_listing,
    site_listing_render,
)

# Tuesday 2026-12-01, 13:42 in the installation.
_NOW = datetime.datetime(2026, 12, 1, 13, 42)

_WALKIN = {"id": "general-espontanea", "nombre": "Medicina general - Demanda espontánea",
           "cluster": "clinica", "centro": "caps", "modo": "walkin",
           # the posted text: every opening of the three doctors, no closing time
           "horario": "Jueves de 14Hs, Martes de 16Hs, Jueves de 8Hs, Martes de 8 h"}
_TURNOS = {"id": "general", "nombre": "Medicina general",
           "cluster": "clinica", "centro": "caps", "modo": "solicitud"}
_SERVICES = [_WALKIN, _TURNOS]


def _band(dias, desde, hasta, servicio):
    return {"dias": dias, "desde": desde, "hasta": hasta, "cada_min": 20, "servicio": servicio}


def _doctor(mid, nombre, franjas, excepciones=()):
    return {"id": mid, "nombre": nombre, "especialidad": "Medicina general", "cluster": "clinica",
            "centro": "caps",
            "centros": [{"centro": "caps", "franjas": franjas, "excepciones": list(excepciones)}]}


# appointments on Monday and walk-in on Tuesday afternoon; a closure that ended
_TARDE = _doctor("tarde", "Dolores Tarde",
                 [_band([1], "16:00", "17:00", "general"), _band([2], "16:00", "20:00", "general-espontanea")],
                 [{"tipo": "cerrado", "desde_fecha": "2026-10-16", "hasta_fecha": "2026-11-18"}])
# walk-in and appointments back to back on the same Thursday
_JUEVES = _doctor("jueves", "Teodoro Jueves",
                  [_band([4], "14:00", "16:00", "general-espontanea"), _band([4], "16:00", "19:40", "general")])
# walk-in only
_MANANA = _doctor("manana", "Amadeo Mañana", [_band([2, 4], "08:00", "10:00", "general-espontanea")])
_DOCTORS = [_TARDE, _JUEVES, _MANANA]


class _Catalog(unittest.TestCase):
    def setUp(self):
        for owner, name, value in (
                (site_catalog, "_services", lambda localize=True: _SERVICES),
                (site_catalog, "_doctors", lambda localize=True: _DOCTORS),
                (site_base, "_now_art", lambda: _NOW),
                (site_listing_render, "closed_days", lambda: frozenset())):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _texto(self, px):
        w = site_listing_render.walkin_state(px["horario"], _NOW, frozenset())
        return w["texto"]


class TestEachDoctorShowsTheirOwnWalkInHours(_Catalog):
    def test_the_walkin_only_doctor_never_gets_a_colleagues_window(self):
        px = site_availability._doctor_next(_MANANA, _WALKIN)
        self.assertEqual(px["horario"], "Martes y jueves de 8 a 10 h")
        # Tuesday 13:42: his morning is over, the next one is Thursday 8 to 10
        # (16 h today is a colleague's)
        texto = self._texto(px)
        self.assertNotIn("16", texto)
        self.assertIn("de 8 a 10", texto)

    def test_the_doctor_who_also_books_appointments_keeps_their_walkin_window(self):
        px = site_availability._doctor_next(_TARDE, _WALKIN)
        self.assertEqual(px["kind"], "walkin")
        self.assertEqual(px["horario"], "Martes de 16 a 20 h")
        self.assertIn("de 16 a 20", self._texto(px))

    def test_walkin_and_appointments_back_to_back_stay_apart(self):
        px = site_availability._doctor_next(_JUEVES, _WALKIN)
        # only the walk-in half of the Thursday: 16 to 19:40 is by appointment
        self.assertEqual(px["horario"], "Jueves de 14 a 16 h")

    def test_the_service_row_says_every_window_with_its_closing_time(self):
        px = site_availability._service_next(_WALKIN)
        self.assertEqual(px["horario"],
                         "Martes de 8 a 10 y de 16 a 20 h y jueves de 8 a 10 y de 14 a 16 h")
        self.assertIn("de 16 a 20", self._texto(px))

    def test_a_note_a_person_wrote_in_the_posted_text_is_kept(self):
        svc = dict(_WALKIN, horario="Martes de 16Hs (traer libreta)")
        with mock.patch.object(site_catalog, "_services", lambda localize=True: [svc, _TURNOS]):
            self.assertEqual(site_availability._service_next(svc)["horario"], svc["horario"])
            # the doctor's own hours are still the doctor's
            self.assertEqual(site_availability._doctor_next(_TARDE, svc)["horario"], "Martes de 16 a 20 h")

    def test_posted_hours_that_say_when_it_closes_are_not_shrunk_to_the_tagged_ones(self):
        # tagged so far: three doctors of a service open all week
        svc = dict(_WALKIN, horario="Lunes a viernes de 8 a 20 h")
        with mock.patch.object(site_catalog, "_services", lambda localize=True: [svc, _TURNOS]):
            self.assertEqual(site_availability._service_next(svc)["horario"], svc["horario"])

    def test_an_untagged_window_counts_for_the_doctors_own_service_only(self):
        sin_marca = {"dias": [5], "desde": "09:00", "hasta": "11:00", "cada_min": 20}
        propio = _doctor("propio", "Propio Suyo", [_band([2], "08:00", "10:00", "general-espontanea"), sin_marca])
        with mock.patch.object(site_availability.site_doctors, "_doctor_service", lambda m: _WALKIN):
            self.assertEqual(site_availability._doctor_next(propio, _WALKIN)["horario"],
                             "Martes de 8 a 10 h y viernes de 9 a 11 h")
        with mock.patch.object(site_availability.site_doctors, "_doctor_service", lambda m: _TURNOS):
            self.assertEqual(site_availability._doctor_next(propio, _WALKIN)["horario"], "Martes de 8 a 10 h")

    def test_a_doctor_without_hours_tagged_on_it_reads_the_posted_text(self):
        suelto = _doctor("suelto", "Suelto Sin Horario", [])
        self.assertEqual(site_availability._doctor_next(suelto, _WALKIN)["horario"], _WALKIN["horario"])


class TestTheSearchListsAllThree(_Catalog):
    def _rows(self):
        return {r["id"]: r for r in site_listing._doctors_enriched()}

    def test_the_doctor_of_two_modes_carries_the_walkin_row_for_the_search(self):
        rows = self._rows()
        for mid, horario in (("tarde", "Martes de 16 a 20 h"), ("jueves", "Jueves de 14 a 16 h")):
            row = rows[mid]
            # the row itself stays the bookable one: that is what a search by name shows
            self.assertNotEqual(row["proximo"].get("kind"), "walkin", mid)
            alts = row["sin_turno"]
            self.assertEqual([a["servicio"] for a in alts], ["Medicina general - Demanda espontánea"], mid)
            self.assertEqual(alts[0]["fila"]["proximo"]["horario"], horario, mid)
            self.assertEqual(alts[0]["fila"]["proximo"]["kind"], "walkin", mid)
            # still a search term of the row: search.mjs decides which form to draw
            self.assertIn("Medicina general - Demanda espontánea", row["palabras"], mid)

    def test_the_walkin_only_doctor_is_one_row_with_their_hours(self):
        row = self._rows()["manana"]
        self.assertEqual(row["proximo"]["horario"], "Martes y jueves de 8 a 10 h")
        self.assertNotIn("sin_turno", row)
        self.assertIn("Medicina general - Demanda espontánea", row["palabras"])


if __name__ == "__main__":
    unittest.main()
