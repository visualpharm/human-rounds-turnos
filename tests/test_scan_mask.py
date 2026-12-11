"""test_scan_mask.py — el escaneo sale TAPADO: nombre y DNI del paciente no viajan.

Se arma una orden de derivacion sintetica (texto tipeado, como las que salen del
sistema del hospital), se pasa por scan_mask y se vuelve a leer con el mismo OCR:
el paciente ya no se lee, el medico y la practica si. Se omite sin Tesseract
(en el contenedor viene instalado, ver Dockerfile).
"""

import io
import os
import sys
import shutil
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _env  # noqa: E402
from app.ai import ai_referral  # noqa: E402
from app.core import scan_mask  # noqa: E402

try:
    from PIL import Image, ImageDraw, ImageFont
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

HAVE_OCR = HAVE_PIL and scan_mask.available()

PACIENTE = "Valentina Roldan"
DNI = "30123456"
LINEAS = [
    "ORDEN DE DERIVACION",
    "Paciente: Valentina Roldan",
    "DNI: 30.123.456",
    "Telefono: 2254 456789",
    "Solicito: Ecografia abdominal",
    "Diagnostico: Dolor abdominal",
    "Fecha: 12/11/2026",
    "Dr. Mario Gomez",
]


def _orden(lineas=LINEAS):
    img = Image.new("RGB", (1400, 1000), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=46)
    y = 60
    for linea in lineas:
        d.text((80, y), linea, fill="black", font=font)
        y += 100
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def _palabras(raw):
    """Palabras que el OCR lee de unos bytes de imagen (minusculas, sin signos)."""
    buf = io.BytesIO()
    Image.open(io.BytesIO(raw)).convert("RGB").save(buf, format="PNG")
    ws = scan_mask._ocr(buf.getvalue(), 3) + scan_mask._ocr(buf.getvalue(), 11)
    return " ".join(w["t"] for w in ws).lower()


@unittest.skipUnless(HAVE_OCR, "sin Pillow o Tesseract")
class TestOrdenSintetica(unittest.TestCase):
    def test_tapa_paciente_y_dni_y_deja_medico_y_practica(self):
        antes = _palabras(_orden())
        self.assertIn("roldan", antes)
        self.assertIn("123", antes)
        local = {}
        raw, mime = scan_mask.mask_bytes(_orden(), [{"nombre": "Valentina", "apellido": "Roldan", "dni": DNI}], local)
        self.assertEqual(mime, "image/jpeg")
        despues = _palabras(raw)
        for oculto in ("valentina", "roldan", "123456", "456789"):
            self.assertNotIn(oculto, despues)
        for visible in ("gomez", "ecografia", "abdominal"):
            self.assertIn(visible, despues)
        # lo leido antes de tapar vuelve para comparar con la cuenta
        self.assertEqual(local["dni"], DNI)
        self.assertIn("roldan", local["paciente"].lower())
        self.assertGreater(local["tapados"], 0)

    def test_tapa_sin_saber_quien_es_por_las_etiquetas(self):
        raw, _mime = scan_mask.mask_bytes(_orden())
        despues = _palabras(raw)
        for oculto in ("valentina", "roldan", "123456"):
            self.assertNotIn(oculto, despues)
        self.assertIn("gomez", despues)

    def test_fecha_de_la_orden_no_se_tapa(self):
        raw, _mime = scan_mask.mask_bytes(_orden())
        self.assertIn("12/11/2026", _palabras(raw))


