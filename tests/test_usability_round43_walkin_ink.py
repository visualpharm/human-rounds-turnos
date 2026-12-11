"""Usability round 43, J6: «Próxima atención» is key information, in ink.

On a walk-in service page the line under the week that says when to come
next («Próxima atención: Hoy de 8 a 11:30; …», «Abierta las 24 horas») was
printed with the hours-note class, whose colour is the hint grey
(`--text-2`), the colour of the side notes («No hay indicaciones
especiales…»). It is the one fact the person came for: it is drawn in the
ink token (`--text`), by its own class next to the note's, in the one
stylesheet every service page uses (`site_shell`). The side notes keep
their grey.
"""
import re
import unittest
from pathlib import Path
from unittest import mock

import _env  # noqa: E402,F401

from app.core import i18n  # noqa: E402
from app.patient_web import site_availability, site_page_service, site_shell  # noqa: E402


def _shell_src():
    """site_shell's source, the one stylesheet every service page uses (read
    and closed: `-W error::ResourceWarning`)."""
    return Path(site_shell.__file__).read_text(encoding="utf-8")


def _rule(css, selector):
    """The declarations of the stand-alone rule `selector{...}`."""
    m = re.search(r"(?m)^[ \t]*" + re.escape(selector) + r"\{([^}]*)\}", css)
    return m.group(1) if m else None


class _Es(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)


class TheNextWindowIsInk(_Es):
    def _html(self, reading):
        s = {"id": "odontologia-r43", "nombre": "Odontología", "modo": "walkin"}
        with mock.patch.object(site_availability, "walkin_reading", return_value=reading):
            return site_page_service._walkin_next_html(s)

    def test_the_next_window_line_has_the_ink_class(self):
        html = self._html({"open": False, "texto": "Hoy de 8 a 11:30"})
        self.assertIn("Próxima atención: Hoy de 8 a 11:30", html)
        self.assertRegex(html, r'<p class="[^"]*\bsvc-hours-next\b[^"]*">')

    def test_open_now_has_it_too(self):
        html = self._html({"open": True, "texto": "Abierta las 24 horas"})
        self.assertRegex(html, r'<p class="[^"]*\bsvc-hours-next\b[^"]*">Abierta las 24 horas</p>')

    def test_the_stylesheet_draws_it_in_the_ink_token(self):
        rule = _rule(_shell_src(), ".svc-hours-next")
        self.assertIsNotNone(rule, "no .svc-hours-next rule")
        self.assertIn("color:var(--text);", rule)
        self.assertNotIn("--text-2", rule)
        self.assertNotIn("--text-3", rule)

    def test_the_ink_rule_comes_after_the_note_rule_so_it_wins(self):
        src = _shell_src()
        nota = src.find(".svc-hours-note{")
        tinta = src.find(".svc-hours-next{")
        self.assertNotEqual(tinta, -1)
        self.assertGreater(tinta, nota)

    def test_side_notes_stay_grey(self):
        src = _shell_src()
        self.assertIn("color:var(--text-2)", _rule(src, ".svc-hours-note") or "")


if __name__ == "__main__":
    unittest.main()
