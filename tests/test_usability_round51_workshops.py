"""Usability round 51, the workshops page (/d/grupos).

J4: a centre page links its groups as `/d/grupos?center=<slug>` (the link every specialty
of a centre carries, `site_catalog._cluster_href`), but the workshops page ignored the
parameter and listed every group in name order, the visitor's centre lost in the mosaic.
Rule: `_page_cluster` passes the centre to `_page_workshops`, which lists that centre's
groups first and the rest after, each part in name order; no centre, an unknown one, or
one with no group here leaves the page as it was.

J5: a group's room printed as «consultorio <room>» whatever the room was, so a named room
read «consultorio Salón de usos múltiples (SUM)». Rule: the one room formatter
(`site_centers._room_text`, the service page's and the receipt's) reads it: a number or a
code («9», «12B», the pack's «Consultorio 9») takes the label, a named room prints alone.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round51_workshops.py
"""
import json
import re
import unittest
from unittest import mock

import _env  # noqa: F401
from app.core import i18n
from app.patient_web import site_catalog, site_centers, site_page_centers, site_page_doctors

CENTROS = {
    "caps-norte": {"slug": "caps-norte", "name": "CAPS Norte"},
    "caps-sur": {"slug": "caps-sur", "name": "CAPS Sur"},
}
GRUPOS = [
    {"id": "g-ansiedad", "nombre": "Ansiedad", "categoria": "grupos", "centro": "caps-sur",
     "consultorio": "Salón de usos múltiples (SUM)", "horario": "Martes de 10 a 11 h"},
    {"id": "g-bienestar", "nombre": "Bienestar", "categoria": "grupos", "centro": "caps-norte",
     "consultorio": "Consultorio 9", "horario": "Lunes de 9 a 10 h"},
    {"id": "g-caminatas", "nombre": "Caminatas", "categoria": "grupos", "centro": "caps-sur",
     "consultorio": "12B", "horario": "Jueves de 8 a 9 h"},
    {"id": "g-duelo", "nombre": "Duelo", "categoria": "grupos", "centro": "caps-norte",
     "horario": "Viernes de 14 a 15 h"},
]
CLUSTER = {"id": "grupos", "nombre": "Talleres"}


def _tiles(html):
    m = re.search(r'<script type="application/json" class="tiles-data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("\\u003c", "<"))["centros"]


class _Pack(unittest.TestCase):
    def setUp(self):
        _lang, tok = i18n.bind_lang("es")
        self.addCleanup(i18n.unbind, tok)
        for target, attr, value in ((site_catalog, "_services", lambda: list(GRUPOS)),
                                    (site_centers, "_centers_by_slug", lambda: dict(CENTROS))):
            p = mock.patch.object(target, attr, side_effect=value)
            p.start()
            self.addCleanup(p.stop)

    def page(self, center=None):
        if center is None:
            return site_page_centers._page_workshops(CLUSTER).decode()
        return site_page_centers._page_workshops(CLUSTER, center=center).decode()


class TestJ4TheCentreFirst(_Pack):
    def test_the_centres_groups_lead_the_mosaic(self):
        names = [t["nombre"] for t in _tiles(self.page(center="caps-sur"))]
        self.assertEqual(names, ["Ansiedad", "Caminatas", "Bienestar", "Duelo"])
        names = [t["nombre"] for t in _tiles(self.page(center="caps-norte"))]
        self.assertEqual(names, ["Bienestar", "Duelo", "Ansiedad", "Caminatas"])

    def test_no_centre_or_an_unknown_one_keeps_the_plain_page(self):
        plain = self.page()
        self.assertEqual([t["nombre"] for t in _tiles(plain)], ["Ansiedad", "Bienestar", "Caminatas", "Duelo"])
        self.assertEqual(self.page(center="no-such-centre"), plain)

    def test_the_cluster_page_passes_the_centre_through(self):
        seen = []
        with mock.patch.object(site_catalog, "_cluster_by_id", return_value=CLUSTER), \
                mock.patch.object(site_page_centers, "_page_workshops",
                                  side_effect=lambda cl, center=None: seen.append(center) or b""):
            site_page_doctors._page_cluster("grupos", center="caps-sur")
        self.assertEqual(seen, ["caps-sur"])


class TestJ5TheRoom(_Pack):
    def test_a_named_room_prints_alone_a_number_takes_the_label(self):
        sufijos = {t["nombre"]: t["jtbd_suffix"] for t in _tiles(self.page())}
        self.assertEqual(sufijos["Ansiedad"], ", Salón de usos múltiples (SUM)")
        self.assertEqual(sufijos["Bienestar"], ", consultorio 9")
        self.assertEqual(sufijos["Caminatas"], ", consultorio 12B")
        self.assertEqual(sufijos["Duelo"], "")

    def test_the_inline_label_is_the_room_formatters(self):
        self.assertEqual(site_centers._room_text("Consultorio 9", inline=True), "consultorio 9")
        self.assertEqual(site_centers._room_text("SUM", inline=True), "SUM")
        self.assertEqual(site_centers._room_text("Consultorio 9"), "Consultorio 9")


if __name__ == "__main__":
    unittest.main()
