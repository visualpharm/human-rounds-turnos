"""doctor_photos.py — admin-uploaded profile photo for a doctor (Pinamar Turnos).

Owner of this module:
  GET    /api/admin/doctors/<id>/photo   current status (for the editor's preview)
  POST   /api/admin/doctors/<id>/photo   uploads (or replaces) the photo
  DELETE /api/admin/doctors/<id>/photo   removes it (falls back to the offline sprite / initials)
  GET    /doctor-photo/<id>              serves the uploaded file (public, no session)
  GET    /api/mi/foto                    a 'medico' session's OWN photo status
  POST   /api/mi/foto                    a 'medico' session uploads/replaces THEIR OWN photo
  DELETE /api/mi/foto                    a 'medico' session removes THEIR OWN photo (falls
                                          back to the offline sprite / initials — doing
                                          nothing at all leaves whatever photo they had)

The three `/api/mi/foto` routes (2026-08-27, hospital meeting: "a doctor should
be able to manage their own photo") are the SAME business logic as the admin
routes above (`_preview_body`/`_upload_body`/`_remove_body`), reached through a
different gate: `_mine_identity()` requires a 'medico' session
(`permitir_medico=True`) and resolves `mid` from `db_operators.operator_doctor_id(usuario)`
— the id NEVER comes from the URL or the request body (identity always from the
session, repo invariant). A medico account with no doctor linked gets
`cuenta_sin_medico`, same shape as `/api/admin/my-appointments`
(doctor_appointments.py) uses for the same situation. Because it's the exact
same body functions, the sprite invalidation on upload/remove
(`_invalidar_sprite()`) is automatic — no separate code path to keep in sync.

Storage (2026-11-30): `core/file_store`, so the web and a worker of its own reach the same files.
A doctor's portrait is a VERSION `medico-fotos/<id>/<version>/` holding `original` (the upload, never
transformed), `portrait.webp`, `metadata.json` and, written last, `done`: only a version with `done` is
shown, so the marker is the commit the symlink used to be. A center's photo is
`centro-fotos/<slug>/<version>.jpg`. The newest version is the photo; a new one removes the ones
before it. With the local store these are under `data/medico-fotos/` and `data/centro-fotos/`
(`PHOTOS_DIR`, `CENTER_PHOTOS_DIR`, which tests point elsewhere). A photo from before — a flat
`<id>.<ext>`, for a doctor maybe a symlink into `.originals/<id>/portrait-*/` — is still read until an
upload replaces it or `manage.py files migrate` moves it. Writers of one id are serialized by a
Postgres advisory lock (a `flock` serialized only one machine's processes).

Portrait priority: admin upload (this module) > offline sprite
(webdata/medico-photo-sprite.webp, generated offline) > initials. The one
that applies that priority is `site_doctors._photo_style` — it imports
`photo_url()` from here. This module does NOT import patient_web/site_*.py at module
level (to avoid the cycle); the only use that needs hospital's helper (the
admin preview, which wants the portrait ALREADY resolved with the same
priority) imports it inside the function itself, when the request arrives —
by then both modules have finished loading, so there's no real cycle.

Upload body = JSON `{filename, mime, data_b64}` — same contract as
booking_requests.py/preparation.py (no multipart: cgi is dead in py3.13). The
mime the client declares is NOT trusted: both photo surfaces decode actual
bytes through `core/photo_guard`; doctor portraits retain the private original
and their separate portrait rendering (portrait_processing.py). Center photos
are normalized into an upright, bounded JPEG before storage.

Caching for `/doctor-photo/<id>`: the public URL carries `?v=<version>`
(same pattern as the sprite's `?v=N` and the site's JS/CSS; a photo from before, its mtime). Since the
version changes as soon as the photo is replaced, the URL changes with it — so the
response can be declared cacheable "forever" (`immutable`) without risking
Cloudflare keeps serving an old photo under a URL that no longer maps to it
(see docs/solutions/deploy/cloudflare-js-cache.md: the edge ignores origin's
no-cache, so the only reliable way to invalidate is to change the URL).
"""

import base64
import os
import re
import json
import tempfile
import shutil
import threading
import time
from contextlib import contextmanager
from urllib.parse import quote

from app.patient_web import catalog
from app.core.photo_guard import PhotoRejected
from app.core.status_error import BodyStatusError
from app.core import paths

