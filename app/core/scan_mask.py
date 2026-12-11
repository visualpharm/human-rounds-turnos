"""scan_mask.py — oculta, EN LA MAQUINA, lo que identifica al paciente en una
foto/PDF escaneado antes de que la imagen salga hacia un proveedor de IA.

Por que existe
--------------
`pii.py` limpia texto, pero la orden de derivacion (foto o PDF), el informe de
laboratorio subido y la foto del chat viajaban a OpenRouter sin tocar. Aca se
tapan con rectangulos negros las palabras que identifican a la persona, con un
OCR local (Tesseract, castellano + ingles) y sin ningun servicio externo: hasta
que la imagen esta tapada no sale nada de la maquina.

Que se tapa
-----------
1. Lo que ya sabemos del paciente (`known`: nombre, apellido, DNI, telefono,
   email, domicilio, nacimiento): coincidencia aproximada con las palabras que
   lee el OCR (sin acentos ni mayusculas, DNI con o sin puntos y espacios).
2. Patrones genericos: DNI (7-8 digitos), CUIL/CUIT (11), telefonos (9+), email.
3. El valor que sigue a una etiqueta con dos puntos: "Paciente:", "Nombre y
   apellido:", "Documento:", "Afiliado:", "Domicilio:", "Telefono:", "Fecha de
   nacimiento:"... hasta el final de la linea (cubre nombres que no conocemos).

Que NO se tapa, a proposito: el medico (nombre, firma, sello, matricula), el
centro, la practica o servicio pedido, el diagnostico, la fecha de la orden, la
obra social. El modelo lee eso para decir si la orden sirve.

Lo que el modelo ya no puede leer (nombre y DNI del paciente) se lee ACA, antes
de tapar, y vuelve en `local` para que la comparacion con la cuenta no se pierda.

Limite honesto: es OCR. Texto impreso o tipeado se tapa de forma confiable;
la letra manuscrita no la lee Tesseract y puede pasar. Con `TURNOS_SCAN_MASK_STRICT=1`
una pagina de la que casi no se pudo leer texto no se manda (queda para revision
manual). Sin Tesseract o ante cualquier falla de tapado manda la casilla de
Ajustes `TURNOS_SCAN_MASK_SEND_ANYWAY` (encendida por defecto, decision del
responsable 2026-11-28: una falla del OCR no puede frenar la atencion): encendida,
`mask_or_pass` devuelve la imagen tal cual y deja una linea WARNING en el
registro (sin datos del paciente); apagada, `MaskUnavailable` y quien llama NO
manda la imagen (orden a revision manual). `TURNOS_SCAN_MASK=0` apaga todo
(instalaciones que lo decidan); por defecto esta encendido.
"""

import difflib
import io
import logging
import os
import re
import threading
import shutil
import subprocess

from app.core import config
from app.core import text_fold

_log = logging.getLogger("turnos.scan_mask")

_MAX_SIDE = 2200
_MIN_SIDE = 1500
_OCR_TIMEOUT = 45
# At most one tesseract per CPU, process-wide (patient upload inline, staff view in the threadpool), each one
# single-threaded (OMP_THREAD_LIMIT=1): tesseract otherwise spawns a thread per core per run.
_OCR_SLOTS = threading.BoundedSemaphore(os.cpu_count() or 1)


class MaskUnavailable(OSError):
    """No se pudo tapar la imagen: quien llama NO la manda afuera sin tapar."""


def enabled():
    return str(config.get("TURNOS_SCAN_MASK", "1") or "1").strip().lower() not in ("0", "false", "off", "no")


def send_anyway():
    """Casilla de Ajustes «Si no se puede tapar los datos, enviar la imagen
    igual» (TURNOS_SCAN_MASK_SEND_ANYWAY, encendida por defecto): una falla del
    OCR no frena la orden del paciente. Apagada, la imagen sin tapar no sale
    y la solicitud queda para revision manual en el mostrador."""
    return str(config.get("TURNOS_SCAN_MASK_SEND_ANYWAY", "1") or "1").strip().lower() not in ("0", "false", "off", "no")


