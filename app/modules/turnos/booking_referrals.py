"""booking_referrals.py — the referral file («orden de derivación»): analysis before registration, the
pending-token store, serving the file to staff and the Confirmá preview, and the retention sweep.

Split out of booking_requests.py (TASK-60, 2026-11-06). The shared mutable paths (`REFERRALS_DIR`) and
limits (`MAX_REFERRAL_BYTES`) stay in booking_requests.py and are read there at call time (`bkr.<name>`),
so a test that points them elsewhere still reaches this module.
"""

import os
import re
import sys
import time
import base64
import secrets
import threading
import mimetypes
from datetime import datetime

from app.modules.turnos import booking_requests_store as store
from app.ai import ai_referral
from app.ai import abuse_guard
from app.cuentas import portal_identity
from app.core import i18n
from app.core import referral_files
from app.core import referral_storage
from app.core import log_pii
from app.modules.turnos import booking_requests as bkr

# The order files' local directory follows REFERRALS_DIR (core/referral_storage.py).
referral_storage.set_local_dir(lambda: bkr.REFERRALS_DIR)


def _log(msg):
    print(f"[retencion-ordenes] {msg}", file=sys.stderr, flush=True)


# ---- pending referrals (analyzed before registration) -----------------------

def _pending_dir():
    return os.path.join(bkr.REFERRALS_DIR, "pending")


# The file-type rules (magic bytes, the allowlist, the served type) live in core/referral_files.py: the lab
# upload reads them too and a domain package may not import a module. The names stay here for the callers.
_sniff_referral = referral_files.sniff
referral_served_type = referral_files.served_type
_ext_for = referral_files.ext_for


_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _load_pending(token):
    """Saved analysis metadata (server-side, tamper-proof), from the file store."""
    if not token or not _TOKEN_RE.match(token):
        return None
    try:
        return referral_storage.load_meta(token)
    except OSError:
        return None


def _discard_pending_meta(token):
    if not token or not _TOKEN_RE.match(token):
        return
    try:
        referral_storage.discard_meta(token)
    except OSError:
        pass


def _cleanup_pending(max_age_h=48):
    """Deletes pending files older than max_age_h (best-effort). Only the local volume keeps a file's
    age; an S3 store's pending objects are removed when their request takes them and by the store's
    own expiry rule for `ordenes/pending/` (the deploy runbook)."""
    pdir = _pending_dir()
    if not os.path.isdir(pdir):
        return
    cutoff = time.time() - max_age_h * 3600
    try:
        for name in os.listdir(pdir):
            fp = os.path.join(pdir, name)
            try:
                if os.path.isfile(fp) and os.path.getmtime(fp) < cutoff:
                    os.remove(fp)
            except OSError:
                pass
    except OSError:
        pass


# ---- retención de archivos de orden (auditoría 2026-08-06) ----------------
#
# `data/ordenes/` guardaba el archivo PARA SIEMPRE, uno por solicitud
# (promedio 118 KB, hasta 25 MB cada uno). Este barrido borra sólo el
# ARCHIVO -- nunca la fila de `booking_requests`, nunca el historial clínico
# -- de solicitudes que llegaron a un estado terminal (aprobada con el turno
# ya pasado, rechazada, cancelada) hace más de TURNOS_REFERRAL_RETENTION_DAYS
# (default 180). Una pendiente, o una aprobada con turno futuro, jamás es
# candidata -- eso lo decide `referrals_to_purge` (ver su docstring).

_REFERRAL_RETENTION_DAYS_DEFAULT = 180


_referral_sweep_stop = threading.Event()


def _referral_retention_days():
    try:
        dias = int(bkr._env("TURNOS_REFERRAL_RETENTION_DAYS") or _REFERRAL_RETENTION_DAYS_DEFAULT)
    except (TypeError, ValueError):
        return _REFERRAL_RETENTION_DAYS_DEFAULT
    return dias


def _referral_data_path(path):
    """`path` of a referral file relative to the data volume
    (`ordenes/<id>.<ext>`) — the key `backup_journal` and `purged_files` use.
    A pointer that lies outside the current `data/ordenes/` (a row written
    when the volume was mounted elsewhere) is journaled by its file name:
    the file is `<id>.<ext>` either way, and it must never block the sweep."""
    rel = os.path.relpath(path, bkr.REFERRALS_DIR).replace(os.sep, "/")
    if rel.startswith("../") or rel == "..":
        rel = os.path.basename(path)
    return "ordenes/" + rel


