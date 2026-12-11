"""test_usability_round27_rows.py — usability round 27, J12.

A row whose service's page opens with a notice («Vacuna antirrábica
temporalmente no disponible») led with its hours («Hoy de 9 a 13, sin turno,
por llegada») and left the notice's title as the last plain line. The title
is the first thing the row's availability cell says and the hours follow it:
in the server table engine, on the walk-in page and in the line the chat's
code writes. No new data: the row still carries `aviso` and its hours.
Twin: tests/usability-round27-rows.test.mjs.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round27_rows.py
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
from app.modules.chat import chat_tools  # noqa: E402
from app.patient_web import site_availability, site_catalog, site_page_centers  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

_TITLE = "Vacuna antirrábica temporalmente no disponible"
_BODY = "Consultá por WhatsApp antes de acercarte."
_HOURS = "Lunes a viernes de 9 a 13 h"
_RABIA = {"id": "rabia", "nombre": "Vacuna antirrábica", "centro": "zoo", "cluster": "zoonosis",
          "modo": "walkin", "horario": _HOURS}
_NOTICE = {"title": _TITLE, "body": _BODY, "service_ids": ["rabia"]}
_MARK = f'<span class="lst-notice">{_TITLE}</span>'


class TheNoticeLeadsTheRow(unittest.TestCase):
    def setUp(self):
        token = i18n._ACTIVE.set("es")
        self.addCleanup(i18n._ACTIVE.reset, token)
        for target, attr, value in ((site_catalog, "_doctors", []),
                                    (site_catalog, "_announcements", [_NOTICE])):
            p = mock.patch.object(target, attr, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def _table(self, px):
        cols = [{"key": "nombre", "t": "text"}, {"key": "prox", "t": "proximo"}]
        rows = [{"nombre": "Vacuna antirrábica", "href": "/service/rabia", "prox": dict(px)}]
        return R.slot_html(cols, rows, {"search": False})

    def test_the_server_engine_prints_the_title_and_then_the_cell(self):
        px = site_availability._service_next(_RABIA)
        self.assertEqual(px.get("aviso"), _TITLE)
        html = self._table(px)
        sin = self._table({k: v for k, v in px.items() if k != "aviso"})
        self.assertEqual(html.count(_MARK), 1)
        # still only ADDED: without the notice the table is the same table
        self.assertEqual(html.replace(_MARK, ""), sin)
        # and it opens the cell: nothing of the cell is printed before it
        at = html.index(_MARK)
        self.assertEqual(html[:at], sin[:at])
        self.assertEqual(html[:at].rsplit("<td", 1)[1].count(">"), 1,
                         "the title is the first thing inside its cell")
        self.assertIn("lst-", sin[at:].split("</td>")[0], "the hours follow the title in the same cell")

    def test_the_walk_in_page_says_the_notice_and_then_the_hours(self):
        with mock.patch.object(site_catalog, "_walkin_services", return_value=[_RABIA]):
            html = site_page_centers._page_walkin({"id": "de", "nombre": "Demanda espontánea",
                                                   "kind": "walkin"}).decode()
        self.assertIn(f'</a><span class="wk-when wk-notice">{_TITLE}</span>'
                      f'<span class="wk-when">{_HOURS}</span></li>', html)
        self.assertRegex(html, r"\.wk-notice\{[^}]*font-weight:600")

    def test_the_line_the_chat_writes_says_the_title_first(self):
        fila = {"horario": _HOURS, "ahora": "abierto", "aviso": {"titulo": _TITLE, "texto": _BODY}}
        self.assertEqual(chat_tools.linea_de_horario(fila), f"{_TITLE}. {_HOURS} (abierto)")
        self.assertEqual(chat_tools.linea_de_horario({"aviso": {"titulo": _TITLE}}), _TITLE)


if __name__ == "__main__":
    unittest.main()
