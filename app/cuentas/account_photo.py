"""account_photo.py — patient profile photo (Pinamar Turnos).

Where the photo comes from, by priority: (1) uploaded by hand from My
account, or cropped from the DNI PORTRAIT at registration — the crop is done
by account-form.js in the browser with the bbox /api/ocr-dni returns (the
image is never processed here); (2) if nothing was uploaded, the account
email's GRAVATAR (responsable del producto 2026-07-18: "en cuanto tipean el email, traé la
imagen de Gravatar; si la traés, la usás"). Gravatar comes from the email's
MD5 hash and is only queried if the email has no photo of its own — so the
avatar "just appears" on the rail AND on the menu's "My account" button
without the person uploading anything. Always the session's OWNER: the file
is named by their account and there's no way to touch someone else's photo.

Native routes owned by this module through ``account_photo_router.py``:
  GET    /api/account/photo          serves the photo (upload > gravatar; empty 204 if none)
  GET    /api/account/photo?probe=1  JSON {source: upload|gravatar|none} (for the rail)
  POST   /api/account/photo          uploads (or replaces) the photo  {data_b64}
  DELETE /api/account/photo          removes the UPLOAD (if there's a gravatar, falls back to it)

Storage (2026-11-30): `core/file_store`, key `cuenta-fotos/<account id>/<upload>.jpg` —
the account's `users.id`, never the DNI, and one key per upload (time-ordered), never
reused: a removed or replaced photo is journaled in `purged_files`, so a restore never
brings it back, and a journaled key must never name a later photo. The newest key is the
photo. A DNI change leaves it where it is. With the local store it is
`data/cuenta-fotos/<id>/<upload>.jpg` on the data volume (`PHOTOS_DIR`, which a test
points elsewhere). A file from before,
`data/cuenta-fotos/<dni>.<ext>`, is still served and removed until
`manage.py files migrate` moves it (`legacy_paths`).

The photo is personal data: served ONLY to the session's owner (there's
never a public URL by DNI — it would be enumerable) and with
Cache-Control: private (cached in the owner's own browser, never in a
shared/proxy cache).

Upload body = JSON `{data_b64}` — same base64 contract as
booking_requests.py/doctor_photos.py (no multipart: cgi died in py3.13). The mime
isn't declared, and magic bytes alone were never enough: the upload goes through
`core/photo_guard.normalize()`, which decodes the actual bytes (EXIF orientation
applied, pixels bounded, long edge capped at 600) and stores a real upright JPEG
— a broken file, an SVG or an oversized dump never lands.

Import-safe: accounts/db are imported lazily; no DB → clean 401
(current_user already degrades to None). Never takes down server startup.
"""

import base64
import hashlib
import os
import re
import secrets
import time
import urllib.request

from app.cuentas import session_user
from app.cuentas.native_result import Result
from app.core import file_store
from app.core import ids as _ids
from app.core import paths

# Tier 2 batch G: this file now lives one level deeper (cuentas/), not at
# the repo root — PHOTOS_DIR has to keep pointing at the repo's real
# `data/` (the persistent volume at runtime), so go up TWO dirnames, not
# one.
ROOT = paths.PROJECT_ROOT
PHOTOS_DIR = os.path.join(ROOT, "data", "cuenta-fotos")

MAX_BYTES = 5 * 1024 * 1024  # 5 MB (the client already shrinks to <=600px)

# Gravatar: turned off with TURNOS_GRAVATAR_OFF=1. In-memory cache keyed by
# email hash (including the negative: "this email has no gravatar") so we
# don't hit the network on every avatar load. Short TTL: if someone just
# created their gravatar, it shows up within minutes.
_GRAVATAR_OFF = os.environ.get("TURNOS_GRAVATAR_OFF", "") in ("1", "true", "yes")
_GRAV_TTL = 600  # 10 min
_grav_cache = {}  # md5(email) -> (expires_ts, (data, ext, mime) | None)

_EXTS = ("jpg", "jpeg", "png", "webp")
_MIME_BY_EXT = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

