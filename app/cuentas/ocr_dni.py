"""ocr_dni.py — leer los datos del DNI de una FOTO (frente y dorso) con IA.

En el registro (`/cuenta`) el paciente puede sacarle una foto al DNI en vez de
tipear todo. El cliente (account-form.js) intenta primero leer el código de
barras PDF417 del frente EN EL NAVEGADOR (zxing-wasm, gratis, sin red); si no lo
logra, o para el DORSO (donde vive el domicilio, que NO está en el código),
sube la foto acá y un modelo multimodal lee los campos impresos.

Por qué el dorso siempre pasa por IA: el PDF417 del DNI argentino sólo lleva
DNI, nombre, apellido, sexo y fecha de nacimiento. El DOMICILIO está impreso
únicamente en el dorso — no hay código que leer, así que la única vía es OCR.

  POST /api/ocr-dni  {imageDataUrl, lado}   lado ∈ "frente" | "dorso" | "foto"
    frente → {"ok": true, "patient": {dni, apellido, nombres, sexo, nacimiento},
              "bbox": {x, y, w, h}}   (bbox del retrato — puede faltar)
    dorso  → {"ok": true, "domicilio": {calle, numero, piso, localidad,
                                        provincia, cp, texto}}
    foto   → {"ok": true, "bbox": {x, y, w, h}}   sólo el recuadro del retrato
             (fracciones 0..1 de la imagen). Lo usa account-form.js cuando el
             código de barras YA leyó los datos en el navegador y sólo falta
             ubicar la cara para recortar la foto de perfil — el recorte se
             hace client-side con canvas, acá nunca se toca la imagen.
    no se pudo leer → {"ok": false}   (el form sigue a mano, nunca bloquea)

  Donde corre el worker de la cola heavy (core.jobs.queued_mode; el dueño,
  2026-11-30: lo pesado nunca en el proceso web) la lectura es el trabajo
  `dni.read`: la foto espera en el almacén de archivos (`dni/<token>.img`, con
  su nota `dni/<token>.json`) sólo mientras el worker la lee, y la subida
  contesta enseguida {"ok": true, "estado": "leyendo", "lectura": <token>}.
  GET /api/ocr-dni/<token> contesta {"estado": "leyendo"} o lo de arriba con
  {"estado": "listo"}; tener el token es el permiso (como el de la orden). Sin
  worker todo es como antes: se lee en el pedido y no se guarda nada.

Reusa el cliente OpenRouter de ai_referral (mismo Gemini Flash, misma key). Modo
FAKE con TURNOS_FAKE_AI=1 (sin red, para tests/CI). Rate limit propio por IP
(bucket separado de abuse_guard.py: el WiFi del hospital comparte IP entre muchos
pacientes) + Turnstile en producción, igual que /api/analyze-order.

Nunca tumba el arranque del server.
"""

import re
import json
import base64
import secrets
import time

from app.ai import ai_referral
from app.cuentas.native_result import Result
from app.core import file_store, jobs, paths, rate_window
from app.core.ids import digits as _digits

MAX_BYTES = 8 * 1024 * 1024  # el cliente ya baja la foto a <=2000px; techo de sanidad
TIMEOUT = 40


# ---- prompts ----------------------------------------------------------------

_PROMPT_FRENTE = """Sos un lector de documentos de identidad argentinos (DNI).
Te paso la foto del FRENTE de un DNI. Devolvé SOLO un JSON con lo que puedas
leer de los campos impresos (NO inventes; si un campo no se lee, dejalo null):

{
  "es_dni": true|false,          // ¿es realmente el frente de un DNI argentino?
  "dni": "30123456",             // sólo dígitos, sin puntos (7 u 8 dígitos)
  "apellido": "PEREZ",           // en mayúsculas, como figura
  "nombres": "JUAN CARLOS",      // en mayúsculas
  "sexo": "M"|"F"|"X",           // la letra del campo Sexo
  "fecha_nacimiento": "1980-05-09", // YYYY-MM-DD (de "Fecha de nacimiento")
  "foto": {"x": 0.05, "y": 0.30, "w": 0.24, "h": 0.52},
  "legible": true|false
}

"foto" = el recuadro del RETRATO GRANDE de la persona (la foto principal, NO la
miniatura fantasma repetida), como fracciones 0..1 de la IMAGEN completa que te
pasé (x,y = esquina superior izquierda; w,h = ancho y alto). Ajustalo a la cara
con un poco de aire. Si no ves un retrato claro, "foto": null.

Ojo: en el DNI conviven "Fecha de nacimiento" y "Fecha de emisión" — devolvé
SIEMPRE la de nacimiento (la más antigua). El "Número de trámite" (11 dígitos)
NO es el DNI."""

