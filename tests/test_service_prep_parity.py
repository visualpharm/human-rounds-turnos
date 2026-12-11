"""The Python twins of the wizard's preparation matcher (service-logic.mjs,
tests/service-prep-parity.test.mjs reads the same file) answer every case of
tests/fixtures/service-prep-parity.json exactly as the JS does."""
import json
import os
import unittest
from unittest import mock

from app.modules.turnos import prep_model
from app.patient_web import site_catalog, site_preparation

_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "service-prep-parity.json")


class ServicePrepParity(unittest.TestCase):
    def setUp(self):
        with open(_FIXTURE, encoding="utf-8") as fh:
            self.data = json.load(fh)

    def test_picks_up_results(self):
        for c in self.data["pickup"]:
            with self.subTest(c=c):
                self.assertEqual(site_preparation.picks_up_results(c["text"]), c["out"])

    def test_keyword_in(self):
        for c in self.data["keyword"]:
            with self.subTest(c=c):
                self.assertEqual(prep_model.keyword_in(c["k"], c["t"]), c["out"])

    def test_match(self):
        with mock.patch.object(site_catalog, "_preparations", return_value=self.data["prep"]):
            for c in self.data["match"]:
                with self.subTest(c=c):
                    e = site_preparation._prep_match(c["text"], animales=c["animales"])
                    self.assertEqual(e["id"] if e else None, c["out"])

    def test_title(self):
        for c in self.data["title"]:
            with self.subTest(c=c):
                self.assertEqual(site_preparation._prep_title(c["nombre"]), c["out"])


if __name__ == "__main__":
    unittest.main()
