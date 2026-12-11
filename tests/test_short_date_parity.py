"""The Python twins of dates.mjs's short date — site_schedule._short_date (the
public list and band) and admin_cola_initial.date_label (the panel's day row,
cortaFija) — write every case of tests/fixtures/short-date.json exactly as
dates.mjs does (tests/short-date-cjk.test.mjs reads the same file): ja and zh
month first and weekday last, every other language unmoved."""
import datetime
import json
import os
import unittest

from app.admin_panel import admin_cola_initial
from app.core import i18n
from app.patient_web import site_schedule, site_studies

_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "short-date.json")


class ShortDateParity(unittest.TestCase):
    def setUp(self):
        with open(_FIXTURE, encoding="utf-8") as fh:
            self.data = json.load(fh)
        self.hoy = datetime.date.fromisoformat(self.data["hoy"])

    def _in(self, lang, run):
        _, tok = i18n.bind_lang(lang)
        try:
            return run()
        finally:
            i18n.unbind(tok)

    def test_every_case(self):
        for c in self.data["cases"]:
            with self.subTest(c=c):
                if c["kind"] == "corta":
                    got = self._in(c["lang"], lambda: site_schedule._short_date(c["dia"], c["hora"], self.hoy))
                elif c["kind"] == "semana":
                    got = self._in(c["lang"], lambda: site_schedule._short_date(c["dia"], c["hora"], self.hoy, week=True))
                else:
                    got = self._in(c["lang"], lambda: admin_cola_initial.date_label(c["dia"], self.hoy))
                self.assertEqual(got, c["out"])

    def test_fixture_covers_every_language(self):
        self.assertEqual({c["lang"] for c in self.data["cases"]}, set(i18n.LANGUAGE_NAMES))

    def test_japanese_in_phrase(self):
        # no article in Japanese: the label stands as it is
        got = self._in("ja", lambda: site_schedule._short_date_in_phrase("2026-11-24", "17:00", self.hoy))
        self.assertEqual(got, "11月24日(火) 17:00")


class BandButtonCase(unittest.TestCase):
    """The band's two forms of one button (from 601px and on a phone) agree on
    «today»: English said «Book Today» and «Book today»."""

    def _label(self, lang, v):
        _, tok = i18n.bind_lang(lang)
        try:
            return site_studies._get_label(v)
        finally:
            i18n.unbind(tok)

    def test_english_today_and_tomorrow_lower(self):
        self.assertEqual(self._label("en", "Today, 14:40"), "Book today, 14:40")
        self.assertEqual(self._label("en", "Tomorrow, Tuesday 17, 09:00"), "Book tomorrow, Tuesday 17, 09:00")

    def test_english_weekday_keeps_its_capital(self):
        self.assertEqual(self._label("en", "Friday 20 November, 13:00"), "Book Friday 20 November, 13:00")

    def test_spanish_unmoved(self):
        self.assertEqual(self._label("es", "Hoy, 14:40"), "Sacar hoy, 14:40")
        self.assertEqual(self._label("es", "Viernes 20 de noviembre, 13:00"), "Sacar el viernes 20 de noviembre, 13:00")


if __name__ == "__main__":
    unittest.main()