ROOT = paths.PROJECT_ROOT
PHOTOS_DIR = os.path.join(ROOT, "data", "medico-fotos")

# Same mechanism for the two entities that show a portrait (the product owner,
# 2026-07-24: "for new center, there should be a photo"). A center has
# neither an offline sprite nor initials — it either has an uploaded photo,
# or it has nothing — so only what the preview returns changes, not storage.
CENTER_PHOTOS_DIR = os.path.join(ROOT, "data", "centro-fotos")

_ENTITIES = {
    "doctors": {
        "tipo": "medicos",
        "publico": "doctor-photo",
        "no_encontrado": "médico no encontrado",
        "avatar": True,      # sprite + initials as fallback
    },
    "centers": {
        "tipo": "centros",
        "publico": "center-photo",
        "no_encontrado": "centro no encontrado",
        "avatar": False,
    },
}


def _dir(ent):
    """Entity's folder, read from the module global on EVERY CALL — not
    cached inside _ENTITIES: tests patch `PHOTOS_DIR` to write into a tmpdir,
    and freezing the path at import time would break that seam (same issue
    as `catalog._DIR`, see CLAUDE.md)."""
    return CENTER_PHOTOS_DIR if ent == "centers" else PHOTOS_DIR

MAX_BYTES = 20 * 1024 * 1024  # professional originals; decoded pixels are separately bounded

_EXTS = ("jpg", "jpeg", "png", "webp")
_MIME_BY_EXT = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

_SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _invalidar_sprite():
    """The small round avatars all come out of one shared atlas
    (avatar_sprite.py) keyed by the sources' mtimes, and that key is trusted
    for a few seconds so it isn't re-stat'd on every face drawn. Replacing a
    photo has to show up NOW, not in five seconds. Imported here and not at
    module level: avatar_sprite imports THIS module."""
    try:
        from app.patient_web import avatar_sprite
        avatar_sprite.invalidate()
    except Exception:
        pass


_VERSION_RE = re.compile(r"^[0-9a-f]{16}$")
_INDEX_TTL = 5.0  # seconds a listing answers photo_url() on every page render; a write here clears it
_index = {}       # (ent, where) -> (monotonic time, local folder mtime, {id: newest complete version})
_index_lock = threading.Lock()
_CACHE_DIR = os.path.join(tempfile.gettempdir(), "hr-photo-cache")  # an S3 store's photos, for PIL


def _area(ent):
    from app.core import file_store
    if ent == "centers":
        return file_store.Area("centro-fotos/", lambda: CENTER_PHOTOS_DIR)
    return file_store.Area("medico-fotos/", lambda: PHOTOS_DIR)


def _new_version():
    return f"{time.time_ns():016x}"


def _index_key(ent):
    """Where the listing came from: the entity and its local folder or store (tests repoint them)."""
    from app.core import settings
    cfg = settings.FilesSettings.current()
    return ent, _dir(ent), cfg.backend, cfg.s3_endpoint, cfg.s3_bucket


def _forget_index(ent):
    with _index_lock:
        for key in [k for k in _index if k[0] == ent]:
            _index.pop(key, None)


def _versions(ent):
    """{id: newest complete version} from one listing of the entity's files, kept `_INDEX_TTL` seconds.
    A store that does not answer keeps the last listing (or none): a page never breaks over a photo."""
    now, where = time.monotonic(), _index_key(ent)
    stamp = _folder_stamp(ent)  # local backend: an id's folder added or removed shows at once
    with _index_lock:
        hit = _index.get(where)
    if hit and now - hit[0] < _INDEX_TTL and hit[1] == stamp:
        return hit[2]
    try:
        names = _area(ent).names()
    except OSError:
        return hit[2] if hit else {}
    out = {}
    for name in names:
        parts = name.split("/")
        if not _SAFE_ID_RE.match(parts[0]):
            continue  # `.originals/`, a flat photo from before, a stray file
        if ent == "doctors":
            ok = len(parts) == 3 and parts[2] == "done" and _VERSION_RE.match(parts[1])
            ver = parts[1]
        else:
            ver, _dot, ext = parts[-1].partition(".")
            ok = len(parts) == 2 and ext in _EXTS and _VERSION_RE.match(ver)
        if ok and ver > out.get(parts[0], ""):
            out[parts[0]] = ver
    with _index_lock:
        _index[where] = (now, stamp, out)
    return out


