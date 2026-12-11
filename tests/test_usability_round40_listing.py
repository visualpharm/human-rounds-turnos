"""Usability round 40, J6: a list whose rows are named only by their center.

Under the «Medicina general» heading of /d/clinica every row is one center
(«CAPS Valeria», «CAPS Ostende»), and that name linked the center's whole page:
the person who wanted Medicina general at Valeria had to scroll and filter the
center's page to find it. Rule: when the center is the row's only name (no
«Servicio» column), it opens that row's service at that center — the row's own
page; a table that names the service keeps the center's link to the center.
One column for every such list (`site_listing._place_cols`): the specialty page,
in sections or in one table, and a study's «Dónde te lo hacés».
"""
import json
import re
import unittest
from unittest import mock

import _env  # noqa: F401
from app.patient_web import site_catalog, site_page_doctors, site_studies
from test_cluster_groups import FILAS, SERVICIOS


def _payloads(html):
    return [json.loads(m.group(1)) for m in
            re.finditer(r'<script type="application/json" class="lst-data">(.*?)</script>', html, re.S)]


def _slots(html):
    return re.findall(r'<div class="lst-slot" data-ssr="1">(.*?)</div><script', html, re.S)


def _blocks(svs, filas):
    with mock.patch.object(site_catalog, "_services", return_value=svs):
        return site_page_doctors._cluster_service_blocks("Clínica", svs, filas, {"searchPlaceholder": "Buscar"})


def _centro(p):
    (c,) = [c for c in p["cols"] if c["key"] == "centro"]
    return c


class J6TheCenterOpensItsRowsService(unittest.TestCase):

    def test_under_a_heading_the_center_opens_the_rows_service(self):
        html = _blocks(SERVICIOS, FILAS)
        grupo, _ = _payloads(html)
        self.assertEqual(grupo["cols"][0]["key"], "centro")
        self.assertEqual(_centro(grupo)["href"], "href")
        # what the server draws: «Valeria» opens Medicina general at Valeria, not /center/valeria
        ssr = _slots(html)[0]
        self.assertIn('href="/service/mg-b">Valeria</a>', ssr)
        self.assertNotIn('href="/center/valeria">Valeria</a>', ssr)

    def test_a_table_that_names_the_service_keeps_the_centers_page(self):
        _, otros = _payloads(_blocks(SERVICIOS, FILAS))
        self.assertEqual(otros["cols"][0]["key"], "nombre")
        self.assertEqual(_centro(otros)["href"], "centro_href")

    def test_one_table_named_by_the_center_too(self):
        (p,) = _payloads(_blocks(SERVICIOS[:2], FILAS[:2]))
        self.assertEqual([c["key"] for c in p["cols"]][0], "centro")
        self.assertEqual(_centro(p)["href"], "href")

    def test_a_studys_centers_open_the_study_at_that_center(self):
        s = {"id": "eco-a", "nombre": "Ecografía", "cluster": "diagnostico", "centro": "hospital", "modo": "solicitud"}
        with mock.patch.object(site_catalog, "_cluster_by_id", return_value={"id": "diagnostico", "nombre": "Estudios"}), \
                mock.patch.object(site_catalog, "_services", return_value=[s]):
            html = site_studies._page_study("diagnostico", "ecografia")
        (p,) = _payloads(html.decode() if isinstance(html, bytes) else html)
        self.assertEqual(_centro(p)["href"], "href")


if __name__ == "__main__":
    unittest.main()