_SAFE_DNI_RE = re.compile(r"^\d{7,9}$")
PREFIX = "cuenta-fotos/"


class Owner(tuple):
    """The session's owner, as the photo needs it: the account id names the file, the DNI finds a
    photo from before the store (`data/cuenta-fotos/<dni>.<ext>`)."""
    __slots__ = ()

    def __new__(cls, user_id, dni):
        return super().__new__(cls, (int(user_id), dni))

    @property
    def id(self):
        return self[0]

    @property
    def dni(self):
        return self[1]


# Session's user, or None. Deliberate indirection (same pattern as booking_requests._get_user): the lazy
# import lives in `session_user` and tests monkeypatch this name.
_user = session_user.current_or_none


def _attr(u, k):
    return (u.get(k) if isinstance(u, dict) else getattr(u, k, None)) if u else None


def _dni_of(u):
    dni = _ids.dni(_attr(u, "dni"))
    return dni if _SAFE_DNI_RE.match(dni) else None


PENDING = object()  # the gravatar's job has not answered yet


def _gravatar(email):
    """Bytes of the email's gravatar (data, ext, mime) or None if the email
    doesn't have one (or Gravatar is off/down). d=404: Gravatar responds 404
    instead of serving a generic avatar, so we can tell "has one" from
    "doesn't". Best-effort with an in-memory cache — never raises upward.
    Where the heavy-queue worker runs the fetch is the job `gravatar.fetch`
    (its row keeps the answer ten minutes, for every web process): until it
    answered, PENDING."""
    if _GRAVATAR_OFF:
        return None
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return None
    h = hashlib.md5(email.encode("utf-8")).hexdigest()  # noqa: S324 (Gravatar's own spec)
    now = time.time()
    hit = _grav_cache.get(h)
    if hit and hit[0] > now:
        return hit[1]
    from app.core import jobs
    if not jobs.queued_mode():
        result = _fetch_gravatar(h)
    else:
        try:
            result = _gravatar_job_answer(h)
        except Exception:  # noqa: BLE001 — the database down: no gravatar now, asked again on the next look
            return None
        if result is PENDING:
            return PENDING
    _grav_cache[h] = (now + _GRAV_TTL, result)
    return result


def _fetch_gravatar(h):
    """The network fetch of the gravatar of the email hash `h`: (data, ext, mime) or None."""
    try:
        url = "https://www.gravatar.com/avatar/%s?d=404&s=400&r=g" % h
        req = urllib.request.Request(url, headers={"User-Agent": "sana-turnos"})
        with urllib.request.urlopen(req, timeout=3) as r:  # noqa: S310 (fixed https host)
            if getattr(r, "status", 200) == 200:
                data = r.read(MAX_BYTES + 1)
                if data and len(data) <= MAX_BYTES:
                    sniff = _sniff(data)
                    if sniff:
                        return (data, sniff[0], sniff[1])
    except Exception:  # noqa: BLE001  (404 = HTTPError; any failure => no gravatar)
        pass
    return None


def _gravatar_subject(h):
    """The job's subject: a keyed hash of the email hash, never the email nor its plain MD5."""
    from app.core import access_log
    return access_log.keyed_hash("gravatar:" + h)[:32]


GRAVATARS_DIR = paths.project_path("data", "gravatar")
_GRAVATARS = file_store.Area("gravatar/", lambda: GRAVATARS_DIR)


def _gravatar_job_answer(h):
    """The answer of the job `gravatar.fetch` for the email hash `h` — asked when there is none (or its row
    expired): (data, ext, mime), None, or PENDING."""
    from app.core import jobs
    subject = _gravatar_subject(h)
    st = jobs.status_of("gravatar.fetch", subject)
    if st is None:
        st = jobs.submit("gravatar.fetch", subject, {"h": h})
    if st["state"] in ("queued", "running"):
        return PENDING
    found = (st["result"] or {}) if st["state"] == "done" else {}
    if not found.get("ext"):
        return None
    try:
        return _GRAVATARS.get(subject), found["ext"], found["mime"]
    except file_store.Missing:  # swept with its row: asked again once the row expires
        return None


