"""lab_upload.py — transcripción del resultado de laboratorio que sube el
PROPIO paciente desde su cuenta (docs/architecture/laboratorio-paciente.md,
«Resultados aportados por el paciente»).

Una sola lectura barata, exactamente el mismo camino de modelo que usa la
orden de derivación (`ai_referral.read_studies`): normalizar la imagen (o
convertir la primera página del PDF), armar el contenido multimodal y pedirle
al modelo UN JSON. Acá el pedido es más chico todavía: transcribir, no
interpretar — la lectura clínica (tipo de estudio, resumen, sensibilidad,
determinaciones) ya la hace `lab_analysis.py` sobre el texto, igual que con
cualquier otra entrada de la historia.

Sin IA (TURNOS_FAKE_AI=1, sin clave, o el modelo falla): texto vacío y
`sin_lectura=True`, para que la cuenta diga que el archivo se va a leer más
tarde en vez de mentir con un informe vacío.

La imagen pasa por `scan_mask` (igual que la orden de derivación): se tapan
nombre, DNI y demás datos del paciente antes de salir; si no se puede, la
casilla `TURNOS_SCAN_MASK_SEND_ANYWAY` decide (enviar igual, o `sin_lectura`).
Ver pii.py y docs/architecture/legal.md.
"""
from __future__ import annotations

import base64
import os
import re
import sys
import tempfile
from datetime import date

from app.ai import ai_referral
from app.core import log_pii
from app.core import referral_files

_PROMPT = (
    "Transcribí este resultado de laboratorio. Copiá TODAS las "
    "determinaciones con su valor, su unidad y su rango de referencia, tal "
    "como figuran en el papel, y la fecha del informe. No interpretes, no "
    "resumas y no agregues nada que no esté escrito. Respondé sólo con JSON: "
    '{"texto": "<la transcripción completa>", "fecha": "AAAA-MM-DD o null"}'
)

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _sin_lectura(modelo=None):
    return {"texto": "", "fecha": None, "modelo": modelo, "sin_lectura": True}


def _fecha_ok(valor):
    """El día del informe si es un día real (AAAA-MM-DD); si no, None — y la
    subida usa entonces el día en que se hizo (`lab_results._hoy`)."""
    valor = str(valor or "").strip()[:10]
    if not _FECHA_RE.match(valor):
        return None
    try:
        date.fromisoformat(valor)
    except ValueError:
        return None
    return valor


def leer_resultado(archivo_bytes, mime=None, filename=None):
    """{"texto", "fecha", "modelo", "sin_lectura"} de un informe subido.

    Nunca levanta: cualquier problema es "todavía no lo leímos", nunca un
    error en la cara del paciente que acaba de subir su análisis — el archivo
    se guarda igual (`lab_results.subir_resultado`)."""
    try:
        return _leer(archivo_bytes, mime, filename)
    except Exception as e:  # noqa: BLE001 — degradar, no fallar: la subida no se pierde por la lectura
        print(f"[lab_upload] no se pudo leer el resultado: {log_pii.exc(e)}", file=sys.stderr, flush=True)
        return _sin_lectura()


def _leer(archivo_bytes, mime, filename):
    if not archivo_bytes:
        return _sin_lectura()
    if ai_referral._env("TURNOS_FAKE_AI") == "1" or not ai_referral._any_api_key():
        return _sin_lectura("fake" if ai_referral._env("TURNOS_FAKE_AI") == "1"
                            else "sin_clave_api")

    mime = mime or "image/jpeg"
    ext = referral_files.ext_for(archivo_bytes, mime, filename)
    # The upload and the page rendered from it are copies of the patient's
    # result: both live in a directory that goes away with the reading.
    try:
        with tempfile.TemporaryDirectory(prefix="lab-") as workdir:
            path = os.path.join(workdir, f"resultado.{ext}")
            with open(path, "wb") as f:
                f.write(archivo_bytes)
            if "pdf" in mime.lower():
                png = ai_referral._pdf_to_png(path, workdir)
                if png:
                    path, mime = png, "image/png"
            local = {}
            raw, mime, _meta = ai_referral._image_for_model(path, mime, None, local)
    except (OSError, ValueError):
        return _sin_lectura()

    data_uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    content = ai_referral._build_content(
        _PROMPT + (ai_referral._MASK_NOTE if ai_referral.scan_mask.enabled() and not local.get("sin_tapar") else ""), data_uri, mime, filename or f"laboratorio.{ext}")

    model = ai_referral._model()
    leido, _costo, _svc = ai_referral._read_once(content, model, None, 0.1)
    if not leido:
        fb = ai_referral._fallback_model()
        if fb and fb != model:
            leido, _costo, _svc = ai_referral._read_once(content, fb, None, 0.1)
            model = fb
    if not isinstance(leido, dict):
        return _sin_lectura(model)

    texto = " ".join(str(leido.get("texto") or "").split())
    if not texto:
        return _sin_lectura(model)
    return {"texto": texto, "fecha": _fecha_ok(leido.get("fecha")),
            "modelo": model, "sin_lectura": False}
