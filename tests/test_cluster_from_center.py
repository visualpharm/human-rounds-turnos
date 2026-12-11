"""/d/<area>?center=<slug>: a specialty opened from a center page lists that center first.

Usability round 6 (2026-11-27), #39: from the CAPS Valeria page «odontología» opened the
whole specialty with the hospital on top; the visitor came for Valeria's. The center page's
link carries the center (`site_catalog._cluster_href`), the page marks that center's rows
`lead`, and the listing engine draws `lead` rows first under any sort, the rest below in
their usual order. Without the parameter, or with a center that offers nothing there, the
page is byte for byte the plain one.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_cluster_from_center.py
"""
import json
import re
import unittest
from unittest import mock

import _env  # noqa: F401
from app.core import i18n
from app.patient_web import (site_catalog, site_centers, site_listing, site_listing_render, site_page_centers,
                             site_page_doctors)


def _payloads(html):
    return [json.loads(m.group(1).replace("\\u003c", "<")) for m in
            re.finditer(r'<script type="application/json" class="lst-data">(.*?)</script>', html, re.S)]


def _row(sid, centro, sort, lead=False):
    r = {"nombre": "Odontología", "centro": centro, "centro_href": "/center/" + centro.lower(),
         "href": "/service/" + sid, "proximo": {"kind": "turno", "sort": sort, "v": sort}}
    if lead:
        r["lead"] = True
    return r


class TestTheLink(unittest.TestCase):
    def test_the_specialty_link_carries_the_center_only_when_given(self):
        self.assertEqual(site_catalog._cluster_href("odontologia"), "/d/odontologia")
        self.assertEqual(site_catalog._cluster_href("odontologia", center="caps-valeria"),
                         "/d/odontologia?center=caps-valeria")


class TestTheEngineDrawsLeadRowsFirst(unittest.TestCase):
    def test_lead_rows_first_then_the_rest_soonest_first(self):
        rows = [_row("h", "Hospital", "02026-11-28"), _row("v", "Valeria", "02026-12-04", lead=True),
                _row("o", "Ostende", "02026-11-30")]
        cols = site_listing._cols("centro", "proximo")
        visible = site_listing_render.Listing(cols, rows, {}).visible()
        self.assertEqual([r["centro"] for r in visible], ["Valeria", "Hospital", "Ostende"])

    def test_without_lead_rows_the_order_is_the_usual_one(self):
        rows = [_row("v", "Valeria", "02026-12-04"), _row("h", "Hospital", "02026-11-28")]
        visible = site_listing_render.Listing(site_listing._cols("centro", "proximo"), rows, {}).visible()
        self.assertEqual([r["centro"] for r in visible], ["Hospital", "Valeria"])

    def test_inside_a_group_the_centers_rows_come_first(self):
        svs = [{"id": i, "nombre": "Odontología", "cluster": "odontologia"} for i in ("h", "v", "o")]
        rows = [_row("h", "Hospital", "02026-11-28"), _row("v", "Valeria", "02026-12-04", lead=True),
                _row("o", "Ostende", "02026-11-30"),
                dict(_row("u", "Hospital", "1walkin"), nombre="Urgencias")]
        svs.append({"id": "u", "nombre": "Urgencias", "cluster": "odontologia"})
        with mock.patch.object(site_catalog, "_services", return_value=svs):
            secciones, _otras = site_page_doctors._service_groups(svs, rows)
        self.assertEqual([r["centro"] for r in secciones[0][1]], ["Valeria", "Hospital", "Ostende"])


class TestWhichRowsLead(unittest.TestCase):
    """The row is this center's by the center's ONE address (`center_href`),
    in either place `center_cell` writes it."""

    CENTERS = {"hospital": {"slug": "hospital"}, "oncologia": {"slug": "oncologia"}, "zoo": {"slug": "zoo"}}

    def _lead(self, rows, center, pages=None):
        with mock.patch.object(site_centers, "_centers_by_slug", return_value=self.CENTERS), \
                mock.patch.object(site_centers, "_center_pages", return_value=pages or {}):
            return [bool(r.get("lead")) for r in site_page_doctors._lead_center(rows, center)]

    def test_a_hosted_units_rows_lead_from_the_units_page(self):
        # center_cell: the HOST in centro_href, the unit's own page in centro_sub_href
        rows = [{"centro_href": "/center/hospital"},
                {"centro_href": "/center/hospital", "centro_sub_href": "/center/oncologia"}]
        self.assertEqual(self._lead(rows, "oncologia"), [False, True])
        self.assertEqual(self._lead(rows, "hospital"), [True, True])

    def test_a_center_whose_page_is_an_informational_page(self):
        rows = [{"centro_href": "/zoonosis-info"}, {"centro_href": "/center/hospital"}]
        self.assertEqual(self._lead(rows, "zoo", {"zoo": "/zoonosis-info"}), [True, False])

    def test_no_row_of_the_center_marks_nothing(self):
        rows = [{"centro_href": "/center/hospital"}]
        self.assertEqual(self._lead(rows, "zoo"), [False])
        self.assertEqual(self._lead(rows, "nope"), [False])


