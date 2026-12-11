"""test_output_lang.py — the language of the clinical text an installation
stores (`app/ai/output_lang.py`, decision 2026-11-28): Spanish everywhere,
English on the public demo. Pins that a Spanish installation is untouched
(empty directive, same fingerprint, archives named) and what the demo gets
(the directive, English catalogs by id, a provenance line with no archive
name), plus the referrals and exam findings of a confirmed visit.

No database.
"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
from app.ai import chart_summary  # noqa: E402
from app.ai import output_lang  # noqa: E402
from app.modules.intake import consult_compose  # noqa: E402
from app.modules.intake import intake_catalog  # noqa: E402

_HISTORIA = [
    {"sistema": "marqui", "fecha": "2019-03-02", "tipo": "evolucion"},
    {"sistema": "alepo", "fecha": "2024-05-10", "tipo": "evolucion"},
    {"sistema": "alepo", "fecha": "2023-01-15", "tipo": "evolucion"},
]


def _demo(on):
    return mock.patch("app.ops.demo_installation.enabled", return_value=on)


class SpanishInstallationTest(unittest.TestCase):
    def setUp(self):
        patcher = _demo(False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_code_and_directive(self):
        self.assertEqual(output_lang.code(), "es")
        self.assertEqual(output_lang.directive(), "")

    def test_fingerprint_does_not_carry_the_language(self):
        with mock.patch.object(chart_summary.prompts, "is_edited", return_value=False):
            es = chart_summary._fingerprint([], [], [], "Cardiologia")
            with _demo(True):
                en = chart_summary._fingerprint([], [], [], "Cardiologia")
        self.assertNotEqual(es, en)
        # The hash every stored Spanish summary already has: the five base
        # fields and nothing else.
        import hashlib
        import json
        base = {"t": [], "e": [], "h": [0, None], "esp": "Cardiologia", "prompt_editado": False}
        self.assertEqual(es, hashlib.sha256(json.dumps(
            base, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:32])

    def test_provenance_names_the_archives_and_counts_in_the_singular(self):
        lineas = chart_summary._fuentes_linea([{"fecha": "2026-11-01"}], [], _HISTORIA, {})
        self.assertEqual(lineas, ["Marqui: 1 registro 2019", "Alepo: 2 registros 2023–2024",
                                  "Este sistema: 1 solicitud"])

    def test_catalogs_keep_their_spanish(self):
        labels = {d["id"]: d["label"] for d in intake_catalog.referrals(None)}
        self.assertEqual(labels.get("guardia"), "Guardia")


class DemoInstallationTest(unittest.TestCase):
    def setUp(self):
        patcher = _demo(True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_code_and_directive(self):
        self.assertEqual(output_lang.code(), "en")
        self.assertIn("English", output_lang.directive())

    def test_provenance_names_no_archive(self):
        lineas = chart_summary._fuentes_linea([{"fecha": "2026-11-01"}], [{}], _HISTORIA,
                                              {"marqui": "ok", "local_history": "no_disponible"})
        self.assertEqual(lineas, ["Clinical record: 3 entries 2019–2024",
                                  "This system: 1 request", "Pre-visit interviews: 1"])

    def test_fallback_summary_is_english(self):
        resumen = chart_summary._deterministic([], [{"banderas_rojas": ["x"]}], [], [], "fake")
        self.assertEqual(resumen["titular"],
                         "Pre-visit interview answered; no history in the connected systems.")
        self.assertEqual(resumen["preguntas"], ["Review the red flags of the pre-visit interview."])

    def test_catalogs_read_english_by_id(self):
        labels = {d["id"]: d["label"] for d in intake_catalog.referrals(None)}
        self.assertEqual(labels.get("guardia"), "Emergency department")
        # Every referral has its English name: a Spanish one left over would
        # show in the middle of an English form.
        spanish = {d["id"]: d["label"] for d in
                   intake_catalog._filtered(intake_catalog._DERIVACIONES_FILE, "derivaciones", None)}
        self.assertEqual(set(labels), set(spanish))


class ReferralsAndFindingsTest(unittest.TestCase):
    _DOCTOR = {"nombre": "Dra. Uno", "matricula": "MP1", "especialidad": "Medicina general"}
    _PACIENTE = {"nombre": "Paciente Uno", "dni": "99000002"}

    def _compose(self, **extra):
        return consult_compose.compose(
            self._DOCTOR, self._PACIENTE, [{"label": "Dolor toracico"}], [{"label": "ECG"}],
            [], "", allow_ai=False, **extra)

    def test_an_order_without_them_is_the_earlier_document(self):
        _receta, orden = self._compose()
        for key in ("derivaciones", "derivaciones_sel", "examen"):
            self.assertNotIn(key, orden)
        self.assertEqual(
            sorted(consult_compose.review_choices([], [], [], "")),
            ["diagnosticos", "estudios", "medicacion", "notas"])

    def test_filled_they_are_saved_in_the_order(self):
        sel = [{"id": "guardia", "label": "Guardia"}, {"label": ""}]
        _receta, orden = self._compose(derivaciones=sel, examen="  TA 150/95  ")
        self.assertEqual(orden["derivaciones"], ["Guardia"])
        self.assertEqual(orden["derivaciones_sel"], [{"id": "guardia", "label": "Guardia"}])
        self.assertEqual(orden["examen"], "TA 150/95")
        choices = consult_compose.review_choices([], [], [], "", sel[:1], "TA 150/95")
        self.assertEqual(choices["derivaciones"], ["Guardia"])
        self.assertEqual(choices["examen"], "TA 150/95")


class DemoVisitEnglishTest(unittest.TestCase):
    """The demo's visit screen read in English: the code system of an issued
    diagnosis, the medicines of the sample history, the objective row."""

    def test_issued_diagnosis_names_its_system_in_the_page_language(self):
        dx = [{"label": "Palpitaciones", "codigo": "R00.2", "sistema": "CIE-10"}]
        self.assertEqual(consult_compose.review_choices(dx, [], [], "")["diagnosticos"],
                         ["Palpitaciones (CIE-10 R00.2)"])
        with mock.patch("app.core.i18n.active", return_value="en"):
            self.assertEqual(consult_compose.review_choices(dx, [], [], "", shown=True)["diagnosticos"],
                             ["Palpitaciones (ICD-10 R00.2)"])

    def test_medicine_of_the_sample_history_is_named_in_the_stored_language(self):
        historia = [{"fecha": "2021-01-18", "tipo": "receta", "sistema": "alepo",
                     "medicamentos": [{"nombre": "Levotiroxina", "dosis": "50 mcg"}]}]
        with mock.patch.object(output_lang, "code", return_value="en"), _demo(True):
            resumen = chart_summary._deterministic([], [], historia, [], "")
        self.assertEqual(resumen["medicacion"][0]["nombre"], "Levothyroxine")
        self.assertEqual(resumen["preguntas"], ["Still taking Levothyroxine?"])
        # A real installation keeps the name its record holds.
        with mock.patch.object(output_lang, "code", return_value="en"), _demo(False):
            resumen = chart_summary._deterministic([], [], historia, [], "")
        self.assertEqual(resumen["medicacion"][0]["nombre"], "Levotiroxina")

    def test_template_prescription_is_on_file_for_some_dnis_only(self):
        from app.connectors.legacy_history import LegacySystem
        data = {"plantillas": {"adulto_m": [{"fecha": "2020-01-01", "medicamentos": [{"nombre": "X"}]},
                                            {"fecha": "2021-01-01"}]}}
        con = sin = 0
        for n in range(40):
            entradas = LegacySystem._template_for(str(30000000 + n), data, person=(None, None))
            tiene = any(e.get("medicamentos") for e in entradas)
            con += tiene
            sin += not tiene
        self.assertTrue(con and sin)

    def test_infant_vitals_fit_the_age(self):
        import re
        from app.ops import demo_exam
        with _env.patched_env(TURNOS_DEMO_MODE="1"):
            fc = int(re.search(r"HR (\d+)", demo_exam.findings("99000005", 1, "F", "en")).group(1))
        self.assertGreaterEqual(fc, 110)

    def test_objective_row_is_filled_on_the_demo_only(self):
        from app.ops import demo_exam
        with _env.patched_env(TURNOS_DEMO_MODE=""):
            self.assertEqual(demo_exam.findings("99000001", 40, "F", "en"), "")
        with _env.patched_env(TURNOS_DEMO_MODE="1"):
            a = demo_exam.findings("99000001", 40, "F", "en")
            self.assertEqual(a, demo_exam.findings("99000001", 40, "F", "en"))
            self.assertRegex(a, r"^BP \d+/\d+ mmHg, HR \d+ bpm, weight \d+ kg, SpO2 \d+ %$")
            self.assertRegex(demo_exam.findings("99000001", 40, "F", "es"), r"^TA \d+/\d+ mmHg, FC ")


if __name__ == "__main__":
    unittest.main()
