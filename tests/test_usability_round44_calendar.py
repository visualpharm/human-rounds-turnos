"""Usability round 44, B (c1): changing an Endocrinología turno with
«Cualquiera», the service's calendar greyed Monday 7, 14 and 28 December with
«Endocrinología no atiende los lunes» while Monday 21 — the turno being
changed — was green two rows below.

That Monday is an `extra` date of one of the service's schedules. Round 39
(J2) made «no atiende los <día>» read every schedule of the block's PERSON,
extra dates included (`_person_week`); a block that names nobody — the
service's own calendar, «Cualquiera» — still read only the weekly bands of
its schedules, so a weekday worked only on extra dates was said not worked
at all, next to the green extra date.

Now the block's own schedules feed the same weekday reading: a weekday one
of them works on an extra date in the calendar says the dated sentence
(«El lunes 7 de diciembre Endocrinología no atiende.»), and the extra date
itself offers its times, or says it is full, never «no atiende»."""

import datetime
import unittest
from unittest import mock

import _env  # noqa: F401

from app.core import i18n
from app.modules.turnos import site_holidays
from app.patient_web import site_availability, site_base, site_catalog, site_slot_lines


def _next_monday():
    hoy = datetime.date.today()
    lunes = hoy + datetime.timedelta(days=(7 - hoy.weekday()) % 7 + 7)
    return datetime.datetime.combine(lunes, datetime.time(7, 0))


_LUNES = _next_monday()
_MAR_MIE = {"dias": [2, 3], "desde": "12:00", "hasta": "13:30", "cada_min": 15}


def _day(offset):
    return (_LUNES.date() + datetime.timedelta(days=offset)).isoformat()


def _extra(offset):
    return {"tipo": "extra", "fecha": _day(offset), "desde": "08:00", "hasta": "10:00", "cada_min": 30}


def _service(excepciones):
    return {"id": "endo-x", "nombre": "Endocrinología", "centro": "caps-x", "modo": "turno",
            "agenda": {"franjas": [_MAR_MIE], "excepciones": excepciones,
                       "dias_anticipacion": 20, "apertura_turnos": "08:00"}}


# «Cualquiera»: the block names nobody; one free time on the extra Monday of the third week
_ANY = {"medico": "", "turnos": [{"dia": _day(14), "hora": "08:00"}, {"dia": _day(15), "hora": "12:00"}]}


class _Bound(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for target, name, value in ((site_base, "_today_art", _LUNES.date()), (site_base, "_now_art", _LUNES),
                                    (site_holidays, "by_date", {})):
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def dias(self, s, block=_ANY):
        return {d["dia"]: d for d in site_slot_lines._calendar_days(s, block, now=_LUNES)}


class AMondayWorkedOnAnExtraDate(_Bound):
    def test_no_monday_of_that_calendar_says_no_atiende_los_lunes(self):
        dias = self.dias(_service([_extra(14)]))
        lunes = [v for d, v in dias.items() if datetime.date.fromisoformat(d).weekday() == 0]
        self.assertTrue(lunes, dias)
        for v in lunes:
            self.assertNotIn("los lunes", v["texto"], v)

    def test_a_monday_with_nothing_is_said_by_its_date(self):
        dias = self.dias(_service([_extra(14)]))
        self.assertEqual(dias[_day(7)]["estado"], "no_atiende")
        self.assertTrue(dias[_day(7)]["texto"].startswith("El lunes"), dias[_day(7)])
        self.assertTrue(dias[_day(7)]["texto"].endswith("Endocrinología no atiende."), dias[_day(7)])

    def test_the_extra_monday_offers_its_times(self):
        self.assertNotIn(_day(14), self.dias(_service([_extra(14)])))

    def test_a_full_extra_monday_says_it_has_no_free_times(self):
        block = {"medico": "", "turnos": [{"dia": _day(15), "hora": "12:00"}]}
        dia = self.dias(_service([_extra(14)]), block)[_day(14)]
        self.assertEqual(dia["estado"], "lleno", dia)

    def test_a_weekday_nothing_works_still_says_the_weekday(self):
        dias = self.dias(_service([_extra(14)]))
        self.assertEqual(dias[_day(5)]["texto"], "Endocrinología no atiende los sábados.")
        self.assertEqual(dias[_day(3)]["texto"], "Endocrinología no atiende los jueves.")

    def test_without_the_extra_the_weekday_sentence_stays(self):
        dias = self.dias(_service([]), {"medico": "", "turnos": [{"dia": _day(15), "hora": "12:00"}]})
        self.assertEqual(dias[_day(7)]["texto"], "Endocrinología no atiende los lunes.")


class TheServiceOfSeveralDoctors(_Bound):
    """The c1 shape: no agenda of the service's own, each doctor's windows;
    one doctor's extra Monday is the green day of «Cualquiera»."""

    def setUp(self):
        super().setUp()
        doctores = [
            {"id": "doc-a", "nombre": "Ana Ruiz", "centro": "caps-x", "servicios": ["endo-x"],
             "agenda": {"franjas": [dict(_MAR_MIE, servicio="endo-x")], "excepciones": []}},
            {"id": "doc-b", "nombre": "Bruno Sosa", "centro": "caps-x", "servicios": ["endo-x"],
             "agenda": {"franjas": [{"dias": [5], "desde": "08:30", "hasta": "11:20", "cada_min": 20,
                                     "servicio": "endo-x"}],
                        "excepciones": [_extra(14)]}},
        ]
        for target, name, value in ((site_catalog, "_doctors", doctores),):
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def service(self):
        return {"id": "endo-x", "nombre": "Endocrinología", "centro": "caps-x", "modo": "turno",
                "dias_anticipacion": 20, "apertura_turnos": "08:00"}

    def test_the_pool_reads_both_doctors(self):
        self.assertEqual(len(site_availability._block_schedules(self.service(), None)), 2)

    def test_no_monday_says_no_atiende_los_lunes(self):
        dias = self.dias(self.service())
        lunes = [v for d, v in dias.items() if datetime.date.fromisoformat(d).weekday() == 0]
        self.assertTrue(lunes, dias)
        for v in lunes:
            self.assertNotIn("los lunes", v["texto"], v)
        self.assertTrue(dias[_day(7)]["texto"].endswith("Endocrinología no atiende."), dias[_day(7)])

    def test_english(self):
        _, tok = i18n.bind_lang("en")
        self.addCleanup(i18n.unbind, tok)
        texto = self.dias(self.service())[_day(7)]["texto"]
        self.assertNotIn("Mondays", texto)


if __name__ == "__main__":
    unittest.main()
