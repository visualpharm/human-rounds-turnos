"""lab_storage.py — where a patient's lab file is kept: core/file_store, under `lab/<id>.<ext>`.

The owner's rule (2026-11-30): files are never kept in the database. A new upload's bytes go to the
store and its row (`patient_lab_uploads`) names them by `archivo_key`; a row from before still holds
them in `archivo` until the migration of existing files. With the local store the file is
`<data>/lab/<id>.<ext>` on the data volume (`local_dir`, which a test points elsewhere); with S3 it is
an object of the installation's store. The per-file copy to B2 (`ops/data_backups.py`) leaves `lab/`
out: the encrypted full backup carries these files.

Removal (the patient's delete, the retention, an erasure) journals the key in `purged_files` first,
so a restore never brings the file back (`ops/files_backup.push`).
"""
from pathlib import Path

from app.core import file_store
from app.core import paths
from app.core import referral_files

PREFIX = "lab/"


def local_dir():
    """The local directory of the lab files (a test patches this)."""
    return paths.project_path("data", "lab")


def _resolve(key):
    file_store.check_key(key)
    if not key.startswith(PREFIX):
        raise ValueError("Not a lab file key")
    st = file_store.store()
    if isinstance(st, file_store.LocalStore):
        return file_store.LocalStore(local_dir()), key[len(PREFIX):]
    return st, key


def key_for(upload_id, data, mime, filename):
    return file_store.check_key(f"{PREFIX}{int(upload_id)}.{referral_files.ext_for(data, mime, filename)}")


def put(key, data, mime=None):
    st, name = _resolve(key)
    st.put(name, data, mime)


def get(key):
    """The file's bytes; file_store.Missing when there are none."""
    st, name = _resolve(key)
    return st.get(name)


def remove(key, reason):
    """Journals `key` in `purged_files`, then deletes the file (a missing one is not an error)."""
    from app.core import db_backup
    db_backup.purged_file_record(key, reason)
    st, name = _resolve(key)
    st.delete(name)


def discard(key):
    """Deletes a copy that was never the file of record (the files-migration lost its race): no journal."""
    st, name = _resolve(key)
    st.delete(name)


def keys():
    st = file_store.store()
    if isinstance(st, file_store.LocalStore):
        base = file_store.LocalStore(local_dir())
        for k in base.keys(""):
            yield PREFIX + k
        return
    yield from st.keys(PREFIX)


def local_path(key):
    st, name = _resolve(key)
    return str(Path(st.root) / name) if isinstance(st, file_store.LocalStore) else None