_PROMPT_FOTO = """Te paso la foto del FRENTE de un DNI argentino. Devolvé SOLO
un JSON con el recuadro del RETRATO GRANDE de la persona (la foto principal del
documento, NO la miniatura fantasma repetida), como fracciones 0..1 de la
IMAGEN completa (x,y = esquina superior izquierda; w,h = ancho y alto),
ajustado a la cara con un poco de aire:

{
  "es_dni": true|false,
  "foto": {"x": 0.05, "y": 0.30, "w": 0.24, "h": 0.52}
}

Si no es un DNI o no ves un retrato claro, "foto": null."""

_PROMPT_DORSO = """Sos un lector de documentos de identidad argentinos (DNI).
Te paso la foto del DORSO de un DNI. El dorso trae el DOMICILIO. Devolvé SOLO
un JSON con el domicilio impreso (NO inventes; campo que no se lee → null):

{
  "es_dorso": true|false,        // ¿es el dorso de un DNI (trae domicilio)?
  "domicilio": {
    "calle": "AV SIEMPRE VIVA",
    "numero": "742",
    "piso": "3 B",               // piso/depto si figura, si no null
    "localidad": "PINAMAR",
    "provincia": "BUENOS AIRES",
    "cp": "7167"                 // código postal si figura
  },
  "texto": "AV SIEMPRE VIVA 742 3 B, PINAMAR, BUENOS AIRES (7167)",
  "legible": true|false
}"""


# ---- FAKE (sin red) ---------------------------------------------------------

_FAKE_BBOX = {"x": 0.06, "y": 0.28, "w": 0.24, "h": 0.5}


def _fake_frente():
    return {"ok": True, "patient": {
        "dni": "30123456", "apellido": "PEREZ", "nombres": "JUAN CARLOS",
        "sexo": "M", "nacimiento": "1980-05-09"}, "bbox": dict(_FAKE_BBOX)}


def _fake_foto():
    return {"ok": True, "bbox": dict(_FAKE_BBOX)}


def _fake_dorso():
    return {"ok": True, "domicilio": {
        "calle": "AV DEL LIBERTADOR", "numero": "742", "piso": None,
        "localidad": "PINAMAR", "provincia": "BUENOS AIRES", "cp": "7167",
        "texto": "AV DEL LIBERTADOR 742, PINAMAR, BUENOS AIRES (7167)"}}


# ---- normalización de lo leído ---------------------------------------------

def _up(s, n=120):
    return re.sub(r"\s+", " ", str(s or "").strip()).upper()[:n] or None


