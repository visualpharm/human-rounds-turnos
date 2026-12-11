"""«Novedades» of the panel (2026-11-26): who sees which entry, and the menu badge.

The source is `site_news_items._NEWS` (one list, public and staff); only an item written with `S(..., to=...)`
is announced. The tests pin the audience rule (role, `*`, area), the read bookkeeping, and that history
(an item with no audience) never reaches the panel.
"""

import unittest
from unittest import mock

from app.admin_panel import staff_news
from app.patient_web import site_news_items


def _who(role, usuario="u1"):
    return {"rol": role, "usuario": usuario}


class _Prefs:
    """In-memory stand-in for the account's server-side preferences."""

    def __init__(self):
        self.data = {}

    def get_items(self, usuario):
        return dict(self.data.get(usuario, {}))

    def save_item(self, usuario, key, value):
        self.data.setdefault(usuario, {})[key] = value


class TestAudience(unittest.TestCase):
    def _keys(self, role, centers=()):
        with mock.patch.object(staff_news, "_centers", return_value=list(centers)):
            return {e["key"] for e in staff_news.visible(_who(role))}

    def test_item_without_audience_is_history_not_news(self):
        keys = {e["key"] for e in staff_news.all_entries()}
        announced = sum(1 for _f, items in site_news_items._NEWS for i in items if getattr(i, "panel", None))
        self.assertEqual(len(keys), announced)
        plain = site_news_items.S("texto sin adresados")
        self.assertIsNone(plain.panel)

    def test_keys_are_unique_and_roles_are_real(self):
        entries = staff_news.all_entries()
        keys = [e["key"] for e in entries]
        self.assertEqual(len(keys), len(set(keys)), "two announced entries share a key")
        for e in entries:
            for role in e["to"]:
                self.assertIn(role, ("*", "admin", "admisionista", "medico", "reportes"), e["key"])

    def test_admin_with_a_center_list_still_sees_every_area(self):
        self.assertIn("zoonosis-animal", self._keys("admin", centers=["hospital-pinamar"]))

    def test_audience_needs_a_key(self):
        with self.assertRaises(ValueError):
            site_news_items.S("texto", to="admin")

    def test_technician_news_is_for_admin_only(self):
        self.assertIn("servicio-sin-tecnico", self._keys("admin"))
        for role in ("admisionista", "medico", "reportes"):
            self.assertNotIn("servicio-sin-tecnico", self._keys(role))

    def test_everyone_gets_the_opinion_form(self):
        for role in ("admin", "admisionista", "medico", "reportes"):
            self.assertIn("tu-opinion", self._keys(role))

    def test_doctor_invitation_is_for_admin_and_doctor(self):
        self.assertIn("invitar-medico-enlace", self._keys("admin"))
        self.assertIn("invitar-medico-enlace", self._keys("medico"))
        self.assertNotIn("invitar-medico-enlace", self._keys("admisionista"))

    def test_desk_news_reaches_the_desk_not_the_doctor(self):
        for key in ("escanear-dni", "reprogramar-en-grupo"):
            self.assertIn(key, self._keys("admisionista"))
            self.assertIn(key, self._keys("admin"))
            self.assertNotIn(key, self._keys("medico"))

    def test_zoonosis_area_only_for_people_of_that_center(self):
        self.assertNotIn("zoonosis-animal", self._keys("admisionista", centers=["hospital-pinamar"]))
        self.assertIn("zoonosis-animal", self._keys("admisionista", centers=["zoonosis-pinamar"]))
        # an account with no center list is not in the area: only the admin (all centers) is told
        self.assertIn("zoonosis-animal", self._keys("admin"))
        self.assertNotIn("zoonosis-animal", self._keys("admisionista"))
        self.assertNotIn("zoonosis-animal", self._keys("medico", centers=["zoonosis-pinamar"]))

    def test_every_zoonosis_entry_reaches_its_desk_and_nobody_else(self):
        # Both entries written for the Zoonosis desk (the Animales screen, the animal on the appointment).
        for key in ("zoonosis-animales", "zoonosis-animal"):
            self.assertIn(key, self._keys("admisionista", centers=["zoonosis-pinamar"]), key)
            self.assertIn(key, self._keys("admin"), key)
            self.assertNotIn(key, self._keys("admisionista", centers=["hospital-pinamar"]), key)
            self.assertNotIn(key, self._keys("medico", centers=["zoonosis-pinamar"]), key)
            self.assertNotIn(key, self._keys("reportes", centers=["zoonosis-pinamar"]), key)
        zoo = [e for e in staff_news.all_entries() if e.get("area") == "zoonosis"]
        self.assertEqual(sorted(e["key"] for e in zoo), ["zoonosis-animal", "zoonosis-animales"])
        for e in zoo:
            self.assertEqual(tuple(e["to"]), ("admin", "admisionista"), e["key"])

    def test_the_opinion_form_entry_does_not_call_every_reader_hospital_staff(self):
        entry = [e for e in staff_news.all_entries() if e["key"] == "tu-opinion"][0]
        self.assertNotIn("hospital", str(entry["item"]).lower())