def reapply_purged_files():
    """Removes, from `data/ordenes/`, every file the retention already
    journaled as purged that is back on disk (an old volume restored, a copy
    pasted back). Returns how many it removed; never raises. Journaled paths
    outside `ordenes/` are not this sweep's business."""
    try:
        paths = store.purged_file_paths()
    except Exception as e:  # noqa: BLE001 — sin la memoria no se borra nada
        _log(f"no se pudo leer el registro de archivos borrados: {log_pii.exc(e)}")
        return 0
    quitados = 0
    for rel in sorted(paths):
        if not rel.startswith("ordenes/") or "/pending/" in rel:
            continue
        fp = os.path.join(bkr.REFERRALS_DIR, rel[len("ordenes/"):])
        try:
            if os.path.isfile(fp):
                os.remove(fp)
                quitados += 1
        except OSError as e:
            _log(f"no se pudo quitar un archivo borrado que volvió: {log_pii.exc(e)}")
    if quitados:
        _log(f"{quitados} archivo(s) de orden ya purgado(s) que habían vuelto: quitados")
    return quitados


def sweep_referrals(retention_days=None, limit=200):
    """Runs one retention pass (pure/testable, injectable `retention_days` —
    same shape as reminders.tick()). `retention_days<=0` disables it
    outright (an explicit opt-out, not silently 0-days-means-delete-today).
    Best-effort per file: a bad path never stops the rest of the sweep, and
    a missing file on disk still clears the DB pointer (nothing left to
    retry). Returns how many files were purged, never raises."""
    days = _referral_retention_days() if retention_days is None else int(retention_days)
    if days <= 0:
        return 0
    reapply_purged_files()
    try:
        candidatos = store.referrals_to_purge(days, limit)
    except Exception as e:  # noqa: BLE001 — el servidor nunca cae por esto
        _log(f"no se pudieron leer candidatos: {log_pii.exc(e)}")
        return 0
    borrados = 0
    for row in candidatos:
        sid = row.get("id")
        try:
            name = referral_storage.journal_key(row, _referral_data_path)
            if name:
                # The intent goes on record BEFORE the file goes (schema review
                # №11): the B2 sweep deletes the remote copies of what is
                # journaled, and nothing journaled is ever uploaded or
                # restored again. No record, no deletion — retried next pass.
                store.purged_file_record(name, "retention")
            referral_storage.delete(row)
            store.clear_referral_path(sid)
            borrados += 1
        except OSError as e:
            _log(f"no se pudo borrar el archivo de la solicitud {sid}: {log_pii.exc(e)}")
        except Exception as e:  # noqa: BLE001 — una fila rota no frena las demás
            _log(f"fallo al purgar la solicitud {sid}: {log_pii.exc(e)}")
    if borrados:
        _log(f"{borrados} archivo(s) de orden purgado(s) (retención {days}d)")
    return borrados


def _referral_sweep_loop(interval_h):
    while not _referral_sweep_stop.is_set():
        try:
            sweep_referrals()
        except Exception as e:  # noqa: BLE001 — el hilo nunca muere
            _log(f"barrido falló: {log_pii.exc(e)}")
        _referral_sweep_stop.wait(interval_h * 3600)


def _referral_sweep_interval_h():
    """THE one resolution of TURNOS_REFERRAL_SWEEP_INTERVAL_H — the thread
    loop and the queue registration (worker.py) both derive their cadence
    from this, never a second parse (same contract as
    reminders._interval_min())."""
    try:
        return int(bkr._env("TURNOS_REFERRAL_SWEEP_INTERVAL_H") or 24)
    except (TypeError, ValueError):
        return 24


