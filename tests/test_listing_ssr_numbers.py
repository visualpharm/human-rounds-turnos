"""The two show rules of the public lists are one pair of numbers in two languages."""

import re
import unittest
from pathlib import Path

import _env  # noqa: F401
from app.patient_web import site_listing_render

ROOT = Path(__file__).resolve().parents[1]


class TestListingShowRules(unittest.TestCase):
    def test_python_rules_equal_the_js_metrics(self):
        src = (ROOT / "static/platform/listing.mjs").read_text(encoding="utf-8")
        m = re.search(r'"rules":\s*\{"searchAbove":\s*(\d+),\s*"phoneSortAbove":\s*(\d+)\}', src)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), site_listing_render.SEARCH_ABOVE)
        self.assertEqual(int(m.group(2)), site_listing_render.PHONE_SORT_ABOVE)


if __name__ == "__main__":
    unittest.main()
