"""Usability round 50 — code review of the round's fixes (the server's side;
the browser's twins are in tests/usability-round50-review.test.mjs).

R2. A walk-in sign named EVERY closed day it skipped: a doctor away three
    weeks on a Monday-to-Friday sign read fifteen «… cerrado» parts before
    the next opening. Three or more skipped days in a row (no opening between
    them) read as ONE range, «Mañana, lunes 7 cerrado hasta el vie 25 dic»;
    one or two are still named each (the holiday case of round 50, J1).
R3. The blood-donation page printed the hours of a centre it fell back to
    (the main centre, when the link names no place and no one centre names
    the link), a centre `horario` the weekly card cannot draw as raw text,
    and read an age range of a description sentence as hours. Hours come
    only from the link or the centre the page resolved to on its own; only
    what the card draws; a figure followed by a word that is not part of an
    hours text is not an hour.
R5. A context column with an empty value but a «+N centros» control
    (`extra`, the studies' `lugar_mas`) counts as filled.
R6. «Elegí dónde atenderte» is said only when a place column is DRAWN.
N1. The chat's register sentence names every generated language while the
    conversation's language is not settled, and follows «In other languages,
    translate …».
N2. `translate_locales.py --redo`: a language's own list adds to the «*»
    list, never replaces it.
"""

import datetime
import importlib.util
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_language  # noqa: E402
from app.patient_web import site_centers, site_listing, site_news  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "translate_locales_r50_review", os.path.join(ROOT, "scripts", "translate_locales.py"))
translate_locales = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(translate_locales)

SIGN = "Lunes a viernes de 8 a 12"
DOMINGO = datetime.datetime(2026, 12, 6, 10, 0)            # Sunday 6


def _days(first, last):
    d, out = datetime.date.fromisoformat(first), []
    while d <= datetime.date.fromisoformat(last):
        out.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return tuple(out)


LEAVE = _days("2026-12-07", "2026-12-25")                  # three weeks away


def _in(lang, fn):
    _, token = i18n.bind_lang(lang)
    try:
        return fn()
    finally:
        i18n.unbind(token)


class TestALongLeaveIsOneRange(unittest.TestCase):
    def test_three_weeks_away_read_as_one_range(self):
        w = _in("es", lambda: R.walkin_state(SIGN, DOMINGO, frozenset(), LEAVE))
        self.assertEqual(w["texto"], "Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic de 8 a 12")

    def test_the_same_from_site_holidays(self):
        w = _in("es", lambda: R.walkin_state(SIGN, DOMINGO, frozenset(LEAVE)))
        self.assertEqual(w["texto"], "Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic de 8 a 12")

    def test_three_days_are_a_range_two_are_named(self):
        tres = _in("es", lambda: R.walkin_state(SIGN, DOMINGO, frozenset(_days("2026-12-07", "2026-12-09"))))
        self.assertEqual(tres["texto"], "Mañana, lunes 7 cerrado hasta el mié 9; Jue 10 de 8 a 12")
        dos = _in("es", lambda: R.walkin_state(SIGN, DOMINGO, frozenset(_days("2026-12-07", "2026-12-08"))))
        self.assertEqual(dos["texto"], "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a 12")

    def test_english(self):
        w = _in("en", lambda: R.walkin_state(SIGN, DOMINGO, frozenset(), LEAVE))
        self.assertEqual(w["texto"].count("closed"), 1, w["texto"])
        self.assertIn("closed through", w["texto"])

    def test_a_sign_with_groups_says_the_range_once(self):
        sign = "Lunes a viernes de 8 a 11:30; Martes de 13 a 16 (odontopediatría)"
        w = _in("es", lambda: R.walkin_state(sign, DOMINGO, frozenset(), LEAVE))
        self.assertEqual(w["texto"].count("cerrado"), 1, w["texto"])
        self.assertTrue(w["texto"].startswith("Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic"), w["texto"])

    def test_every_language_takes_the_last_day_once_and_never_doubles_the_article(self):
        # «bis am Fr. 25», «jusqu'au le ven 25», «até na sex 25»: the
        # language's own preposition takes the bare date, {last_date}
        doubled = {"de": "bis am ", "fr": "jusqu'au le ", "pt": "até na ", "it": "fino a il "}
        for lang in ("en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"):
            with self.subTest(lang=lang):
                tpl = i18n.t_or("listing.walkin.closed_through", "", lang)
                self.assertEqual(("{last}" in tpl) + ("{last_date}" in tpl), 1, tpl)
                self.assertTrue(tpl.startswith("{day}"), tpl)
                w = _in(lang, lambda: R.walkin_state(SIGN, DOMINGO, frozenset(), LEAVE))
                if lang in doubled:
                    self.assertNotIn(doubled[lang], w["texto"])


BANK = {"slug": "blood-bank", "name": "Blood Bank Service", "address": "Main Rd. 123",
        "jtbd": "Donar sangre es una forma de cuidar a la comunidad."}
MAIN = {"slug": "main-hospital", "name": "Main Hospital", "address": "Main Rd. 1",
        "horario": "Lunes a viernes de 7 a 19"}
