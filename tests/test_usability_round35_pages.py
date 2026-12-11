"""Usability round 35, F8 (c3): the next walk-in window read «Mañana de 8 a
13» in the search row and on the centre page; a bare «Mañana» over morning
hours reads as «in the morning», and the person doubted which day it was.
Tomorrow carries its weekday and number there too — «Mañana, viernes 4, de 8
a 13» — the dated form every other patient-facing «Mañana» already has
(`date.tomorrow_dated`). One formatter: `site_listing_render.walkin_state`,
twin of listing.mjs walkinAbre (tests/copy-lint.test.mjs compares them)."""

import datetime
import os
import sys
import unittest

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
from app.core import i18n, tz  # noqa: E402
from app.patient_web import site_listing_render  # noqa: E402

# Thursday 3 December 2026, 23:06 in the installation's timezone (the c3 run).
_THURSDAY_NIGHT = datetime.datetime(2026, 12, 3, 23, 6, tzinfo=tz.tzinfo())


class TheWalkInWindowSaysWhichDay(unittest.TestCase):
    def _texto(self, horario, now, lang="es"):
        _, token = i18n.bind_lang(lang)
        try:
            w = site_listing_render.walkin_state(horario, now, [])
        finally:
            i18n.unbind(token)
        return w and w.get("texto")

    def test_tomorrow_carries_its_weekday_and_number(self):
        self.assertEqual(self._texto("Lunes a viernes de 8 a 13", _THURSDAY_NIGHT),
                         "Mañana, viernes 4, de 8 a 13")

    def test_a_later_day_keeps_its_short_form(self):
        friday_night = _THURSDAY_NIGHT + datetime.timedelta(days=1)
        self.assertEqual(self._texto("Lunes a viernes de 8 a 13", friday_night), "Lun 7 de 8 a 13")

    def test_today_stays_today(self):
        morning = _THURSDAY_NIGHT.replace(hour=6)
        self.assertEqual(self._texto("Lunes a viernes de 8 a 13", morning), "Hoy de 8 a 13")


# F5 (c4): Nutrición at CAPS DiabetPin. The sign on top of its page said «Se
# atiende: martes de 8 a 12 h» — a hand-kept copy of the pack's `horario` —
# while «Cuándo se atiende» right under it, read from the agendas, listed
# Tuesday 8–10 and 12–13:30, Wednesday 12–13:30 and Friday 8:30–11:20; the
# change screen repeated «Martes de 8 a 12 h» while it offered a Wednesday.
_F5_HORARIO = "Martes de 8 a 12 h"
_F5_CARTEL = "Pedí tu turno acá y el hospital te lo confirma. Se atiende: martes de 8 a 12 h."
_F5_SVC = {"id": "nutri-f5", "nombre": "Nutrición", "centro": "diabetpin", "modo": "solicitud",
           "horario": _F5_HORARIO, "cartel": _F5_CARTEL}
_F5_DOC = {"id": "d-f5", "nombre": "Doc Uno"}
# the week rows count from Sunday: 2 = Tuesday, 3 = Wednesday, 5 = Friday
_F5_SRC = {"centro": "diabetpin", "servicio": "nutri-f5", "excepciones": [],
           "franjas": [{"dias": [2], "desde": "08:00", "hasta": "10:00"},
                       {"dias": [2, 3], "desde": "12:00", "hasta": "13:30"},
                       {"dias": [5], "desde": "08:30", "hasta": "11:20"}]}


class TheSignSaysNoOtherHours(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from app.modules.turnos import doctor_windows
        from app.patient_web import site_availability
        from app.patient_web import site_page_service as P
        self.P = P
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)
        for target, attr, value in ((P, "service_doctors", ([_F5_DOC], [_F5_DOC])),
                                    (doctor_windows, "for_service", [_F5_SRC]),
                                    (site_availability, "_offers_appointments", True),
                                    (site_availability, "_opens_same_day", False)):
            p = mock.patch.object(target, attr, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_the_block_reads_the_agenda(self):
        # the premise: «Cuándo se atiende» is not the pack's «8 a 12»
        self.assertNotEqual(self.P._mismo_horario(self.P.shown_hours(_F5_SVC)),
                            self.P._mismo_horario(_F5_HORARIO))

    def test_the_sign_drops_its_own_copy_of_the_hours(self):
        html = self.P._service_request_cartel_html(dict(_F5_SVC))
        self.assertIn("Pedí tu turno acá y el hospital te lo confirma.", html)
        self.assertNotIn("8 a 12", html)
        self.assertNotIn("Se atiende", html)

    def test_hours_of_something_else_stay_on_the_sign(self):
        otro = dict(_F5_SVC, cartel=_F5_CARTEL + " Para las indicaciones, acercate de lunes a viernes de 15 a 17 h.")
        html = self.P._service_request_cartel_html(otro)
        self.assertIn("de 15 a 17 h", html)
        self.assertNotIn("8 a 12", html)

    def test_a_page_without_the_block_keeps_the_whole_sign(self):
        sin = dict(_F5_SVC, horario="Con turno, según agenda", cartel="Se atiende: martes de 8 a 12 h.")
        from unittest import mock
        with mock.patch.object(self.P, "shown_hours", return_value=""):
            self.assertIn("Se atiende: martes de 8 a 12 h.", self.P._service_request_cartel_html(sin))

    def test_the_booking_steps_line_is_the_block_hours(self):
        linea = self.P._wizard_hours_line(dict(_F5_SVC))
        self.assertNotEqual(linea, _F5_HORARIO)
        self.assertIn("12 a 13:30", linea)
        self.assertIn("Viernes", linea)


class TheWalkInRowSaysThePageHours(unittest.TestCase):
    """F5, the same place on the walk-in page: a row printed the pack's posted
    «Martes 13Hs» while the service's own page (and its listing cell) read the
    windows tagged on it, «Martes de 13 a 15:30»."""

    def test_the_row_reads_what_the_service_page_prints(self):
        from unittest import mock
        from app.patient_web import site_availability, site_catalog, site_centers, site_page_centers
        svc = {"id": "wk-f5", "nombre": "Vacunatorio", "centro": "c-f5", "modo": "walkin",
               "horario": "Martes 13Hs"}
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)
        for target, attr, value in (
                (site_catalog, "_walkin_services", [svc]),
                (site_catalog, "service_closure", None),
                (site_availability, "notice_of", ""),
                (site_availability, "_walkin_hours", "Martes de 13 a 15.30 h"),
                (site_centers, "_centers_by_slug", {"c-f5": {"name": "CAPS", "slug": "c-f5"}})):
            p = mock.patch.object(target, attr, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        page = getattr(site_page_centers._page_walkin, "__wrapped__", site_page_centers._page_walkin)
        html = page({"id": "sin-turno", "nombre": "Sin turno", "kind": "walkin"}) or b""
        html = html.decode("utf-8") if isinstance(html, bytes) else html
        import re
        filas = re.findall(r'<span class="wk-when">([^<]*)</span>', html)
        self.assertEqual(filas, ["Martes de 13 a 15.30 h"])


if __name__ == "__main__":
    unittest.main()
