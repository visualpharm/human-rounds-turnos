"""test_usability_round27_alternatives.py — usability round 27, J8.

A service page with no turnos names the other services that do the same and
have one. «Consultorio niño sano» at one center offered «Pediatría» at a
center in another town for an hour the Pediatría of its own center also had:
among turnos at the same time, the one in the patient's center comes first.
An earlier turno elsewhere still leads.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round27_alternatives.py
"""
import unittest
from unittest import mock

from app.patient_web import site_availability, site_catalog, site_centers, site_listing

WORDS = ["control pediátrico", "niño sano", "libreta sanitaria", "vacunas", "crecimiento"]


def _svc(sid, nombre, centro):
    return {"id": sid, "nombre": nombre, "palabras": list(WORDS), "modo": "solicitud",
            "centro": centro, "edad": {"min": None, "max": 14}}


class SameCenterFirstTest(unittest.TestCase):
    def _otros(self, nexts):
        sano = _svc("sano-b", "Consultorio niño sano", "caps-b")
        # the catalog lists the other center's row before the own center's
        servicios = [sano, _svc("ped-a", "Pediatría", "caps-a"), _svc("ped-b", "Pediatría", "caps-b"),
                     _svc("ped-c", "Pediatría", "caps-c")]
        with mock.patch.object(site_catalog, "_services", return_value=servicios), \
                mock.patch.object(site_availability, "_service_next",
                                  side_effect=lambda o: dict(nexts.get(o["id"], {}))), \
                mock.patch.object(site_centers, "_centers_by_slug",
                                  return_value={"caps-a": {"name": "CAPS A"}, "caps-b": {"name": "CAPS B"},
                                                "caps-c": {"name": "CAPS C"}}):
            return [(o["centro"], o["href"].split("?slot=")[1]) for o in site_listing._same_care_sooner(sano)]

    def test_the_same_hour_in_the_own_center_comes_first(self):
        turno = {"kind": "turno", "dia": "2031-03-04", "hora": "08:00"}
        self.assertEqual(
            self._otros({"ped-a": turno, "ped-b": turno, "ped-c": turno}),
            [("CAPS B", "2031-03-04T08:00"), ("CAPS A", "2031-03-04T08:00"), ("CAPS C", "2031-03-04T08:00")])

    def test_an_earlier_turno_elsewhere_still_leads(self):
        self.assertEqual(
            self._otros({"ped-a": {"kind": "turno", "dia": "2031-03-04", "hora": "07:30"},
                         "ped-b": {"kind": "turno", "dia": "2031-03-04", "hora": "08:00"},
                         "ped-c": {"kind": "turno", "dia": "2031-03-04", "hora": "08:00"}}),
            [("CAPS A", "2031-03-04T07:30"), ("CAPS B", "2031-03-04T08:00"), ("CAPS C", "2031-03-04T08:00")])

    def test_a_later_turno_in_the_own_center_does_not_jump_the_queue(self):
        self.assertEqual(
            self._otros({"ped-a": {"kind": "turno", "dia": "2031-03-04", "hora": "08:00"},
                         "ped-b": {"kind": "turno", "dia": "2031-03-05", "hora": "08:00"}}),
            [("CAPS A", "2031-03-04T08:00"), ("CAPS B", "2031-03-05T08:00")])


if __name__ == "__main__":
    unittest.main()