def _iso(s):
    """Normaliza a YYYY-MM-DD lo que devuelva el modelo (tolera dd/mm/yyyy)."""
    s = str(s or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        return s
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", s)
    if m:
        d, mo, y = m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return None


def _patient_from(leido):
    if not isinstance(leido, dict) or leido.get("es_dni") is False:
        return None
    dni = _digits(leido.get("dni"))
    sexo = str(leido.get("sexo") or "").strip().upper()
    patient = {
        "dni": dni if 7 <= len(dni) <= 8 else "",
        "apellido": _up(leido.get("apellido")) or "",
        "nombres": _up(leido.get("nombres")) or "",
        "sexo": sexo if sexo in ("M", "F", "X") else None,
        "nacimiento": _iso(leido.get("fecha_nacimiento")),
    }
    if not (patient["dni"] or patient["apellido"] or patient["nombres"]):
        return None  # nada útil salió: tratamos como ilegible
    return patient


def _bbox_from(leido):
    """El recuadro del retrato que devolvió el modelo, validado a fracciones
    0..1 sanas (recuadro degenerado o fuera de la imagen → None; nunca se
    confía en que el modelo respetó el formato)."""
    if not isinstance(leido, dict) or leido.get("es_dni") is False:
        return None
    b = leido.get("foto")
    if not isinstance(b, dict):
        return None
    try:
        x, y = float(b.get("x")), float(b.get("y"))
        w, h = float(b.get("w")), float(b.get("h"))
    except (TypeError, ValueError):
        return None
    if not (0 <= x < 1 and 0 <= y < 1):
        return None
    if not (0.02 <= w <= 1 and 0.02 <= h <= 1):
        return None
    # recorta lo que se pase del borde (el modelo a veces redondea de más)
    w = min(w, 1 - x)
    h = min(h, 1 - y)
    if w < 0.02 or h < 0.02:
        return None
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def _domicilio_from(leido):
    if not isinstance(leido, dict) or leido.get("es_dorso") is False:
        return None
    d = leido.get("domicilio")
    d = d if isinstance(d, dict) else {}
    dom = {
        "calle": _up(d.get("calle")),
        "numero": _up(_digits(d.get("numero")) or d.get("numero"), 12),
        "piso": _up(d.get("piso"), 20),
        "localidad": _up(d.get("localidad"), 80),
        "provincia": _up(d.get("provincia"), 80),
        "cp": _up(_digits(d.get("cp")), 12),
        "texto": _up(leido.get("texto"), 200),
    }
    if not any(dom.get(k) for k in ("calle", "localidad", "texto")):
        return None
    return dom


# ---- llamada al modelo ------------------------------------------------------

def _leer(data_uri, mime, prompt):
    """Una pasada al modelo con la imagen. Devuelve (dict_leido | None,
    costo_usd, modelo, error_de_servicio). El costo es el usage.cost de
    OpenRouter (0.0 si no viene). Reporta el resultado a ai_health (baja el
    estado si OpenRouter falló por servicio, lo sube si respondió)."""
    if not ai_referral._any_api_key():
        return None, 0.0, None, False
    content = ai_referral._build_content(prompt, data_uri, mime, "dni")
    model = ai_referral._model()
    try:
        data = ai_referral._call_openrouter(content, model, None, timeout=TIMEOUT, temperature=0.1)
    except Exception as e:  # noqa: BLE001 — red/modelo caído: el form sigue a mano
        svc = ai_referral._report_ai(e)
        fb = ai_referral._fallback_model()
        if not (fb and fb != model):
            return None, 0.0, None, svc
        model = fb
        try:
            data = ai_referral._call_openrouter(content, fb, None, timeout=TIMEOUT, temperature=0.1)
        except Exception as e2:  # noqa: BLE001
            svc = svc or ai_referral._report_ai(e2)
            return None, 0.0, None, svc
    ai_referral._report_ai(None)
    cost = 0.0
    try:
        c = data.get("usage", {}).get("cost")
        if c is not None:
            cost = float(c)
    except (AttributeError, TypeError, ValueError):
        cost = 0.0
    try:
        txt = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None, cost, model, False
    leido = ai_referral.extract_json(txt) if hasattr(ai_referral, "extract_json") else _loose_json(txt)
    return leido, cost, model, False


def _loose_json(txt):
    try:
        return json.loads(txt)
    except (ValueError, TypeError):
        m = re.search(r"\{.*\}", str(txt or ""), re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
        return None


def leer_frente(data_uri, mime):
    if ai_referral._env("TURNOS_FAKE_AI") == "1":
        return _fake_frente()
    leido, cost, model, svc = _leer(data_uri, mime, _PROMPT_FRENTE)
    patient = _patient_from(leido)
    out = {"ok": True, "patient": patient} if patient else {"ok": False}
    if patient:
        bbox = _bbox_from(leido)
        if bbox:
            out["bbox"] = bbox
    out["_costo"], out["_modelo"], out["_svc"] = cost, model, svc  # internos: handle() los saca
    return out


def _leer_parte(data_uri, mime, fake, prompt, campo, extraer):
    """One part of the card read on its own: `fake()` under TURNOS_FAKE_AI, else the model reads `prompt` and
    `extraer` takes `campo` out of the answer; `{"ok": False}` when it finds nothing. The cost, model and
    service ride along as internals."""
    if ai_referral._env("TURNOS_FAKE_AI") == "1":
        return fake()
    leido, cost, model, svc = _leer(data_uri, mime, prompt)
    valor = extraer(leido)
    out = {"ok": True, campo: valor} if valor else {"ok": False}
    out["_costo"], out["_modelo"], out["_svc"] = cost, model, svc
    return out


def leer_foto(data_uri, mime):
    """Sólo el recuadro del retrato (para el recorte de la foto de perfil).
    Se usa cuando el barcode ya leyó los datos y no hace falta el OCR completo."""
    return _leer_parte(data_uri, mime, _fake_foto, _PROMPT_FOTO, "bbox", _bbox_from)


def leer_dorso(data_uri, mime):
    return _leer_parte(data_uri, mime, _fake_dorso, _PROMPT_DORSO, "domicilio", _domicilio_from)


# ---- rate limit propio (bucket separado de abuse_guard.py) -----------------------

_HITS = {}
_HOUR = 3600


def _per_hour():
    try:
        v = ai_referral._env("TURNOS_OCR_PER_HOUR")
        return int(v) if v else 40
    except ValueError:
        return 40


def _permitido(ip):
    return rate_window.allow(_HITS, ip, _per_hour(), _HOUR)


# ---- ruta -------------------------------------------------------------------

def _parse_data_url(url):
    """('image/jpeg', 'data:image/jpeg;base64,...') → (data_uri, mime) o (None, None)."""
    m = re.match(r"^data:([\w/+.\-]+);base64,(.+)$", str(url or ""), re.S)
    if not m:
        return None, None
    mime, b64 = m.group(1), m.group(2)
    if not mime.startswith("image/"):
        return None, None
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:  # noqa: BLE001
        return None, None
    if not raw or len(raw) > MAX_BYTES:
        return None, None
    return url, mime


def _process_core(headers, client_host, body):
    """Process one OCR request from explicit request values and parsed JSON."""
    lado = str(body.get("lado") or "frente").strip().lower()
    if lado not in ("frente", "dorso", "foto"):
        lado = "frente"

    data_uri, mime = _parse_data_url(body.get("imageDataUrl"))
    if not data_uri:
        return Result.json({"error": "imagen inválida"}, status=400)

    # IA caída (tope diario agotado / OpenRouter caído): no gastamos un token
    # que va a fallar. Respondemos ia_no_disponible y el form pide todo a mano
    # (el cliente además esconde la tarjeta de foto vía /api/ai-status).
    # Donde los pacientes entran por el portal (TURNOS_PATIENT_PORTAL_LOGIN=1)
    # no hay alta con foto del DNI: ninguna foto va a la IA, como dice el
    # registro de IA («sin uso»).
    from app.ai import ai_health
    from app.cuentas import portal_identity
    if portal_identity.patient_login_enabled() or not ai_health.available():
        return Result.json({"ok": False, "motivo": "ia_no_disponible"})

    # Turnstile (mismo gate del sitio) + rate limit propio + fair-use. Sin
    # credenciales de IA el endpoint responde ok:false y el form pide todo a mano.
    from app.ai import abuse_guard
    from app.ai import ai_costs
    ip = abuse_guard.client_ip(headers, client_host)
    tok = body.get("turnstile_token")
    from app.auth import turnstile
    if turnstile.activo_from(headers, client_host) and not abuse_guard.turnstile_ok(
        headers, client_host, tok
    ):
        return Result.json({"ok": False, "error": "captcha"}, status=403)
    # Fair-use: una IP que ya viene subiendo pura basura (fotos que no son un
    # DNI) no gasta otro token — se corta ANTES de llamar al modelo.
    if ai_costs.blocked(ip):
        return Result.json(
            {"error": "abuso",
             "mensaje": "Demasiadas fotos que no pudimos leer. Cargá los datos a mano."},
            status=429)
    if not _permitido(ip):
        return Result.json({"error": "demasiadas consultas, esperá un rato"}, status=429)
    return Result.json(leer(data_uri, mime, lado, ip))


def state_core(token):
    """GET /api/ocr-dni/<token>: the reading of an uploaded photo (the job `dni.read`)."""
    status, out = estado_lectura(token)
    headers = {"Retry-After": "2"} if out.get("estado") == "leyendo" else None
    return Result.json(out, status=status, extra_headers=headers)


# ---- la lectura: en el pedido o como trabajo de la cola heavy ----------------

DNI_DIR = paths.project_path("data", "dni")
_AREA = file_store.Area("dni/", lambda: DNI_DIR)
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")
_LEFTOVER_S = 3600


def _leer_y_registrar(data_uri, mime, lado, quien, mesa=False):
    """One reading of the photo, its cost recorded under `quien` (the IP, or the desk account); what the
    route answers. `mesa`: the desk's form, which never crops a portrait (no `bbox`)."""
    from app.ai import ai_costs
    out = (leer_frente(data_uri, mime) if lado == "frente"
           else leer_dorso(data_uri, mime) if lado == "dorso"
           else leer_foto(data_uri, mime))
    costo = out.pop("_costo", 0.0)
    modelo = out.pop("_modelo", None)
    svc = out.pop("_svc", False)
    # Sólo registramos costo si de verdad hubo una llamada al modelo (no cuando
    # falló por servicio antes de consumir tokens).
    if not svc:
        ai_costs.record("ocr_" + lado, cost_usd=costo, ip=quien,
                        model=modelo, recognized=bool(out.get("ok")))
    # Si el fallo fue de SERVICIO (no una foto ilegible), decílo claro: el
    # cliente muestra "no disponible ahora", no "probá con más luz".
    if not out.get("ok") and svc:
        out["motivo"] = "ia_no_disponible"
    if mesa:
        out.pop("bbox", None)
    return out


def leer(data_uri, mime, lado, quien, *, mesa=False):
    """The reading of a DNI photo once the route's gates passed. Without the heavy worker it runs here and
    returns what was read; with it, the photo goes to the store for the job `dni.read` and the answer is
    «leyendo» with the token to poll. A full queue or a store that does not answer is the reader being
    unavailable (the form goes on by hand), never the web reading."""
    if not jobs.queued_mode():
        return _leer_y_registrar(data_uri, mime, lado, quien, mesa)
    _barrer()
    token = secrets.token_urlsafe(16)
    nota = {"lado": lado, "mime": mime, "quien": quien, "mesa": bool(mesa)}
    try:
        _AREA.put(token + ".json", json.dumps(nota).encode("utf-8"), "application/json")
        _AREA.put(token + ".img", base64.b64decode(data_uri.split(",", 1)[1]), mime)
    except OSError:  # file_store.Unavailable is one
        _quitar(token)
        return {"ok": False, "motivo": "ia_no_disponible"}
    if jobs.submit("dni.read", token)["state"] == "failed":  # the heavy queue is full
        _quitar(token)
        return {"ok": False, "motivo": "ia_no_disponible"}
    return {"ok": True, "estado": "leyendo", "lectura": token}


@jobs.body("dni.read")
def _leer_trabajo(token):
    """The job: the photo out of the store, read and recorded as in the request, then removed."""
    try:
        nota = json.loads(_AREA.get(token + ".json"))
        crudo = _AREA.get(token + ".img")
    except file_store.Missing:
        _quitar(token)
        raise jobs.Failed("archivo_ausente") from None
    except file_store.Unavailable:
        raise jobs.Transient("store") from None
    try:
        mime = str(nota.get("mime") or "image/jpeg")
        data_uri = f"data:{mime};base64," + base64.b64encode(crudo).decode("ascii")
        return _leer_y_registrar(data_uri, mime, nota.get("lado") or "frente", nota.get("quien"),
                                 bool(nota.get("mesa")))
    finally:
        _quitar(token)


def estado_lectura(token):
    """(status, body) of a reading by its token: «leyendo», or what was read with «listo». A reading that
    failed is the form going on by hand — `ia_no_disponible` when the queue was full or it ran out of
    time. 404 for an unknown token, another kind of job or an expired reading."""
    if not _TOKEN.fullmatch(str(token or "")):
        return 404, {"error": "no_encontrado"}
    st = jobs.status_of("dni.read", token)
    if st is None:
        return 404, {"error": "no_encontrado"}
    if st["state"] in ("queued", "running"):
        return 200, {"ok": True, "estado": "leyendo", "lectura": token}
    if st["state"] == "done":
        return 200, dict(st["result"] or {"ok": False}, estado="listo")
    out = {"ok": False, "estado": "listo"}
    if st["error"] in ("cola_llena", "timeout"):
        out["motivo"] = "ia_no_disponible"
    return 200, out


def _quitar(token):
    for name in (token + ".img", token + ".json"):
        try:
            _AREA.delete(name)
        except OSError:  # the store down: the sweep takes it later
            pass


def purge_leftovers(max_age_s=_LEFTOVER_S):
    """Photos (and notes) of readings left in the store past `max_age_s` — a job that never ran to its
    end. Returns how many files went."""
    cutoff, n = time.time() - max_age_s, 0
    for name, when in _AREA.entries():
        if when is not None and when < cutoff:
            try:
                _AREA.delete(name)
                n += 1
            except OSError:
                continue
    return n


def _barrer():
    """At each queued reading: what is left of old ones goes (the photos, the expired rows). Never fails
    the upload."""
    try:
        purge_leftovers()
        jobs.purge_expired(kind="dni.read")
    except Exception:  # noqa: BLE001 — a sweep that fails now runs at the next upload
        pass
