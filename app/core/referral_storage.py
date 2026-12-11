"""referral_storage.py — where the file of a referral (the patient's order) is kept, one place for all.

A referral row names its file by `orden_key`, a key of `core.file_store` (`ordenes/<id>.<ext>`; before
the request exists, `ordenes/pending/<token>.<ext>`). A row from before the store names it by
`orden_path` only, a path on this server's disk; both are read here until the migration of existing
files moves the old ones. With the local store (the default) a key is the same file the path used to
name — `data/ordenes/<id>.<ext>` — and the path is still written, so nothing on disk moves.

Everything that reads, checks, copies or deletes an order file goes through these functions:
`read(row)`, `present(row)`, `local_copy(row)`, `delete(row)`, `journal_key(row)`. The pending
token's metadata (the reading, the file's key) is kept in the store too (`ordenes/pending/<token>.json`),
so a separate worker service reads it like the web does.

The masked copy of a referral (patient name, DNI and contacts blacked out, core/scan_mask — what the AI
is given and staff can switch to) is kept beside it: `masked/<request id>/<fingerprint>.jpg`, the
fingerprint naming the file's bytes and the people known on the request. It goes with the referral
(`remove`, `delete`), journaled in `purged_files` like the file it came from.
"""
import contextlib
import json
import os
import re

from app.core import file_store, paths

PENDING = "ordenes/pending/"
_PREFIX = "ordenes/"
_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,64}")

# The local directory of the order files: the turnos module's REFERRALS_DIR, told here at its import
# (core never imports a module). With the local store, key `ordenes/<x>` is the file `<dir>/<x>` —
# exactly where it always was, and wherever a test points REFERRALS_DIR.
_ordenes_dir = None


def set_local_dir(resolver):
    """`resolver()` -> the local directory of the order files (called on every use, never cached)."""
    global _ordenes_dir
    _ordenes_dir = resolver


def _resolve(key):
    """(store, name in that store) for an `ordenes/...` key."""
    file_store.check_key(key)
    st = file_store.store()
    if isinstance(st, file_store.LocalStore) and _ordenes_dir is not None:
        if not key.startswith(_PREFIX):
            raise ValueError("Not an order key")
        return file_store.LocalStore(_ordenes_dir()), key[len(_PREFIX):]
    return st, key


def final_key(sid, ext):
    return file_store.check_key(f"ordenes/{int(sid)}.{ext}")


def final_key_for_name(name):
    """The key of an old referral file by its file name on disk (`<id>.<ext>`, the files-migration)."""
    return file_store.check_key(f"ordenes/{name}")


def pending_key(token, ext):
    if not _TOKEN.fullmatch(token or ""):
        raise ValueError("Unsafe token")
    return file_store.check_key(f"{PENDING}{token}.{ext}")


def meta_key(token):
    if not _TOKEN.fullmatch(token or ""):
        raise ValueError("Unsafe token")
    return f"{PENDING}{token}.json"


def local_path(key):
    """The file on this server's disk that holds `key` when the store is the local volume, else None:
    the path rows still carry with the local store (the readers and tools that predate the store)."""
    st, name = _resolve(key)
    if isinstance(st, file_store.LocalStore):
        return str(st.root / name)
    return None


def put(key, data, mime=None):
    st, name = _resolve(key)
    st.put(name, data, mime)


def get(key):
    """The bytes under `key`; file_store.Missing when there are none."""
    st, name = _resolve(key)
    return st.get(name)


_FINAL = re.compile(r"ordenes/(\d+)\.[A-Za-z0-9]+")


def remove(key):
    st, name = _resolve(key)
    st.delete(name)
    m = _FINAL.fullmatch(key)
    if m:
        masked_drop(int(m.group(1)), "with its referral")


def _masked_area():
    """`masked/` in the store; with the local store, `masked/` beside the order folder (a test that points
    REFERRALS_DIR elsewhere takes it along)."""
    from app.core import paths
    local = (lambda: os.path.join(os.path.dirname(os.path.abspath(_ordenes_dir())), "masked")) \
        if _ordenes_dir is not None else (lambda: paths.project_path("data", "masked"))
    return file_store.Area("masked/", local)


def masked_get(sid, fingerprint):
    """The masked copy of request `sid` for `fingerprint`, or None."""
    try:
        return _masked_area().get(f"{int(sid)}/{fingerprint}.jpg")
    except file_store.Missing:
        return None