def fallback(reason, local=None):
    """Se llama cuando NO se pudo tapar. Con la casilla encendida deja una linea
    en el registro (sin datos del paciente: solo el motivo) y vuelve, y quien
    llama manda la imagen tal cual; apagada, levanta MaskUnavailable."""
    if send_anyway():
        _log.warning("scan_mask: no se pudo tapar (%s); la imagen se envia igual por configuracion del centro", reason)
        if isinstance(local, dict):
            local["sin_tapar"] = reason
        return
    _log.warning("scan_mask: no se pudo tapar (%s); la imagen NO se envia, queda para revision manual", reason)
    raise MaskUnavailable(reason)


def _strict():
    return str(config.get("TURNOS_SCAN_MASK_STRICT", "0") or "0").strip().lower() in ("1", "true", "on", "yes")


_LANGS = None


def _langs():
    """'spa+eng' si Tesseract tiene castellano, 'eng' si no; None sin Tesseract."""
    global _LANGS
    if _LANGS is not None:
        return _LANGS or None
    exe = shutil.which("tesseract")
    if not exe:
        _LANGS = ""
        return None
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=20).stdout
        have = set(out.split())
    except Exception:  # noqa: BLE001
        have = set()
    if "spa" in have and "eng" in have:
        _LANGS = "spa+eng"
    elif "eng" in have:
        _LANGS = "eng"
    else:
        _LANGS = ""
    return _LANGS or None


def available():
    return _langs() is not None


# ----------------------------------------------------------------- helpers

def _fold(s):
    return text_fold.strip_accents(str(s or "")).lower()


def _alnum(s):
    return re.sub(r"[^a-z0-9]", "", _fold(s))


def _digits(s):
    return "".join(c for c in str(s or "") if c.isdigit())


_STOP_NAME = {"del", "los", "las", "von", "van", "san", "santa"}
_STOP_ADDR = {"calle", "avenida", "barrio", "piso", "depto", "dpto", "casa", "entre", "esquina"}

_LABELS_NAME = {"paciente", "nombre", "nombres", "apellido", "apellidos", "nombre y apellido",
                "apellido y nombre", "apellidos y nombres", "nombres y apellidos", "nombre completo",
                "nombre del paciente", "apellido y nombre del paciente", "nome do paciente", "nome da mae",
                "nome", "nome completo", "nombre de la madre"}
_LABELS_DNI = {"documento", "dni", "d n i", "nro de documento", "n de documento", "documento de identidad",
               "cuil", "cuit", "doc", "cpf", "rg", "cartao sus", "cartao do sus", "rut"}
_LABELS_OTHER = {"afiliado", "nro de afiliado", "n de afiliado", "numero de afiliado", "n afiliado", "nro afiliado",
                 "domicilio", "direccion", "telefono", "tel", "celular", "email", "e mail", "correo", "mail",
                 "fecha de nacimiento", "nacimiento", "f nac", "fecha nac", "edad", "sexo",
                 "endereco", "telefone", "data de nascimento", "data nasc",
                 "patient", "patient name", "name", "dob", "date of birth", "address", "phone", "mrn", "ssn"}
_LABELS = _LABELS_NAME | _LABELS_DNI | _LABELS_OTHER
# Un numero que sigue a esto es del medico, no del paciente.
_LICENSE_WORDS = {"mp", "mn", "matricula", "mat", "m p", "m n"}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_NUM_IN_TOKEN = re.compile(r"\d[\d.\-]{5,}\d")
_NUMISH = re.compile(r"^[\d.\-+()]+$")
_DATE_RE = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")


def _is_name_like(tok):
    return bool(re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñÜü]", tok)) and not any(c.isdigit() for c in tok)