def _folder_stamp(ent):
    from app.core import file_store
    if not isinstance(file_store.store(), file_store.LocalStore):
        return None
    try:
        return os.stat(_dir(ent)).st_mtime_ns
    except OSError:
        return None


def _current(mid, ent):
    """(version, name of the shown image) of `mid`'s photo in the store, or (None, None)."""
    ver = _versions(ent).get(mid)
    if not ver:
        return None, None
    return ver, f"{mid}/{ver}/portrait.webp" if ent == "doctors" else f"{mid}/{ver}.jpg"


def _local_file(ent, name):
    """A real file with the image `name` (PIL and the sprite open files): the local store's own, or this
    process's copy of an S3 object (downloaded once per version). None when it cannot be had."""
    from app.core import file_store
    if isinstance(file_store.store(), file_store.LocalStore):
        path = os.path.join(_dir(ent), name)
        return path if os.path.isfile(path) else None
    path = os.path.join(_CACHE_DIR, ent, name)
    if os.path.isfile(path):
        return path
    try:
        data = _area(ent).get(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _atomic_file(path, data)
    except (OSError, file_store.Missing):
        return None
    return path


def _legacy_existing(mid, ent):
    """(path, mtime epoch) of a photo from before the store on the data volume, or None."""
    carpeta = _dir(ent)
    root = os.path.realpath(carpeta)
    for ext in (("webp", "jpg", "jpeg", "png") if ent == "doctors" else _EXTS):
        p = os.path.join(carpeta, f"{mid}.{ext}")
        if os.path.isfile(p):
            # a symlink into `.originals/` is ours; one that leads out of the folder is not a photo
            if os.path.commonpath([os.path.realpath(p), root]) != root:
                continue
            try:
                return p, int(os.path.getmtime(p))
            except OSError:
                return None
    return None


def legacy_ids(ent):
    """The ids that still have a photo from before the store on the data volume (a flat `<id>.<ext>`,
    for a doctor maybe only `.originals/<id>/`)."""
    carpeta, ids = _dir(ent), set()
    if not os.path.isdir(carpeta):
        return ids
    for name in os.listdir(carpeta):
        stem, _dot, ext = name.rpartition(".")
        if ext in _EXTS and _SAFE_ID_RE.fullmatch(stem) and not os.path.isdir(os.path.join(carpeta, name)):
            ids.add(stem)
    originals = os.path.join(carpeta, ".originals")
    if ent == "doctors" and os.path.isdir(originals):
        ids |= {n for n in os.listdir(originals) if _SAFE_ID_RE.fullmatch(n)
                and os.path.isdir(os.path.join(originals, n)) and not os.path.islink(os.path.join(originals, n))}
    return ids


def adopt_legacy(mid, ent):
    """Moves `mid`'s photo from before into the store as a version (`manage.py files migrate`): for a
    doctor the original, the portrait and the metadata as they are — nothing is re-processed. True when
    it moved; False when there was nothing readable (a private folder without a portrait is removed)."""
    with _portrait_lock(mid, ent):
        if _versions(ent).get(mid):
            _drop_legacy(mid, ent)  # an upload already replaced it
            return True
        info = _legacy_existing(mid, ent)
        if ent == "centers":
            if not info:
                return False
            ext = info[0].rsplit(".", 1)[1]
            with open(info[0], "rb") as fh:
                _publish(mid, ent, {"jpg" if ext == "jpeg" else ext: (fh.read(), _MIME_BY_EXT.get(ext))})
            return True
        if not info:
            _drop_legacy(mid, ent)
            return False
        with open(info[0], "rb") as fh:
            shown = fh.read()
        try:
            with open(os.path.join(_current_bundle(mid), "original"), "rb") as fh:
                original = fh.read()
        except OSError:
            original = shown  # a flat upload from before: it is its own original
        status = _portrait_status(mid)
        portrait = shown if info[0].endswith(".webp") else _as_webp(shown)
        _publish(mid, ent, {
            "original": (original, None),
            "portrait.webp": (portrait, "image/webp"),
            "metadata.json": (json.dumps({"status": status["status"], "rotation": status["rotation"]}).encode(),
                              "application/json"),
            "done": (b"", "text/plain"),
        })
        return True


def publish_plain(mid, raw):
    """A portrait as it is (no processing): the demo seed's fictional faces. `raw` is its own original."""
    with _portrait_lock(mid):
        _publish(mid, "doctors", {
            "original": (raw, None),
            "portrait.webp": (_as_webp(raw), "image/webp"),
            "metadata.json": (json.dumps({"status": "original", "rotation": 0}).encode(), "application/json"),
            "done": (b"", "text/plain"),
        })
    _invalidar_sprite()


def _as_webp(raw):
    from PIL import Image
    import io
    with Image.open(io.BytesIO(raw)) as im:
        out = io.BytesIO()
        im.convert("RGB").save(out, format="WEBP", quality=90)
        return out.getvalue()


def stored_ids(ent):
    """The ids that have anything in the store (a shown version, or a partial one a write left)."""
    try:
        names = _area(ent).names()
    except OSError:
        return set()
    return {n.split("/", 1)[0] for n in names if "/" in n and _SAFE_ID_RE.fullmatch(n.split("/", 1)[0])}


def _existing(mid, ent="doctors"):
    """(path of a real file, mtime epoch) of the shown photo of `mid`, or None — what the sprite, the
    thumbnails and the center tiles open."""
    if not mid or not _SAFE_ID_RE.match(mid):
        return None
    _ver, name = _current(mid, ent)
    if name:
        path = _local_file(ent, name)
        if not path:
            return None
        try:
            return path, int(os.path.getmtime(path))
        except OSError:
            return None
    return _legacy_existing(mid, ent)


def photo_url(mid, ent="doctors"):
    """Public URL of the admin-uploaded photo for `mid`, or None if there's
    no upload — this is what patient_web/site_*.py consumes to decide the portrait's
    priority (admin > sprite > initials)."""
    if not mid or not _SAFE_ID_RE.match(mid):
        return None
    ver, _name = _current(mid, ent)
    if not ver:
        info = _legacy_existing(mid, ent)
        if not info:
            return None
        try:
            ver = os.stat(info[0]).st_mtime_ns
        except OSError:
            return None
    return f"/{_ENTITIES[ent]['publico']}/{quote(mid, safe='')}?v={ver}"


def photo_url_center(slug):
    """Public URL of center `slug`'s photo, or None. A center has no
    fallback (no sprite, no initials): without an upload, there's no
    portrait."""
    return photo_url(slug, "centers")


def _doc(mid, ent="doctors"):
    """Merged doc (json+overlay) for entity `mid`, or None. Strict mode
    (catalog.admin_list) — if the DB goes down, lets db.DbUnavailable
    propagate so the router's 503 guard answers instead of letting a photo pass or
    be rejected against an id that might no longer exist."""
    tipo = _ENTITIES[ent]["tipo"]
    key = catalog.id_key(tipo)
    for it in catalog.admin_list(tipo):
        if it.get(key) == mid:
            return it
    return None


_ENTITY_BY_PUBLIC = {"doctor": "doctors", "center": "centers"}


class DoctorPhotoError(BodyStatusError):
    """Carries the exact `(status, body)` a domain function raises.
    `doctor_photos_router.py`'s native endpoints catch this and build their
    response bytes from it — `db.DbUnavailable` is deliberately NOT wrapped
    here: the router has its own 503 guard (a try/except) around the domain
    call."""


# ---- pure domain functions (the native router's entry points) ------

def photo_bytes(mid, ent="doctors"):
    """(data, mime) for the admin-uploaded file `mid`/`ent`. Raises
    `DoctorPhotoError` when there's no upload or it can't be read."""
    from app.core import file_store
    if not mid or not _SAFE_ID_RE.match(mid):
        raise DoctorPhotoError(404, {"error": "sin foto"})
    _ver, name = _current(mid, ent)
    if name:
        try:
            return _area(ent).get(name), "image/webp" if ent == "doctors" else "image/jpeg"
        except file_store.Missing:
            raise DoctorPhotoError(404, {"error": "sin foto"})
        except OSError:
            raise DoctorPhotoError(500, {"error": "no se pudo leer la foto"})
    info = _legacy_existing(mid, ent)
    if not info:
        raise DoctorPhotoError(404, {"error": "sin foto"})
    path, _mt = info
    ext = path.rsplit(".", 1)[1]
    mime = _MIME_BY_EXT.get(ext, "application/octet-stream")
    try:
        with open(path, "rb") as f:
            return f.read(), mime
    except OSError:
        raise DoctorPhotoError(500, {"error": "no se pudo leer la foto"})


def preview_payload(mid, ent="doctors"):
    """The editor-preview body for `mid`/`ent`. Raises `DoctorPhotoError(404,
    ...)` when the entity doesn't exist in the catalog; may raise
    `db.DbUnavailable` (caller's guard turns that into a 503, unchanged)."""
    cfg = _ENTITIES[ent]
    m = _doc(mid, ent)
    if m is None:
        raise DoctorPhotoError(404, {"error": cfg["no_encontrado"]})
    url = photo_url(mid, ent)
    if cfg["avatar"]:
        from app.patient_web import site_doctors
        # the 64 px circle is one of the small round avatars: its tile comes from
        # the shared atlas; the full portrait only when the atlas can't be built
        style = site_doctors._photo_style(mid, chico=True)
        ini, color = ("", 0) if style else site_doctors._avatar(m.get("nombre"))
    else:
        # a center has no fallback: either there's an uploaded photo, or the
        # circle stays empty. The 64 px circle takes its tile from the shared
        # atlas (the same cut the public home shows); the upload itself, which
        # can be several MB, only when the atlas can't be built.
        style = ""
        if url:
            from app.patient_web import site_doctors
            style = (site_doctors.center_circle_style(mid)
                     or f"background-image:url('{url}');background-size:cover;"
                        "background-position:center")
        ini, color = "", 0
    return {
        "ok": True,
        "has_upload": url is not None,
        "foto_url": url,
        "style": style,
        "ini": ini,
        "color": color,
        **(_portrait_status(mid) if ent == "doctors" else {}),
    }


def _private_dir(mid):
    """A doctor's private folder of a photo from before the store (`.originals/<id>/`)."""
    if not mid or not _SAFE_ID_RE.fullmatch(mid):
        raise DoctorPhotoError(404, {"error": "médico no encontrado"})
    return os.path.join(PHOTOS_DIR, '.originals', mid)


def original_bytes(mid):
    from app.core import file_store
    ver, _name = _current(mid, "doctors") if mid and _SAFE_ID_RE.fullmatch(mid) else (None, None)
    if ver:
        try:
            return _area("doctors").get(f"{mid}/{ver}/original")
        except (OSError, file_store.Missing) as exc:
            raise DoctorPhotoError(404, {"error": "sin original"}) from exc
    try:
        with open(os.path.join(_current_bundle(mid), 'original'), 'rb') as source:
            return source.read()
    except OSError as exc:
        raise DoctorPhotoError(404, {"error": "sin original"}) from exc


def _current_bundle(mid):
    """The folder of a photo from before the store: the bundle its symlink points into, else the
    private folder."""
    private = _private_dir(mid)
    public = os.path.join(PHOTOS_DIR, mid + '.webp')
    target = os.path.realpath(public)
    if os.path.islink(public) and os.path.commonpath([target, os.path.realpath(private)]) == os.path.realpath(private):
        return os.path.dirname(target)
    return private  # previous flat metadata or a legacy public upload


def _portrait_status(mid):
    ver, _name = _current(mid, "doctors") if mid and _SAFE_ID_RE.fullmatch(mid) else (None, None)
    try:
        if ver:
            meta = json.loads(_area("doctors").get(f"{mid}/{ver}/metadata.json"))
        else:
            with open(os.path.join(_current_bundle(mid), 'metadata.json')) as source:
                meta = json.load(source)
        return {"status": meta['status'], "rotation": meta.get('rotation', 0), "has_original": True}
    except Exception:  # noqa: BLE001 — no metadata (none yet, a store that does not answer): the default
        return {"status": "original", "rotation": 0, "has_original": False}


def _atomic_file(path, raw):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'wb') as target:
            target.write(raw)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


