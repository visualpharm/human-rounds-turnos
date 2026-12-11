"""test_usability_round28_centers.py — a center has ONE display name per language (usability round 28, J10).

The French service page read «…par ordre d'arrivée, à Sampleton Hospital.» over the block «Hôpital de
Sampleton»: the center's own name is translated, and a service's sentence that names the center was
translated as a whole, where the translator keeps a proper name as it found it. The name is read in one
place (`pack_l10n.center_name`), and a service's translated text says that same name.

No database: the translation cache is replaced by a table of this file.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round28_centers.py
"""

import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.core import pack_l10n  # noqa: E402

CENTROS = [
    {"slug": "sampleton-hospital", "name": "Sampleton Hospital"},
    {"slug": "lakeview-clinic", "name": "Lakeview Clinic"},
    {"slug": "maternity-center", "name": "Maternity Center"},
    {"slug": "sampleton-zoonosis", "name": "Zoonosis Sampleton"},
]
GUARDIA = {"id": "guardia-ped", "nombre": "Guardia pediátrica", "centro": "sampleton-hospital",
           "descripcion": "Consulta sin turno, por orden de llegada, en Sampleton Hospital.",
           "palabras": ["Sampleton Hospital"]}
PEDIATRIA = {"id": "pediatria-lake", "nombre": "Pediatría", "centro": "lakeview-clinic",
             "descripcion": "Pedí el turno y Lakeview Clinic te lo confirma.",
             "nota": "También en Maternity Center."}

FR = {
    "centros.sampleton-hospital.name": "Hôpital de Sampleton",
    "centros.lakeview-clinic.name": "Clinique Lakeview",
    # the maternity center has no French name yet: it keeps the pack's
    "centros.sampleton-zoonosis.name": "Zoonoses Sampleton",
    "servicios.guardia-ped.nombre": "Urgences pédiatriques",
    "servicios.guardia-ped.descripcion": "Consultation sans rendez-vous, par ordre d'arrivée, à Sampleton Hospital.",
    "servicios.guardia-ped.palabras.0": "Sampleton Hospital",
    "servicios.pediatria-lake.nombre": "Pédiatrie",
    "servicios.pediatria-lake.descripcion": "Demandez le rendez-vous et Lakeview Clinic vous le confirme.",
    "servicios.pediatria-lake.nota": "Aussi au Maternity Center.",
    "servicios.ya-dicho.descripcion": "À Hôpital de Sampleton, près de Zoonoses Sampleton.",
    "servicios.otro-lugar.descripcion": "Au Lakeview Clinical Lab.",
}


def _cached(source_key, text, lang, pack_lang=None):
    return FR.get(source_key, text) if i18n.primary_language(lang) == "fr" else text


class UnNombrePorIdioma(unittest.TestCase):
    def setUp(self):
        pack_l10n.invalidate_memo()
        for target, value in (("app.core.translate.cached_text", _cached),
                              ("app.core.translate.pack_language", lambda: "es"),
                              ("app.patient_web.catalog.centers", lambda: [dict(c) for c in CENTROS])):
            p = patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(pack_l10n.invalidate_memo)

    def test_el_nombre_de_un_centro_se_lee_en_un_solo_lugar(self):
        self.assertEqual(pack_l10n.center_name("sampleton-hospital", "fr"), "Hôpital de Sampleton")
        self.assertEqual(pack_l10n.center_name("lakeview-clinic", "fr"), "Clinique Lakeview")
        # no translation yet, and the pack's own language: the pack's name
        self.assertEqual(pack_l10n.center_name("maternity-center", "fr"), "Maternity Center")
        self.assertEqual(pack_l10n.center_name("sampleton-hospital", "es"), "Sampleton Hospital")
        self.assertEqual(pack_l10n.center_name("no-such-center", "fr"), "")
        self.assertEqual(pack_l10n.center_name("", "fr"), "")

    def test_la_frase_de_un_servicio_dice_el_nombre_del_centro_en_ese_idioma(self):
        filas = pack_l10n.localize("servicios", [GUARDIA, PEDIATRIA], "fr")
        guardia, pediatria = filas
        self.assertEqual(guardia["descripcion"],
                         "Consultation sans rendez-vous, par ordre d'arrivée, à Hôpital de Sampleton.")
        self.assertEqual(pediatria["descripcion"], "Demandez le rendez-vous et Clinique Lakeview vous le confirme.")
        # a center with no name in that language keeps the one the sentence has
        self.assertEqual(pediatria["nota"], "Aussi au Maternity Center.")
        # the pack's rows are not touched
        self.assertIn("en Sampleton Hospital", GUARDIA["descripcion"])
        for fila in filas:
            for campo in ("descripcion", "nota"):
                with self.subTest(servicio=fila["id"], campo=campo):
                    self.assertNotIn("Sampleton Hospital", fila.get(campo) or "")
                    self.assertNotIn("Lakeview Clinic", fila.get(campo) or "")

    def test_las_palabras_de_busqueda_no_cambian(self):
        # search words are a list of terms, not a sentence: a person may type the pack's name
        guardia = pack_l10n.localize("servicios", [GUARDIA], "fr")[0]
        self.assertEqual(guardia["palabras"], ["Sampleton Hospital"])

    def test_un_nombre_que_ya_esta_en_el_idioma_no_se_repite(self):
        # «Zoonoses Sampleton» holds no pack name whole; a sentence that already says the French name stays
        fila = {"id": "ya-dicho", "nombre": "Vacuna", "centro": "sampleton-hospital",
                "descripcion": "En Sampleton Hospital."}
        out = pack_l10n.localize("servicios", [fila], "fr")[0]
        self.assertEqual(out["descripcion"], "À Hôpital de Sampleton, près de Zoonoses Sampleton.")

    def test_en_el_idioma_del_paquete_no_se_toca_nada(self):
        filas = [GUARDIA, PEDIATRIA]
        self.assertIs(pack_l10n.localize("servicios", filas, "es"), filas)

    def test_solo_el_nombre_entero(self):
        # «Lakeview Clinical Lab» is not the center «Lakeview Clinic»
        fila = {"id": "otro-lugar", "nombre": "Laboratorio", "centro": "lakeview-clinic",
                "descripcion": "En el laboratorio."}
        out = pack_l10n.localize("servicios", [fila], "fr")[0]
        self.assertEqual(out["descripcion"], "Au Lakeview Clinical Lab.")


class LasPaginasDelTurnoUsanEseNombre(unittest.TestCase):
    """The remedies and the two link pages of a turno read the same name."""

    def setUp(self):
        pack_l10n.invalidate_memo()
        for target, value in (("app.core.translate.cached_text", _cached),
                              ("app.core.translate.pack_language", lambda: "es"),
                              ("app.patient_web.catalog.centers", lambda: [dict(c) for c in CENTROS])):
            p = patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(pack_l10n.invalidate_memo)

    def _en(self, lang, fn, *args):
        _, token = i18n.bind_lang(lang)
        try:
            return fn(*args)
        finally:
            i18n.unbind(token)

    def test_remedios_y_paginas_de_enlace(self):
        from app.modules.turnos import appointment_page_support, remedies
        for fn in (remedies._center_name, appointment_page_support.center_name):
            with self.subTest(fn=fn.__module__):
                self.assertEqual(self._en("fr", fn, "sampleton-hospital"), "Hôpital de Sampleton")
                self.assertEqual(self._en("es", fn, "sampleton-hospital"), "Sampleton Hospital")
                self.assertEqual(self._en("fr", fn, "no-such-center"), "")


if __name__ == "__main__":
    unittest.main()
