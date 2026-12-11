"""Usability round 39, J2 (c4): changing a Diabetología turno, the calendar
greyed Monday 21 December with «<the doctor> no atiende los lunes», while
the doctor's own page announced «Además, el lunes 21 de diciembre, de 8 a 12».

The live data: that Monday is an `extra` date of the agenda he keeps for
ANOTHER service (Endocrinología, at another centre). Round 37 (J7) read
«no atiende los <día>» from the weekdays of the block's own schedules only
(`site_availability._block_schedules`: the person's windows for THIS
service), so every weekday the person works elsewhere, weekly or on an extra
date, was said not worked at all.

Now a greyed day of a block that names a person reads every schedule that
person keeps (`doctor_windows.sources`, the same source as the doctor's page
«Cuándo atiende»), weekly bands and extra dates alike:

- a date the person works for another service says so, with that service
  and its centre — «El lunes 21 de diciembre Ana Ruiz atiende Endocrinología
  en Hospital Y.»;
- «no atiende los <día>» only for a weekday none of the person's schedules
  works, and no extra date of the calendar falls on; a weekday that has one
  such date elsewhere in the calendar says the dated «El lunes 14 de
  diciembre Ana Ruiz no atiende.»;
- an extra date of the block's own service keeps offering its slots (full,
  or when it opens), never «no atiende»."""

import datetime
import unittest
from unittest import mock

import _env  # noqa: F401

from app.core import i18n, pack_l10n
from app.modules.turnos import site_holidays
from app.patient_web import catalog, site_availability, site_base, site_catalog, site_slot_lines


def _next_monday():
    hoy = datetime.date.today()
    lunes = hoy + datetime.timedelta(days=(7 - hoy.weekday()) % 7 + 7)
    return datetime.datetime.combine(lunes, datetime.time(7, 0))


_LUNES = _next_monday()


def _day(offset):
    return (_LUNES.date() + datetime.timedelta(days=offset)).isoformat()


_SVC_X = {"id": "diabetologia-x", "nombre": "Diabetología", "centro": "caps-x", "modo": "turno"}
_SVC_Y = {"id": "endocrinologia-y", "nombre": "Endocrinología", "centro": "hospital-y", "modo": "turno"}
_CENTROS = {"caps-x": "CAPS X", "hospital-y": "Hospital Y"}


def _doctor(extra_x=None):
    return {
        "id": "ana-ruiz", "nombre": "Ana Ruiz", "centro": "caps-x",
        "servicios": ["diabetologia-x", "endocrinologia-y"],
        "centros": [
            {"centro": "caps-x",
             "franjas": [{"dias": [3], "desde": "13:00", "hasta": "15:00", "cada_min": 20,
                          "servicio": "diabetologia-x"}],
             "excepciones": [{"tipo": "extra", "fecha": extra_x, "desde": "08:00", "hasta": "10:00",
                              "cada_min": 20}] if extra_x else []},
            {"centro": "hospital-y",
             "franjas": [{"dias": [5], "desde": "08:00", "hasta": "10:00", "cada_min": 20,
                          "servicio": "endocrinologia-y"}],
             # the one-off Monday of the other service (c4's 21 December)
             "excepciones": [{"tipo": "extra", "fecha": _day(7), "desde": "08:00", "hasta": "12:00",
                              "cada_min": 20}]},
        ],
    }


# one free time on the Wednesday of the second week
_BLOCK = {"medico": "Ana Ruiz", "medico_id": "ana-ruiz", "turnos": [{"dia": _day(9), "hora": "13:00"}]}


class _Bound(unittest.TestCase):
    doctor = None

    def setUp(self):
        _, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        doctor = self.doctor or _doctor()
        servicios = {s["id"]: s for s in (_SVC_X, _SVC_Y)}
        for target, name, kw in (
                (site_base, "_today_art", {"return_value": _LUNES.date()}),
                (site_base, "_now_art", {"return_value": _LUNES}),
                (site_holidays, "by_date", {"return_value": {}}),
                (site_availability, "_doctor_for_ref", {"return_value": doctor}),
                (catalog, "services", {"return_value": [dict(s) for s in servicios.values()]}),
                (site_catalog, "_service_by_id", {"side_effect": servicios.get}),
                (site_catalog, "_services", {"return_value": [dict(s) for s in servicios.values()]}),
                (pack_l10n, "center_name", {"side_effect": lambda slug, lang=None: _CENTROS.get(slug, "")})):
            patcher = mock.patch.object(target, name, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)

    def dias(self):
        return {d["dia"]: d for d in site_slot_lines._calendar_days(dict(_SVC_X), _BLOCK, now=_LUNES)}


class ADayThePersonWorksElsewhereSaysWhere(_Bound):
    def test_the_extra_monday_of_another_service_is_not_no_atiende(self):
        dia = self.dias()[_day(7)]
        self.assertNotEqual(dia["estado"], "no_atiende", dia)
        self.assertNotIn("no atiende", dia["texto"])
        self.assertIn("Ana Ruiz atiende Endocrinología en Hospital Y", dia["texto"])

    def test_a_weekly_day_of_another_service_says_where_too(self):
        dia = self.dias()[_day(4)]
        self.assertNotIn("no atiende", dia["texto"])
        self.assertIn("Ana Ruiz atiende Endocrinología en Hospital Y", dia["texto"])

    def test_a_monday_without_the_extra_is_said_by_its_date(self):
        # the same calendar holds an extra Monday: «no atiende los lunes» would contradict it
        dia = self.dias()[_day(0)]
        self.assertNotIn("los lunes", dia["texto"])
        self.assertTrue(dia["texto"].endswith("Ana Ruiz no atiende."), dia)

    def test_a_weekday_nobody_works_still_says_the_weekday(self):
        self.assertEqual(self.dias()[_day(5)]["texto"], "Ana Ruiz no atiende los sábados.")

    def test_english(self):
        _, tok = i18n.bind_lang("en")
        self.addCleanup(i18n.unbind, tok)
        texto = self.dias()[_day(7)]["texto"]
        self.assertIn("Ana Ruiz sees patients in Endocrinología at Hospital Y", texto)


class AnExtraDateOfTheOwnServiceOffersItsDay(_Bound):
    doctor = _doctor(extra_x=_day(1))

    def test_its_own_extra_tuesday_is_a_working_day(self):
        dia = self.dias()[_day(1)]
        self.assertIn(dia["estado"], ("lleno", "abre"), dia)


if __name__ == "__main__":
    unittest.main()
