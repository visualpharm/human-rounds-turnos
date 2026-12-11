"""test_doctor_closure_on_service.py - one doctor of a service that sets its own hours falls ill
(Ivan, 2026-11-26: «si alguien se enferma, un médico, cerramos el día que tenía que atender»).

The service keeps its hours; the doctor's own closures at the service's center go on top of them:
- that doctor's minutes are offered nowhere (doctor's agenda, the desk's pool, the group move);
- the other doctor's minutes still are, and the service's anonymous minute stays offered while
  somebody of its pool can take it;
- the affected turnos move to the other doctor or to the nearest dates, never two on one minute;
- taking over the doctor's hours (`reset_doctor`) keeps the doctor's days off.
"""

import datetime
import unittest
from unittest.mock import patch

from app.admin_panel import admin_appointments
from app.modules.turnos import group_resched, schedule_policy
from app.patient_web import site_availability

_LUNES = datetime.datetime(2026, 7, 6, 7, 0)
_DIA = "2026-07-06"
_SERVICIO = {"id": "cardiologia-hosp", "nombre": "Cardiologia", "centro": "hosp", "cluster": "cardio",
             "agenda": {"franjas": [{"dias": [1], "desde": "08:00", "hasta": "09:00", "cada_min": 20}]}}


def _doctor(id_, nombre, cierres=None):
    doc = {"id": id_, "nombre": nombre, "especialidad": "Cardiologia", "cluster": "cardio", "centro": "hosp"}
    if cierres is not None:
        doc["centros"] = [{"centro": "hosp", "franjas": [], "excepciones": cierres}]
    return doc


_ENFERMA = _doctor("dra-a", "Dra A", [{"tipo": "cerrado", "fecha": _DIA, "motivo": "Enferma"}])
_SANO = _doctor("dr-b", "Dr B")


def _horas(slots, dia=_DIA):
    return [t["hora"] for t in slots if t["dia"] == dia]


class TestDoctorAgenda(unittest.TestCase):
    def test_the_closed_doctor_has_no_minute_that_day_the_other_has_all(self):
        with patch.object(site_availability.site_catalog, "_doctors", return_value=[_ENFERMA, _SANO]):
            enferma = [t for a in schedule_policy.doctor_agendas(_ENFERMA, _SERVICIO)
                       for t in site_availability._agenda_slots(a, now=_LUNES, service=_SERVICIO)]
            sano = [t for a in schedule_policy.doctor_agendas(_SANO, _SERVICIO)
                    for t in site_availability._agenda_slots(a, now=_LUNES, service=_SERVICIO)]
        self.assertEqual(_horas(enferma), [])
        self.assertEqual(_horas(sano), ["08:00", "08:20", "08:40"])
        # The next Monday the doctor works again.
        self.assertEqual(_horas(enferma, "2026-07-13"), ["08:00", "08:20", "08:40"])

    def test_a_blocked_hour_closes_only_those_minutes(self):
        medio = _doctor("dra-a", "Dra A", [{"tipo": "bloqueado", "fecha": _DIA, "desde": "08:00", "hasta": "08:40"}])
        with patch.object(site_availability.site_catalog, "_doctors", return_value=[medio, _SANO]):
            slots = [t for a in schedule_policy.doctor_agendas(medio, _SERVICIO)
                     for t in site_availability._agenda_slots(a, now=_LUNES, service=_SERVICIO)]
        self.assertEqual(_horas(slots), ["08:40"])


class TestServiceGrid(unittest.TestCase):
    def test_the_service_minute_stays_while_someone_of_the_pool_can_take_it(self):
        with patch.object(site_availability.site_catalog, "_doctors", return_value=[_ENFERMA, _SANO]):
            slots = site_availability._agenda_slots(_SERVICIO["agenda"], now=_LUNES, service=_SERVICIO)
        self.assertEqual(_horas(slots), ["08:00", "08:20", "08:40"])

    def test_nobody_left_means_no_minute_that_day(self):
        otra = _doctor("dr-b", "Dr B", [{"tipo": "cerrado", "desde_fecha": _DIA, "hasta_fecha": "2026-07-07"}])
        with patch.object(site_availability.site_catalog, "_doctors", return_value=[_ENFERMA, otra]):
            slots = site_availability._agenda_slots(_SERVICIO["agenda"], now=_LUNES, service=_SERVICIO)
        self.assertEqual(_horas(slots), [])
        self.assertEqual(_horas(slots, "2026-07-13"), ["08:00", "08:20", "08:40"])


def _libres():
    return [{"dia": d, "hora": h, "medico": ""} for d in (_DIA, "2026-07-13") for h in ("08:00", "08:20", "08:40")]


class TestDeskPool(unittest.TestCase):
    def test_the_desk_does_not_offer_the_closed_doctor(self):
        with patch.object(admin_appointments.catalog, "doctors", return_value=[_ENFERMA, _SANO]), \
             patch.object(admin_appointments, "_busy_by_doctor",
                          side_effect=lambda nombres, libres: {n: set() for n in nombres}):
            ocupados = admin_appointments._pool_busy(["Dra A", "Dr B"], _libres(), _SERVICIO)
        self.assertEqual(ocupados, {"Dra A": [_DIA + " 08:00", _DIA + " 08:20", _DIA + " 08:40"]})


