"""files_backup.py — the patient files of an S3 file store inside the encrypted full backup, and back.

With the local store the files are under `data/`, and `backup_full` archives that directory as it
always did. With an S3 store (`TURNOS_FILES_BACKEND=s3`, core/file_store.py) they are objects of a
server the backup cannot walk: `stage` downloads them, after the database dump, into the backup's
scratch directory, and `backup_full` archives that directory as the root `store/` — inside the same
encrypted archive, under the same reference check as files on disk (a key the database names that the
store no longer has is reported in `reference_check.absent_at_source`, exactly like a file gone from
disk). Nothing leaves the installation unencrypted.

After `manage.py backup restore --into <dir>`, `push(<dir>/store)` puts the restored objects back,
by key. It never puts back what the retention or an erasure already deleted (`purged_files`), and
without `apply` it only counts.
"""
import os
from pathlib import Path

from app.core import file_store

# What lives in the store today (one prefix per kind of file that has moved there). `packs/` is the copy of
# the installation's own packs the web publishes for a worker service (core/pack_mirror.py): there the full
# backup runs in the worker, which does not see the web's volume.
PREFIXES = ("ordenes/", "lab/", "cuenta-fotos/", "feedback/", "marca/", "medico-fotos/", "centro-fotos/",
            "packs/")


def s3_store():
    """The configured store when it is an S3 one (then it must be staged), else None."""
    st = file_store.store()
    return st if isinstance(st, file_store.S3Store) else None


def stage(st, target, prefixes=PREFIXES):
    """Downloads every object under `prefixes` of `st` into `target/<key>`. Returns how many."""
    target = Path(target)
    count = 0
    for prefix in prefixes:
        for key in st.keys(prefix):
            path = target / file_store.check_key(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            st.download(key, path)
            count += 1
    return count


def push(source, *, apply=False, st=None, purged=None):
    """Puts the files under `source` (a restored `store/` directory) back into the store, each under
    its relative path as key. Skips what `purged_files` names. Returns {"files", "purged", "put"}."""
    st = st or file_store.store()
    if purged is None:
        from app.core import db_backup
        purged = set(db_backup.purged_file_paths())
    source = Path(source)
    plan = {"files": 0, "purged": 0, "put": 0}
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        key = path.relative_to(source).as_posix()
        file_store.check_key(key)
        plan["files"] += 1
        if key in purged:
            plan["purged"] += 1
            continue
        if apply:
            st.put(key, path.read_bytes())
            plan["put"] += 1
    return plan