def start_referral_sweep():
    """Launches the daemon thread, unless TURNOS_REFERRAL_SWEEP_OFF=1 or the
    retention window is disabled. Never raises (same start() contract as
    reminders.py/waitlist.py).

    Tier 4 worker-topology (periodic-daemon batch 2): TURNOS_QUEUE_WORKER=1
    means a SEPARATE worker process (worker.py)
    owns this sweep via modules/turnos/referrals_queue.py — this web
    process starts nothing for it. Same mutual-exclusion-by-construction
    shape as `waitlist.start()`/`reminders.start()`, proven by
    tests/test_queue_worker.py::TestDelegationMatrix."""
    if bkr._env("TURNOS_REFERRAL_SWEEP_OFF") == "1":
        _log("desactivado (TURNOS_REFERRAL_SWEEP_OFF=1)")
        return
    if _referral_retention_days() <= 0:
        _log("retención desactivada (TURNOS_REFERRAL_RETENTION_DAYS<=0)")
        return
    from app.core import queue_infra
    modo_worker = queue_infra.worker_mode()
    if modo_worker:
        _log(f"delegado al worker externo (TURNOS_QUEUE_WORKER={modo_worker}) — este proceso no barre")
        return
    interval_h = _referral_sweep_interval_h()
    try:
        th = threading.Thread(target=_referral_sweep_loop, args=(interval_h,),
                              name="retencion-ordenes", daemon=True)
        th.start()
        _log(f"iniciado (cada {interval_h}h, retención {_referral_retention_days()}d)")
    except Exception as e:  # noqa: BLE001
        _log(f"no se pudo iniciar: {log_pii.exc(e)}")


def _decode_referral(orden):
    """orden = {filename, mime, data_b64} -> (bytes, mime, filename) or raises
    ValueError with an error message if the base64 fails to decode."""
    orden_mime = (orden.get("mime") or "").strip() or None
    orden_filename = (orden.get("filename") or "").strip() or None
    data_b64 = orden.get("data_b64") or ""
    if data_b64.strip().startswith("data:") and "," in data_b64:
        data_b64 = data_b64.split(",", 1)[1]
    try:
        orden_bytes = base64.b64decode(data_b64, validate=False)
    except Exception:  # noqa: BLE001
        raise ValueError(i18n.t_or(
            "booking.error.referral_decode_failed",
            "la orden no se pudo decodificar", i18n.active()))
    if not orden_mime:
        orden_mime = (mimetypes.guess_type(orden_filename or "")[0]
                      if orden_filename else None) or "application/octet-stream"
    return orden_bytes, orden_mime, orden_filename


def analyze_referral_bytes(orden_bytes, orden_mime, orden_filename, servicio_id="",
                   especialidad="", ip=None, ident=None, dni=None, wait=True):
    """The REUSABLE core of "analyze a referral": save the file (core/referral_storage) under a token,
    then read it — run the AI (or degrade to 'pendiente_ia' if it's down), match preparation, save the
    metadata. The web wizard, the MCP connector and the chat engine (chat_tools.analizar_orden_para)
    share it; the only difference between surfaces is the gates BEFORE getting here (Turnstile/
    abuse_guard.py for the web, its own Bearer/rate-limit for MCP, ai_cooldown across all three).

    The reading is the background job `referral.read` where the heavy-queue worker runs
    (`core.jobs.queued_mode()`, owner 2026-11-30: heavy work never in the web process); elsewhere it runs
    here, as it always did. With the job, `wait=False` (the web wizard) returns at once with no reading
    (`ai_json` None) and the browser polls `GET /api/analyze-order/<token>`; `wait=True` (chat, MCP,
    WhatsApp, which answer in the same turn) waits for the job up to `_WAIT_S` and degrades to
    'pendiente_ia' after it — the request then enters the queue like that and the reprocess reads it.

    `ip` is only for ai_costs.record (can be missing — MCP/chat don't
    always have a real IP worth logging); `ident` is the per-browser key the
    fair-use window counts under (`abuse_guard.identity`), default `ip`;
    `dni` is the known patient, recorded with the spend (ai_costs `user_dni`).

    Returns (token, ai_json, ia_disponible)."""
    especialidad = especialidad or (bkr._service_name(servicio_id) if servicio_id else "")
    _cleanup_pending()  # opportunistic: deletes pendings older than 48h

    token = secrets.token_urlsafe(16)
    fkey = referral_storage.pending_key(token, _ext_for(orden_bytes, orden_mime, orden_filename))
    referral_storage.put(fkey, orden_bytes, orden_mime)
    # The path the readers that predate the store use (the local volume only; None with S3).
    base = {"orden_key": fkey, "orden_path": referral_storage.local_path(fkey), "orden_mime": orden_mime,
            "orden_filename": orden_filename, "servicio_id": servicio_id, "especialidad": especialidad,
            "created": datetime.now().isoformat()}

    from app.core import jobs
    if not jobs.queued_mode():
        ai_json, ia_disponible = _read_pending(token, base, orden_bytes, ip=ip, ident=ident, dni=dni)
        return token, ai_json, ia_disponible
    # The reading is a job: the metadata waits without it (`ai` None: «being read»).
    _save_meta(token, dict(base, ai=None))
    state = jobs.submit("referral.read", token, {"ip": ip, "ident": ident, "dni": dni})
    if not wait:
        return token, None, None
    state = _wait_for(token, state)
    if state and state["state"] == "done":
        return token, state["result"]["ai"], state["result"]["ia_disponible"]
    return token, ai_referral.pending_ai_3pass(), False