@contextmanager
def _portrait_lock(mid, ent="doctors"):
    """Serializes the writers of one photo — on every machine of the installation (a Postgres advisory
    lock, held to the end of its transaction): an upload, a removal, an erasure."""
    if not mid or not _SAFE_ID_RE.fullmatch(mid):
        raise DoctorPhotoError(404, {"error": _ENTITIES[ent]["no_encontrado"]})
    from app.core import db, db_locks
    with db._connect() as conn, conn.cursor() as cur:
        db_locks._advisory_xact_lock(cur, "photo:", ent, ":", mid)
        yield


def _drop_versions(mid, ent, keep=None, strict=True):
    """Deletes `mid`'s versions in the store but `keep`'s. Returns how many files went. `strict` False:
    a file the store cannot delete now waits for the next write (it is not the shown one)."""
    area, n = _area(ent), 0
    for name in area.names(f"{mid}/"):
        if keep and name.startswith(f"{mid}/{keep}"):
            continue
        try:
            area.delete(name)
            n += 1
        except OSError:
            if strict:
                raise
    _forget_index(ent)
    return n


def _drop_legacy(mid, ent):
    """Deletes a photo from before the store on the data volume (its flat files and, for a doctor, its
    `.originals/<id>/`). Returns how many public files and private folders went."""
    carpeta, n = _dir(ent), 0
    for ext in _EXTS:
        path = os.path.join(carpeta, f"{mid}.{ext}")
        if os.path.lexists(path):
            os.unlink(path)
            n += 1
    private = os.path.join(carpeta, ".originals", mid)
    if ent == "doctors" and os.path.isdir(private):
        if os.path.dirname(os.path.realpath(private)) != os.path.realpath(os.path.join(carpeta, ".originals")):
            raise OSError("portrait folder outside .originals")
        shutil.rmtree(private)
        n += 1
    return n


