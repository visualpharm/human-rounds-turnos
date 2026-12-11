"""scripts/mirror_availability.py: a test installation takes another site's public
availability picture as catalog blocks, never as bookings (synthetic catalog only)."""
import importlib.util
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from app.core import config, db_catalog
from app.patient_web import catalog, site_base

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("mirror_availability",
                                               os.path.join(ROOT, "scripts", "mirror_availability.py"))
mirror = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mirror)

NOW = datetime(2026, 11, 19, 9, 0)          # Thursday
SERVICE = {"id": "study", "nombre": "Study", "modo": "turno", "cluster": "c", "centro": "hospital",
           "dias_anticipacion": 14}
DOCTOR = {"id": "doctor", "nombre": "Doctor Example", "cluster": "c", "centro": "hospital",
          "especialidad": "Study",
          "centros": [{"centro": "hospital", "excepciones": [],
                       "franjas": [{"dias": [1, 2, 3, 4, 5], "desde": "15:00", "hasta": "16:00",
                                    "cada_min": 20, "servicio": "study"}]}]}
HOURS = ("15:00", "15:20", "15:40")


def _catalog():
    merged = {"servicios": [SERVICE], "medicos": [DOCTOR]}
    return [
        patch.object(catalog, "_merged", side_effect=lambda tipo, **kw: (merged[tipo], None)),
        patch.object(catalog, "services", return_value=[SERVICE]),
        patch.object(catalog, "doctors", return_value=[DOCTOR]),
        patch.object(site_base, "_now_art", return_value=NOW),
    ]


def _run(snap):
    m = mirror.Mirror(snap, NOW)
    m.run()
    return m


def _snap(**target):
    return {"taken_at": NOW.isoformat(), "services": {}, "doctors": {"doctor": {"main": "study"}},
            "targets": [dict(target, service="study", doctor="doctor")],
            "hide": {"services": [], "doctors": []}}