class _Known:
    """Lo que sabemos de la persona, ya normalizado para comparar."""

    def __init__(self, people):
        self.names = set()
        self.dnis = set()
        self.phones = set()
        self.emails = set()
        self.addr = set()
        self.dates = set()
        for p in people or []:
            if isinstance(p, dict):
                self._add(p)

    def _add(self, p):
        for k in ("nombre", "apellido"):
            for part in re.split(r"\s+", str(p.get(k) or "").strip()):
                f = _alnum(part)
                if len(f) >= 3 and f not in _STOP_NAME:
                    self.names.add((f, part[:1].isupper()))
        for k in ("dni", "documento"):
            d = _digits(p.get(k))
            if len(d) >= 6:
                self.dnis.add(d)
        for k in ("contacto", "telefono", "celular"):
            d = _digits(p.get(k))
            if len(d) >= 7:
                self.phones.add(d)
        em = str(p.get("email") or "").strip().lower()
        if "@" in em:
            self.emails.add(em)
        dom = p.get("domicilio")
        texto = dom.get("texto") if isinstance(dom, dict) else dom
        if isinstance(dom, dict):
            texto = " ".join(str(x) for x in (texto, dom.get("calle")) if x)
        for part in re.split(r"[\s,]+", str(texto or "")):
            f = _alnum(part)
            if len(f) >= 4 and not f.isdigit() and f not in _STOP_ADDR:
                self.addr.add(f)
        nac = str(p.get("nacimiento") or p.get("birth_date") or "").strip()
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", nac)
        if m:
            y, mo, d = m.groups()
            for sep in ("/", "-", "."):
                self.dates.add(f"{d}{sep}{mo}{sep}{y}")
                self.dates.add(f"{int(d)}{sep}{int(mo)}{sep}{y}")
        elif re.match(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}$", nac):
            self.dates.add(nac)

    def name_hit(self, word):
        """El token conocido al que se parece `word` (OCR con errores), o None."""
        f = _alnum(word)
        if len(f) < 3:
            return None
        cap = word[:1].isupper()
        for token, token_cap in self.names:
            if f == token:
                if len(token) < 4 and not cap:
                    continue
                return token
            if len(token) >= 4 and len(f) >= 4 and difflib.SequenceMatcher(None, f, token).ratio() >= 0.8:
                return token
        return None

    def addr_hit(self, word):
        f = _alnum(word)
        if len(f) < 4 or f.isdigit():
            return False
        return any(f == a or difflib.SequenceMatcher(None, f, a).ratio() >= 0.85 for a in self.addr)


# --------------------------------------------------------------------- OCR