def _publish(mid, ent, files):
    """Writes a new version of `mid`'s photo — `files` {name: (bytes, mime)}, `done` last for a doctor —
    then removes the versions before it and a photo from before. A write that fails leaves the shown
    photo as it was (its own partial version is removed)."""
    area, ver = _area(ent), _new_version()
    written = []
    try:
        for name, (data, mime) in files.items():
            full = f"{mid}/{ver}/{name}" if ent == "doctors" else f"{mid}/{ver}.{name}"
            area.put(full, data, mime)
            written.append(full)
    except OSError:
        for full in written:
            try:
                area.delete(full)
            except OSError:
                pass
        raise
    _forget_index(ent)
    _drop_versions(mid, ent, keep=ver, strict=False)
    try:
        _drop_legacy(mid, ent)
    except OSError:
        pass  # the new version is shown first anyway
    return ver


def _save_portrait(mid, body, raw=None):
    from app.core import config
    from app.patient_web.portrait_processing import portrait
    action = body.get('action', 'upload')
    if action not in ('upload', 'restore', 'process', 'rotate'):
        raise DoctorPhotoError(400, {"error": "acción de foto inválida"})
    try:
        with _portrait_lock(mid):
            prior = _portrait_status(mid)
            if raw is None:
                try:
                    raw = original_bytes(mid)
                except DoctorPhotoError:
                    # Adopt a legacy upload without changing a byte of its source.
                    raw, _mime = photo_bytes(mid)
            rotation = body.get('rotation', prior.get('rotation', 0) if action != 'upload' else 0)
            enhance = action != 'restore' and (action == 'process' or config.get('TURNOS_PHOTO_AUTO_ENHANCE', '1') != '0')
            try:
                output = portrait(raw, rotation, enhance)
            except PhotoRejected as exc:
                raise DoctorPhotoError(exc.status, exc.error) from exc
            except Exception as exc:
                # Invalid/oversized images are input failures, not disk errors.
                raise DoctorPhotoError(400, {"error": "La foto no se pudo procesar. Elegí un JPG, PNG o WEBP válido."}) from exc
            # Validate/process before any write; the uploaded original is never transformed.
            status = 'procesada' if enhance else 'original'
            # `done` last: the version is shown only once its three files are there.
            _publish(mid, "doctors", {
                "original": (raw, None),
                "portrait.webp": (output, "image/webp"),
                "metadata.json": (json.dumps({"status": status, "rotation": rotation}).encode(), "application/json"),
                "done": (b"", "text/plain"),
            })
    except DoctorPhotoError:
        raise
    except OSError as exc:
        raise DoctorPhotoError(507, {"ok": False, "error": "No se pudo guardar la foto (disco lleno)."}) from exc
    _invalidar_sprite()
    return {"ok": True, "foto_url": photo_url(mid), **_portrait_status(mid)}



