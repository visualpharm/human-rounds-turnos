"""A lab result uploaded on an installation WITH an AI key is read, and when the
reading cannot be done the file is still stored (`sin_lectura`), never a 500.

Before: `lab_upload.leer_resultado` called `ai_referral._ext_for`, a function
`ai_referral` never had (the file-type rules sat in the referral store) — outside
its `try`, so the first upload with a key answered 500 and kept nothing. The
other tests ran with TURNOS_FAKE_AI=1 and returned before that line."""

import base64
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")

from app.ai import ai_referral, lab_upload  # noqa: E402
from app.core import scan_mask  # noqa: E402

# 1x1 white PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

_ANSWER = {"choices": [{"message": {"content":
    '{"texto": "Glucosa 90 mg/dL (70-110)", "fecha": "2026-11-01"}'}}]}


def _with_key():
    """The installation has an AI key: the fake switch is off and the model answers."""
    stack = mock.patch.object(ai_referral, "_any_api_key", return_value=True)
    return stack


class LeerResultadoConClave(unittest.TestCase):
    def _leer(self, call, mime="image/png", data=PNG, filename="analisis.png"):
        with _env.patched_env({"TURNOS_FAKE_AI": ""}), \
             _with_key(), \
             mock.patch.object(scan_mask, "enabled", return_value=False), \
             mock.patch.object(ai_referral, "_call_openrouter", side_effect=call) as llamada:
            return lab_upload.leer_resultado(data, mime, filename), llamada

    def test_con_clave_lee_la_imagen(self):
        lectura, llamada = self._leer(lambda *a, **k: _ANSWER)
        self.assertEqual(llamada.call_count, 1)
        self.assertFalse(lectura["sin_lectura"])
        self.assertEqual(lectura["texto"], "Glucosa 90 mg/dL (70-110)")
        self.assertEqual(lectura["fecha"], "2026-11-01")

    def test_con_clave_lee_el_pdf(self):
        lectura, _ = self._leer(lambda *a, **k: _ANSWER, mime="application/pdf",
                                data=b"%PDF-1.4 resultado", filename="analisis.pdf")
        self.assertFalse(lectura["sin_lectura"])

    def test_el_modelo_falla_queda_sin_lectura(self):
        def boom(*a, **k):
            raise OSError("proveedor caido")
        lectura, _ = self._leer(boom)
        self.assertTrue(lectura["sin_lectura"])
        self.assertEqual(lectura["texto"], "")

    def test_un_error_inesperado_de_la_lectura_no_sube(self):
        """Degrade, never fail: whatever breaks in the reading, the patient's
        file is stored with «todavía no lo leímos»."""
        with _env.patched_env({"TURNOS_FAKE_AI": ""}), _with_key(), \
             mock.patch.object(scan_mask, "enabled", return_value=False), \
             mock.patch.object(ai_referral, "_image_for_model", side_effect=AttributeError("x")):
            lectura = lab_upload.leer_resultado(PNG, "image/png", "analisis.png")
        self.assertTrue(lectura["sin_lectura"])
        self.assertEqual(lectura["texto"], "")


class SubidaConClave(unittest.TestCase):
    """The upload route's function, with a key configured: 200 and the file stored."""

    def _subir(self, call):
        from app.ai import lab_results
        from app.core import db_clinical, lab_storage
        with _env.patched_env({"TURNOS_FAKE_AI": ""}), _with_key(), \
             mock.patch.object(scan_mask, "enabled", return_value=False), \
             mock.patch.object(ai_referral, "_call_openrouter", side_effect=call), \
             mock.patch.object(db_clinical, "patient_lab_upload_insert", return_value=7) as insert, \
             mock.patch.object(db_clinical, "patient_lab_upload_set_key"), \
             mock.patch.object(lab_storage, "put") as put:
            res = lab_results.subir_resultado({"dni": "30111222"}, PNG, "image/png", "analisis.png")
        # The file goes to the store, never into the row (owner, 2026-11-30: no files in the database).
        self.assertIsNone(insert.call_args.kwargs["archivo"])
        self.assertEqual(put.call_args.args[:2], ("lab/7.png", PNG))
        return res, insert

    def test_subida_con_clave_guarda_y_lee(self):
        (status, body), insert = self._subir(lambda *a, **k: _ANSWER)
        self.assertEqual(status, 200)
        self.assertFalse(body["sin_lectura"])
        self.assertEqual(insert.call_args.kwargs["texto"], "Glucosa 90 mg/dL (70-110)")

    def test_subida_con_la_lectura_caida_guarda_sin_lectura(self):
        def boom(*a, **k):
            raise RuntimeError("proveedor caido")
        (status, body), insert = self._subir(boom)
        self.assertEqual(status, 200)
        self.assertTrue(body["sin_lectura"])
        self.assertTrue(insert.call_args.kwargs["sin_lectura"])


if __name__ == "__main__":
    unittest.main()