def _gravatar_job(subject, h):
    """The job: the gravatar fetched and kept in the file store (`gravatar/<subject>`) as long as its row
    (ten minutes, `jobs.RETENTION_S`); the row names only its kind."""
    from app.core import jobs
    found = _fetch_gravatar(h)
    if not found:
        return {"ext": None}
    data, ext, mime = found
    try:
        _GRAVATARS.put(subject, data, mime)
    except file_store.Unavailable:
        raise jobs.Transient("store") from None
    return {"ext": ext, "mime": mime}


def purge_gravatars(max_age_s=600):
    """Gravatars kept past their row's ten minutes. Returns how many went."""
    cutoff, n = time.time() - max_age_s, 0
    for name, when in _GRAVATARS.entries():
        if when is not None and when < cutoff:
            try:
                _GRAVATARS.delete(name)
                n += 1
            except OSError:
                continue
    return n


def _sniff(data):
    """(ext, mime) by magic bytes — only for the GRAVATAR fetch (it never
    stores user uploads). Uploads themselves go through photo_guard, which
    decodes; this stays for the network edge, where a claim is all we need.
    The family is `photo_guard.sniff`'s; Gravatar never serves HEIC, so that
    one is not taken."""
    from app.core import photo_guard
    kind = photo_guard.sniff(data)
    return (kind, _MIME_BY_EXT[kind]) if kind in ("png", "jpg", "webp") else None


def new_key(user_id):
    """A fresh key for an upload of this account: time-ordered, so the newest is the photo."""
    import secrets
    return file_store.check_key(f"{PREFIX}{int(user_id)}/{time.time_ns():x}-{secrets.token_hex(4)}.jpg")


def _resolve(key):
    file_store.check_key(key)
    if not key.startswith(PREFIX):
        raise ValueError("Not an account photo key")
    st = file_store.store()
    if isinstance(st, file_store.LocalStore):
        return file_store.LocalStore(PHOTOS_DIR), key[len(PREFIX):]
    return st, key


def keys_of(user_id):
    """Every key the account has in the store, oldest first (one, but a crash between writing a new
    photo and removing the old one can leave two)."""
    prefix = f"{PREFIX}{int(user_id)}/"
    st = file_store.store()
    if isinstance(st, file_store.LocalStore):
        return sorted(PREFIX + k for k in file_store.LocalStore(PHOTOS_DIR).keys(prefix[len(PREFIX):]))
    return sorted(st.keys(prefix))


def _stored(user_id):
    """The photo's bytes in the store (the newest key), or None."""
    for key in reversed(keys_of(user_id)):
        st, name = _resolve(key)
        try:
            return st.get(name)
        except file_store.Missing:
            continue
    return None


def put(user_id, data):
    """Stores `data` (a JPEG) as the account's photo and removes the ones before it, journaled."""
    before = keys_of(user_id)
    st, name = _resolve(new_key(user_id))
    st.put(name, data, "image/jpeg")
    for key in before:
        try:
            _remove_key(key, "replaced by a new upload")
        except Exception:  # noqa: BLE001 — the new photo is stored and is the newest: the old one waits
            pass           # for the next replace, the owner's delete or an erasure (they take every key)


def _remove_key(key, reason):
    from app.core import db_backup
    db_backup.purged_file_record(key, reason)
    st, name = _resolve(key)
    st.delete(name)


def legacy_paths(dni):
    """The files from before the store this DNI has on the data volume (`<dni>.<ext>`): served and
    removed until the migration moves them."""
    if not _SAFE_DNI_RE.match(str(dni or "")):
        return []
    return [p for p in (os.path.join(PHOTOS_DIR, f"{dni}.{ext}") for ext in _EXTS)
            if os.path.isfile(p)]


def _photo(owner):
    """(bytes, ext) of the owner's uploaded photo — the store's, else a file from before — or None.
    OSError when it cannot be read (the store down, the disk)."""
    data = _stored(owner.id)
    if data is not None:
        return data, "jpg"
    for path in legacy_paths(owner.dni)[:1]:
        with open(path, "rb") as f:
            return f.read(), path.rsplit(".", 1)[1]
    return None


