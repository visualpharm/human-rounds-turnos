"""lab_results.py — «Resultados de laboratorio» en la cuenta del paciente
(rediseño 2026-08-06, docs/architecture/laboratorio-paciente.md).

El resumen del médico (chart_summary.py) ya sabe leer la historia clínica
digitalizada y clasificar sus entradas; acá se le da al PACIENTE una vista
propia de la misma fuente, filtrada a lo que le importa a él: sus estudios de
laboratorio. No inventa una segunda taxonomía — reusa
`chart_summary._historia_clinica` (los mismos tres conectores: local_history,
alepo, marqui).

La lectura por informe (tipo de estudio, resumen cauteloso, sensibilidad,
extracción de determinaciones catalogadas y no catalogadas) es trabajo de
`lab_analysis.py` — un pase de IA por lote, cacheado, con un piso de
sensibilidad no editable. Este módulo sólo arma la vista para el paciente a
partir de lo que ese motor ya resolvió: TODO informe de laboratorio se
muestra (catalogado o no); uno marcado sensible se redacta del lado del
servidor, nunca con CSS — sus valores, tipo y resumen nunca cruzan el cable.

Identidad SIEMPRE de la sesión (accounts.current_user) — nunca de un DNI en
la query string, para que un paciente no pueda pedir la historia de otro.

  GET /api/account/lab-results
"""
from __future__ import annotations

import sys

from app.ai import lab_analysis
from app.ai import lab_language
from app.core import i18n
from app.core import log_pii
from app.patient_web import site_availability, site_catalog


def _log(msg):
    print(f"[lab_results] {msg}", file=sys.stderr, flush=True)

_ROUTE = "/api/account/lab-results"

# Mismos topes que la orden de derivación (modules/turnos/booking_requests.py):
# ~25 MB y la MISMA allowlist de formatos — un resultado de laboratorio llega
# por la misma vía (foto del celular o PDF del laboratorio) y no hay razón
# para que la cuenta acepte algo distinto que el wizard.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_MIMES_OK = ("image/png", "image/jpeg", "image/jpg", "image/webp",
             "image/heic", "image/gif", "application/pdf")


def _digits(v):
    return "".join(c for c in str(v or "") if c.isdigit())


def subir_resultado(user, archivo_bytes, mime=None, filename=None,
                    paciente_dni=None):
    """El paciente sube un resultado propio. (status, body).

    La identidad sale SIEMPRE de la sesión: `paciente_dni` sólo puede ser una
    persona a cargo ya vinculada a esa cuenta (mismo criterio que la
    solicitud de turno), nunca un DNI cualquiera.

    La imagen sale tapada por `scan_mask` hacia el proveedor de IA; si no se
    puede tapar, manda la casilla `TURNOS_SCAN_MASK_SEND_ANYWAY`
    (docs/architecture/legal.md)."""
    from app.core import db_clinical
    from app.core import db_slots

    solicitante = _digits(user.get("dni"))
    if not solicitante:
        return 401, {"error": "auth_requerida"}

    dni = solicitante
    pedido = _digits(paciente_dni)
    if pedido and pedido != solicitante:
        if not db_slots.get_dependent(solicitante, pedido):
            return 403, {"error": "paciente_no_vinculado"}
        dni = pedido

    if not archivo_bytes:
        return 400, {"error": "falta_archivo"}
    if len(archivo_bytes) > MAX_UPLOAD_BYTES:
        return 413, {"error": "archivo_muy_pesado"}
    if (mime or "").lower() not in _MIMES_OK:
        return 415, {"error": "formato_no_soportado"}

    from app.core import jobs
    if jobs.queued_mode():
        return _subir_en_cola(dni, solicitante, archivo_bytes, mime, filename)
    from app.ai import lab_upload
    lectura = lab_upload.leer_resultado(archivo_bytes, mime, filename)
    fecha = lectura.get("fecha") or _hoy()
    # The bytes go to the file store, never into the row (owner, 2026-11-30: no files in the database).
    upload_id = db_clinical.patient_lab_upload_insert(
        dni, solicitante, filename=filename, mime=mime, archivo=None,
        texto=lectura.get("texto") or None, fecha=fecha,
        sin_lectura=bool(lectura.get("sin_lectura")))
    from app.core import lab_storage
    try:
        key = lab_storage.key_for(upload_id, archivo_bytes, mime, filename)
        lab_storage.put(key, archivo_bytes, mime)
        db_clinical.patient_lab_upload_set_key(upload_id, key)
    except OSError as e:
        _log(f"no se pudo guardar el archivo del resultado {upload_id}: {log_pii.exc(e)}")
        db_clinical.patient_lab_upload_delete(upload_id, solicitante)
        return 503, {"error": "no_se_pudo_guardar"}
    return 200, {"ok": True, "id": upload_id,
                 "sin_lectura": bool(lectura.get("sin_lectura"))}


