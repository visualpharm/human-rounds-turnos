"""Code review of usability round 52: the backend findings.

R2 — a walk-in group's note is said once whatever the visitor's language: «the lede already
holds the note» is asked of the PACK-language fields (`nota` inside `descripcion`), never of
the translated text, which pack_l10n translates field by field (so the English lede and the
English note never match as substrings).

R4 — «Cuándo atiende» keeps a weekday closed this week only when the band opens again inside
the page's own horizon, `_LATER_WINDOW_DAYS` from today, not 56 days from the closed day.

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round52_review.py
"""

import datetime
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_usability_round52_doctor_schedule as semana  # noqa: E402
import test_usability_round52_walkin_note as nota  # noqa: E402

from app.core import pack_l10n  # noqa: E402
from app.patient_web import site_page_service  # noqa: E402

# What a translator makes of each field on its own: the lede's last sentence and the note
# say the same thing in other words.
_NOTA_EN = "If it is your first time, the team does a short interview to guide you."
_LEDE_EN = ("Come during the group's hours. On your first visit the team holds a brief "
            "interview to point you the right way.")
_EN = {nota._NOTA: _NOTA_EN, "Acercate durante el horario del grupo. " + nota._NOTA: _LEDE_EN}


def _localize_en(kind, rows, *args, **kwargs):
    if kind != "servicios":
        return rows
    out = []
    for r in rows:
        r = dict(r)
        for campo in ("nota", "descripcion"):
            if r.get(campo):
                r[campo] = _EN.get(r[campo], r[campo])
        out.append(r)
    return out


class R2TheNoteOnceInEveryLanguage(unittest.TestCase):
    # the round's own fixture, without re-running its Spanish tests here
    _clear_caches = staticmethod(nota.WalkinNote._clear_caches)
    _requisitos = nota.WalkinNote._requisitos

    def setUp(self):
        nota.WalkinNote.setUp(self)
        p = mock.patch.object(pack_l10n, "localize", _localize_en)
        p.start()
        self.addCleanup(p.stop)
        self._clear_caches()

    def test_a_lede_holding_the_note_in_the_pack_language_says_it_once_in_english(self):
        html = site_page_service._page_service_body("grupo-con-lede", None)
        html = html.decode("utf-8") if isinstance(html, bytes) else html
        self.assertIn("Come during the group", html)  # the lede, in English
        self.assertNotIn(_NOTA_EN, self._requisitos("grupo-con-lede"))

    def test_the_note_a_lede_lacks_is_said_in_the_visitors_language(self):
        req = self._requisitos("grupo-sur")
        self.assertIn(f"<li>{_NOTA_EN}</li>", req)
        self.assertNotIn(nota._NOTA, req)


# Every Friday from this one (offset 4) to the 29th of January is closed; the first Friday
# open again is 2027-02-05, 60 days from today: outside the page's horizon.
_FRIDAYS_CLOSED = tuple({"tipo": "cerrado", "fecha": (datetime.date(2026, 12, 11)
                                                      + datetime.timedelta(days=7 * k)).isoformat()}
                        for k in range(8))


class R4TheHorizonIsTheDoctorPages(semana._Base):
    excepciones = _FRIDAYS_CLOSED

    def test_a_friday_that_opens_only_after_the_horizon_is_not_promised(self):
        self.assertEqual(datetime.date(2026, 12, 11) + datetime.timedelta(days=56),
                         semana._NOW.date() + datetime.timedelta(days=60))
        self.assertEqual(self.lines(), [("", [2], "08:30", "11:20", "endocrino-sur")])


class R4AFridayInsideTheHorizonStays(semana._Base):
    excepciones = _FRIDAYS_CLOSED[:7]

    def test_a_friday_open_again_inside_the_horizon_is_weekly(self):
        self.assertEqual(self.lines(), semana._WEEK)


if __name__ == "__main__":
    unittest.main()
