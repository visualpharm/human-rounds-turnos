"""Usability round 37: what a walk-in sign says.

J1 (c3, c4): the hospital's 24-hour Guardia said «Vení en el día» in the
search, the listing, the centre's list and its own page, the words of a
walk-in with no hours, while a CAPS window that opens another day named its
day and hour. A sign whose hours are «Las 24 horas, todos los días»
(`site_schedule.round_the_clock`, the reader the page's week block uses)
reads as open now, «Abierta las 24 horas», through the one walk-in reading
(`site_listing_render.walkin_state`) every surface prints.

J8 (c3): the dental walk-in's next children's window skipped Monday 7, a site
closure, and named Wednesday 9 as if Monday had no hours. When the next
regular window of a sign falls on a closed day, the reading names that day
first: «Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)».
"""

import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if TEST_DIR not in sys.path:
    sys.path.insert(0, TEST_DIR)

import _env  # noqa: E402,F401
from app.core import i18n, tz  # noqa: E402

_H24 = "Las 24 horas, todos los días"
_DENTAL = ("Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); "
           "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h")


def _friday_before_dawn():
    """The coming Friday at 02:36 (the reading is computed for it)."""
    hoy = datetime.date.today()
    viernes = hoy + datetime.timedelta(days=(4 - hoy.weekday()) % 7 + 7)
    return datetime.datetime(viernes.year, viernes.month, viernes.day, 2, 36, tzinfo=tz.tzinfo())


def _iso(now, dias):
    return (now.date() + datetime.timedelta(days=dias)).isoformat()


class _Es(unittest.TestCase):
    def setUp(self):
        _, token = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, token)


class TheGuardiaIsOpenRoundTheClock(_Es):
    def test_the_reading_says_open_24_hours(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state(_H24, _friday_before_dawn(), frozenset())
        self.assertTrue(w and w["open"], w)
        self.assertEqual(w["texto"], "Abierta las 24 horas")
        self.assertIsNone(w["hasta"])

    def test_a_day_its_source_is_shut_is_no_open_day(self):
        from app.patient_web import site_listing_render as R
        now = _friday_before_dawn()
        w = R.walkin_state(_H24, now, frozenset(), off=(_iso(now, 0),))
        self.assertFalse(w and w["open"])

    def test_the_listing_cell_says_it(self):
        from app.patient_web import site_base
        from app.patient_web import site_listing_render as R
        cols = [{"key": "proximo", "t": "proximo"}, {"key": "estado", "t": "estado"}]
        p = {"v": "Vení en el día", "kind": "walkin", "sort": "1a", "horario": _H24}
        with mock.patch.object(site_base, "_now_art", return_value=_friday_before_dawn()), \
                mock.patch.object(R, "closed_days", return_value=frozenset()):
            fila = R.enrich_walkins(cols, [{"proximo": dict(p), "estado": dict(p)}])[0]
        self.assertTrue(fila["proximo"].get("open"))
        self.assertTrue(fila["proximo"].get("siempre"))
        self.assertIn("Abierta las 24 horas", R.walkin_open_text(fila["proximo"]))
        self.assertNotIn("Atiende ahora", R.walkin_open_text(fila["proximo"]))

    def test_every_surface_prints_the_one_formatter(self):
        from app.patient_web import site_listing_render as R
        src = open(R.__file__, encoding="utf-8").read()
        # the open label is built in ONE place
        self.assertEqual(src.count('"listing.walkin.open_now"'), 1, "the open label has more than one builder")


class TheSkippedDayIsNamed(_Es):
    def test_the_childrens_window_names_the_closed_monday(self):
        from app.patient_web import site_listing_render as R
        now = _friday_before_dawn()
        lunes, martes = _iso(now, 3), _iso(now, 4)
        w = R.walkin_state(_DENTAL, now, frozenset({lunes, martes}))
        self.assertIsNotNone(w)
        lun = int(lunes[8:])
        mie = int(_iso(now, 5)[8:])
        self.assertIn(f"Lun {lun} cerrado; Mié {mie} de 8 a 11:30 (odontopediatría)", w["texto"])
        self.assertTrue(w["texto"].startswith("Hoy de 8 a 11:30"), w["texto"])

    def test_a_shut_day_of_the_source_is_named_too(self):
        from app.patient_web import site_listing_render as R
        now = _friday_before_dawn()
        w = R.walkin_state("Viernes de 8 a 12 h; Lunes de 8 a 12 h", now, frozenset(), off=(_iso(now, 0),))
        self.assertTrue(w["texto"].startswith("Hoy cerrado; "), w["texto"])
        self.assertIn("de 8 a 12", w["texto"])

    def test_no_closed_day_ahead_names_none(self):
        from app.patient_web import site_listing_render as R
        w = R.walkin_state(_DENTAL, _friday_before_dawn(), frozenset())
        self.assertNotIn("cerrado", w["texto"])

    def test_a_closed_day_with_no_hours_of_its_own_is_not_named(self):
        from app.patient_web import site_listing_render as R
        now = _friday_before_dawn()
        # Saturday holds no hours: closing it hides nothing
        w = R.walkin_state("Lunes de 8 a 12 h", now, frozenset({_iso(now, 1)}))
        self.assertNotIn("cerrado", w["texto"])


_CENTROS = {"centros": [{"slug": "hospital", "name": "Hospital", "address": "Calle 1"}]}
_SERVICIOS = {"servicios": [
    {"id": "guardia-r37", "nombre": "Guardia", "centro": "hospital", "modo": "walkin", "horario": _H24},
    {"id": "odonto-r37", "nombre": "Odontología", "centro": "hospital", "modo": "walkin", "horario": _DENTAL},
]}


class TheServicePageSaysIt(_Es):
    def setUp(self):
        super().setUp()
        from app.patient_web import catalog, site_base
        self._tmp = tempfile.mkdtemp(prefix="r37-walkin-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        webdir = os.path.join(self._tmp, "webdata")
        os.makedirs(webdir)
        for name, doc in (("centros-salud.json", _CENTROS), ("servicios.json", _SERVICIOS),
                          ("medicos.json", {"medicos": []})):
            with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.addCleanup(site_base._CACHE.clear)
        self.addCleanup(catalog._JSON_CACHE.clear)
        self.addCleanup(catalog.invalidate)
        _env.set_env(self, TURNOS_WEBDATA_DIR=webdir)
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        site_base._CACHE.clear()

    def _page(self, sid, closed=frozenset()):
        from app.patient_web import site_base, site_page_service
        from app.patient_web import site_listing_render as R
        with mock.patch.object(site_base, "_now_art", return_value=_friday_before_dawn()), \
                mock.patch.object(R, "closed_days", return_value=closed):
            return site_page_service._page_service(sid).decode()

    def test_the_guardia_page_says_open_24_hours(self):
        page = self._page("guardia-r37")
        self.assertRegex(page, r'<p class="svc-hours-note svc-hours-next">Abierta las 24 horas</p>')

    def test_the_dental_page_names_the_closed_monday(self):
        now = _friday_before_dawn()
        page = self._page("odonto-r37", frozenset({_iso(now, 3)}))
        m = re.search(r'<p class="svc-hours-note svc-hours-next">(Próxima atención:[^<]*)</p>', page)
        self.assertTrue(m, "no next window line")
        self.assertIn(f"Lun {int(_iso(now, 3)[8:])} cerrado;", m.group(1))


if __name__ == "__main__":
    unittest.main()
