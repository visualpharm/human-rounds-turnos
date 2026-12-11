"""test_usability_round54_localities.py — usability round 54, J2, the server's half.

On the demo (Sampleton) the sign-up's «Localidad» offered Pinamar, Cariló, Ostende… with the
postcode 7167: the list was written into the shared form. Rule: the towns the patient forms
suggest, and their postcodes, come from the installation's own data — sitio.json's city, then the
active pack's example-localities.json, then the towns of the chain's postal-codes.json (code review
R1), each with its code from postal-codes.json when the chain has one. A pack that names none gives an empty list (a free text field), never another installation's
towns. GET /api/account/config carries the list to the forms.

No database: the packs are the repository's own (the default chain is the demo's) or a throwaway
directory standing in for one installation.

Run:  python3 -m unittest discover -s tests -p test_usability_round54_localities.py
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import site_identity  # noqa: E402
from app.cuentas import accounts  # noqa: E402
from app.cuentas import api_models  # noqa: E402

OTHER_TOWNS = ("Pinamar", "Cariló", "Ostende", "Valeria del Mar", "7167")


def _installation(files):
    """A throwaway data package holding `files` ({name: json}); sitedata.path points into it."""
    tmp = tempfile.TemporaryDirectory()
    for name, doc in files.items():
        with open(os.path.join(tmp.name, name), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
    patch = mock.patch.object(site_identity.sitedata, "path",
                              side_effect=lambda *parts, **_: os.path.join(tmp.name, *parts))
    return tmp, patch


class TestTheDemoOffersItsOwnTowns(unittest.TestCase):
    def test_sampleton_and_its_neighbours_without_a_postcode(self):
        towns = site_identity.localities()
        self.assertEqual([t["nombre"] for t in towns], ["Sampleton", "Riverside", "Lakeview"])
        self.assertTrue(all(t["cp"] == "" for t in towns), towns)
        self.assertFalse(any(other in json.dumps(towns, ensure_ascii=False) for other in OTHER_TOWNS), towns)

    def test_the_account_config_carries_them(self):
        out = accounts._config_core({}, "127.0.0.1").json_body
        self.assertEqual([t["nombre"] for t in out["localidades"]], ["Sampleton", "Riverside", "Lakeview"])
        self.assertEqual(api_models.AccountConfigOut(**out).localidades[0].nombre, "Sampleton")


class TestAnInstallationWithPostcodes(unittest.TestCase):
    def test_its_city_first_then_its_towns_each_with_its_code(self):
        tmp, patch = _installation({
            "sitio.json": {"city": "Pinamar"},
            "example-localities.json": {"localities": ["Ostende", "Valeria del Mar", "Cariló", "Pinamar"]},
            "postal-codes.json": {"postal_codes": {"Pinamar": "7167", "Carilo": "7167", "Ostende": "7167",
                                                   "Valeria del Mar": "7167", "Villa Gesell": "7165"}},
        })
        with tmp, patch:
            towns = site_identity.localities()
        # the towns of postal-codes.json follow, deduplicated (code review of round 54, R1)
        self.assertEqual(towns, [
            {"nombre": "Pinamar", "cp": "7167"}, {"nombre": "Ostende", "cp": "7167"},
            {"nombre": "Valeria del Mar", "cp": "7167"}, {"nombre": "Cariló", "cp": "7167"},
            {"nombre": "Villa Gesell", "cp": "7165"}])

    def test_a_pack_naming_no_town_gives_none(self):
        tmp, patch = _installation({})
        with tmp, patch:
            self.assertEqual(site_identity.localities(), [])


if __name__ == "__main__":
    unittest.main()
