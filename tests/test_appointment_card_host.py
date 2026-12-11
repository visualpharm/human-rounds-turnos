"""The token pages draw the turno as the ONE appointment card (2026-11-30).

«¿Vas a poder venir?» (appointment_confirm.py) and the waitlist offer
(appointment_offer.py) open from an email with no session, and the link may
have been forwarded: the card host carries the turno, never who it is for.
"""
import html
import json
import os
import re
import sys
import unittest
from unittest import mock
from datetime import datetime, timezone

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", DATABASE_URL="")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.modules.turnos import appointment_confirm, appointment_offer  # noqa: E402
from app.modules.turnos import appointment_page_support as support  # noqa: E402

_ROW = {
    "id": 4711, "dni": "30123456", "nombre": "Ana", "apellido": "Gomez", "email": "ana@example.com",
    "telefono": "2254000000", "servicio_id": "cardiologia", "centro_slug": "hospital", "estado": "aprobada",
    "turno_dt": datetime(2031, 1, 5, 12, 0, tzinfo=timezone.utc), "medico_asignado": "ANA PAZ",
    "confirm_token": "tok-secret", "ai_json": {"campo": "de la orden"}, "animal_nombre": "Firulais",
}
_HOST_RE = re.compile(r'data-appt-card="([^"]*)"')


def _data(page):
    page = page.decode("utf-8") if isinstance(page, bytes) else page
    m = _HOST_RE.search(page)
    return page, (json.loads(html.unescape(m.group(1))) if m else None)


class TestCardHost(unittest.TestCase):
    def test_the_host_carries_the_turno_and_nothing_about_the_person(self):
        out = support.card_host(_ROW, '<p class="lede">Cardiologia</p>')
        page, data = _data(out)
        self.assertIsNotNone(data, page)
        self.assertEqual(set(data), {"item", "center"})
        self.assertLessEqual(set(data["item"]) - {"servicio_nombre"}, set(support.CARD_FIELDS))
        self.assertEqual(data["item"]["servicio_id"], "cardiologia")
        self.assertTrue(data["item"]["turno_dt"].startswith("2031-01-05T09:00"))
        for leak in ("4711", "30123456", "Gomez", "ana@example.com", "2254000000", "tok-secret", "de la orden", "Firulais"):
            self.assertNotIn(leak, page, leak)
        # The plain line stays inside the host: it is the page without the module.
        self.assertIn('<p class="lede">Cardiologia</p></div>', page)
        self.assertIn("hydratePage(document)", page)

    def test_a_row_the_card_cannot_read_leaves_the_plain_line(self):
        self.assertEqual(support.card_host(None, "<p>x</p>"), "<p>x</p>")

    def test_the_offer_slot_is_a_draft_card(self):
        o = {"servicio_id": "cardiologia", "centro_slug": "hospital",
             "slot_dt": datetime(2031, 1, 5, 12, 0, tzinfo=timezone.utc)}
        _page, data = _data(appointment_offer._offer_available_page("tok", "Cardiologia", "Hospital", "domingo 5", o))
        self.assertEqual(data["state"], "draft")
        self.assertNotIn("estado", data["item"])
        # Taken: the card is the request it moved, with its own doctor.
        moved = dict(_ROW, turno_dt=o["slot_dt"])
        with mock.patch.object(appointment_offer, "_booking_of", return_value=moved):
            _page, done = _data(appointment_offer._confirmed_page("Cardiologia", "Hospital", "domingo 5", o))
        self.assertEqual(done["item"]["estado"], "aprobada")
        self.assertTrue(done["item"].get("medico_asignado"))
        self.assertNotIn("state", done)
        # Cancelled or moved since: no card, the plain line.
        with mock.patch.object(appointment_offer, "_booking_of", return_value=None):
            page, gone = _data(appointment_offer._confirmed_page("Cardiologia", "Hospital", "domingo 5", o))
        self.assertIsNone(gone)
        self.assertIn("Cardiologia", page)

    def test_booking_of_needs_the_request_still_on_the_slot(self):
        slot = datetime(2031, 1, 5, 12, 0, tzinfo=timezone.utc)
        o = {"lista_espera_id": 3, "slot_dt": slot}
        with mock.patch.object(appointment_offer.store, "waitlist_row", return_value={"solicitud_id": 4711}):
            for row, expected in ((dict(_ROW, turno_dt=slot), True),
                                  (dict(_ROW, turno_dt=slot, estado="cancelada"), False),
                                  (dict(_ROW, turno_dt=datetime(2031, 1, 6, 12, 0, tzinfo=timezone.utc)), False),
                                  (None, False)):
                with mock.patch.object(appointment_offer.booking_store, "get_booking_request", return_value=row):
                    self.assertEqual(appointment_offer._booking_of(o) is not None, expected, row and row.get("estado"))


class TestConfirmPagesDrawTheCard(unittest.TestCase):
    def test_ask_release_and_confirmed_pages_carry_the_card(self):
        pages = {
            "ask": appointment_confirm._ask_page("tok", "Cardiologia", "Hospital", "domingo 5", "", _ROW),
            "release": appointment_confirm._ask_page("tok", "Cardiologia", "Hospital", "domingo 5", "no", _ROW),
            "si": appointment_confirm._already_page("si", "Cardiologia", "domingo 5", "tok", "cardiologia", _ROW),
        }
        for name, out in pages.items():
            page, data = _data(out)
            self.assertIsNotNone(data, name)
            self.assertEqual(page.count("data-appt-card="), 1, name)
            self.assertNotIn("30123456", page, name)
        # The release step still says what releasing does, outside the card.
        self.assertIn("queda disponible para otra persona", _data(pages["release"])[0])

    def test_without_a_row_the_page_is_the_plain_line(self):
        page, data = _data(appointment_confirm._ask_page("tok", "Cardiologia", "Hospital", "domingo 5"))
        self.assertIsNone(data)
        self.assertIn('<p class="lede">Cardiologia, domingo 5, Hospital.</p>', page)


if __name__ == "__main__":
    unittest.main()
