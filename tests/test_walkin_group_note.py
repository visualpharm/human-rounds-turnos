"""A walk-in row tells today's opening AND closing, and the way to the whole
week; «sin turno, por llegada» is said once, beside the group's title, when
every row of the group is walk-in (the product owner, 2026-11-24, Medicina
General on salud: «Demanda espontánea», «Anticoncepción» wrapped the note
under each row though the line had room).

Correr:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_walkin_group_note.py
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

import _clock  # noqa: E402
from app.core import hours_parse  # noqa: E402
from app.modules.turnos import site_holidays  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

_MONDAY_7 = "2026-11-23T10:00:00Z"  # 07:00 in Buenos Aires
_WEEKDAYS = "Lunes a viernes de 8 a 13 h"
_COLS = [{"key": "nombre", "t": "text"}, {"key": "prox", "t": "proximo"}]
_GRP = {"id": "de", "primary": "Demanda espontánea"}


def _row(name, prox):
    return {"nombre": name, "href": "/service/demanda-" + name, "grupo": dict(_GRP), "prox": prox}


class WalkinGroupNoteTest(unittest.TestCase):
    def setUp(self):
        _clock.freeze(self, _MONDAY_7)
        p = mock.patch.object(site_holidays, "by_date", return_value={})
        p.start()
        self.addCleanup(p.stop)

    def test_estado_gives_the_closing_of_the_next_opening(self):
        import datetime
        e = hours_parse.estado(_WEEKDAYS, datetime.datetime(2026, 11, 23, 7, 0), [])
        self.assertEqual((e["min"], e["fin"]), (8 * 60, 13 * 60))

    def test_all_walkin_group_says_the_mode_once_in_its_title(self):
        rows = [_row("a", {"horario": _WEEKDAYS}), _row("b", {"horario": _WEEKDAYS})]
        html = R.slot_html(_COLS, rows, {"search": False})
        self.assertIn('<span class="lst-grp-l"> sin turno, por llegada</span>', html)
        self.assertNotIn("lst-open-note", html)
        self.assertEqual(html.count("Hoy de 8 a 13"), 2)
        self.assertIn('class="stz-link lst-hours" href="/service/demanda-a#horarios">Horarios</a>', html)

    def test_mixed_group_keeps_the_note_on_each_walkin_row(self):
        rows = [_row("a", {"horario": _WEEKDAYS}),
                _row("b", {"dia": "2026-11-25", "hora": "09:00", "kind": "turno"})]
        html = R.slot_html(_COLS, rows, {"search": False})
        self.assertNotIn("lst-grp-l", html)
        self.assertIn('<span class="lst-open-note"> sin turno, por llegada</span>', html)

    def test_no_hours_no_link(self):
        self.assertEqual(R.hours_link({"kind": "walkin"}, "/service/x"), "")
        self.assertEqual(R.hours_link({"horario": _WEEKDAYS}, ""), "")
        self.assertIn('href="/service/x#top"', R.hours_link({"horario": _WEEKDAYS}, "/service/x#top"))

    def test_a_group_that_already_has_a_secondary_keeps_it(self):
        g = {"id": "x", "primary": "P", "secondary": "Laboratorio"}
        self.assertIs(R.grupo_con_nota(g, True), g)

    def test_group_with_its_own_secondary_keeps_the_note_on_the_rows(self):
        grp = {"id": "lab", "primary": "P", "secondary": "Laboratorio"}
        rows = [dict(_row("a", {"horario": _WEEKDAYS}), grupo=dict(grp)),
                dict(_row("b", {"horario": _WEEKDAYS}), grupo=dict(grp))]
        html = R.slot_html(_COLS, rows, {"search": False})
        self.assertNotIn("sin turno, por llegada</span></th>", html)
        self.assertEqual(html.count('<span class="lst-open-note"> sin turno, por llegada</span>'), 2)

    def test_an_admission_desk_row_is_not_walkin(self):
        self.assertFalse(R.walkin_cell({"kind": "walkin", "admision": {"centro": "CAPS"}}))
        self.assertTrue(R.walkin_cell({"kind": "walkin"}))


class OtherDoctorsLinkTest(unittest.TestCase):
    """«Otros médicos de la especialidad» opens the specialty, even when the
    specialty cell links to the one service the row books."""

    def test_uses_the_specialty_page(self):
        row = {"esp_href": "/service/ergo", "esp_otros_href": "/d/cardiologia"}
        self.assertIn('href="/d/cardiologia"', R.remedio_html(None, row, "/doctor/x"))

    def test_rows_without_the_field_fall_back(self):
        self.assertIn('href="/d/cardiologia"', R.remedio_html(None, {"esp_href": "/d/cardiologia"}, "/doctor/x"))


if __name__ == "__main__":
    unittest.main()