def user_ids(dni):
    """The account ids of this DNI (one, or none): what the export and the erasure name the photo by."""
    import sqlalchemy as sa
    from app.core import db, sqlcore
    from app.core import schema_model as sm
    with db._connect() as conn, conn.cursor() as cur:
        return [r["id"] for r in sqlcore.run(cur, sa.select(sm.users.c.id).where(
            sm.users.c.dni == _ids.dni(dni))).fetchall()]


def photo_bytes(dni):
    """(bytes, ext) of the person's uploaded photo, or None: what the data-subject export copies
    (core/subject_export.py)."""
    for uid in user_ids(dni):
        found = _photo(Owner(uid, dni))
        if found:
            return found
    for path in legacy_paths(dni)[:1]:
        with open(path, "rb") as f:
            return f.read(), path.rsplit(".", 1)[1]
    return None


def remove(user_id, reason):
    """Journals the account's photo keys in `purged_files`, then deletes them; how many there were.
    OSError when the store does not answer."""
    keys = keys_of(user_id)
    for key in keys:
        _remove_key(key, reason)
    return len(keys)


def _drop_legacy(dni):
    for path in legacy_paths(dni):
        try:
            os.remove(path)
        except OSError:
            pass


def _resolve_identity(request):
    """Resolve identity from the native request's session cookie.
    Returns `(dni, email, None)` on success, or `(None, None, Result)` with
    the ready-made 401."""
    u = _user(request)
    dni = _dni_of(u)
    if not dni:
        return None, None, Result.json({"error": "no_autenticado"}, status=401)
    try:
        user_id = int(_attr(u, "id"))
    except (TypeError, ValueError):  # a user record without its id: the account by its DNI
        try:
            user_id = user_ids(dni)[0]
        except Exception:  # noqa: BLE001 — no account (or no database): nobody to name the photo by
            return None, None, Result.json({"error": "no_autenticado"}, status=401)
    email = str(_attr(u, "email") or "")
    return Owner(user_id, dni), email, None


def _probe_core(owner, email):
    """Avatar source, so the rail knows whether "Remove" makes sense (only an
    UPLOADED photo can be removed from here; the gravatar comes from the
    email). Pure: `owner`/`email` already resolved, `Result` out."""
    try:
        uploaded = _photo(owner) is not None
    except OSError:
        uploaded = False
    grav = None if uploaded else _gravatar(email)
    if uploaded:
        source = "upload"
    elif grav and grav is not PENDING:
        source = "gravatar"
    else:
        source = "none"
    return Result.json({"ok": True, "source": source})


def _serve_core(owner, email):
    """Pure."""
    data = ext = None
    grav = False
    pending = False
    try:
        found = _photo(owner)
    except OSError:
        return Result.json({"error": "no se pudo leer la foto"}, status=500)
    if found:
        data, ext = found
    else:
        # No own photo: try the account email's gravatar.
        g = _gravatar(email)
        if g is PENDING:
            pending = True
        elif g:
            data, ext, _mime = g
            grav = True
    if data is None:
        # No photo is an ordinary account state, not a missing resource: an empty 204 that the
        # header's <img> takes as "no image" (initials), with no 404 in the console and no
        # ?probe=1 round trip before it. Cached like the gravatar: a gravatar set later shows
        # within minutes, an upload changes the URL (?v=). While the gravatar's job has not
        # answered, not cached: the next look shows it.
        return Result.raw(b"", status=204, content_type=None, extra_headers={
            "Cache-Control": "no-store" if pending else "private, max-age=600", "Vary": "Cookie"})
    # personal data: "private" so only the owner's own browser cache keeps it
    # (never a shared/proxy cache) — but DO cache it, otherwise the rail's
    # avatar repeats the download on every /account load (the product owner 2026-07-17).
    # The client cache-busts with ?t= only when a new photo is uploaded. The
    # gravatar caches shorter: if the person changes it on Gravatar, or just
    # set their email, the avatar catches up within minutes.
    # `Vary: Cookie`: the URL (?v=) names no account, so on a shared computer (a CAPS desk,
    # a family PC) the next person's session cookie must miss the previous person's cached
    # photo — or their cached "no photo" — instead of being served it.
    return Result.raw(
        data, content_type=_MIME_BY_EXT.get(ext, "application/octet-stream"),
        extra_headers={"Cache-Control": "private, max-age=" + ("600" if grav else "86400"),
                       "Vary": "Cookie"})


