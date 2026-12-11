"""The login gate (scripts/check_logins.py): the fixed set of 9 items, short names that lead with site and role."""

import importlib.util
import os
import unittest

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "check_logins.py")
_spec = importlib.util.spec_from_file_location("check_logins", _PATH)
check_logins = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_logins)


class TestLoginSet(unittest.TestCase):
    def test_four_roles_per_test_site_and_the_team_site(self):
        titles = [row[0] for row in check_logins.ITEMS]
        self.assertEqual(len(titles), len(set(titles)))
        for role in ("Admin", "Doctor", "Desk", "Patient"):
            self.assertIn("Pinamar " + role, titles)
        for role in ("Admin", "Doctor", "Front desk", "Patient"):
            self.assertIn("HR " + role, titles)
        self.assertEqual(len(titles), 9)

    def test_titles_fit_the_plugin_and_items_are_found_by_id(self):
        # 2026-11-29: the browser plugin cut "Human Rounds — Front desk" to its
        # first words, so every row read the same. A rename must not break the gate.
        refs = [row[1] for row in check_logins.ITEMS]
        self.assertEqual(len(refs), len(set(refs)))
        for title, ref, *_rest in check_logins.ITEMS:
            self.assertLessEqual(len(title), 15, title)
            self.assertRegex(ref, r"^[a-z0-9]{26}$", title)

    def test_an_item_renamed_in_the_vault_is_a_failure_not_a_pass(self):
        title, ref, site, base, kind, role, address = check_logins.ITEMS[4]
        seen = []
        original = check_logins.get_item
        check_logins.get_item = lambda r: seen.append(r) or {"title": "Human Rounds - demo - admin", "urls": [{"href": address}]}
        try:
            problem = check_logins.check(title, ref, site, base, kind, role, address, "")
        finally:
            check_logins.get_item = original
        self.assertEqual(seen, [ref])
        self.assertIn("is titled", problem)

    def test_each_item_lists_the_address_of_its_own_site(self):
        for title, _ref, _site, base, _kind, _role, address in check_logins.ITEMS:
            self.assertTrue(address.startswith(base + "/"), title)
            self.assertTrue(address.startswith("https://"), title)

    def test_the_one_time_code_comes_from_the_item_already_read(self):
        # one vault call per item: the code is in the JSON, `item get --otp` is only the fallback
        item = {"fields": [{"type": "STRING", "value": "x"}, {"type": "OTP", "totp": " 123456 "}]}
        self.assertEqual(check_logins.current_totp(item), "123456")
        self.assertEqual(check_logins.current_totp({"fields": [{"type": "OTP"}]}), "")
        self.assertEqual(check_logins.current_totp({}), "")


if __name__ == "__main__":
    unittest.main()