def _ocr(png, psm):
    """`png`: bytes de la imagen; entran por stdin (sin archivo temporal: no
    queda una copia del escaneo en disco ni depende del directorio temporal)."""
    exe = shutil.which("tesseract")
    langs = _langs()
    if not exe or not langs:
        raise MaskUnavailable("Tesseract no esta instalado")
    try:
        with _OCR_SLOTS:
            res = subprocess.run([exe, "stdin", "stdout", "-l", langs, "--psm", str(psm), "-c", "tessedit_create_tsv=1"],
                                 input=png, capture_output=True, timeout=_OCR_TIMEOUT,
                                 env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    except Exception as exc:  # noqa: BLE001
        raise MaskUnavailable(f"fallo el OCR ({type(exc).__name__})") from None
    if res.returncode != 0:
        raise MaskUnavailable("fallo el OCR (codigo %s: %s)" % (
            res.returncode, (res.stderr or b"").decode("utf-8", "replace").strip()[:160]))
    lineas = {}
    # bytes + utf-8 explicito: el locale del proceso (C/ASCII en un contenedor) no decide
    for row in res.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5":
            continue
        text = c[11].strip()
        try:
            conf = float(c[10])
            box = tuple(int(c[i]) for i in (6, 7, 8, 9))
        except ValueError:
            continue
        if not text or conf < 0:
            continue
        lineas.setdefault((c[2], c[3], c[4]), []).append(
            {"t": text, "l": box[0], "top": box[1], "w": box[2], "h": box[3], "conf": conf})
    return [w for words in lineas.values() for w in words]


def _rows(dense, sparse):
    """Palabras de las dos pasadas del OCR (la segunda solo aporta lo que la primera
    no vio) agrupadas en filas por posicion vertical: el valor de un campo de una
    tabla queda en otro bloque que su etiqueta, pero en la misma fila."""
    words = list(dense)
    for w in sparse:
        cx, cy = w["l"] + w["w"] / 2, w["top"] + w["h"] / 2
        if not any(d["l"] <= cx <= d["l"] + d["w"] and d["top"] <= cy <= d["top"] + d["h"] for d in dense):
            words.append(w)
    words.sort(key=lambda w: w["top"] + w["h"] / 2)
    rows = []
    for w in words:
        cy = w["top"] + w["h"] / 2
        for row in rows[-3:]:
            ref = row[0]
            if abs(cy - (ref["top"] + ref["h"] / 2)) <= 0.5 * max(w["h"], ref["h"]):
                row.append(w)
                break
        else:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w["l"])
    return rows


# --------------------------------------------------------------- detection

def _detect(lines, known, local):
    """Indices (fila, palabra) a tapar. Llena `local` con lo leido."""
    hits = set()
    for li, line in enumerate(lines):
        n = len(line)
        # 1) valor despues de una etiqueta con dos puntos
        if True:
            for wi, w in enumerate(line):
                t = w["t"]
                inner = ":" in t.strip(":") and not t.endswith(":")
                if not (t.endswith(":") or inner or (wi + 1 < n and line[wi + 1]["t"].startswith(":"))):
                    continue
                if inner:
                    head, _, tail = t.partition(":")
                    label_words = [x["t"] for x in line[max(0, wi - 2):wi]] + [head]
                    start = wi if tail else wi + 1
                else:
                    cur = t.rstrip(":")
                    label_words = [x["t"] for x in line[max(0, wi - 2):wi]] + [cur]
                    start = wi + 1 + (1 if (not t.endswith(":") and wi + 1 < n) else 0)
                label = None
                for k in range(len(label_words)):
                    cand = " ".join(re.sub(r"[^a-z0-9 ]", " ", _fold(x)).strip() for x in label_words[k:])
                    cand = " ".join(cand.split())
                    if cand in _LABELS:
                        label = cand
                        break
                if not label or start >= n:
                    continue
                if label in ("edad", "sexo"):
                    continue
                value = line[start:]
                if label in _LABELS_NAME and _alnum(value[0]["t"]) in {"dr", "dra", "doctor", "doctora", "lic", "md"}:
                    continue    # es el nombre del profesional, que el modelo necesita
                for vi in range(start, n):
                    hits.add((li, vi))
                if label in _LABELS_NAME:
                    corrected = []
                    for x in value:
                        tok = re.sub(r"^.*:", "", x["t"]) if x is value[0] else x["t"]
                        if tok.endswith(":"):
                            break
                        if not _is_name_like(tok):
                            continue
                        # tal como se lee en la orden: corregirlo hacia el nombre de la
                        # cuenta taparia justo la diferencia que la comparacion busca
                        corrected.append(tok)
                    if corrected and not local["paciente"]:
                        local["paciente"] = " ".join(corrected)
                elif label in _LABELS_DNI:
                    d = _digits(" ".join(x["t"] for x in value))
                    if 7 <= len(d) <= 11 and not local["dni"]:
                        local["dni"] = d if len(d) != 11 else d[2:10]
        # 2) palabras conocidas
        for wi, w in enumerate(line):
            t = w["t"]
            if _alnum(t) == "dob":
                hits.update((li, k) for k in range(wi, n))
            if _is_name_like(t.strip(".,;:()")) and known.name_hit(t.strip(".,;:()")):
                hits.add((li, wi))
            elif known.addr_hit(t.strip(".,;:()")):
                hits.add((li, wi))
            if _EMAIL_RE.search(t) or "@" in t:
                hits.add((li, wi))
            if t in known.dates or _alnum(t) in known.dates:
                hits.add((li, wi))
        # 3) numeros: dentro de un token, o varios tokens seguidos ("12 345 678")
        windows = [(wi, wj) for wi in range(n) for wj in range(min(n, wi + 4), wi, -1)]
        used = set()
        for wi, wj in windows:
            if any(k in used for k in range(wi, wj)):
                continue
            toks = [line[k]["t"] for k in range(wi, wj)]
            joined = " ".join(toks)
            if "/" in joined and _DATE_RE.match(joined.strip()):
                continue
            if wj - wi == 1:
                m = _NUM_IN_TOKEN.search(toks[0])
                if not m:
                    continue
                digits = _digits(m.group(0))
                if _DATE_RE.match(m.group(0)):
                    continue
            else:
                if not all(_NUMISH.match(x) for x in toks):
                    continue
                digits = _digits(joined)
            prev = _alnum(" ".join(x["t"] for x in line[max(0, wi - 1):wi]))
            if prev in {"mp", "mn", "matricula", "mat"}:
                continue
            known_hit = digits in known.dnis or any(digits.endswith(p) or p.endswith(digits) for p in known.phones
                                                    if len(digits) >= 7)
            if len(digits) == 7 and not known_hit and re.fullmatch(r"\d\.\d{3}\.\d{3}", joined.strip()):
                continue    # 4.500.000 de un informe de laboratorio, no un DNI
            if known_hit or len(digits) in (7, 8, 11) or len(digits) >= 9:
                for k in range(wi, wj):
                    hits.add((li, k))
                    used.add(k)
                # el DNI que viaja a la comparacion sale de la etiqueta o de la cuenta,
                # no de cualquier numero (matricula, CUIT del medico, nro de orden)
                if known_hit and not local["dni"] and digits in known.dnis:
                    local["dni"] = digits
    return hits