class MirrorAvailability(unittest.TestCase):
    def setUp(self):
        for p in _catalog():
            p.start()
            self.addCleanup(p.stop)

    def test_free_hours_become_blocks_on_the_schedule(self):
        # the live site: Tuesday 24 fully taken, Friday 20 at 15:00 taken
        days = ("2026-11-19", "2026-11-20", "2026-11-23", "2026-11-25", "2026-11-26", "2026-11-27")
        free = [[d, h] for d in days for h in HOURS if (d, h) != ("2026-11-20", "15:00")]
        m = _run(_snap(free=free))
        self.assertEqual(m.check(), [])
        exc = [e for c in m.docs["doctor"]["centros"] for e in c.get("excepciones") or []]
        self.assertTrue(exc)
        self.assertTrue(all(e["motivo"] == mirror.MARK and e["tipo"] == "bloqueado" for e in exc), exc)
        self.assertEqual(DOCTOR["centros"][0]["excepciones"], [])   # the catalog read is a copy

    def test_opening_date_becomes_a_closure_up_to_it(self):
        snap = _snap(opening={"dia": "2026-12-04", "hora": "08:00"})
        snap["services"] = {"study": {"set": {"apertura_turnos": "08:00"}}}
        m = _run(snap)
        self.assertEqual(m.check(), [])
        self.assertTrue(any(e["tipo"] == "cerrado" and e["motivo"] == mirror.MARK
                            for c in m.docs["doctor"]["centros"] for e in c.get("excepciones") or []))

    def test_write_keeps_an_undo_and_restore_puts_rows_back(self):
        m = _run(_snap(closed=True))
        self.assertEqual(m.check(), [])
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mirror, "UNDO", os.path.join(tmp, "undo.json")), \
                patch.object(catalog, "validate", side_effect=lambda tipo, doc, new, name_rule=True: (doc, None)), \
                patch.object(catalog, "invalidate"), \
                patch.object(db_catalog, "catalog_get", return_value=None), \
                patch.object(db_catalog, "catalog_upsert") as upsert, \
                patch.object(db_catalog, "catalog_delete_row") as delete:
            out, errors = m.write(dry=True)
            self.assertEqual(errors, [])
            self.assertIn("doctor", {i for _, i, _, _ in out})
            upsert.assert_not_called()
            m.write(dry=False)
            self.assertTrue(upsert.called)
            self.assertEqual(mirror.restore(), len(out))
            delete.assert_any_call("medicos", "doctor")
            self.assertFalse(os.path.exists(mirror.UNDO))

    def test_a_row_the_target_deleted_stays_deleted(self):
        m = _run(_snap(closed=True))
        stored = {"doc": dict(DOCTOR), "borrado": True}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mirror, "UNDO", os.path.join(tmp, "undo.json")), \
                patch.object(catalog, "validate", side_effect=lambda tipo, doc, new, name_rule=True: (doc, None)), \
                patch.object(catalog, "invalidate"), \
                patch.object(db_catalog, "catalog_get", return_value=stored), \
                patch.object(db_catalog, "catalog_upsert") as upsert:
            m.write(dry=False)
        self.assertTrue(upsert.called)
        self.assertTrue(all(c.kwargs["borrado"] for c in upsert.call_args_list), upsert.call_args_list)

    def _mirrored_service(self, cartel, modo_before, sets):
        snap = _snap(closed=True)
        snap["services"] = {"study": {"set": sets}}
        m = mirror.Mirror(snap, NOW)
        m.svcs["study"].update(modo=modo_before, cartel=cartel)
        m.apply_services()
        return m.svcs["study"]

    def test_a_mode_change_swaps_the_stock_opening_and_keeps_the_hours(self):
        s = self._mirrored_service("Pedí tu turno acá y el hospital te lo confirma. Se atiende: miércoles de 8 a 10 h.",
                                   "solicitud", {"modo": "solicitud_con_orden"})
        self.assertEqual(s["modo"], "solicitud_con_orden")
        self.assertEqual(s["cartel"], "Necesitás una orden de derivación. Subí la orden acá y el hospital "
                                      "te confirma el turno. Se atiende: miércoles de 8 a 10 h.")
        s = self._mirrored_service("No necesitás turno. Se atiende por orden de llegada: lunes de 8 a 12 h.",
                                   "walkin", {"modo": "solicitud"})
        self.assertEqual(s["cartel"], "Pedí tu turno acá y el centro te lo confirma. Se atiende: lunes de 8 a 12 h.")

    def test_the_snapshot_cartel_wins_and_a_hand_written_one_stays(self):
        s = self._mirrored_service("Pedí tu turno acá y el hospital te lo confirma.", "solicitud",
                                   {"modo": "solicitud_con_orden", "cartel": "Traé la orden."})
        self.assertEqual(s["cartel"], "Traé la orden.")
        hand = "Necesitás una orden de derivación. Subí la orden acá y el servicio te llama para acordar los días."
        s = self._mirrored_service(hand, "solicitud_con_orden", {"modo": "solicitud"})
        self.assertEqual((s["modo"], s["cartel"]), ("solicitud", hand))
        # the same mode: nothing to follow, even a contradicting text stays (the revision owns that)
        s = self._mirrored_service("No necesitás turno.", "solicitud", {"modo": "solicitud"})
        self.assertEqual(s["cartel"], "No necesitás turno.")

    def test_restore_gives_back_the_cartel_the_mode_change_replaced(self):
        before = "Pedí tu turno acá y el hospital te lo confirma. Se atiende: martes de 10 a 11 h."
        snap = _snap(closed=True)
        snap["services"] = {"study": {"set": {"modo": "solicitud_con_orden"}}}
        m = mirror.Mirror(snap, NOW)
        m.svcs["study"].update(modo="solicitud", cartel=before)
        m.run()
        stored = {"study": {"doc": dict(SERVICE, modo="solicitud", cartel=before), "borrado": False}}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(mirror, "UNDO", os.path.join(tmp, "undo.json")), \
                patch.object(catalog, "validate", side_effect=lambda tipo, doc, new, name_rule=True: (doc, None)), \
                patch.object(catalog, "invalidate"), \
                patch.object(db_catalog, "catalog_get", side_effect=lambda tipo, i: stored.get(i)), \
                patch.object(db_catalog, "catalog_upsert") as upsert, \
                patch.object(db_catalog, "catalog_delete_row"):
            m.write(dry=False)
            written = [c.args[2] for c in upsert.call_args_list if c.args[1] == "study"]
            self.assertTrue(written[0]["cartel"].startswith("Necesitás una orden de derivación."), written)
            upsert.reset_mock()
            mirror.restore()
            back = [c.args[2] for c in upsert.call_args_list if c.args[1] == "study"]
        self.assertEqual([(d["modo"], d["cartel"]) for d in back], [("solicitud", before)])

    def test_refuses_a_government_installation_and_another_host(self):
        with patch.object(config, "government_installation", return_value=True), \
                patch.object(config, "installation_host", return_value="test.example"):
            with self.assertRaises(SystemExit):
                mirror._guard("test.example")
        with patch.object(config, "government_installation", return_value=False), \
                patch.object(config, "installation_host", return_value="other.example"):
            with self.assertRaises(SystemExit):
                mirror._guard("test.example")


if __name__ == "__main__":
    unittest.main()