class TestGroupMove(unittest.TestCase):
    def setUp(self):
        patches = [
            patch.object(admin_appointments.catalog, "doctors", return_value=[_ENFERMA, _SANO]),
            patch.object(admin_appointments, "_busy_by_doctor",
                         side_effect=lambda nombres, libres: {n: set() for n in nombres}),
            patch.object(group_resched, "_other_centers", return_value=[]),
            patch.object(group_resched.catalog, "center_name", return_value="Hospital"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.minutos = group_resched._by_doctor(_SERVICIO, {"libres": _libres(), "medicos": ["Dra A", "Dr B"]})

    def test_spread_minutes_skip_the_closed_doctor(self):
        del_dia = [(t["hora"], t["medico"]) for t in self.minutos if t["dia"] == _DIA]
        self.assertEqual(del_dia, [("08:00", "Dr B"), ("08:20", "Dr B"), ("08:40", "Dr B")])
        self.assertIn({"dia": "2026-07-13", "hora": "08:00", "medico": "Dra A", "suelto": True}, self.minutos)

    def test_turnos_go_to_their_doctors_next_free_day_then_to_the_other_doctor_never_twice(self):
        cache = {(_SERVICIO["id"], False): self.minutos, (_SERVICIO["id"], True): self.minutos}
        taken, out = set(), []
        for i in range(5):
            row = {"id": i, "medico_asignado": "Dra A", "hsi_appointment_id": None}
            out.append(group_resched._proposal_of({}, row, _SERVICIO, cache, taken))
        cuando = [(m["dia"], m["hora"], m["medico"]) for m in out]
        # The same doctor first wherever she has room (2026-11-26), then the other doctor of the service.
        self.assertEqual(cuando, [
            ("2026-07-13", "08:00", "Dra A"), ("2026-07-13", "08:20", "Dra A"), ("2026-07-13", "08:40", "Dra A"),
            (_DIA, "08:00", "Dr B"), (_DIA, "08:20", "Dr B")])
        self.assertEqual(len({(d, h) for d, h, _ in cuando}), len(cuando))

    def test_one_service_minute_never_goes_to_two_doctors(self):
        cache = {(_SERVICIO["id"], False): self.minutos, (_SERVICIO["id"], True): self.minutos}
        taken = set()
        a = group_resched._proposal_of({}, {"id": 1, "medico_asignado": "Dr B"}, _SERVICIO, cache, taken)
        b = group_resched._proposal_of({}, {"id": 2, "medico_asignado": "Dra A"}, _SERVICIO, cache, taken)
        self.assertNotEqual((a["dia"], a["hora"]), (b["dia"], b["hora"]))

    def test_a_turno_without_doctor_takes_the_service_minute(self):
        cache = {(_SERVICIO["id"], False): self.minutos, (_SERVICIO["id"], True): self.minutos}
        m = group_resched._proposal_of({}, {"id": 1, "medico_asignado": None}, _SERVICIO, cache, set())
        self.assertEqual((m["dia"], m["hora"], m["medico"]), (_DIA, "08:00", None))


class TestStoredClosures(unittest.TestCase):
    def test_taking_over_the_hours_keeps_the_days_off(self):
        doc = _doctor("dra-a", "Dra A", [{"tipo": "cerrado", "fecha": _DIA},
                                         {"tipo": "extra", "fecha": _DIA, "desde": "14:00", "hasta": "15:00"}])
        doc["centros"][0]["franjas"] = [{"dias": [1], "desde": "08:00", "hasta": "12:00", "cada_min": 20}]
        reset = schedule_policy.reset_doctor(doc, _SERVICIO)
        self.assertEqual(reset["centros"][0]["franjas"], [])
        self.assertEqual(reset["centros"][0]["excepciones"], [{"tipo": "cerrado", "fecha": _DIA}])

    def test_the_flat_shape_keeps_the_days_off_too(self):
        doc = {"id": "dra-a", "nombre": "Dra A", "centro": "hosp",
               "agenda": {"franjas": [{"dias": [1], "desde": "08:00", "hasta": "12:00", "cada_min": 20}],
                          "excepciones": [{"tipo": "cerrado", "fecha": _DIA},
                                          {"tipo": "extra", "fecha": _DIA, "desde": "14:00", "hasta": "15:00"}]}}
        reset = schedule_policy.reset_doctor(doc, _SERVICIO)
        self.assertFalse(schedule_policy.has_schedule(reset))
        self.assertEqual(schedule_policy.doctor_closures(reset, _SERVICIO), [{"tipo": "cerrado", "fecha": _DIA}])

    def test_a_disabled_doctor_keeps_no_service_minute_open(self):
        apagado = dict(_SANO, _borrado=True)
        closed = schedule_policy.nobody_at(_SERVICIO, [_ENFERMA, apagado])
        self.assertTrue(closed(_DIA, "08:00"))

    def test_with_closures_replaces_only_the_closures_of_that_center(self):
        doc = _doctor("dra-a", "Dra A", [{"tipo": "cerrado", "fecha": "2026-07-01"},
                                         {"tipo": "extra", "fecha": _DIA, "desde": "14:00", "hasta": "15:00"}])
        nuevo = {"tipo": "cerrado", "fecha": _DIA, "motivo": "Enferma"}
        centros = schedule_policy.with_closures(doc, {"hosp": [nuevo], "caps-1": [nuevo]})
        hosp = next(c for c in centros if c["centro"] == "hosp")
        self.assertEqual([e["tipo"] for e in hosp["excepciones"]], ["extra", "cerrado"])
        self.assertEqual(hosp["excepciones"][1], nuevo)
        self.assertEqual(next(c for c in centros if c["centro"] == "caps-1")["franjas"], [])
        # The stored record is not touched.
        self.assertEqual(doc["centros"][0]["excepciones"][0]["fecha"], "2026-07-01")


if __name__ == "__main__":
    unittest.main()
