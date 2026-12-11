"""A panel row keeps the hospital's edits, and still takes from the pack the fields the panel cannot edit.

The panel's forms have no control for a doctor's `genero` nor a service's `grupo` and `variante`;
the pack is their only source. A panel row replaces the pack record whole, so a record edited in the
panel before the pack gained those fields would never show them. Public reads fill them from the pack
record when the panel row lacks the KEY; a key the panel row has, even empty, wins. The writes never
add them to a row (`db_catalog.without_new_pack_only`; against a real database in
test_db_catalog_store.py), so saving a form does not freeze the pack's value into the row.

No database: the overlay rows are stubbed at their owner, `db_catalog.catalog_list`.
"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import db_catalog  # noqa: E402
from app.patient_web import catalog  # noqa: E402


def _row(id_, doc, borrado=False):
    return {"id": id_, "doc": doc, "borrado": borrado, "created": None, "updated": None}


class PackOnlyFieldsTest(unittest.TestCase):
    def setUp(self):
        catalog.invalidate()
        self.addCleanup(catalog.invalidate)

    def _merge(self, tipo, base, rows, **kw):
        with mock.patch.object(db_catalog, "catalog_list", lambda t: rows if t == tipo else []):
            catalog.invalidate()
            return catalog.merge_with_overlay(tipo, base, **kw)[0]

    def test_doctor_edited_in_panel_takes_genero_from_pack(self):
        base = [{"id": "ana-perez", "nombre": "Ana Pérez", "especialidad": "Ginecología", "genero": "f"}]
        rows = [_row("ana-perez", {"nombre": "Ana B. Pérez", "especialidad": "Ginecología", "foto": "x.jpg"})]
        (doc,) = self._merge("medicos", base, rows)
        self.assertEqual(doc["genero"], "f")
        self.assertEqual(doc["nombre"], "Ana B. Pérez")
        self.assertEqual(doc["foto"], "x.jpg")

    def test_panel_key_wins_even_when_empty(self):
        base = [{"id": "ana-perez", "nombre": "Ana Pérez", "genero": "f"}]
        rows = [_row("ana-perez", {"nombre": "Ana Pérez", "genero": ""})]
        (doc,) = self._merge("medicos", base, rows)
        self.assertEqual(doc["genero"], "")

    def test_service_edited_in_panel_takes_grupo_and_variante_from_pack(self):
        base = [{"id": "mg-ostende", "nombre": "Medicina general - Salud de la mujer", "grupo": "Medicina general",
                 "variante": "Salud de la mujer", "descripcion": "Del pack"}]
        rows = [_row("mg-ostende", {"nombre": "Medicina general - Salud de la mujer", "horario": "Martes"})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["grupo"], "Medicina general")
        self.assertEqual(doc["variante"], "Salud de la mujer")
        self.assertEqual(doc["horario"], "Martes")
        # A field the panel CAN edit is never filled from the pack.
        self.assertNotIn("descripcion", doc)

    def test_service_panel_grupo_wins(self):
        base = [{"id": "s", "nombre": "S", "grupo": "Pack", "variante": "V"}]
        rows = [_row("s", {"nombre": "S", "grupo": "Panel", "variante": None})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["grupo"], "Panel")
        self.assertIsNone(doc["variante"])

    def test_record_without_panel_row_is_the_pack_record(self):
        base = [{"id": "s", "nombre": "S", "grupo": "G"}]
        (doc,) = self._merge("servicios", base, [])
        self.assertEqual(doc, {"id": "s", "nombre": "S", "grupo": "G"})

    def test_pack_without_the_field_adds_nothing(self):
        base = [{"id": "ana-perez", "nombre": "Ana Pérez"}]
        rows = [_row("ana-perez", {"nombre": "Ana Pérez"})]
        (doc,) = self._merge("medicos", base, rows)
        self.assertNotIn("genero", doc)

    def test_centers_are_not_filled(self):
        base = [{"slug": "c", "name": "C", "phone": "123"}]
        rows = [_row("c", {"name": "C"})]
        (doc,) = self._merge("centros", base, rows)
        self.assertNotIn("phone", doc)

    def test_the_admin_list_reads_what_the_public_reads(self):
        base = [{"id": "ana-perez", "nombre": "Ana Pérez", "genero": "f"}]
        rows = [_row("ana-perez", {"nombre": "Ana B. Pérez"})]
        with mock.patch.object(catalog, "_base_items_raw", lambda t: base if t == "medicos" else []), \
                mock.patch.object(db_catalog, "catalog_list", lambda t: rows if t == "medicos" else []):
            (doc,) = catalog.admin_list("medicos")
        self.assertEqual((doc["nombre"], doc["genero"]), ("Ana B. Pérez", "f"))

    def test_the_write_filter_drops_only_the_new_pack_only_keys(self):
        doc = {"nombre": "S", "grupo": "G", "variante": "V", "horario": "Martes"}
        self.assertEqual(db_catalog.without_new_pack_only("servicios", doc, None),
                         {"nombre": "S", "horario": "Martes"})
        self.assertEqual(db_catalog.without_new_pack_only("servicios", doc, {"grupo": ""}),
                         {"nombre": "S", "grupo": "G", "horario": "Martes"})
        self.assertIs(db_catalog.without_new_pack_only("centros", doc, None), doc)
        self.assertIsNone(db_catalog.without_new_pack_only("medicos", None, None))


class PackWordsUnionTest(unittest.TestCase):
    """The search words are the union of the pack's and the panel row's (2026-11-29): a row that is an
    old copy of the pack record must not keep a later pack word out of search."""

    def setUp(self):
        catalog.invalidate()
        self.addCleanup(catalog.invalidate)

    def _merge(self, tipo, base, rows):
        with mock.patch.object(db_catalog, "catalog_list", lambda t: rows if t == tipo else []):
            catalog.invalidate()
            return catalog.merge_with_overlay(tipo, base)[0]

    def test_new_pack_word_reaches_a_service_with_an_old_row(self):
        base = [{"id": "traumatologia-hospital", "nombre": "Traumatología", "palabras": ["huesos", "codo"]}]
        rows = [_row("traumatologia-hospital", {"nombre": "Traumatología", "palabras": ["huesos"]})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertIn("codo", doc["palabras"])

    def test_the_words_the_panel_added_stay(self):
        base = [{"id": "s", "nombre": "S", "palabras": ["a", "b"]}]
        rows = [_row("s", {"nombre": "S", "palabras": ["b", "propia"]})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["palabras"], ["a", "b", "propia"])

    def test_a_word_the_pack_removes_leaves_a_row_that_still_holds_it(self):
        base = [{"id": "anticoncepcion", "nombre": "Anticoncepcion", "palabras": ["pastillas"],
                 "palabras_quitar": ["ginecología", " Ginecologia"]}]
        rows = [_row("anticoncepcion", {"nombre": "Anticoncepcion",
                                        "palabras": ["pastillas", "ginecología", "propia"]})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["palabras"], ["pastillas", "propia"])

    def test_without_removal_the_row_word_stays(self):
        base = [{"id": "s", "nombre": "S", "palabras": ["a"]}]
        rows = [_row("s", {"nombre": "S", "palabras": ["a", "ginecología"]})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertIn("ginecología", doc["palabras"])

    def test_no_duplicate_by_case_or_blanks(self):
        self.assertEqual(db_catalog.union_list(["codo", "Rodilla"], [" Codo", "rodilla ", "mano"]),
                         ["codo", "Rodilla", "mano"])

    def test_a_malformed_item_is_skipped_not_fatal(self):
        self.assertEqual(db_catalog.union_list(["a"], [{"w": "x"}, ["y"], "b"]), ["a", "b"])

    def test_row_without_words_gets_the_pack_words(self):
        base = [{"id": "s", "nombre": "S", "palabras": ["a"]}]
        rows = [_row("s", {"nombre": "S"})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["palabras"], ["a"])

    def test_pack_without_words_leaves_the_row_alone(self):
        base = [{"id": "s", "nombre": "S"}]
        rows = [_row("s", {"nombre": "S", "palabras": ["propia"]})]
        (doc,) = self._merge("servicios", base, rows)
        self.assertEqual(doc["palabras"], ["propia"])

    def test_the_search_rows_read_the_merged_words(self):
        base = [{"id": "s", "nombre": "S", "palabras": ["codo"]}]
        rows = [_row("s", {"nombre": "S", "palabras": []})]
        with mock.patch.object(catalog, "_base_items_raw", lambda t: base if t == "servicios" else []), \
                mock.patch.object(db_catalog, "catalog_list", lambda t: rows if t == "servicios" else []):
            catalog.invalidate()
            (doc,) = catalog.admin_list("servicios")
        self.assertEqual(doc["palabras"], ["codo"])


class ShadowReportTest(unittest.TestCase):
    def setUp(self):
        catalog.invalidate()
        self.addCleanup(catalog.invalidate)

    def _shadow(self, base, rows):
        with mock.patch.object(db_catalog, "catalog_list", lambda t: rows if t == "servicios" else []):
            catalog.invalidate()
            return catalog.shadowed_pack_fields("servicios", base)

    def test_lists_missing_and_different_fields_but_not_the_resolved_ones(self):
        base = [{"id": "s", "nombre": "S", "descripcion": "Nueva", "horario": "Lunes",
                 "palabras": ["a"], "grupo": "G"}]
        rows = [_row("s", {"nombre": "S", "horario": "Martes", "palabras": []})]
        self.assertEqual(sorted(self._shadow(base, rows)),
                         [("s", "descripcion", "missing"), ("s", "horario", "differs")])

    def test_no_row_no_warning_and_equal_fields_are_quiet(self):
        base = [{"id": "s", "nombre": "S"}, {"id": "t", "nombre": "T"}]
        self.assertEqual(self._shadow(base, [_row("t", {"nombre": "T"})]), [])

    def test_the_command_warns_and_strict_fails(self):
        from app import manage
        found = {"servicios": [("s", "descripcion", "missing")], "medicos": [], "centros": []}
        with mock.patch.object(catalog, "shadowed_pack_fields", lambda t: found[t]), \
                mock.patch("builtins.print") as out:
            self.assertEqual(manage.main(["catalog", "shadow"]), 0)
            self.assertEqual(manage.main(["catalog", "shadow", "--strict"]), 1)
        self.assertTrue(any("WARNING servicios.descripcion" in str(c.args[0]) for c in out.call_args_list))


if __name__ == "__main__":
    unittest.main()
