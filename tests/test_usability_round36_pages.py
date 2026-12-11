"""Usability round 36: the patient pages.

J8 (c4): Obstetricia at the hospital confirms a turno the moment it is asked
(`auto_confirmar`), and its «Cómo funciona» sign said «Pedí tu turno acá y el
hospital te lo confirma.» — the stock sentence of a request the centre
reviews, hand-kept in the pack. The sign's confirmation sentence comes from
the service's confirmation mode (`booking_create._confirms_itself`'s rule),
never from the pack's copy of it.
"""

import os
import sys
import unittest

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
from app.core import i18n  # noqa: E402

_J8_CARTEL = "Pedí tu turno acá y el hospital te lo confirma. Se atiende: con turno, según agenda."
_J8_SVC = {"id": "obstetricia-j8", "nombre": "Obstetricia", "centro": "hospital", "modo": "solicitud",
           "cartel": _J8_CARTEL}


class TheSignSaysHowTheTurnoIsConfirmed(unittest.TestCase):
    def setUp(self):
        from app.patient_web import site_page_service as P
        self.P = P
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def test_a_service_that_confirms_itself_never_says_the_hospital_confirms(self):
        texto = self.P.cartel_text(dict(_J8_SVC, auto_confirmar=True), semanal="")
        self.assertNotIn("te lo confirma", texto)
        self.assertIn("queda confirmado", texto)
        self.assertIn("Se atiende: con turno, según agenda.", texto)   # the rest of the sign stays

    def test_a_request_the_centre_reviews_keeps_its_sign(self):
        self.assertEqual(self.P.cartel_text(dict(_J8_SVC), semanal=""), _J8_CARTEL)

    def test_a_hand_written_sign_stays_whole(self):
        propio = "Traé la libreta sanitaria. Se atiende con turno."
        self.assertEqual(self.P.cartel_text(dict(_J8_SVC, auto_confirmar=True, cartel=propio), semanal=""),
                         propio)


class TheHomeChatButtonIsThereAtFirstPaint(unittest.TestCase):
    """J5 (c5, c6): on a phone the home's chat button was the floating one,
    which steps aside (hidden, untappable) whenever content sits under it —
    and on the home the first screen is content. c5 saw it over the loading
    cards and tapped it as the cards arrived: the tap timed out on a hidden
    button; c6 never saw it until two scrolls down. The home now has the
    same server-rendered room the booking page has, so on a phone the button
    stands in the page under the search, painted with it and never aside."""

    ANCHOR = 'id="stzc-booking-launcher-anchor"'

    def _home(self):
        from app.core import site_identity
        _lang, token = i18n.bind_lang("es")
        try:
            body, _ctype = site_identity.render_page("index.html", lang=_lang)
        finally:
            i18n.unbind(token)
        return body.decode("utf-8") if isinstance(body, bytes) else body

    def test_the_home_reserves_the_chat_button_under_the_search(self):
        _env.set_env(self, TURNOS_FAKE_AI="1", TURNOS_AI_DISABLED=None)
        page = self._home()
        self.assertIn(self.ANCHOR, page)
        # under the search and its examples, before the rest of the page
        self.assertLess(page.index('id="ejemplos"'), page.index(self.ANCHOR))
        self.assertLess(page.index(self.ANCHOR), page.index('id="directorio-host"'))
        # placed as soon as the anchor is parsed, not at DOMContentLoaded
        after = page[page.index(self.ANCHOR):page.index('id="directorio-host"')]
        self.assertIn("window.stzcPlaceChatControls()", after)
        self.assertIn("window.stzcPlaceChatControls = placeBootstrapControls;", page)
        # its room is reserved at the widths where the button goes inline
        self.assertRegex(page, r"@media\s*\(max-width:1100px\)\s*\{\s*\.stzc-booking-launcher-anchor\{min-height:52px;")

    def test_no_ai_key_no_room_for_a_chat_button(self):
        from unittest import mock
        from app.ai import ai_client
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_AI_DISABLED=None)
        with mock.patch.object(ai_client, "available", return_value=False):
            page = self._home()
        self.assertNotIn(self.ANCHOR, page)


# J4 (c3): Odontología at CAPS Ostende is by arrival, children only on Monday
# and Wednesday. On the night of Friday 4 December the search row and the
# centre page said «Hoy de 8 a 11:30» — Friday is the adults' morning — and
# the service page only the weekdays: the parent of a 9-year-old never learnt
# that the next children's morning is Wednesday 9 (Monday 7 and Tuesday 8 are
# holidays). One reading of the sign names the next window of each group of
# patients its hours are for, from its own hours.
_J4_HORARIO = ("Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); "
               "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h")
