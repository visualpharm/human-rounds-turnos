"""Usability round 35, F6 (c4, J11): on the «Cambiar día u hora» calendar
Tuesday 8 December (a national holiday on a working Tuesday) and Tuesday 15
(no web hours that day) were plain disabled buttons: a tap answered nothing,
not why, not the waitlist. Round 33 gave a reason only to a day with free
times all taken («lleno») and a day past the window («abre»); a day the
schedule works that offers no time at all — a holiday, a closure, hours kept
off the web — was skipped. Now it says why when touched: a holiday «El {day}
es feriado.», any other such day «El {day} no hay turnos para pedir.» — never
«full», which it is not (review of round 33, finding 6: a doctor's away week
is not «lleno»), and never a waitlist that could not fire. The same answer
feeds every patient calendar of the wizard: the service page, the doctor's
grid and the change."""

import datetime
import unittest
from unittest import mock

import _env  # noqa: F401

from app.core import i18n
from app.modules.turnos import site_holidays
from app.patient_web import site_base, site_slot_lines

# Monday 2026-07-06, 07:00 ART (the round 33 fixture).
_LUNES = datetime.datetime(2026, 7, 6, 7, 0)
_MAR_JUE = {"dias": [2, 4], "desde": "08:00", "hasta": "10:00", "cada_min": 20}
_FERIADOS = {"2026-07-09": "Día de la Independencia", "2026-07-08": "Un miércoles"}


def _service(**agenda):
    return {"id": "svc-x", "nombre": "Pediatría", "centro": "caps-x", "modo": "turno",
            "agenda": dict({"franjas": [_MAR_JUE], "dias_anticipacion": 10, "apertura_turnos": "08:00"},
                           **agenda)}


_BLOCK = {"medico": "", "turnos": [{"dia": "2026-07-16", "hora": "08:00"}]}


class _Bound(unittest.TestCase):
    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for target, name, value in ((site_base, "_today_art", _LUNES.date()), (site_base, "_now_art", _LUNES),
                                    (site_holidays, "by_date", _FERIADOS)):
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def dias(self, s=None, block=_BLOCK):
        return {d["dia"]: d for d in site_slot_lines._calendar_days(s or _service(), block, now=_LUNES)}


class AHolidaySaysItIsAHoliday(_Bound):
    def test_a_working_day_on_a_holiday_says_so(self):
        dias = self.dias()
        self.assertIn("2026-07-09", dias, "a holiday on a working Thursday answers a tap")
        self.assertEqual(dias["2026-07-09"]["estado"], "feriado")
        self.assertEqual(dias["2026-07-09"]["texto"], "El jueves 9 de julio es feriado.")

    def test_a_holiday_the_schedule_does_not_work_says_the_weekday_is_not_worked(self):
        # it said nothing up to round 36; usability round 37, J7: the day
        # nobody works says so, never «feriado» (it would be off anyway)
        self.assertEqual(self.dias()["2026-07-08"]["texto"], "Pediatría no atiende los miércoles.")

    def test_a_holiday_past_the_window_is_a_holiday_too(self):
        with mock.patch.object(site_holidays, "by_date", return_value={"2026-07-21": "Otro feriado"}):
            dias = self.dias()
        self.assertEqual(dias["2026-07-21"]["estado"], "feriado")


class AClosedDayIsNotFull(_Bound):
    def test_a_closure_says_there_is_nothing_to_ask_for(self):
        s = _service(excepciones=[{"tipo": "cerrado", "fecha": "2026-07-14", "motivo": "Licencia"}])
        dias = self.dias(s)
        self.assertEqual(dias["2026-07-14"]["estado"], "cerrado")
        self.assertEqual(dias["2026-07-14"]["texto"], "El martes 14 de julio no hay turnos para pedir.")

    def test_hours_kept_off_the_web_are_not_full_either(self):
        franja = dict(_MAR_JUE, dias=[2], cupos={"web": 0})
        s = _service(franjas=[dict(_MAR_JUE, dias=[4]), franja])
        self.assertEqual(self.dias(s)["2026-07-14"]["estado"], "cerrado")

    def test_a_day_with_times_all_taken_stays_full(self):
        self.assertEqual(self.dias()["2026-07-07"]["estado"], "lleno")

    def test_today_after_its_hours_says_nothing(self):
        tarde = datetime.datetime(2026, 7, 7, 18, 0)
        with mock.patch.object(site_base, "_today_art", return_value=tarde.date()), \
                mock.patch.object(site_base, "_now_art", return_value=tarde):
            dias = {d["dia"]: d for d in site_slot_lines._calendar_days(_service(), _BLOCK, now=tarde)}
        self.assertNotIn("2026-07-07", dias)


if __name__ == "__main__":
    unittest.main()