def upload_payload(mid, body, ent="doctors"):
    """Validates + saves the upload from a parsed JSON `body`
    (`{data_b64, ...}`), returns `{"ok": True, "foto_url": ...}`. Raises
    `DoctorPhotoError` on any of the same 400/404/413/507 conditions the
    legacy `_upload` checked, in the SAME order; may raise
    `db.DbUnavailable` from the initial catalog lookup (caller's guard)."""
    return _process_upload(mid, body, ent, _checked_upload(mid, body, ent))


def _checked_upload(mid, body, ent):
    """The checks before any decoding, in the legacy order: the uploaded bytes, or None for a portrait
    action (restore, process, rotate) that works on the kept original."""
    cfg = _ENTITIES[ent]
    if _doc(mid, ent) is None:
        raise DoctorPhotoError(404, {"error": cfg["no_encontrado"]})

    if not isinstance(body, dict):
        raise DoctorPhotoError(400, {"error": "foto inválida"})
    if ent == 'doctors' and body.get('action') in ('restore', 'process', 'rotate'):
        return None

    data_b64 = (body or {}).get("data_b64") or ""
    if not isinstance(data_b64, str):
        raise DoctorPhotoError(400, {"error": "la foto no se pudo decodificar"})
    if data_b64.strip().startswith("data:") and "," in data_b64:
        data_b64 = data_b64.split(",", 1)[1]
    limit = MAX_BYTES if ent == "doctors" else 5 * 1024 * 1024
    if len(data_b64) > 4 * ((limit + 2) // 3):
        raise DoctorPhotoError(413, {"error": f"La foto supera los {limit // (1024 * 1024)} MB."})
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except Exception:  # noqa: BLE001
        raise DoctorPhotoError(400, {"error": "la foto no se pudo decodificar"})

    if not _SAFE_ID_RE.match(mid):
        raise DoctorPhotoError(404, {"error": cfg["no_encontrado"]})

    if ent == 'doctors':
        if not raw:
            raise DoctorPhotoError(400, {"error": "falta la foto"})
        if len(raw) > MAX_BYTES:
            raise DoctorPhotoError(413, {"error": "La foto supera los 20 MB. Elegí una más liviana."})
    return raw


def _process_upload(mid, body, ent, raw):
    """The decoding and the write of a checked upload (`raw` None: a portrait action on the original)."""
    if ent == 'doctors':
        return _save_portrait(mid, body, raw)

    # Centers: the shared gate DECODES the actual bytes (magic bytes only say
    # what a file claims to be), applies EXIF orientation, bounds pixels and
    # re-encodes — the same robustness the staff photo picker already has via
    # portrait_processing, for the surface that used to store raw bytes
    # (a broken JPEG or an iPhone HEIC never survived this step intact).
    from app.core import photo_guard
    try:
        raw, ext, _mime = photo_guard.normalize(raw, max_dim=1600)
    except photo_guard.PhotoRejected as exc:
        raise DoctorPhotoError(exc.status, exc.error)
    try:
        with _portrait_lock(mid, ent):
            _publish(mid, ent, {ext: (raw, _MIME_BY_EXT.get(ext))})
    except OSError:
        raise DoctorPhotoError(507, {"ok": False, "error": "No se pudo guardar la foto (disco lleno)."})
    _invalidar_sprite()

    return {"ok": True, "foto_url": photo_url(mid, ent)}


# ---- the processing as a staff job (core/admin_jobs.py) ---------------------------------------------

UPLOADS_DIR = os.path.join(ROOT, "data", "retratos-subidos")
_LEFTOVER_S = 3600


def _uploads():
    from app.core import file_store
    return file_store.Area("retratos-subidos/", lambda: UPLOADS_DIR)


def upload_request(mid, body, ent, identity):
    """POST of a photo: (status, body). Without the heavy-queue worker the upload is processed here, as
    always (`DoctorPhotoError` raised). With it the checks before the decoding answer here — the record's
    404, a broken or oversized upload — and the decoding and the write are the staff job `photo.portrait`:
    the upload waits in the file store (`retratos-subidos/<token>`, a short-lived area) until the job took
    it; the answer is «trabajando» and the job's id, then exactly what this answered before."""
    from app.core import admin_jobs, jobs
    import secrets
    if not jobs.queued_mode():
        return 200, upload_payload(mid, body, ent)
    raw = _checked_upload(mid, body, ent)
    args = {"mid": mid, "ent": ent, "body": {k: v for k, v in body.items() if k != "data_b64"}}
    if raw is not None:
        _purge_quietly()
        args["token"] = secrets.token_urlsafe(16)
        try:
            _uploads().put(args["token"], raw, "application/octet-stream")
        except OSError as exc:  # file_store.Unavailable is one
            raise DoctorPhotoError(507, {"ok": False, "error": "No se pudo guardar la foto."}) from exc
    status, out = admin_jobs.run("photo.portrait", f"{ent}.{mid}", args, identity,
                                 lambda: (200, upload_payload(mid, body, ent)))
    if status != 200 and args.get("token"):  # the heavy queue is full: nothing will take it
        _quitar(args["token"])
    return status, out


def _portrait_job(mid, ent, body, token=None):
    """The job: the kept upload (or the original, for a portrait action) decoded and written as the
    request did; the upload removed."""
    from app.core import file_store, jobs
    raw = None
    if token:
        try:
            raw = _uploads().get(token)
        except file_store.Missing:
            return 400, {"error": "La foto no se pudo procesar. Volvé a subirla."}
        except file_store.Unavailable:
            raise jobs.Transient("store") from None
    try:
        return 200, _process_upload(mid, body, ent, raw)
    except DoctorPhotoError as exc:
        return exc.status, exc.body
    finally:
        if token:
            _quitar(token)


def _quitar(token):
    try:
        _uploads().delete(token)
    except OSError:  # the store down: the sweep takes it later
        pass


def purge_leftovers(max_age_s=_LEFTOVER_S):
    """Uploads left in the store past `max_age_s` — a job that never ran to its end. Returns how many."""
    cutoff, n = time.time() - max_age_s, 0
    area = _uploads()
    for name, when in area.entries():
        if when is not None and when < cutoff:
            try:
                area.delete(name)
                n += 1
            except OSError:
                continue
    return n


def _purge_quietly():
    try:
        purge_leftovers()
    except Exception:  # noqa: BLE001 — a sweep that fails now runs at the next upload
        pass


def _register_jobs():
    from app.core import admin_jobs
    admin_jobs.body("photo.portrait")(_portrait_job)


def remove_payload(mid, ent="doctors"):
    """Deletes the upload for `mid`/`ent`, returns `{"ok": True}`. Raises
    `DoctorPhotoError(404, ...)` when the entity doesn't exist; may raise
    `db.DbUnavailable` from the initial catalog lookup (caller's guard)."""
    cfg = _ENTITIES[ent]
    if _doc(mid, ent) is None:
        raise DoctorPhotoError(404, {"error": cfg["no_encontrado"]})
    try:
        with _portrait_lock(mid, ent):
            _drop_versions(mid, ent)
            _drop_legacy(mid, ent)
    except OSError as exc:
        raise DoctorPhotoError(507, {"error": "No se pudo quitar la foto."}) from exc
    _invalidar_sprite()
    return {"ok": True}


def erase(mid, ent="doctors", unless=None):
    """Removes every file kept for `mid` when its catalog record is deleted
    for good (2026-11-06): every version in the store (for a doctor its
    original, portrait and metadata) and a photo from before (its flat file
    and private `.originals/<mid>/`). The id is
    derived from the name, so a photo left behind would be shown on the next
    record with the same name, and a private original would outlive its
    person (Ley 25.326). Returns how many went (the store's versions count as
    one, then each file and private folder from before); nothing to remove is not an error, a removal that fails raises
    OSError. An id the uploads would refuse removes nothing: no path is ever
    built outside the entity's folder. `unless()`, when given, is asked right
    before anything goes (under the photo's lock): true keeps
    every file and returns 0 — the orphan sweep re-reads the catalog there."""
    if not isinstance(mid, str) or not _SAFE_ID_RE.fullmatch(mid):
        return 0
    # The same lock an upload publishes under: one already running finishes first, and its version goes
    # with the rest.
    with _portrait_lock(mid, ent):
        if unless is not None and unless():
            return 0
        removed = int(_drop_versions(mid, ent) > 0) + _drop_legacy(mid, ent)
    _invalidar_sprite()
    return removed


_register_jobs()