_J4_CLOSED = frozenset({"2026-12-07", "2026-12-08"})


def _j4_now():
    import datetime
    from app.core import tz
    return datetime.datetime(2026, 12, 4, 2, 36, tzinfo=tz.tzinfo())   # the c3 run


class TheWalkInNamesEachGroupsNextWindow(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)

    def test_the_sign_knows_its_groups(self):
        from app.core import hours_parse
        self.assertEqual(hours_parse.notas(_J4_HORARIO), ["odontopediatría"])
        self.assertEqual(hours_parse.notas("Lunes a viernes de 8 a 13"), [])

    def test_the_childrens_next_window_skips_the_holidays(self):
        from app.core import hours_parse
        e = hours_parse.estado(_J4_HORARIO, _j4_now().replace(tzinfo=None), _J4_CLOSED, nota="odontopediatría")
        self.assertEqual((e["abierto"], e["off"], e["dia"], e["min"], e["fin"]), (False, 5, 3, 480, 690))

    def test_the_row_names_both_windows_with_their_days(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state(_J4_HORARIO, _j4_now(), _J4_CLOSED)
        self.assertEqual(w["texto"], "Hoy de 8 a 11:30; Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)")

    def test_open_now_still_names_the_childrens_window(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state(_J4_HORARIO, _j4_now().replace(hour=9), _J4_CLOSED)
        self.assertTrue(w["open"])
        self.assertEqual(w["texto"], "Atiende ahora hasta las 11:30; Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)")

    def test_asked_for_a_group_the_row_names_only_its_window(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state(_J4_HORARIO, _j4_now(), _J4_CLOSED, nota="odontopediatría")
        self.assertEqual(w["texto"], "Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)")
        self.assertEqual(w["iso"], "2026-12-09")

    def test_a_sign_with_one_group_reads_as_before(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state("Lunes a viernes de 8 a 13", _j4_now(), _J4_CLOSED)
        self.assertEqual(w["texto"], "Hoy de 8 a 13")

    def test_the_centre_page_row_carries_it(self):
        from unittest import mock
        from app.patient_web import site_base
        from app.patient_web import site_listing_render as R
        cols = [{"key": "prox", "t": "proximo"}]
        rows = [{"prox": {"kind": "walkin", "v": "Vení en el día", "horario": _J4_HORARIO}}]
        with mock.patch.object(site_base, "_now_art", return_value=_j4_now()), \
                mock.patch.object(R, "closed_days", return_value=_J4_CLOSED):
            out = R.enrich_walkins(cols, rows)
        self.assertEqual(out[0]["prox"]["abre"]["dow"], "Hoy de 8 a 11:30; Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)")

    # Narrowed by the code review of round 36 (findings 1, 2, 10): the line
    # left the request page's place block (`_service_request_place_html`,
    # which a walk-in page never renders) for the walk-in page's own hours
    # block; these read the line itself, and test_usability_round36_review
    # reads it on the rendered walk-in page.
    def test_the_service_page_names_the_next_windows(self):
        from unittest import mock
        from app.patient_web import site_base
        from app.patient_web import site_listing_render as R
        from app.patient_web import site_page_service as P
        s = {"id": "odonto-j4", "nombre": "Odontología", "centro": "caps-ostende", "modo": "walkin",
             "horario": _J4_HORARIO}
        with mock.patch.object(site_base, "_now_art", return_value=_j4_now()), \
                mock.patch.object(R, "closed_days", return_value=_J4_CLOSED):
            linea = P._walkin_next_html(s)
        self.assertIn("Hoy de 8 a 11:30; Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)", linea)

    def test_a_booked_service_page_names_no_walk_in_window(self):
        from unittest import mock
        from app.patient_web import site_base
        from app.patient_web import site_listing_render as R
        from app.patient_web import site_page_service as P
        s = {"id": "odonto-j4b", "nombre": "Odontología", "centro": "caps-ostende", "modo": "solicitud",
             "horario": _J4_HORARIO}
        with mock.patch.object(site_base, "_now_art", return_value=_j4_now()), \
                mock.patch.object(R, "closed_days", return_value=_J4_CLOSED), \
                mock.patch.object(P, "shown_hours", return_value=_J4_HORARIO):
            _lugar, semana = P._service_request_place_html(s, {})
        self.assertNotIn("Mié 9 de 8 a 11:30", semana)
        self.assertEqual(P._walkin_next_html(s), "")


if __name__ == "__main__":
    unittest.main()
