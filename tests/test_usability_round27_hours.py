"""test_usability_round27_hours.py — usability round 27, J9.

A service whose pack text gives one hour and no closing time («Martes de
13Hs») and whose agenda says nothing else was told by the chat as written in
the pack, while its page's weekly card read «Martes, a las 13:00». What is
said of a service's hours outside its page is the card's line.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round27_hours.py
"""

import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.patient_web import site_page_service as P  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402


def _svc(horario):
    return {"id": "nutricion-caps-x", "nombre": "Nutrición", "centro": "caps-x",
            "modo": "solicitud", "horario": horario}


class StartOnlyHoursTest(unittest.TestCase):
    """`site_schedule.week_card_text`: the weekly card's line for a text with
    hours that open and give no closing time; '' for anything else."""

    def test_one_hour_follows_the_day_in_lowercase(self):
        for crudo, dicho in (
                ("Martes de 13Hs", "Martes, a las 13:00"),
                ("Martes a las 14 h", "Martes, a las 14:00"),
                ("Miércoles 8Hs", "Miércoles, a las 08:00"),
                ("Lunes y viernes de 8Hs", "Lunes y viernes, a las 08:00"),
                ("Lunes, martes y miércoles de 12Hs", "Lunes a miércoles, a las 12:00"),
                ("Lunes a viernes a las 6:15 h", "Lunes a viernes, a las 06:15"),
        ):
            self.assertEqual(site_schedule.week_card_text(crudo), dicho, crudo)

    def test_days_with_other_hours_are_other_lines(self):
        self.assertEqual(site_schedule.week_card_text("Lunes 10Hs ,  Miércoles 12Hs"),
                         "Lunes, a las 10:00; miércoles, a las 12:00")
        self.assertEqual(site_schedule.week_card_text("Lunes de 8Hs,  Miércoles 8Hs y  Viernes 9Hs."),
                         "Lunes y miércoles, a las 08:00; viernes, a las 09:00")

    def test_two_hours_of_one_day_are_listed(self):
        self.assertEqual(site_schedule.week_card_text("Martes 8 y 16 h"), "Martes, 08:00, 16:00")

    def test_anything_else_is_not_rewritten(self):
        # a week where only some days lack a closing time IS the card's text
        # (tests/test_usability_round27_review.py); these are not
        for crudo in ("Lunes a viernes de 8 a 13 h",
                      "Las 24 horas, todos los días", "Con turno, según agenda",
                      "Lunes de 8Hs (odontopediatría)", "Primer lunes de cada mes a las 8 h",
                      "Martes de 13Hs, por orden de llegada", "", None):
            self.assertEqual(site_schedule.week_card_text(crudo), "", crudo)

    def test_no_capital_after_the_comma_in_any_language(self):
        for lang in ("en", "pt", "fr", "it", "de"):
            _, token = i18n.bind_lang(lang)
            try:
                texto = site_schedule.week_card_text("Martes de 13Hs")
            finally:
                i18n.unbind(token)
            # one phrase of the catalog (`date.day_at`): each language places
            # the day and the hour its own way
            self.assertIn("13:00", texto, lang)
            self.assertNotIn("Martes", texto, (lang, texto))
            self.assertNotIn("a las", texto, (lang, texto))
            dia, coma, hora = texto.partition(", ")
            if coma:
                self.assertEqual(hora[:1], hora[:1].lower(), (lang, texto))
        _, token = i18n.bind_lang("en")
        try:
            self.assertEqual(site_schedule.week_card_text("Martes de 13Hs"), "Tuesday, at 13:00")
        finally:
            i18n.unbind(token)


class SaidHoursTest(unittest.TestCase):
    """`service_hours_text` is what the chat tells: the card's line, never the
    pack's «13Hs»."""

    def _dicho(self, horario):
        s = _svc(horario)
        with mock.patch.object(P, "_horario_de_agenda", return_value=""), \
                mock.patch.object(P, "_service_extra_dates", return_value=[]):
            return P.service_hours_text(s)

    def test_start_only_text_is_said_as_the_card_prints_it(self):
        self.assertEqual(self._dicho("Martes de 13Hs"), "Martes, a las 13:00")
        self.assertEqual(self._dicho("Lunes 8Hs y Miércoles 8Hs"), "Lunes y miércoles, a las 08:00")

    def test_a_schedule_with_closing_hours_stays_as_written(self):
        self.assertEqual(self._dicho("Lunes a viernes de 8 a 13 h"), "Lunes a viernes de 8 a 13 h")
        self.assertEqual(self._dicho("Las 24 horas, todos los días"), "Las 24 horas, todos los días")


class NoScriptTextTest(unittest.TestCase):
    """The plain-text copy of the weekly card (what a visitor without script
    and a crawler read) says a start-only hour as the card does, never «14Hs»
    (usability round 44, D3)."""

    def test_start_only_text_is_not_printed_raw(self):
        from app.patient_web import site_listing
        html = site_listing._week_markup("Martes de 8Hs, Jueves 8Hs", "Cuándo se atiende")
        self.assertIn('<p class="sem-txt">Martes y jueves, a las 08:00</p>', html)
        self.assertNotIn("8Hs</p>", html)
        # the wire datum the grid parses stays as the pack wrote it
        self.assertIn('data-horario="Martes de 8Hs, Jueves 8Hs"', html)

    def test_a_schedule_with_closing_hours_stays_as_written(self):
        from app.patient_web import site_listing
        html = site_listing._week_markup("Lunes a viernes de 8 a 13 h", "Horarios")
        self.assertIn('<p class="sem-txt">Lunes a viernes de 8 a 13 h</p>', html)


if __name__ == "__main__":
    unittest.main()