@unittest.skipUnless(HAVE_PIL, "sin Pillow")
class TestPoliticaDeSalida(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="scan-mask-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def _archivo(self, nombre, datos):
        path = os.path.join(self.dir, nombre)
        with open(path, "wb") as f:
            f.write(datos)
        return path

    # --- la casilla «Si no se puede tapar los datos, enviar la imagen igual» ---

    def test_casilla_por_defecto_es_encendida(self):
        _env.set_env(self, TURNOS_SCAN_MASK_SEND_ANYWAY=None)
        self.assertTrue(scan_mask.send_anyway())

    def test_sin_tesseract_y_casilla_encendida_la_imagen_sale_tal_cual_y_queda_en_el_registro(self):
        _env.set_env(self, TURNOS_SCAN_MASK_SEND_ANYWAY="1")
        original = _orden()
        path = self._archivo("orden.png", original)
        local = {}
        with mock.patch.object(scan_mask, "available", return_value=False), \
                self.assertLogs("turnos.scan_mask", level="WARNING") as registro:
            raw, mime, _meta = ai_referral._image_for_model(path, "image/png", None, local)
        self.assertTrue(local["sin_tapar"])
        self.assertIn("se envia igual", registro.output[0])
        self.assertNotIn(PACIENTE.lower(), registro.output[0].lower())
        self.assertTrue(raw)

    def test_sin_tesseract_y_casilla_apagada_no_sale_la_imagen(self):
        _env.set_env(self, TURNOS_SCAN_MASK_SEND_ANYWAY="0")
        path = self._archivo("orden.png", _orden())
        with mock.patch.object(scan_mask, "available", return_value=False), \
                self.assertLogs("turnos.scan_mask", level="WARNING") as registro:
            with self.assertRaises(scan_mask.MaskUnavailable):
                ai_referral._image_for_model(path, "image/png")
        self.assertIn("NO se envia", registro.output[0])

    def test_pdf_sin_convertir_segun_la_casilla(self):
        path = self._archivo("orden.pdf", b"%PDF-1.4 fake")
        _env.set_env(self, TURNOS_SCAN_MASK_SEND_ANYWAY="0")
        with self.assertLogs("turnos.scan_mask", level="WARNING"):
            with self.assertRaises(scan_mask.MaskUnavailable):
                ai_referral._image_for_model(path, "application/pdf")
        _env.set_env(self, TURNOS_SCAN_MASK_SEND_ANYWAY="1")
        with self.assertLogs("turnos.scan_mask", level="WARNING"):
            raw, mime, _meta = ai_referral._image_for_model(path, "application/pdf")
        self.assertEqual((raw, mime), (b"%PDF-1.4 fake", "application/pdf"))

    def test_apagado_por_la_instalacion_deja_pasar_sin_registro(self):
        _env.set_env(self, TURNOS_SCAN_MASK="0")
        path = self._archivo("orden.pdf", b"%PDF-1.4 fake")
        raw, mime, _meta = ai_referral._image_for_model(path, "application/pdf")
        self.assertEqual(mime, "application/pdf")

    def _analizar(self, casilla):
        _env.set_env(self, TURNOS_FAKE_AI=None, TURNOS_SCAN_MASK_SEND_ANYWAY=casilla)
        path = self._archivo("orden.png", _orden())
        leido = {"es_orden": True, "dni": None, "paciente": None}
        with mock.patch.object(scan_mask, "available", return_value=False), \
                mock.patch.object(ai_referral, "_read_once", return_value=(leido, 0.0, False)) as leer, \
                mock.patch.object(ai_referral, "_any_api_key", return_value=True), \
                mock.patch.object(ai_referral, "reading_enabled", return_value=True), \
                self.assertLogs("turnos.scan_mask", level="WARNING"):
            res = ai_referral.analyze_referral_3pass(path, "image/png", {"dni": DNI})
        return res, leer

    def test_analisis_con_falla_de_mascara_y_casilla_encendida_igual_lee_la_orden(self):
        res, leer = self._analizar("1")
        leer.assert_called()
        self.assertNotEqual(res["modelo"], "revision_manual")

    def test_analisis_con_falla_de_mascara_y_casilla_apagada_va_a_revision_manual_sin_llamar_al_modelo(self):
        res, leer = self._analizar("0")
        self.assertEqual(res["modelo"], "revision_manual")
        leer.assert_not_called()


class TestCasillaEnAjustes(unittest.TestCase):
    def test_la_casilla_se_muestra_encendida_sin_valor_guardado_y_se_guarda_0_o_1(self):
        from app.admin_panel import settings_admin
        with mock.patch("app.core.config.get", return_value=None):
            campos = [c for g in settings_admin._api_keys_payload() for c in g["campos"]
                      if c["clave"] == "TURNOS_SCAN_MASK_SEND_ANYWAY"]
        self.assertEqual(len(campos), 1)
        self.assertEqual((campos[0]["tipo"], campos[0]["valor"]), ("toggle", "1"))
        for raw, esperado in (("0", "0"), (False, "0"), ("1", "1"), (True, "1")):
            with mock.patch("app.core.config.get", return_value=None), \
                    mock.patch("app.core.config.guardar") as guardado, \
                    mock.patch.object(settings_admin, "_api_keys_payload", return_value=[]):
                _, error = settings_admin._guardar_api_keys({"TURNOS_SCAN_MASK_SEND_ANYWAY": raw}, [])
            self.assertIsNone(error)
            guardado.assert_called_once_with({"TURNOS_SCAN_MASK_SEND_ANYWAY": esperado})
        with mock.patch("app.core.config.guardar") as guardado:
            _, error = settings_admin._guardar_api_keys({"TURNOS_SCAN_MASK_SEND_ANYWAY": ""}, [])
        self.assertTrue(error)
        guardado.assert_not_called()


class TestLocalSeAplica(unittest.TestCase):
    def test_lo_leido_localmente_reemplaza_a_lo_que_el_modelo_no_vio(self):
        leido = {"dni": None, "paciente": None, "medico_firmante": "Dr. Gomez"}
        out = ai_referral._apply_local(leido, {"dni": DNI, "paciente": PACIENTE})
        self.assertEqual(out["dni"], DNI)
        self.assertEqual(out["paciente"], PACIENTE)
        self.assertEqual(out["medico_firmante"], "Dr. Gomez")

    def test_sin_lectura_local_no_toca_nada(self):
        leido = {"dni": "1", "paciente": "x"}
        self.assertEqual(ai_referral._apply_local(dict(leido), {"dni": "", "paciente": ""}), leido)


class TestVistaOculta(unittest.TestCase):
    """La copia que ve la IA, para el interruptor Original / Lo que ve la IA."""

    def test_un_pdf_no_ofrece_copia_oculta(self):
        self.assertFalse(scan_mask.view_offered("application/pdf"))

    def test_sin_mascara_encendida_no_se_ofrece(self):
        with mock.patch.object(scan_mask, "enabled", return_value=False):
            self.assertFalse(scan_mask.view_offered("image/jpeg"))

    def test_sin_ia_no_hay_interruptor_ni_ocr(self):
        """An installation where the AI reads no order (no key, or reading off) offers no switch and runs no OCR."""
        _env.set_env(self, TURNOS_FAKE_AI=None)
        with mock.patch.object(scan_mask, "available", return_value=True), \
                mock.patch.object(scan_mask, "_ocr") as ocr, \
                mock.patch("app.ai.ai_client.available", return_value=False):
            self.assertFalse(scan_mask.view_offered("image/jpeg"))
            ocr.assert_not_called()
        with mock.patch.object(scan_mask, "available", return_value=True), \
                mock.patch("app.ai.ai_client.available", return_value=True), \
                mock.patch("app.ai.ai_referral.reading_enabled", return_value=False):
            self.assertFalse(scan_mask.view_offered("image/jpeg"))
        with mock.patch.object(scan_mask, "available", return_value=True), \
                mock.patch("app.ai.ai_client.available", return_value=True), \
                mock.patch("app.ai.ai_referral.reading_enabled", return_value=True):
            self.assertTrue(scan_mask.view_offered("image/jpeg"))

    def test_el_ocr_corre_con_un_hilo_y_bajo_un_semaforo_del_tamano_de_la_cpu(self):
        self.assertEqual(scan_mask._OCR_SLOTS._initial_value, os.cpu_count() or 1)
        seen = {}

        def fake_run(cmd, **kw):
            seen["env"] = kw.get("env")
            seen["held"] = scan_mask._OCR_SLOTS._value
            return mock.Mock(returncode=0, stdout=b"header\n", stderr=b"")

        before = scan_mask._OCR_SLOTS._value
        with mock.patch.object(scan_mask.shutil, "which", return_value="/x/tesseract"), \
                mock.patch.object(scan_mask, "_langs", return_value="spa"), \
                mock.patch.object(scan_mask.subprocess, "run", side_effect=fake_run):
            scan_mask._ocr(b"png", 6)
        self.assertEqual(seen["env"]["OMP_THREAD_LIMIT"], "1")
        self.assertEqual(seen["held"], before - 1, "the run holds one slot")
        self.assertEqual(scan_mask._OCR_SLOTS._value, before, "and gives it back")

    def test_cajas_a_mano_de_una_muestra_solo_para_ese_archivo(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "masks.json"), "w", encoding="utf-8") as f:
            f.write('{"a.jpg": [[0.1, 0.1, 0.5, 0.2]]}')
        self.assertEqual(scan_mask.sample_boxes(os.path.join(d, "a.jpg")), [[0.1, 0.1, 0.5, 0.2]])
        self.assertEqual(scan_mask.sample_boxes(os.path.join(d, "b.jpg")), [])
        self.assertEqual(scan_mask.sample_boxes(None), [])

    @unittest.skipUnless(HAVE_OCR, "sin Tesseract")
    def test_cajas_a_mano_tapan_aunque_el_ocr_no_lea(self):
        img = Image.new("RGB", (400, 400), "white")
        buf = io.BytesIO()
        img.save(buf, "JPEG")
        local = {}
        data, mime = scan_mask.mask_bytes(buf.getvalue(), [], local, [[0.25, 0.25, 0.75, 0.5]])
        self.assertEqual(local["tapados"], 1)
        px = Image.open(io.BytesIO(data)).convert("L")
        w, h = px.size
        self.assertLess(px.getpixel((w // 2, round(h * 0.375))), 30)
        self.assertGreater(px.getpixel((round(w * 0.05), round(h * 0.05))), 200)

    def test_el_manifiesto_de_muestras_solo_nombra_archivos_del_paquete(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "packs", "example-town", "ordenes-demo")
        for name in scan_mask.sample_boxes(os.path.join(base, "zzz.jpg")) or []:
            self.fail(name)
        import json
        with open(os.path.join(base, "masks.json"), encoding="utf-8") as f:
            for name, boxes in json.load(f).items():
                self.assertTrue(os.path.exists(os.path.join(base, name)), name)
                for x0, y0, x1, y1 in boxes:
                    self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, name)


if __name__ == "__main__":
    unittest.main()