class TestTheCentersDoctorsTable(unittest.TestCase):
    """On a center page the Especialidad cells open the same address as the
    page's prose links: the specialty with that center first."""

    M = {"id": "m1", "nombre": "Ana Paz", "cluster": "odontologia", "centro": "caps-valeria",
         "especialidad": "Odontología"}

    def setUp(self):
        tok = i18n.bind_lang("es")[1]
        self.addCleanup(i18n.unbind, tok)

    def test_the_specialty_cells_carry_the_center_only_on_its_page(self):
        row = site_listing._doctor_listing_row(self.M, center="caps-valeria")
        self.assertEqual(row["esp_href"], "/d/odontologia?center=caps-valeria")
        self.assertEqual(row["esp_otros_href"], "/d/odontologia?center=caps-valeria")
        plain = site_listing._doctor_listing_row(self.M)
        self.assertEqual((plain["esp_href"], plain["esp_otros_href"]), ("/d/odontologia", "/d/odontologia"))

    def test_a_cell_that_opens_a_service_stays_that_service(self):
        sv = {"id": "eco", "nombre": "Ecografía", "centro": "caps-valeria", "cluster": "diagnostico"}
        row = site_listing._doctor_listing_row(self.M, sv, center="caps-valeria")
        self.assertEqual(row["esp_href"], "/service/eco")

    def test_every_center_page_of_the_pack_sends_one_address_per_specialty(self):
        seen = 0
        for slug in site_centers._centers_by_slug():
            page = site_page_centers._page_center(slug)
            if page is None:
                continue
            for p in _payloads(page.decode()):
                for r in p["rows"]:
                    for k in ("esp_href", "esp_otros_href"):
                        if str(r.get(k) or "").startswith("/d/"):
                            seen += 1
                            self.assertTrue(r[k].endswith("?center=" + slug), (slug, r[k]))
        self.assertGreater(seen, 0)


class TestTheLanguageSwitchKeepsTheCenter(unittest.TestCase):
    def _switch(self, query, **kw):
        with mock.patch.object(i18n, "switcher_mode", return_value="nav"), \
                mock.patch.object(i18n, "enabled_languages", return_value=["es", "en"]):
            return i18n.lang_switch_redirect(query, "/d/odontologia", **kw)

    def test_a_named_parameter_survives_the_clean_redirect(self):
        self.assertEqual(self._switch("lang=en&center=caps-valeria&x=1", keep=("center",))[0],
                         "/d/odontologia?center=caps-valeria")
        self.assertEqual(self._switch("lang=en&center=a%20b%26c", keep=("center",))[0],
                         "/d/odontologia?center=a+b%26c")

    def test_without_keep_or_without_the_parameter_the_redirect_is_the_path(self):
        self.assertEqual(self._switch("lang=en&center=caps-valeria")[0], "/d/odontologia")
        self.assertEqual(self._switch("lang=en", keep=("center",))[0], "/d/odontologia")

    def test_the_specialty_route_asks_to_keep_it(self):
        import inspect
        from app.patient_web import patient_site_router
        self.assertIn('keep=("center",)', inspect.getsource(patient_site_router._cluster_page))


class TestTheRealPage(unittest.TestCase):
    """Every specialty page of the default pack with two or more centers."""

    def setUp(self):
        tok = i18n.bind_lang("es")[1]
        self.addCleanup(i18n.unbind, tok)

    def _cases(self):
        centers = site_centers._centers_by_slug()
        by_cluster = {}
        for s in site_catalog._services():
            if s.get("cluster") and s.get("centro") in centers:
                by_cluster.setdefault(s["cluster"], set()).add(s["centro"])
        return [(cid, slugs) for cid, slugs in sorted(by_cluster.items()) if len(slugs) > 1]

    def test_the_center_leads_every_table_it_is_in(self):
        checked = 0
        for cid, slugs in self._cases():
            plain = site_page_doctors._page_cluster(cid)
            if plain is None:
                continue
            for slug in sorted(slugs):
                page = site_page_doctors._page_cluster(cid, center=slug).decode()
                name = site_centers._centers_by_slug()[slug]["name"]
                for p in _payloads(page):
                    rows = p["rows"]
                    leads = [r for r in rows if r.get("lead")]
                    with self.subTest(cluster=cid, center=slug):
                        # lead marks this center's rows and nothing else
                        self.assertTrue(all(r.get("centro_href") == f"/center/{slug}" for r in leads))
                        mine = [r for r in rows if r.get("centro_href") == f"/center/{slug}"]
                        self.assertEqual(len(leads), len(mine))
                        if leads and p["options"].get("section"):
                            # a section keeps the page's order: within each sub-heading the center first
                            subs = {}
                            for r in rows:
                                subs.setdefault((r.get("grupo") or {}).get("id"), []).append(bool(r.get("lead")))
                            for flags in subs.values():
                                self.assertEqual(flags, sorted(flags, reverse=True))
                        checked += bool(leads)
                # the server's first drawn row of the first table is this center's
                first = re.search(r'<tbody>.*?</tr>', page, re.S)
                if first and any(r.get("lead") for r in (_payloads(page)[:1] or [{"rows": []}])[0]["rows"]):
                    self.assertIn(name.split()[0], first.group(0))
        self.assertGreater(checked, 0)

    def test_without_the_parameter_or_with_an_unknown_center_the_page_is_unchanged(self):
        for cid, _slugs in self._cases()[:3]:
            plain = site_page_doctors._page_cluster(cid)
            if plain is None:
                continue
            self.assertNotIn(b'"lead"', plain)
            self.assertEqual(site_page_doctors._page_cluster(cid, center="no-such-center"), plain)
            self.assertEqual(site_page_doctors._page_cluster(cid, center=None), plain)


if __name__ == "__main__":
    unittest.main()