def _boxes(lines, hits, scale):
    """Un rectangulo por tramo seguido de palabras tapadas (coordenadas de la imagen de trabajo)."""
    boxes = []
    by_line = {}
    for li, wi in hits:
        by_line.setdefault(li, []).append(wi)
    for li, idx in by_line.items():
        idx.sort()
        run = [idx[0]]
        for wi in idx[1:] + [None]:
            if wi is not None and wi == run[-1] + 1:
                run.append(wi)
                continue
            ws = [lines[li][k] for k in run]
            h = max(w["h"] for w in ws)
            padx, pady = max(4, int(h * 0.3)), max(2, int(h * 0.2))
            boxes.append((min(w["l"] for w in ws) - padx, min(w["top"] for w in ws) - pady,
                          max(w["l"] + w["w"] for w in ws) + padx, max(w["top"] + w["h"] for w in ws) + pady))
            run = [wi] if wi is not None else []
    return boxes


# -------------------------------------------------------------------- API

def mask_bytes(raw, people=None, local=None, extra=None):
    """(bytes JPEG tapados, mime). `people`: lista de dicts (nombre, apellido, dni,
    contacto, email, domicilio, nacimiento) de la persona. `local` (dict opcional) se
    llena con lo leido antes de tapar: {"dni", "paciente", "tapados"}. Levanta
    MaskUnavailable si no se pudo: quien llama no manda la imagen."""
    if local is None:
        local = {}
    local.setdefault("dni", "")
    local.setdefault("paciente", "")
    local.setdefault("tapados", 0)
    if not available():
        raise MaskUnavailable("Tesseract no esta instalado")
    try:
        from PIL import Image, ImageDraw, ImageOps
        with Image.open(io.BytesIO(raw)) as opened:
            img = ImageOps.exif_transpose(opened)
            img.load()
    except Exception as exc:  # noqa: BLE001
        raise MaskUnavailable(f"no se pudo abrir la imagen ({type(exc).__name__})") from None
    img = img.convert("RGB")
    side = max(img.size)
    if side < _MIN_SIDE or side > _MAX_SIDE:
        f = (_MIN_SIDE + 500) / side
        img = img.resize((max(1, round(img.width * f)), max(1, round(img.height * f))), Image.Resampling.LANCZOS)
    known = _Known(people)
    buf = io.BytesIO()
    ImageOps.autocontrast(img.convert("L")).save(buf, format="PNG")
    png = buf.getvalue()
    dense = _ocr(png, 3)
    sparse = _ocr(png, 11)
    legibles = sum(1 for w in dense if w["conf"] >= 50 and len(w["t"]) >= 3)
    rows = _rows(dense, sparse)
    local["palabras"] = legibles
    if _strict() and legibles < 8:
        raise MaskUnavailable("casi no se pudo leer texto en la imagen")
    boxes = _boxes(rows, _detect(rows, known, local), 1)
    draw = ImageDraw.Draw(img)
    for b in boxes:
        draw.rectangle(b, fill=(0, 0, 0))
    # `extra`: boxes as fractions of the image (x0, y0, x1, y1) that the OCR
    # cannot find — the demo's handwritten sample orders, whose patient is made up.
    for fx0, fy0, fx1, fy1 in extra or ():
        draw.rectangle((round(fx0 * img.width), round(fy0 * img.height),
                        round(fx1 * img.width), round(fy1 * img.height)), fill=(0, 0, 0))
    local["tapados"] = len(boxes) + len(extra or ())
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90, optimize=True)
    return out.getvalue(), "image/jpeg"


