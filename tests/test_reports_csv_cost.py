"""The report CSVs read the catalog's clusters once per file, not once per row (heavy-jobs plan, P9).

Measured 2026-12-01 on the demo grown to 106,864 requests: `requests.csv` (90 days) took 64.6 s, 94–107 s of
each profiled run in `_cluster_label` — every row composed the pack chain's `clusters.json` and localized it
again. The labels must be the same as before; only the work is done once per file.

Run:  python3 -m unittest discover -s tests -p test_reports_csv_cost.py
"""
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1")

from app.admin_panel import reports  # noqa: E402
from app.patient_web import site_catalog  # noqa: E402

_CLUSTERS = [{"id": "cardio", "nombre": "Cardiología"}, {"id": "piel", "nombre": "Dermatología"}]
_SERVICES = {"s1": {"nombre": "Consulta", "cluster": "cardio"}, "s2": {"nombre": "Control", "cluster": "piel"},
             "s3": {"nombre": "Otra", "cluster": "ausente"}, "s4": {"nombre": "Sin", "cluster": None}}


def _rows(n):
    return [{"servicio_id": f"s{1 + i % 4}", "nombre": "Ana", "apellido": "Paz", "centro_slug": "c1",
             "estado": "aprobada", "created": None, "resuelta_en": None, "turno_dt": None, "resuelta_por": None}
            for i in range(n)]


class ReportsCsvCostTest(unittest.TestCase):
    def test_requests_csv_reads_the_clusters_once_with_the_same_labels(self):
        with patch.object(reports.store, "reports_export_rows", return_value=_rows(40)), \
             patch.object(reports, "_service_map", return_value=_SERVICES), \
             patch.object(reports, "_center_map", return_value={"c1": "Centro"}), \
             patch.object(reports.doctor_appointments, "resolver_names", return_value={}), \
             patch.object(site_catalog, "_clusters", return_value=_CLUSTERS) as clusters:
            out = reports._requests_csv_rows(90)
            calls = clusters.call_count
            expected = [reports._cluster_label(_SERVICES[f"s{1 + i % 4}"]["cluster"], lang="es")
                        if _SERVICES[f"s{1 + i % 4}"]["cluster"] else "" for i in range(40)]
        self.assertLessEqual(calls, 3, "the clusters are read once per distinct cluster, not per row")
        self.assertEqual([row[3] for row in out], expected)
        self.assertEqual(expected[:4], ["Cardiología", "Dermatología", "ausente", ""])

    def test_requests_csv_resolves_the_language_once_with_the_same_wording(self):
        # The «resuelta por» column: i18n.active() lists the locale folders on every call (23 s of 25 s).
        from app.core import i18n
        from app.core.format import resolved_by_text
        rows = _rows(40)
        for i, r in enumerate(rows):
            r["resuelta_por"] = ("auto:web", "mesa:ana", "medico:luis", None)[i % 4]
        with patch.object(reports.store, "reports_export_rows", return_value=rows), \
             patch.object(reports, "_service_map", return_value=_SERVICES), \
             patch.object(reports, "_center_map", return_value={"c1": "Centro"}), \
             patch.object(reports.doctor_appointments, "resolver_names", return_value={}), \
             patch.object(site_catalog, "_clusters", return_value=_CLUSTERS), \
             patch.object(i18n, "active", wraps=i18n.active) as active:
            out = reports._requests_csv_rows(90)
            calls = active.call_count
        self.assertLessEqual(calls, 3, "the language is resolved once per file")
        self.assertEqual([row[7] for row in out],
                         [resolved_by_text(r["resuelta_por"], None, short=True) for r in rows])


if __name__ == "__main__":
    unittest.main()