class TestBadge(unittest.TestCase):
    def setUp(self):
        self.prefs = _Prefs()
        for target in ("get_items", "save_item"):
            p = mock.patch.object(staff_news.admin_preferences, target, getattr(self.prefs, target))
            p.start()
            self.addCleanup(p.stop)
        c = mock.patch.object(staff_news, "_centers", return_value=[])
        c.start()
        self.addCleanup(c.stop)

    def test_badge_counts_unread_then_opening_clears_it(self):
        who = _who("admin")
        total = len(staff_news.visible(who))
        self.assertGreater(total, 0)
        self.assertEqual(staff_news.unread_count(who), total)
        fresh = staff_news.mark_read(who)
        self.assertEqual(len(fresh), total)
        self.assertEqual(staff_news.unread_count(who), 0)
        self.assertEqual(staff_news.mark_read(who), [])

    def test_read_is_per_account(self):
        staff_news.mark_read(_who("admin", "a"))
        self.assertEqual(staff_news.unread_count(_who("admin", "a")), 0)
        self.assertGreater(staff_news.unread_count(_who("admin", "b")), 0)

    def test_a_new_entry_comes_back_as_unread(self):
        who = _who("medico")
        staff_news.mark_read(who)
        extra = {"key": "nuevo", "to": ("*",), "area": None, "link": "", "fecha": "27 de noviembre de 2026",
                 "idx": 0, "item": site_news_items.S("x"), "date": staff_news._date("27 de noviembre de 2026")}
        with mock.patch.object(staff_news, "all_entries", return_value=staff_news.all_entries() + [extra]):
            self.assertEqual(staff_news.unread_count(who), 1)

    def test_no_audience_no_badge(self):
        with mock.patch.object(staff_news, "all_entries", return_value=[]):
            self.assertEqual(staff_news.unread_count(_who("admin")), 0)
            self.assertEqual(staff_news.view(_who("admin")), [])

    def test_failure_degrades_to_zero(self):
        with mock.patch.object(staff_news, "visible", side_effect=RuntimeError("db")):
            self.assertEqual(staff_news.unread_count(_who("admin")), 0)
        self.assertEqual(staff_news.unread_count({}), 0)

    def test_link_only_where_the_role_can_open_it(self):
        rows = {r["key"]: r for r in staff_news.view(_who("admin"))}
        self.assertEqual(rows["servicio-sin-tecnico"]["link"], "/admin/services")
        rows = {r["key"]: r for r in staff_news.view(_who("medico"))}
        self.assertEqual(rows["invitar-medico-enlace"]["link"], "")


class TestBrand(unittest.TestCase):
    def test_short_brand_is_one_short_line(self):
        from app.core import site_identity
        name = site_identity.brand_short()
        self.assertTrue(name)
        self.assertLess(len(name), 30)
        self.assertNotIn("\n", name)


if __name__ == "__main__":
    unittest.main()