# How long chat, MCP and WhatsApp wait for the reading job before answering «we will read it».
_WAIT_S = 60
_POLL_S = 1.0


def _wait_for(token, state):
    from app.core import jobs
    deadline = time.monotonic() + _WAIT_S
    while state and state["state"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(_POLL_S)
        state = jobs.status(state["public_id"])
    return state


def _save_meta(token, meta):
    try:
        referral_storage.save_meta(token, meta)
    except OSError:
        pass


def _read_pending(token, base, orden_bytes, *, ip=None, ident=None, dni=None):
    """Reads a saved pending upload (`base`: its metadata, `orden_bytes`: its file) and saves the metadata
    with the reading. Returns (ai_json, ia_disponible). Runs in the request or in the job."""
    orden_mime, orden_filename = base.get("orden_mime"), base.get("orden_filename")
    servicio_id, especialidad = base.get("servicio_id") or "", base.get("especialidad") or ""
    context = {"servicio_id": servicio_id, "especialidad": especialidad,
               "filename": orden_filename}

    # Exact duplicate uploads are common when a patient retries after a slow
    # connection.  Reuse only the expensive model read: each upload still has
    # its own pending file/token, and the later account-bound reconciliation is
    # performed against that request's identity.  The opaque content key also
    # contains the service and prompt/model contract, so it cannot cross those
    # boundaries.  Cache failures are deliberately invisible to the patient.
    # With the reading switched off (TURNOS_AI_REFERRAL_READING=0) an earlier
    # AI reading is not served either: the desk reviews every upload.
    analysis_cache_key, ai_json = None, None
    if ai_referral.reading_enabled():
        try:
            from app.ai import orden_analysis_cache
            analysis_cache_key = orden_analysis_cache.key_for(
                orden_bytes, orden_mime, servicio_id, ai_referral.analysis_cache_contract())
            ai_json = orden_analysis_cache.get(analysis_cache_key)
        except Exception:  # noqa: BLE001
            analysis_cache_key, ai_json = None, None

    if ai_json is not None:
        # The cached result has no request ownership.  Recalculate all
        # service/context comparisons in code rather than carrying them over.
        ai_json = ai_referral.reconcile_with_request(ai_json, context)
        ia_disponible = True
    else:
        ia_disponible = None

    # AI down (daily cap exhausted / OpenRouter down) or the reading switched
    # off (TURNOS_AI_REFERRAL_READING=0): we do NOT analyze. The
    # referral is already saved (fpath). With the AI down the token stays
    # 'pendiente_ia' and, when the request is created, it enters the queue
    # like that — ai_health reprocesses it once the AI is back; with the
    # reading off nothing would reprocess it, so it goes to manual review.
    from app.ai import ai_health
    if ai_json is None and not ai_health.referral_reading_available():
        ai_json = (ai_referral.pending_ai_3pass() if ai_referral.reading_enabled()
                   else ai_referral.reading_off_3pass())
        _save_meta(token, dict(base, ai=ai_json))
        return ai_json, False

    if ai_json is None:
        with referral_storage.local_copy(base) as readable:
            ai_json = ai_referral.analyze_referral_3pass(readable, orden_mime, context)
        try:
            orden_analysis_cache.put(analysis_cache_key, ai_json)
        except Exception:  # noqa: BLE001
            pass

    # Cost + fair-use: logs what this read spent. "recognized" = the model
    # read an actual referral (parece_correcta/dudosa); a wrong, illegible,
    # or non-analyzable document does NOT count as recognized — so a burst
    # of junk raises the abuse signal (ai_costs.blocked).
    if ia_disponible is None:
        from app.ai import ai_costs
        ai_costs.record(
            "analizar_orden",
            cost_usd=(ai_json.get("costo_usd") if isinstance(ai_json, dict) else 0.0) or 0.0,
            ip=ip, user_dni=dni, window_key=ident,
            model=(ai_json.get("modelo") if isinstance(ai_json, dict) else None),
            recognized=(ai_json.get("verdict") in ("parece_correcta", "dudosa")
                        if isinstance(ai_json, dict) else False),
        )

    # R4 (how to prepare): matching IN CODE, never from the network — the
    # specialty the model read from the referral (if it read one), the
    # practices/studies it listed (ai_json.campos.practicas), and the page
    # service's specialty, all matched against
    # webdata/estudios-preparacion.json. Lazy import: avoids the
    # booking_requests<->preparation cycle. Never blocks submission.
    try:
        from app.modules.turnos import preparation
        campos = ai_json.get("campos") or {}
        esp_leida = (campos.get("especialidad") or {}).get("valor")
        practicas = (campos.get("practicas") or {}).get("valor") or []
        # ONLY what the referral says (patient-flow-design rule 8: the
        # document wins); servicio_id is a FALLBACK if the referral matched
        # nothing.
        textos = [esp_leida] + list(practicas)
        matched, no_rec = preparation.match_studies(textos)
        # Nothing on the order matched: the service's own guide stands in, and
        # says so — the receipt and the card add that the order's own fasting
        # wins (usability round 6 J83: the fallback was stored as if the order
        # had said it, so neither surface ever added that line).
        if not matched and servicio_id:
            matched, _ = preparation.match_studies([], servicio_id)
            if matched:
                ai_json["preparacion_de_servicio"] = True
        ai_json["preparacion"] = matched
        ai_json["preparacion_no_reconocidos"] = [t for t in no_rec if t != esp_leida]
    except Exception:  # noqa: BLE001
        ai_json["preparacion"] = []
        ai_json["preparacion_no_reconocidos"] = []

    _save_meta(token, dict(base, ai=ai_json))
    return ai_json, True




from app.core import jobs as _jobs  # noqa: E402


_MASK_FIELDS = ("nombre", "apellido", "dni", "documento", "contacto", "telefono", "celular", "email", "domicilio",
                "nacimiento", "birth_date")
_MASK_WAIT_S = 20.0  # the OCR of a masked copy takes seconds: a staff switch waits for it, then «preparando»


def _mask_inputs(row, data):
    """(people, boxes, fingerprint) of the masked copy of `row`'s file `data` as the request is now: the
    people known on the request (a name added later is masked too) and a demo sample's hand-placed boxes."""
    import hashlib
    from app.core import scan_mask
    people = ai_referral._known_people(row)
    boxes = scan_mask.sample_boxes(row.get("orden_path"))
    # Only what the mask reads of a person (scan_mask._known_words): a request's status or reading
    # changing must not make a new copy.
    seen = [{k: str(p.get(k) or "") for k in _MASK_FIELDS} for p in people or [] if isinstance(p, dict)]
    digest = hashlib.sha256(data)
    digest.update(repr((seen, boxes)).encode("utf-8"))
    return people, boxes, digest.hexdigest()[:24]


def masked_copy(row, data, *, wait=True):
    """The masked copy (JPEG bytes) of request `row`'s file `data`, made by the job `referral.mask` and
    kept in the file store; "preparando" while the job runs past the wait or the heavy queue is full; None
    when it cannot be made (no Tesseract, an image it could not read)."""
    _people, _boxes, fingerprint = _mask_inputs(row, data)
    got = referral_storage.masked_get(row["id"], fingerprint)
    if got is not None:
        return got
    state = _jobs.submit("referral.mask", str(row["id"]), request_id=row["id"])
    if wait and state and state["state"] in ("queued", "running"):
        deadline = time.monotonic() + _MASK_WAIT_S
        while state and state["state"] in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(_POLL_S)
            state = _jobs.status(state["public_id"])
    if state and (state["state"] in ("queued", "running") or state["error"] == "cola_llena"):
        return "preparando"  # a full queue (core/jobs.py) is a copy for later too
    if state and state["state"] == "done":
        return referral_storage.masked_get(row["id"], (state["result"] or {}).get("fingerprint")) \
            if (state["result"] or {}).get("fingerprint") == fingerprint else masked_copy(row, data, wait=False)
    return None


@_jobs.body("referral.mask")
def _mask_job(subject):
    """The masked copy of request `subject`'s referral, as the request is when the job runs."""
    from app.core import scan_mask
    from app.core import db_booking
    row = db_booking.get_booking_request(int(subject))
    if not row:
        raise _jobs.Failed("solicitud_ausente")
    data = referral_storage.read(row)
    if data is None:
        raise _jobs.Failed("archivo_ausente")
    people, boxes, fingerprint = _mask_inputs(row, data)
    try:
        out, _mime = scan_mask.mask_bytes(data, people, {}, boxes)
    except scan_mask.MaskUnavailable:
        raise _jobs.Failed("sin_mascara")
    referral_storage.masked_put(row["id"], fingerprint, out)
    return {"fingerprint": fingerprint}


def ask_mask(row):
    """Asks for the masked copy right when a request with an image order is created (so the staff switch
    finds it ready) — only where the heavy worker runs: inline, that would be seconds of OCR inside the
    booking. Nothing where no copy is offered. Never raises: the switch asks again."""
    try:
        from app.core import scan_mask
        if row and row.get("id") and _jobs.queued_mode() and scan_mask.view_offered(row.get("orden_mime")):
            _jobs.submit("referral.mask", str(row["id"]), request_id=row["id"])
    except Exception:  # noqa: BLE001
        pass


@_jobs.body("referral.read")
def _read_job(token, ip=None, ident=None, dni=None):
    """The background job of an order's reading (`referral.read`, subject = the upload's token)."""
    meta = _load_pending(token)
    if not meta:
        raise _jobs.Failed("pendiente_vencido")
    data = referral_storage.read(meta)
    if data is None:
        raise _jobs.Failed("archivo_ausente")
    ai_json, ia_disponible = _read_pending(token, meta, data, ip=ip, ident=ident, dni=dni)
    return {"ai": ai_json, "ia_disponible": bool(ia_disponible)}


def reading_state(token):
    """What GET /api/analyze-order/<token> answers: (status, body). The reading of a pending upload by
    its token (possession of the token is the authorization, as for the preview); 404 for an unknown one."""
    from app.core import jobs
    if not token or not _TOKEN_RE.match(token):
        return 404, {"error": "no_encontrado"}
    state = jobs.status_of("referral.read", token)
    if state is None:
        meta = _load_pending(token)
        if meta and meta.get("ai") is not None:  # read in the request (no worker)
            return 200, {"ok": True, "token": token, "estado": "listo", "ai": meta["ai"]}
        return 404, {"error": "no_encontrado"}
    if state["state"] in ("queued", "running"):
        return 200, {"ok": True, "token": token, "estado": "leyendo"}
    if state["state"] == "done":
        out = {"ok": True, "token": token, "estado": "listo", "ai": state["result"]["ai"]}
        if not state["result"].get("ia_disponible"):
            out["ia_disponible"] = False
        return 200, out
    # A reading that failed is never an error for the patient: the request goes on as «to be read».
    return 200, {"ok": True, "token": token, "estado": "listo", "ai": ai_referral.pending_ai_3pass(),
                 "ia_disponible": False}


def _rate_limited():
    return {
        "error": "limite",
        "mensaje": i18n.t_or(
            "booking.error.rate_limited",
            "Hiciste varias consultas seguidas. Esperá unos minutos y volvé a subirla. "
            "Si es urgente, sacá el turno desde Servicios y Centros o en el centro de salud.",
            i18n.active()),
    }


def _analyze_referral_core(headers, client_host, ip, read_body, dni=None):
    """Pure(ish) domain function behind POST /api/analyze-order: typed `ip`
    (already resolved by the native router from headers and client host) and
    `read_body` (a zero-arg callable that parses the already-buffered ASGI
    body) in, `(status, payload)` out.
    `read_body` is a callable, not the already-parsed dict, so the body
    parse keeps happening at the EXACT point the original code reached it —
    AFTER the ai_costs/abuse_guard rate checks below, never before (an IP
    already blocked/rate-limited must get that 429 even with a malformed
    body, same as today). Turnstile receives those same explicit header/host
    values. No request object or handler-shaped adapter crosses into this
    domain function.

    Never requires a session (it can run before registration) => same
    anti-abuse as /api/preparacion (abuse_guard.py): shared rate limit +
    Turnstile, only cuts off automated abuse. On top of that, since
    2026-07-23, a per-identity ai_cooldown layer (the product owner: "protect
    image analysis with an escalating per-identity cooldown, on top of the
    existing coarse limits"). `dni` is the session's patient when there is
    one (on salud, always: the portal gateway's identity): every limit then
    counts her, not the IP (2026-11-18); with none they count the browser
    and the IP."""
    # Fair-use: an IP that's already been burning tokens on documents that
    # aren't referrals gets cut off BEFORE spending another analysis (lazy
    # import — ai_costs is only needed on this route).
    from app.ai import ai_costs, ai_health
    # The per-person limits are about AI spend and about a person feeding the
    # reader junk, so they count PER BROWSER (`ip|id`: a hospital's patients
    # share one IP) and only while the reader can run. With no key, with
    # TURNOS_AI_DISABLED=1, TURNOS_AI_REFERRAL_READING=0 or with the provider down the referral is only
    # saved ("pendiente_ia"): nothing is spent, so nobody is told to wait —
    # that was salud's "Hiciste varias consultas seguidas" with no key at all.
    # The ceiling per IP still bounds the disk and any script — for an
    # anonymous request. A signed-in patient (`dni`, the session's; on salud
    # every request, through the portal gateway) counts on her own in both:
    # behind the gateway the one IP is everybody (salud 2026-11-18: a first
    # upload refused with this text, no key, the gateway's ceiling full) —
    # only where accounts come from a portal; where anyone opens one with a
    # DNI photo the IP's ceiling holds over accounts too. `dni` may be a
    # callable: the session is read only once a limit needs it, after the
    # cheap in-memory look at the ceiling, which records nothing — the hit is
    # recorded below, once the per-browser window let it through
    # (docs/decisions 2026-11-18).
    ai_on = ai_health.referral_reading_available()
    per_patient = portal_identity.accounts_from_portal()
    if not per_patient and abuse_guard.ceiling_full(ip):
        return 429, _rate_limited()
    patient = (dni() if callable(dni) else dni) if (ai_on or per_patient) else None
    ident = abuse_guard.identity(ip, headers, patient=patient)
    if ai_on and ai_costs.blocked(ident):
        return 429, {
            "error": "abuso",
            "mensaje": i18n.t_or(
                "booking.error.upload_abuse",
                "Subiste varios documentos que no pudimos reconocer como una orden. "
                "Esperá un rato o cargá el turno a mano.", i18n.active()),
        }
    if (ai_on and not abuse_guard.allowed(ident)) or not abuse_guard.ceiling_ok(
            ip, patient=patient if per_patient else None):
        return 429, _rate_limited()

    try:
        body = read_body()
    except Exception as e:  # noqa: BLE001
        return 400, {"error": bkr._json_invalido(e)}

    if not abuse_guard.turnstile_ok(
        headers, client_host, body.get("turnstile_token") or ""
    ):
        return 403, {"error": "turnstile"}

    servicio_id = (body.get("servicio_id") or "").strip()
    especialidad = (body.get("especialidad") or "").strip() or bkr._service_name(servicio_id)

    orden = body.get("orden") or {}
    if not orden.get("data_b64"):
        return 400, {"error": i18n.t_or(
            "booking.error.missing_referral", "falta la orden", i18n.active())}
    try:
        orden_bytes, orden_mime, orden_filename = _decode_referral(orden)
    except ValueError as e:
        return 400, {"error": str(e)}
    if len(orden_bytes) > bkr.MAX_REFERRAL_BYTES:
        return 413, {"error": i18n.t_or(
            "booking.error.file_too_large", "el archivo es muy pesado", i18n.active())}

    from app.ai import ai_cooldown
    if ai_on:
        ok, espera = ai_cooldown.attempt(ident)
        if not ok:
            return 429, {
                "error": "enfriamiento", "retry_after_seconds": espera,
                "mensaje": ai_cooldown.message(espera),
            }

    try:
        token, ai_json, ia_disponible = analyze_referral_bytes(
            orden_bytes, orden_mime, orden_filename, servicio_id, especialidad,
            ip=ip, ident=ident, dni=patient, wait=False)
    except OSError:
        return 500, {"error": i18n.t_or(
            "booking.error.referral_save_failed", "no se pudo guardar la orden",
            i18n.active())}

    if ai_json is None and ia_disponible is None:
        # The reading is a background job: the browser polls GET /api/analyze-order/<token>.
        return 200, {"ok": True, "token": token, "estado": "leyendo"}
    out = {"ok": True, "token": token, "ai": ai_json}
    if not ia_disponible:
        out["ia_disponible"] = False
    return 200, out


# ---- GET /api/orden-preview/<token> ---------------------------------------
#
# Confirmá needs a real thumbnail, not a filename, even when the image bytes
# never made it into `wiz` — the "Subí tu orden" handoff and the SSO
# round-trip only carry the analyze-order token forward (service.js:512-528,
# the base64 is megabytes, never stashed in sessionStorage). Same capability
# model as `orden_token` in `create_request()`: possession of the token IS the
# authorization (secrets.token_urlsafe(16), never accepted from anywhere but
# this browser's own sessionStorage/URL) — no session/admin gate needed.
# PDFs are refused here on purpose: Confirmá renders those as a document
# chip (service.js ordenSummary), never an <img src>.

# Raster-only: image/svg+xml would execute inline script on the app origin.
_PREVIEW_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif", "image/heic"}


def _orden_preview_core(token):
    """Pure domain function behind GET /api/orden-preview/<token>: typed
    `token` in, the SAME `(status, is_json, body, content_type,
    extra_headers)` tuple `_referral_stream_response()` returns, out."""
    meta = _load_pending(token)
    mime = (meta or {}).get("orden_mime") or ""
    if not meta or mime not in _PREVIEW_MIMES:
        return 404, True, {"error": "orden no encontrada"}, None, {}
    return _referral_stream_response(
        {"orden_key": meta.get("orden_key"), "orden_path": meta.get("orden_path"), "orden_mime": mime},
        sandbox=True)


# ---- GET /api/admin/order/<id> -----------------------------------------------

def _referral_stream_response(row, sandbox=False):
    """Pure domain function behind streaming a referral file (already
    resolved by the caller — this doesn't re-check auth/ownership): typed
    `row`/`sandbox` in, `(status, is_json, body, content_type, extra_headers)`
    out — no handler/wfile touched. The native booking and doctor-appointments
    routers build their responses from this single source of truth."""
    try:
        data = referral_storage.read(row) if row else None
    except OSError:
        return (500, True,
                {"error": i18n.t_or("admin.srv.referral.error_lectura", "no se pudo leer la orden", i18n.active())},
                None, {})
    if data is None:
        return (404, True,
                {"error": i18n.t_or("admin.srv.referral.no_encontrada", "orden no encontrada", i18n.active())},
                None, {})
    mime = referral_served_type(data)
    headers = {"X-Content-Type-Options": "nosniff"}
    if mime == "application/octet-stream":
        headers["Content-Disposition"] = 'attachment; filename="orden.bin"'
    elif sandbox:
        # Even a mis-classified file must not run script on the app origin.
        headers["Content-Disposition"] = "inline"
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return 200, False, data, mime, headers


def referral_masked_response(row):
    """Same tuple as `_referral_stream_response`, for the copy of the referral
    the AI is given (patient name, DNI and contacts blacked out, scan_mask.py):
    the staff switch "What the AI sees". 404 when there is no masked copy — a
    PDF, masking off, no Tesseract or an image it could not read — and the
    panel then offers no switch."""
    from app.core import scan_mask
    status, is_json, data, mime, headers = _referral_stream_response(row)
    if status != 200 or not scan_mask.view_offered(mime):
        return (404, True, {"error": "sin version oculta"}, None, {})
    masked = masked_copy(row, data)
    if masked is None:
        return (404, True, {"error": "sin version oculta"}, None, {})
    if masked == "preparando":
        return (404, True, {"error": "preparando"}, None, {"Retry-After": "5", "Cache-Control": "no-store"})
    return 200, False, masked, "image/jpeg", {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}


def referral_has_masked(path, mime=None):
    """Cheap test for the row: does this referral get a masked copy (an image
    on disk while masking is available)."""
    from app.core import scan_mask
    return bool(path) and scan_mask.view_offered(mime)