def masked_put(sid, fingerprint, data):
    """Keeps the masked copy of request `sid` and removes the ones before it (other names, another file)."""
    area = _masked_area()
    name = f"{int(sid)}/{fingerprint}.jpg"
    area.put(name, data, "image/jpeg")
    masked_drop(sid, "replaced", keep=name)


def masked_drop(sid, reason, keep=None):
    """Removes the masked copies of request `sid` (but `keep`), each journaled first. Best-effort: a copy
    the store cannot delete now goes with the next pass."""
    area = _masked_area()
    try:
        names = area.names(f"{int(sid)}/")
    except OSError:
        return
    from app.core import db_backup
    for name in names:
        if name == keep:
            continue
        try:
            db_backup.purged_file_record(area.key(name), reason)
            area.delete(name)
        except Exception:  # noqa: BLE001 — the journal or the store: the next pass
            continue


def keys(prefix):
    """Keys under an `ordenes/...` prefix, as keys (whatever the backend)."""
    if not prefix.startswith(_PREFIX):
        raise ValueError("Not an order prefix")
    st = file_store.store()
    if isinstance(st, file_store.LocalStore) and _ordenes_dir is not None:
        for k in file_store.LocalStore(_ordenes_dir()).keys(prefix[len(_PREFIX):]):
            yield _PREFIX + k
        return
    yield from st.keys(prefix)


def _key(row):
    return (row or {}).get("orden_key") or None


def _legacy(row):
    path = (row or {}).get("orden_path")
    return path if path and not _key(row) else None


def is_sample(row):
    """Whether the row's old path names an image of the `packs/` tree: the sample orders the demo's rows
    show (`scripts/seed_demo_all._adjuntar_orden` points many rows at one file, baked into the image). It is
    reference data, not a patient's file: nothing here removes it, journals it or moves it (the retention of
    one row would take it from all the others)."""
    path = _legacy(row)
    if not path:
        return False
    root = os.path.realpath(paths.project_path("packs"))
    try:
        return os.path.commonpath([root, os.path.realpath(path)]) == root
    except ValueError:  # another drive
        return False


def read(row):
    """The file's bytes, or None when there is none (no pointer, or the file is gone)."""
    key = _key(row)
    if key:
        try:
            return get(key)
        except file_store.Missing:
            return None
    path = _legacy(row)
    if path and os.path.isfile(path):
        with open(path, "rb") as f:
            return f.read()
    return None


def present(row):
    """Whether the row has a file to offer. A key counts by itself (the retention clears it with the
    object, and a HEAD per row of a list would cost a request each); an old path is checked on disk."""
    if _key(row):
        return True
    path = _legacy(row)
    return bool(path) and os.path.exists(path)


@contextlib.contextmanager
def local_copy(row):
    """A path to the file for a program that reads paths (pdftoppm, tesseract): a temporary copy for a
    key, removed when the block ends; the file itself for an old path. None when there is no file."""
    key = _key(row)
    if key:
        with contextlib.ExitStack() as stack:
            try:
                st, name = _resolve(key)
                tmp = stack.enter_context(st.local_copy(name))
            except file_store.Missing:
                tmp = None
            yield str(tmp) if tmp else None
        return
    path = _legacy(row)
    yield path if path and os.path.isfile(path) else None


def delete(row):
    """Removes the row's file, by key or by old path; a missing one is not an error, and a sample of the
    packs tree (`is_sample`) is left where it is."""
    key = _key(row)
    if key:
        remove(key)
        return
    path = _legacy(row)
    if path:
        if not is_sample(row):
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
        if (row or {}).get("id"):
            masked_drop(row["id"], "with its referral")


def journal_key(row, legacy_key):
    """The name `purged_files` and the backup journal know the file by: the key, or what
    `legacy_key(path)` makes of an old path (`ordenes/<id>.<ext>`)."""
    key = _key(row)
    if key:
        return key
    path = _legacy(row)
    return legacy_key(path) if path and not is_sample(row) else None


# ---- the pending token's metadata ------------------------------------------------------------------

def save_meta(token, meta):
    put(meta_key(token), json.dumps(meta, ensure_ascii=False).encode("utf-8"), "application/json")


def load_meta(token):
    try:
        raw = get(meta_key(token))
    except (file_store.Missing, ValueError):
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def discard_meta(token):
    with contextlib.suppress(ValueError):
        remove(meta_key(token))