def mask_or_pass(raw, mime, people=None, local=None, path=None):
    """(bytes, mime) listos para el proveedor de IA: tapados, o tal cual si no
    se pudo y la casilla `send_anyway` esta encendida (queda `local["sin_tapar"]`).
    Con la casilla apagada y sin poder tapar levanta MaskUnavailable."""
    if local is None:
        local = {}
    try:
        if "pdf" in str(mime or "").lower():
            raise MaskUnavailable("PDF sin convertir a imagen")
        return mask_bytes(raw, people, local, sample_boxes(path))
    except MaskUnavailable as exc:
        fallback(str(exc), local)
        return raw, mime or "image/jpeg"


# ------------------------------------------- the staff "What the AI sees" view



def view_offered(mime=None):
    """True when staff can be shown the masked copy: masking is on, Tesseract
    is installed and the file is an image (a PDF has no masked copy)."""
    if "pdf" in str(mime or "").lower():
        return False
    if not (enabled() and available()):
        return False
    return _ai_in_use()


def _ai_in_use():
    """The masked copy is what the AI is given: an installation where the AI reads no order (reading off, or no
    key and no simulated AI) has nothing to show and must not spend two OCR passes on a first open."""
    from app.ai import ai_client, ai_referral
    if not ai_referral.reading_enabled():
        return False
    return str(config.get("TURNOS_FAKE_AI", "") or "").strip() == "1" or bool(ai_client.available())


def sample_boxes(path):
    """Hand-placed boxes (fractions) of a demo sample order, from `masks.json`
    beside it in the pack; [] for any other file."""
    import json
    import os
    if not path:
        return []
    try:
        with open(os.path.join(os.path.dirname(path), "masks.json"), encoding="utf-8") as f:
            boxes = json.load(f).get(os.path.basename(path)) or []
        return [[float(v) for v in b] for b in boxes if len(b) == 4]
    except (OSError, ValueError, TypeError, AttributeError):
        return []