LINK = {"id": "donar-sangre", "nombre": "Donar sangre", "palabras": ["donar sangre"],
        "pagina": {"lede": "L"}}
_REAL_CENTERS = site_centers._centers


def _page(*extra, main=MAIN):
    def centers(localize=True):
        return list(_REAL_CENTERS(localize)) + [dict(c) for c in extra]
    with mock.patch.object(site_centers, "_links", lambda localize=True: [LINK]), \
            mock.patch.object(site_centers, "_centers", centers), \
            mock.patch.object(site_centers, "main_center", lambda: dict(main)):
        html = _in("es", lambda: site_news._page_blood_donation().decode())
    start = html.index("Dónde y cuándo donar")
    return html[start:html.index("</section>", start)]


class TestBloodHoursOnlyFromItsOwnPlace(unittest.TestCase):
    def test_the_fallback_centres_hours_are_not_donation_hours(self):
        # two centres name the page: the main centre is shown, not its hours
        where = _page(BANK, dict(BANK, slug="blood-bank-2", name="Second Bank"))
        self.assertIn("Main Hospital", where)
        self.assertNotIn("de 7 a 19", where)
        self.assertIn("Consultá", where)

    def test_a_centre_horario_the_card_cannot_draw_is_not_printed(self):
        where = _page(dict(BANK, horario="Las 24 horas"))
        self.assertNotIn("24 horas", where)
        self.assertIn("Consultá", where)

    def test_an_age_range_is_not_hours(self):
        where = _page(dict(BANK, jtbd="Donar sangre ayuda. Los martes de 16 a 18 años, adolescentes con permiso."))
        self.assertNotIn("Martes, de 16 a 18", where)
        self.assertIn("Consultá", where)

    def test_the_resolved_centres_stated_hours_still_show(self):
        where = _page(dict(BANK, jtbd="Donar sangre ayuda. Recibe donantes de lunes a viernes de 8:00 a 11:00 horas."))
        self.assertIn("Lunes a viernes, de 8 a 11", where)


class TestColumnsAndNote(unittest.TestCase):
    def test_a_more_centres_control_keeps_the_column(self):
        cols = site_listing._cols("servicio", "lugar")
        lugar = next(i for i, c in enumerate(cols) if c["key"] == "lugar")
        rows = [{"nombre": "Ecografía", "href": "/s/e", "lugar": "", "lugar_mas": [{"nombre": "CAPS 1"}]},
                {"nombre": "Rayos", "href": "/s/r", "lugar": ""}]
        skip, _ = R.colapso_uniforme(cols, rows, rows)
        self.assertNotIn(lugar, skip)

    def test_choose_where_only_with_a_drawn_place_column(self):
        cols = site_listing._cols("servicio", "lugar", "proximo")
        sol = {"kind": "solicitud", "sort": "2", "v": "Te confirma el centro"}
        rows = [{"nombre": "Guardia", "href": "/s/g", "lugar": "", "proximo": dict(sol)},
                {"nombre": "Laboratorio", "href": "/s/l", "lugar": "", "proximo": dict(sol)}]
        skip, tipos = R.colapso_uniforme(cols, rows, rows)
        self.assertEqual(tipos, ["solicitud"])
        self.assertFalse(R.elige_lugar(cols, skip))
        html = _in("es", lambda: R.Listing(cols, rows, {"sort": False}).html())
        self.assertNotIn("Elegí dónde", html)
        self.assertIn("El centro te confirma", html)
        # a drawn place column still asks to choose
        con = [dict(rows[0], lugar="CAPS 1"), dict(rows[1], lugar="CAPS 2")]
        html = _in("es", lambda: R.Listing(cols, con, {"sort": False}).html())
        self.assertIn("Elegí dónde", html)


class TestChatRegisterUnsettled(unittest.TestCase):
    def test_every_register_while_no_language_is_settled(self):
        texto = chat_language.rule("Bonjour", codigo="")
        for lang in ("fr", "de", "pt"):
            with self.subTest(lang=lang):
                self.assertIn(i18n.address_form(lang), texto)

    def test_the_register_follows_the_other_languages_sentence(self):
        for texto in (chat_language.rule("Bonjour", codigo=""),
                      chat_language.rule("Bonjour, j'ai besoin d'un rendez-vous", codigo="fr")):
            self.assertGreater(texto.index(i18n.address_form("fr")), texto.index("In other languages, translate"))

    def test_spanish_settled_names_no_register(self):
        self.assertNotIn(i18n.address_form("fr"), chat_language.rule("Hola, necesito un turno", codigo="es"))


class TestRedoMerges(unittest.TestCase):
    def test_a_languages_list_adds_to_the_star_list(self):
        redo = {"*": {"a.b"}, "fr": {"c.d"}}
        self.assertEqual(set(translate_locales._redo_for(redo, "fr")), {"a.b", "c.d"})
        self.assertEqual(set(translate_locales._redo_for(redo, "de")), {"a.b"})
        self.assertEqual(set(translate_locales._redo_for({}, "de")), set())


if __name__ == "__main__":
    unittest.main()
