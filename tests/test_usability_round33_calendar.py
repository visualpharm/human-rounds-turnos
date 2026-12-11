"""Usability round 33, J3: the «Otras fechas» calendar of a change (the wizard's
own calendar, `?change=<id>`) greyed every day but one with no word, while the
service page promised Friday the 11th; the line saying when the next day opens
sat a scroll away under the calendar. Every greyed day of a block now carries
what it says when touched: full, or when it opens, in the words of that line."""

import datetime
import unittest
from unittest import mock

import _env  # noqa: F401

from app.core import i18n
from app.patient_web import patient_site_router, site_base, site_catalog, site_slot_lines

# Monday 2026-07-06, 07:00 ART.
_LUNES = datetime.datetime(2026, 7, 6, 7, 0)
_MAR_JUE = {"dias": [2, 4], "desde": "08:00", "hasta": "10:00", "cada_min": 20}


def _service(**agenda):
    return {"id": "svc-x", "nombre": "Pediatría", "centro": "caps-x", "modo": "turno",
            "agenda": dict({"franjas": [_MAR_JUE], "dias_anticipacion": 10, "apertura_turnos": "08:00"},
                           **agenda)}


class _Bound(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for name, value in (("_today_art", _LUNES.date()), ("_now_art", _LUNES)):
            patcher = mock.patch.object(site_base, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)


class TheGreyedDaysSayWhy(_Bound):
    def test_a_day_in_the_window_with_nothing_free_says_it_is_full(self):
        block = {"medico": "", "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}
        dias = {d["dia"]: d for d in site_slot_lines._calendar_days(_service(), block, now=_LUNES)}
        self.assertEqual(dias["2026-07-07"]["estado"], "lleno")
        self.assertEqual(dias["2026-07-07"]["texto"], "El martes 7 de julio ya no tiene turnos libres.")
        self.assertEqual(dias["2026-07-14"]["estado"], "lleno")
        self.assertNotIn("2026-07-09", dias, "a day the block offers is never greyed")
        # a day the schedule does not work says so (usability round 37, J7;
        # it said nothing up to round 36)
        self.assertEqual(dias["2026-07-08"]["estado"], "no_atiende")

    def test_a_day_past_the_window_says_when_it_opens_in_the_lines_words(self):
        s = _service()
        block = {"medico": "", "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}
        dias = [d for d in site_slot_lines._calendar_days(s, block, now=_LUNES) if d["estado"] == "abre"]
        self.assertTrue(dias)
        line = site_slot_lines._next_day_line(s, block, now=_LUNES)
        # the first day past the window says exactly what the line under the calendar says
        self.assertEqual(dias[0]["dia"], line["para"])
        self.assertEqual(dias[0]["texto"], line["abre"])
        self.assertTrue(all(d["texto"].startswith("Los turnos del ") for d in dias), dias)
        self.assertLessEqual(max(d["dia"] for d in dias), "2026-07-22")

    def test_walk_in_has_no_greyed_days(self):
        s = dict(_service(), modo="walkin")
        self.assertEqual(site_slot_lines._calendar_days(s, {"turnos": []}, now=_LUNES), [])


class TheAnswerCarriesThem(_Bound):
    def test_each_block_of_the_grid_answer_carries_its_greyed_days(self):
        s = _service()
        slots = {"medicos": [{"medico": "", "medico_id": "", "turnos": [{"dia": "2026-07-09", "hora": "08:00"}]}]}
        with mock.patch.object(site_catalog, "_service_by_id", return_value=s), \
                mock.patch.object(patient_site_router, "_service_slots_only", return_value=slots):
            out = patient_site_router._service_slots_answer("svc-x", None, "fixed", None)
        grises = out["medicos"][0].get("dias_grises") or []
        self.assertIn({"dia": "2026-07-07", "estado": "lleno",
                       "texto": "El martes 7 de julio ya no tiene turnos libres."}, grises)
        self.assertTrue(any(d["estado"] == "abre" for d in grises), grises)


if __name__ == "__main__":
    unittest.main()