def _subir_en_cola(dni, solicitante, archivo_bytes, mime, filename):
    """With the heavy worker: the file is kept now and read by the job `lab.read`; the answer says
    `lectura: en_proceso` and the account asks `/api/account/lab-results/status` until it is read."""
    from app.core import db_clinical, jobs, lab_storage
    upload_id = db_clinical.patient_lab_upload_insert(
        dni, solicitante, filename=filename, mime=mime, archivo=None, texto=None, fecha=_hoy(),
        sin_lectura=True)
    try:
        key = lab_storage.key_for(upload_id, archivo_bytes, mime, filename)
        lab_storage.put(key, archivo_bytes, mime)
        db_clinical.patient_lab_upload_set_key(upload_id, key)
    except OSError as e:
        _log(f"no se pudo guardar el archivo del resultado {upload_id}: {log_pii.exc(e)}")
        db_clinical.patient_lab_upload_delete(upload_id, solicitante)
        return 503, {"error": "no_se_pudo_guardar"}
    try:
        jobs.submit("lab.read", str(upload_id))
    except Exception as e:  # noqa: BLE001 — the file is kept as unread: the periodic re-read takes it
        _log(f"no se pudo pedir la lectura del resultado {upload_id}: {log_pii.exc(e)}")
    return 200, {"ok": True, "id": upload_id, "sin_lectura": True, "lectura": "en_proceso"}


from app.core import jobs as _jobs  # noqa: E402


@_jobs.body("lab.read")
def _read_job(subject):
    """The reading of an uploaded lab file (the job `lab.read`; subject: the upload id): the same
    reading the upload did in the request, written into its row; then the patient's analysis is asked
    for, so the view finds it ready. The result holds no content (it is in the row)."""
    from app.ai import lab_analysis, lab_upload
    from app.core import db_clinical, file_store, lab_storage
    fila = db_clinical.patient_lab_upload_for_read(int(subject))
    if not fila or not fila.get("archivo_key"):
        raise _jobs.Failed("archivo_ausente")
    try:
        data = lab_storage.get(fila["archivo_key"])
    except file_store.Missing:
        raise _jobs.Failed("archivo_ausente")
    lectura = lab_upload.leer_resultado(data, fila.get("mime"), fila.get("filename"))
    db_clinical.patient_lab_upload_set_reading(
        fila["id"], lectura.get("texto"), lectura.get("fecha"), lectura.get("sin_lectura"))
    lab_analysis._schedule_ia(fila["dni"])
    return {"sin_lectura": bool(lectura.get("sin_lectura"))}


_REREAD_DAYS = 30
_REREAD_LIMIT = 20


def reread_unread():
    """The periodic re-read (the housekeeping, daily): an upload left unread (the AI was down, out of
    budget) is asked to the job `lab.read` again — only where the heavy worker runs. How many."""
    from app.core import db_clinical, jobs
    if not jobs.queued_mode():
        return 0
    n = 0
    for upload_id in db_clinical.lab_uploads_unread(_REREAD_DAYS, _REREAD_LIMIT):
        jobs.submit("lab.read", str(upload_id))
        n += 1
    return n


def reading_state(dni):
    """{"leyendo": bool, "cola": bool} for the patient's lab view: whether a reading of one of their
    uploads or their analysis is still queued or running (`cola`: the heavy worker runs; without it the
    view keeps its one retry)."""
    from app.ai import lab_analysis
    from app.core import db_clinical, jobs
    dni = _digits(dni)
    if not dni or not jobs.queued_mode():
        return {"leyendo": False, "cola": False}
    leyendo = (jobs.any_live("lab.read", db_clinical.patient_lab_upload_ids(dni))
               or jobs.any_live("lab.analyze", [lab_analysis.job_subject(dni)]))
    return {"leyendo": bool(leyendo), "cola": True}


def entrada_de_subida(fila):
    """La entrada normalizada de una fila de `patient_lab_uploads` — la misma
    que el resumen y esta vista hashean (`lab_analysis.report_hash`)."""
    from app.connectors.patient_uploads import patient_uploads
    return patient_uploads.entry_for(fila)


