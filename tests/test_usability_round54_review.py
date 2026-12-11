"""test_usability_round54_review.py — code review of usability round 54, the server's half.

R1: «Localidad» on pinamar (and salud, the same ar-b chain) offered only the four towns of its
example-localities.json, so Montecarlo, General Madariaga, Villa Gesell and Mar de las Pampas
were no longer suggested and «Villa Gesell» no longer filled 7165. The towns of the chain's
postal-codes.json follow the city and example-localities.json, deduplicated; the demo's chain has
no postal-codes.json and keeps Sampleton, Riverside, Lakeview.
R5: a JSON null (or "") code is no code — never the text «None».
R6: the two pack files are read once per process while they stay the same, not per request.
Phone hint: the sign-up's and «Datos personales»' phone hint («2254 550000») is the
installation's own area code — sitio.json's help line, else its main center's number — and ''
when neither is a complete number; GET /api/account/config carries it as `telefono_pista`.

No database: the packs are the repository's own (the default chain is the demo's) or a throwaway
directory standing in for one installation.

Run:  python3 -m unittest discover -s tests -p test_usability_round54_review.py
"""

import builtins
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

AR_B_CODES = os.path.join(ROOT, "packs", "ar-b", "postal-codes.json")
# Pinamar's own example-localities.json (the private pack), in its order.
PINAMAR_LISTED = ["Ostende", "Valeria del Mar", "Cariló", "Pinamar"]


def _installation(files, real=None):
    """A throwaway data package holding `files` ({name: json}); `real` maps a file name to a file
    of the repository the chain resolves it to (the ar-b level). sitedata.path points into it."""
    tmp = tempfile.TemporaryDirectory()
    for name, doc in files.items():
        with open(os.path.join(tmp.name, name), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
    real = real or {}

    def path(*parts, **_):
        name = os.path.join(*parts)
        return real.get(name) or os.path.join(tmp.name, name)
    patch = mock.patch.object(site_identity.sitedata, "path", side_effect=path)
    return tmp, patch


class TestR1PinamarKeepsItsEightTowns(unittest.TestCase):
    def test_a_pinamar_shaped_chain_offers_all_eight_each_with_its_code(self):
        tmp, patch = _installation(
            {"sitio.json": {"city": "Pinamar"},
             "example-localities.json": {"localities": PINAMAR_LISTED}},
            real={"postal-codes.json": AR_B_CODES})
        with tmp, patch:
            towns = site_identity.localities()
        self.assertEqual([t["nombre"] for t in towns], [
            "Pinamar", "Ostende", "Valeria del Mar", "Cariló",
            "Montecarlo", "General Madariaga", "Villa Gesell", "Mar de las Pampas"])
        codes = {t["nombre"]: t["cp"] for t in towns}
        self.assertEqual(codes["Villa Gesell"], "7165")
        self.assertEqual(codes["General Madariaga"], "7163")
        self.assertEqual(codes["Cariló"], "7167")
        self.assertTrue(all(codes.values()), towns)

    def test_a_town_named_twice_in_other_spelling_is_offered_once(self):
        tmp, patch = _installation({
            "sitio.json": {"city": "Pinamar"},
            "example-localities.json": {"localities": ["Carilo"]},
            "postal-codes.json": {"postal_codes": {"PINAMAR": "7167", "Cariló": "7167", "Ostende": "7167"}},
        })
        with tmp, patch:
            towns = site_identity.localities()
        self.assertEqual(towns, [{"nombre": "Pinamar", "cp": "7167"}, {"nombre": "Carilo", "cp": "7167"},
                                 {"nombre": "Ostende", "cp": "7167"}])

    def test_the_demo_is_unchanged(self):
        towns = site_identity.localities()
        self.assertEqual(towns, [{"nombre": "Sampleton", "cp": ""}, {"nombre": "Riverside", "cp": ""},
                                 {"nombre": "Lakeview", "cp": ""}])


class TestR5ANullCodeIsNoCode(unittest.TestCase):
    def test_null_and_empty_codes_stay_empty_and_a_number_is_kept(self):
        tmp, patch = _installation({
            "sitio.json": {"city": "Pinamar"},
            "postal-codes.json": {"postal_codes": {"Pinamar": None, "Ostende": "", "Cariló": 7167,
                                                   "Montecarlo": ["7167"], "Valeria del Mar": " 7167 "}},
        })
        with tmp, patch:
            towns = site_identity.localities()
        self.assertNotIn("None", json.dumps(towns))
        self.assertEqual({t["nombre"]: t["cp"] for t in towns}, {
            "Pinamar": "", "Ostende": "", "Cariló": "7167", "Montecarlo": "", "Valeria del Mar": "7167"})


class TestR6PackFilesReadOnce(unittest.TestCase):
    def test_two_calls_read_each_file_once_and_a_changed_file_is_read_again(self):
        tmp, patch = _installation({
            "example-localities.json": {"localities": ["Ostende"]},
            "postal-codes.json": {"postal_codes": {"Ostende": "7167"}},
        })
        real_open = builtins.open
        reads = []

        def counting_open(file, *a, **k):
            if str(file).endswith(("example-localities.json", "postal-codes.json")):
                reads.append(os.path.basename(str(file)))
            return real_open(file, *a, **k)
        with tmp, patch, mock.patch("builtins.open", side_effect=counting_open):
            first = site_identity.localities()
            second = site_identity.localities()
            self.assertEqual(first, second)
            self.assertEqual(sorted(reads), ["example-localities.json", "postal-codes.json"])
            codes = os.path.join(tmp.name, "postal-codes.json")
            with real_open(codes, "w", encoding="utf-8") as f:
                json.dump({"postal_codes": {"Ostende": "7166"}}, f)
            st = os.stat(codes)
            os.utime(codes, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            third = site_identity.localities()
        self.assertEqual([t["cp"] for t in third if t["nombre"] == "Ostende"], ["7166"])


class TestPhoneHintIsTheInstallationsOwn(unittest.TestCase):
    def test_pinamar_keeps_2254_from_its_help_line(self):
        tmp, patch = _installation({"sitio.json": {"city": "Pinamar", "help_whatsapp": "2254 60-2222"}})
        with tmp, patch, mock.patch.object(site_identity, "main_center_place", return_value=None):
            self.assertEqual(site_identity.phone_hint(), "2254 550000")

    def test_without_a_help_line_the_main_center_number_gives_the_area_code(self):
        tmp, patch = _installation({"sitio.json": {"city": "Sampleton"}})
        place = {"nombre": "Sampleton Hospital", "telefono": "+54 11 4000-0001"}
        with tmp, patch, mock.patch.object(site_identity, "main_center_place", return_value=place):
            self.assertEqual(site_identity.phone_hint(), "11 55000000")

    def test_no_complete_number_gives_no_hint(self):
        tmp, patch = _installation({"sitio.json": {"city": "X", "help_whatsapp": "107"}})
        with tmp, patch, mock.patch.object(site_identity, "main_center_place", return_value=None):
            self.assertEqual(site_identity.phone_hint(), "")

    def test_the_account_config_carries_it_and_the_demo_never_shows_pinamars(self):
        out = accounts._config_core({}, "127.0.0.1").json_body
        self.assertIn("telefono_pista", out)
        self.assertFalse(out["telefono_pista"].startswith("2254"), out["telefono_pista"])
        self.assertEqual(api_models.AccountConfigOut(**out).telefono_pista, out["telefono_pista"])


if __name__ == "__main__":
    unittest.main()
