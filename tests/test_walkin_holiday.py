"""A site holiday closes the walk-in sign (demanda espontánea) wherever the
sign's hours are shown: the listing cell drawn by the server, the shell that
hands the dates to hours.mjs, and the chat's reading of the hours.

Before 2026-11-18 the walk-in state read only the weekly text, so on a site
holiday at 07:00 the sign said «Abre hoy, 08:00» while every agenda of the
site was closed that day (site_holidays.py is applied to bookings only).
A holiday keeps the sign's SUNDAY hours: weekday-only walk-ins open on the
next open day, round-the-week ones (guardia) stay open.

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_walkin_holiday.py
"""

import datetime
import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

import _clock  # noqa: E402
from app.core import hours_parse  # noqa: E402
from app.modules.turnos import site_holidays  # noqa: E402
from app.patient_web import site_listing_render, site_shell  # noqa: E402

# Monday 2026-11-23 is the holiday; 10:00Z is 07:00 in Buenos Aires.
_HOLIDAY = {"2026-11-23": "Día de la Soberanía Nacional"}
_MONDAY_7 = "2026-11-23T10:00:00Z"
_MONDAY_10 = "2026-11-23T13:00:00Z"
_WEEKDAYS = "Lunes a viernes de 8 a 13 h"


def _holidays(value=None):
    return mock.patch.object(site_holidays, "by_date", return_value=dict(_HOLIDAY if value is None else value))


def _walkin_row(horario):
    cols = [{"key": "prox", "t": "proximo"}]
    return cols, [{"prox": {"horario": horario}}]


class TestWalkinSignClosesOnSiteHoliday(unittest.TestCase):
    def test_holiday_at_seven_is_not_opens_today(self):
        _clock.freeze(self, _MONDAY_7)
        with _holidays():
            w = site_listing_render.walkin_state(_WEEKDAYS)
        self.assertFalse(w["open"])
        self.assertNotIn("hoy", w["texto"])
        self.assertEqual(w["iso"], "2026-11-24")
        self.assertEqual(w["texto"], "Hoy cerrado; Mañana, martes 24, de 8 a 13")

    def test_an_ordinary_monday_still_opens_today(self):
        _clock.freeze(self, _MONDAY_7)
        with _holidays({}):
            w = site_listing_render.walkin_state(_WEEKDAYS)
        self.assertEqual(w["texto"], "Hoy de 8 a 13")

    def test_holiday_mid_morning_is_not_open_now(self):
        _clock.freeze(self, _MONDAY_10)
        with _holidays():
            w = site_listing_render.walkin_state(_WEEKDAYS)
        self.assertFalse(w["open"])
        self.assertEqual(w["iso"], "2026-11-24")

    def test_round_the_week_walkin_stays_open_on_a_holiday(self):
        _clock.freeze(self, _MONDAY_10)
        with _holidays():
            w = site_listing_render.walkin_state("Lunes a domingo de 8 a 20 h")
        self.assertTrue(w["open"])
        self.assertEqual(w["hasta"], "20:00")

    def test_listing_cell_drawn_by_the_server_skips_the_holiday(self):
        _clock.freeze(self, _MONDAY_7)
        cols, rows = _walkin_row(_WEEKDAYS)
        with _holidays():
            cell = site_listing_render.enrich_walkins(cols, rows)[0]["prox"]
        self.assertNotIn("open", cell)
        self.assertEqual(cell["abre"]["off"], 1)
        self.assertEqual(cell["abre"]["dow"], "Hoy cerrado; Mañana, martes 24, de 8 a 13")

    def test_a_run_of_holidays_gives_the_next_open_day(self):
        # Monday to Friday closed: the next weekday opening is the Monday after.
        closed = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]
        e = hours_parse.estado(_WEEKDAYS, datetime.datetime(2026, 11, 23, 7, 0), closed)
        self.assertEqual((e["off"], e["fecha"]), (7, "2026-11-30"))


class TestShellHandsTheHolidaysToTheBrowser(unittest.TestCase):
    def test_upcoming_holidays_are_on_the_html_element(self):
        _clock.freeze(self, _MONDAY_7)
        with _holidays({"2026-11-23": "a", "2026-12-08": "b", "2026-11-01": "past"}):
            attr = site_shell._closed_days_attr()
        self.assertEqual(attr, ' data-closed-days="2026-11-23 2026-12-08"')

    def test_no_holidays_no_attribute(self):
        _clock.freeze(self, _MONDAY_7)
        with _holidays({}):
            self.assertEqual(site_shell._closed_days_attr(), "")


class TestChatReadsTheSameSign(unittest.TestCase):
    def test_chat_service_info_says_closed_today(self):
        from app.modules.chat import chat_tools
        _clock.freeze(self, _MONDAY_7)
        with _holidays():
            info = chat_tools._estado_sin_turno(_WEEKDAYS)
        self.assertEqual(info, {"ahora": "Hoy cerrado; Mañana, martes 24, de 8 a 13", "cerrado_ahora": True,
                                "feriado_hoy": "Día de la Soberanía Nacional"})

    def test_chat_sentence_is_in_the_conversations_language(self):
        from app.modules.chat import chat_tools
        _clock.freeze(self, _MONDAY_7)
        with _holidays():
            info = chat_tools._estado_sin_turno(_WEEKDAYS, "en")
        self.assertNotIn("Abre", info["ahora"])
        self.assertIn("08:00", info["ahora"])


if __name__ == "__main__":
    unittest.main()