def _upload_core(owner, body):
    """Pure: `owner` + already-parsed `body` in, `Result` out."""
    data_b64 = body.get("data_b64") or ""
    if data_b64.strip().startswith("data:") and "," in data_b64:
        data_b64 = data_b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_b64, validate=False)
    except Exception:  # noqa: BLE001
        return Result.json({"error": "la foto no se pudo decodificar"}, status=400)
    from app.core import jobs
    if not jobs.queued_mode():
        status, out = _store_upload(owner, raw)
        return Result.json(out, status=status)
    # Where the heavy-queue worker runs, the decoding is the job `photo.normalize`: the upload waits in
    # the file store, the answer is «procesando» with the token to poll (`?lectura=`).
    _barrer()
    token = secrets.token_urlsafe(16)
    try:
        _UPLOADS.put(token, raw, "application/octet-stream")
    except OSError:  # file_store.Unavailable is one
        return Result.json(dict(_NOT_SAVED), status=503)
    if jobs.submit("photo.normalize", _upload_subject(owner.id, token))["state"] == "failed":  # queue full
        _quitar(token)
        return Result.json(dict(_NOT_SAVED), status=503)
    return Result.json({"ok": True, "estado": "procesando", "lectura": token})


def _store_upload(owner, raw):
    """(status, body) of an upload: the photo decoded and stored, as the POST answered."""
    # The shared gate decodes what the bytes actually are (a JPEG header with
    # a broken body never passes), applies EXIF orientation, bounds pixels
    # and re-encodes — what lands on disk is always a real, upright, <=600px
    # JPEG, whatever the phone produced (HEIC included, when the server has
    # the decoder; otherwise the guard answers with the export-to-JPG remedy).
    from app.core import photo_guard
    try:
        raw, ext, _mime = photo_guard.normalize(raw, max_dim=600, max_bytes=MAX_BYTES)
    except photo_guard.PhotoRejected as e:
        return e.status, e.error

    # Always a JPEG (the guard re-encodes); a new upload replaces the photo before it.
    try:
        put(owner.id, raw)
    except OSError:
        return 507, {"ok": False, "error": "No se pudo guardar la foto (disco lleno)."}
    _drop_legacy(owner.dni)  # a file from before must not come back if this one is removed
    return 200, {"ok": True}


# ---- the upload as a job of the heavy queue ----------------------------------------------------------

UPLOADS_DIR = paths.project_path("data", "fotos-subidas")
_UPLOADS = file_store.Area("fotos-subidas/", lambda: UPLOADS_DIR)
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")
_LEFTOVER_S = 3600
_NOT_SAVED = {"ok": False, "error": "No se pudo guardar la foto. Probá de nuevo en un rato."}


def _upload_subject(user_id, token):
    """The job's subject: the account id and the token, so only that account finds it."""
    return f"{int(user_id)}.{token}"


def _upload_job(subject):
    """The job: the upload out of the store, decoded and stored as the request did, then removed. An
    account erased meanwhile gets nothing."""
    from app.core import jobs
    user_id, token = subject.split(".", 1)
    try:
        raw = _UPLOADS.get(token)
    except file_store.Missing:
        raise jobs.Failed("archivo_ausente") from None
    except file_store.Unavailable:
        raise jobs.Transient("store") from None
    try:
        dni = _dni_of_account(int(user_id))
        if dni is None:
            return {"status": 404, "body": {"error": "no_encontrado"}}
        status, out = _store_upload(Owner(int(user_id), dni), raw)
        return {"status": status, "body": out}
    finally:
        _quitar(token)