def borrar_resultado(user, upload_id):
    """Borra un resultado subido — sólo quien lo subió. Se vacían el archivo,
    su transcripción y su nombre (`db_clinical.patient_lab_upload_delete`) y, con ellos,
    la lectura de IA cacheada de ese informe: su resumen y sus valores son el
    mismo dato clínico que el archivo (revisión de esquema №11)."""
    from app.core import db_clinical

    solicitante = _digits(user.get("dni"))
    if not solicitante:
        return 401, {"error": "auth_requerida"}
    fila = db_clinical.patient_lab_upload_get(upload_id, solicitante)
    key = db_clinical.patient_lab_upload_file_key(upload_id) if fila else None
    if key:
        from app.core import lab_storage
        try:
            lab_storage.remove(key, "deleted_by_patient")
        except OSError as e:
            _log(f"no se pudo borrar el archivo del resultado {upload_id}: {log_pii.exc(e)}")
            return 503, {"error": "no_se_pudo_borrar"}
    if not fila or not db_clinical.patient_lab_upload_delete(upload_id, solicitante):
        return 404, {"error": "no_encontrado"}
    try:
        rhash = lab_analysis.report_hash(entrada_de_subida(fila))
        db_clinical.lab_analysis_delete(fila["dni"], rhash)
        lab_language.olvidar(rhash)   # y sus traducciones
    except Exception as e:  # noqa: BLE001 — el archivo ya se borró; el resto se reintenta con la caché vencida
        _log(f"no se pudo borrar la lectura cacheada del resultado {fila['id']}: {log_pii.exc(e)}")
    return 200, {"ok": True}


def _hoy():
    """La fecha del informe cuando el papel no la dice: el día en que se
    subió, en la zona de la instalación."""
    from app.core import tz as _tz
    from datetime import datetime
    return datetime.now(_tz.tzinfo()).date().isoformat()


def _clinico_href():
    """Link to 'a clinician' for the footer note under an out-of-range
    value — reuses the SAME lookup patient_web/site_*.py already does for the
    upload-order footer (there it's center-scoped; here there's no specific
    center, just the general-medicine cluster), so both surfaces point at
    one real booking route instead of two independent guesses. `/doctors`
    (the full directory) is the fallback for a pack with no clinical service
    configured at all — never a dead '#'."""
    gen = next((x for x in site_catalog._services() if site_availability._is_clinical(x)), None)
    if gen and gen.get("cluster"):
        return f'/d/{gen["cluster"]}'
    return "/doctors"


def informes_de(dni, *, sync=False):
    """Los informes de laboratorio del DNI, más nuevo primero, más la serie
    graficable y cuántos informes todavía esperan su lectura de IA.

    Devuelve (informes, fuentes_estado, series, analisis_pendiente). Un
    informe sensible sale como {"fecha", "sensible": true} y NADA más — la
    redacción es server-side, nunca CSS (docs/architecture/
    laboratorio-paciente.md, «Robustness evaluation» ítem 3).

    `sync=False` (default del GET): no espera al modelo — fallback YA + pase
    de IA en fondo. `sync=True` bloquea hasta el tope de lote (tests)."""
    dni = "".join(c for c in str(dni or "") if c.isdigit())
    if not dni:
        return [], {}, [], 0

    resueltos, pendiente, estados = lab_analysis.analizar(dni, sync=sync)
    lang = i18n.active()

    informes = []
    for entrada, fila in resueltos:
        propio = entrada.get("sistema") == "patient_uploads"
        if fila.get("sensible"):
            informes.append({"fecha": entrada.get("fecha"), "sensible": True,
                             "tercero": bool(entrada.get("tercero"))})
            continue
        # La lectura se guarda en castellano; el idioma de quien mira se
        # resuelve acá, al mostrar (ai/lab_language.py).
        tipo, resumen = lab_language.textos(entrada, fila, lang)
        informes.append({
            # Lo subió el propio paciente (conector patient_uploads): la
            # cuenta lo dice, y el resumen del médico lo lee sin verificar.
            "tercero": bool(entrada.get("tercero")),
            "upload_id": entrada.get("id") if propio else None,
            "fecha": entrada.get("fecha"),
            "tipo_estudio": tipo,
            "resumen": resumen,
            "tono": fila.get("tono"),
            "servicio": str(entrada.get("servicio") or "Laboratorio").strip(),
            "items": lab_language.items_en(lab_analysis.merge_valores(entrada, fila), lang),
        })
    informes.sort(key=lambda i: str(i.get("fecha") or ""), reverse=True)

    series = lab_language.series_en(lab_analysis.series_de(resueltos), lang)
    return informes, estados, series, pendiente
