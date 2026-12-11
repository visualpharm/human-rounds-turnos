"""Usability round 34, J4: the home page's search listed «Abre el lunes 7» on
a site holiday. Every page drawn by the shell prints the upcoming holidays on
`<html data-closed-days>` (`site_shell._closed_days_attr`), which hours.mjs
reads to redraw a sign; the home page and «Acerca de» are Jinja templates,
not the shell, and printed none, so the browser's listing on the home page
opened on a holiday. The two templates now print the same attribute through
the one function."""

import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
import _clock  # noqa: E402
from app.core import site_identity  # noqa: E402
from app.modules.turnos import site_holidays  # noqa: E402

# Thursday 2026-12-03, 19:00 in Buenos Aires.
_THURSDAY = "2026-12-03T22:00:00Z"


class TheTemplatesCarryTheClosedDays(unittest.TestCase):
    def _html_tag(self, page):
        body, _ = site_identity.render_page(page, lang="es")
        text = body.decode("utf-8") if isinstance(body, bytes) else body
        start = text.index("<html")
        return text[start:text.index(">", start) + 1]

    def test_home_and_about_print_the_upcoming_holidays(self):
        _clock.freeze(self, _THURSDAY)
        with mock.patch.object(site_holidays, "by_date",
                               return_value={"2026-12-07": "puente", "2026-12-08": "b", "2026-11-23": "past"}):
            for page in ("index.html", "about.html"):
                with self.subTest(page=page):
                    self.assertIn('data-closed-days="2026-12-07 2026-12-08"', self._html_tag(page))

    def test_no_holidays_no_attribute(self):
        _clock.freeze(self, _THURSDAY)
        with mock.patch.object(site_holidays, "by_date", return_value={}):
            for page in ("index.html", "about.html"):
                with self.subTest(page=page):
                    self.assertNotIn("data-closed-days", self._html_tag(page))


if __name__ == "__main__":
    unittest.main()