def _dni_of_account(user_id):
    import sqlalchemy as sa
    from app.core import db, sqlcore
    from app.core import schema_model as sm
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(sm.users.c.dni).where(sm.users.c.id == int(user_id))).fetchone()
    return row["dni"] if row else None


def upload_state_core(owner, token):
    """GET /api/account/photo?lectura=<token>: «procesando», then what the POST answered before it was a job.
    Another account's token, an unknown or an expired one: 404."""
    from app.core import jobs
    if not _TOKEN.fullmatch(str(token or "")):
        return Result.json({"error": "no_encontrado"}, status=404)
    st = jobs.status_of("photo.normalize", _upload_subject(owner.id, token))
    if st is None:
        return Result.json({"error": "no_encontrado"}, status=404)
    if st["state"] in ("queued", "running"):
        return Result.json({"ok": True, "estado": "procesando", "lectura": token},
                           extra_headers={"Retry-After": "1"})
    if st["state"] == "failed":
        return Result.json(dict(_NOT_SAVED), status=503)
    result = st["result"] or {}
    status, out = int(result.get("status") or 200), dict(result.get("body") or {})
    if status == 200:
        out["estado"] = "listo"
    return Result.json(out, status=status)


def _quitar(token):
    try:
        _UPLOADS.delete(token)
    except OSError:  # the store down: the sweep takes it later
        pass


def purge_leftovers(max_age_s=_LEFTOVER_S):
    """Uploads left in the store past `max_age_s` — a job that never ran to its end. Returns how many."""
    cutoff, n = time.time() - max_age_s, 0
    for name, when in _UPLOADS.entries():
        if when is not None and when < cutoff:
            try:
                _UPLOADS.delete(name)
                n += 1
            except OSError:
                continue
    return n


def _barrer():
    """At each queued upload: what is left of old ones goes (the uploads, the expired rows). Never fails the
    upload."""
    from app.core import jobs
    try:
        purge_leftovers()
        purge_gravatars()
        jobs.purge_expired(kind="photo.normalize")
        jobs.purge_expired(kind="gravatar.fetch")
    except Exception:  # noqa: BLE001 — a sweep that fails now runs at the next upload
        pass


def move(viejo, nuevo):
    """A DNI change (`db_accounts.change_dni`): a photo in the store is named by the account and stays
    where it is; a file from before, named by the old DNI, goes into the store under the account — left
    behind it would greet the next person who registers with that DNI. Best-effort, never overwrites a
    photo the account already has. Returns True if a file moved."""
    olds = legacy_paths(viejo)
    if not olds:
        return False
    for uid in user_ids(nuevo):
        try:
            moved = adopt_legacy(uid, olds[0])
        except OSError:
            return False
        _drop_legacy(viejo)  # not a photo the guard takes: it must not greet the DNI's next owner either
        return moved
    return False


def adopt_legacy(user_id, path):
    """A file from before (`<dni>.<ext>`) into the store under the account, as a JPEG — unless the
    account already has a photo there. The caller removes the file. False when it is not a photo the
    guard takes (left as it is)."""
    if keys_of(user_id):
        return True
    from app.core import photo_guard
    with open(path, "rb") as f:
        raw = f.read()
    try:
        raw, _ext, _mime = photo_guard.normalize(raw, max_dim=600, max_bytes=MAX_BYTES)
    except photo_guard.PhotoRejected:
        return False
    st, name = _resolve(new_key(user_id))
    st.put(name, raw, "image/jpeg")
    return True


def _remove_core(owner):
    """Pure."""
    try:
        remove(owner.id, "deleted by the account owner")
    except Exception:  # noqa: BLE001 — the store or the journal did not answer: nothing was deleted
        return Result.json({"ok": False, "error": "No se pudo borrar la foto."}, status=503)
    _drop_legacy(owner.dni)
    return Result.json({"ok": True})


def _register_jobs():
    from app.core import jobs
    jobs.body("photo.normalize")(_upload_job)
    jobs.body("gravatar.fetch")(_gravatar_job)


_register_jobs()
