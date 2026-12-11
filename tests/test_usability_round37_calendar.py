"""Usability round 37, J7 (c2, c4): on the booking and «Cambiar día u hora»
calendar, a tap on a day nobody works (Clínica on a Monday) did nothing — a
plain disabled cell — and the sentence of the greyed day touched before
stayed in the box. Round 33/35 explained only the days a schedule works
(full, opens later, holiday, closed); a weekday no schedule of the block
works was never listed, so the wizard drew it disabled and its tap handler
returned before the box.

Now `site_slot_lines._calendar_days` lists those days too, from the same
schedules as the grid (`site_availability._block_schedules`): estado
«no_atiende», «Clínica no atiende los lunes.» — the block's person when it
names one, the service otherwise — one whole phrase per weekday. Only up to
the last day the calendar already explains, so the calendar still ends
there (round 36, J10). The wizard draws a listed day as a live cell that
answers in the same `.wz-calendar-dia` box (`diasDelCalendario`), on the
service page, the doctor's grid and the change alike."""

import datetime
import unittest
from unittest import mock

import _env  # noqa: F401

from app.core import i18n
from app.modules.turnos import site_holidays
from app.patient_web import site_base, site_slot_lines


def _next_monday():
    hoy = datetime.date.today()
    lunes = hoy + datetime.timedelta(days=(7 - hoy.weekday()) % 7 + 7)
    return datetime.datetime.combine(lunes, datetime.time(7, 0))


_LUNES = _next_monday()
_MAR_JUE = {"dias": [2, 4], "desde": "08:00", "hasta": "10:00", "cada_min": 20}


def _day(offset):
    return (_LUNES.date() + datetime.timedelta(days=offset)).isoformat()


def _service(**agenda):
    return {"id": "svc-x", "nombre": "Clínica", "centro": "caps-x", "modo": "turno",
            "agenda": dict({"franjas": [_MAR_JUE], "dias_anticipacion": 10, "apertura_turnos": "08:00"},
                           **agenda)}


# one free time on Thursday of the following week
_BLOCK = {"medico": "", "turnos": [{"dia": _day(10), "hora": "08:00"}]}


class _Bound(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for target, name, value in ((site_base, "_today_art", _LUNES.date()), (site_base, "_now_art", _LUNES),
                                    (site_holidays, "by_date", {})):
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def dias(self, s=None, block=_BLOCK):
        return {d["dia"]: d for d in site_slot_lines._calendar_days(s or _service(), block, now=_LUNES)}


class ADayNobodyWorksSaysSo(_Bound):
    def test_a_monday_says_the_service_does_not_work_mondays(self):
        dias = self.dias()
        self.assertIn(_day(0), dias, "today, a Monday nobody works, answers a tap")
        self.assertEqual(dias[_day(0)]["estado"], "no_atiende")
        self.assertEqual(dias[_day(0)]["texto"], "Clínica no atiende los lunes.")
        self.assertEqual(dias[_day(5)]["texto"], "Clínica no atiende los sábados.")
        self.assertEqual(dias[_day(2)]["texto"], "Clínica no atiende los miércoles.")

    def test_every_day_up_to_the_last_one_explained_is_listed(self):
        dias = self.dias()
        ultimo = max(dias)
        hoy = _LUNES.date()
        dia = hoy
        while dia.isoformat() <= ultimo:
            if dia.isoformat() != _day(10):
                self.assertIn(dia.isoformat(), dias, dia.isoformat() + " is a silent grey day")
            dia += datetime.timedelta(days=1)

    def test_the_calendar_still_ends_on_the_last_day_it_explained(self):
        # nothing past the last working day the schedule explains
        dias = self.dias()
        trabaja = [d for d, v in dias.items() if v["estado"] != "no_atiende"] + [_day(10)]
        self.assertLessEqual(max(dias), max(trabaja))

    def test_a_named_person_is_the_one_who_does_not_work(self):
        block = dict(_BLOCK, medico="Ana Ruiz")
        self.assertEqual(self.dias(block=block)[_day(0)]["texto"], "Ana Ruiz no atiende los lunes.")

    def test_english(self):
        _, tok = i18n.bind_lang("en")
        self.addCleanup(i18n.unbind, tok)
        self.assertEqual(self.dias()[_day(0)]["texto"], "Clínica does not see patients on Mondays.")


class AWorkedDayKeepsItsOwnReason(_Bound):
    def test_a_day_another_band_works_is_not_no_atiende(self):
        s = _service(franjas=[_MAR_JUE, {"dias": [1], "desde": "14:00", "hasta": "15:00", "cada_min": 20}])
        dias = self.dias(s)
        self.assertNotEqual(dias.get(_day(0), {}).get("estado"), "no_atiende")
        self.assertEqual(dias[_day(1)]["estado"], "lleno")

    def test_a_walkin_service_still_has_no_calendar_days(self):
        s = dict(_service(), modo="walkin")
        self.assertEqual(site_slot_lines._calendar_days(s, _BLOCK, now=_LUNES), [])


if __name__ == "__main__":
    unittest.main()
