"""A specialty page says its order note once: the services' list above says
«No hace falta orden médica.» and the professionals' list below, whose rows
collapse into the same note, leaves it out (usability round 12, /d/cardiologia
said it twice). A list whose rows say something else keeps its own note.

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_order_note_once.py
"""

import os
import sys
import unittest

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.patient_web import site_listing_render as R  # noqa: E402
from app.patient_web import site_page_doctors as D  # noqa: E402

_COLS = [{"key": "nombre", "t": "text"}, {"t": "orden", "key": "orden", "label": "Orden"}]
_NOTE = "No hace falta orden médica."
_WITH = "Hace falta orden médica."


def _rows(*orden):
    return [{"nombre": "n%d" % i, "orden": o} for i, o in enumerate(orden)]


class OrderNoteOnceTest(unittest.TestCase):
    def test_the_note_a_list_says(self):
        self.assertEqual(D._order_note_said(_rows(False, False)), ["sin_orden"])
        self.assertEqual(D._order_note_said(_rows(False)), ["sin_orden"])
        self.assertEqual(D._order_note_said(_rows(True, True)), ["con_orden"])
        self.assertEqual(D._order_note_said(_rows(True)), [], "one row keeps its own cell")
        self.assertEqual(D._order_note_said(_rows(True, False)), [], "mixed: no note")
        self.assertEqual(D._order_note_said([]), [])

    def test_a_note_said_above_is_not_said_again(self):
        alone = R.slot_html(_COLS, _rows(False, False), {"search": False})
        self.assertEqual(alone.count(_NOTE), 1)
        below = R.slot_html(_COLS, _rows(False, False), {"search": False, "notesSaid": ["sin_orden"]})
        self.assertNotIn(_NOTE, below)

    def test_a_different_note_is_still_said(self):
        html = R.slot_html(_COLS, _rows(True, True), {"search": False, "notesSaid": ["sin_orden"]})
        self.assertEqual(html.count(_WITH), 1)


if __name__ == "__main__":
    unittest.main()
