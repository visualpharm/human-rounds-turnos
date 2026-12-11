"""files_migrate.py — moves the files that predate the file store into it (`manage.py files migrate`).

Two kinds of old rows:

- a referral named only by `booking_requests.referral_path` (a file on this server's disk): its bytes go
  to `ordenes/<file name>`, the row gets `referral_key`. With the local store that is the same file, so
  only the key is written; with S3 the object is written, read back and compared, and the row's path is
  cleared (the disk file then stays until the operator removes the old volume — nothing points at it);
  a row naming a sample order of the `packs/` tree (the demo's rows point many at one file baked into the
  image) is counted apart (`referrals_sample`) and left: a key under `ordenes/` would be shared by all of
  them, and the retention of one row would delete it for the rest;
- a lab upload whose bytes are still in `patient_lab_uploads.archivo`: they go to `lab/<id>.<ext>`,
  the row gets `archivo_key` and `archivo` goes NULL (owner, 2026-11-30: no files in the database);
- an account photo named by its DNI (`data/cuenta-fotos/<dni>.<ext>`): it goes to
  `cuenta-fotos/<account id>/<upload>.jpg` and the file is removed (a key carries no personal data);
  one whose DNI has no account is counted and left;
- a doctor's or a center's photo from before (`data/medico-fotos/<id>.<ext>`, maybe a symlink into
  `.originals/<id>/`; `data/centro-fotos/<slug>.<ext>`): it becomes a version in the store
  (`doctor_photos.adopt_legacy`: the original, the portrait and the metadata as they are) and the old
  files go.

Safe to stop and run again at any point: each row moves on its own, and its row is written with a
compare-and-set (the path or the bytes are still what was read, and no key yet). A row the retention or
an erasure changed meanwhile keeps what they did: the copy just written is removed, never journaled (it
was never the file of record). Without `apply` nothing is written: it counts the rows and the bytes.
"""
import hashlib
import os

import sqlalchemy as sa

from app.core import db, file_store, lab_storage, referral_storage, sqlcore
from app.core import schema_model as sm


def _same(stored, data):
    return hashlib.sha256(stored).digest() == hashlib.sha256(data).digest()


def _referrals(cur, limit):
    b = sm.booking_requests
    q = sa.select(b.c.id, b.c.referral_path, b.c.referral_mime).where(
        b.c.referral_path.is_not(None), b.c.referral_key.is_(None)).order_by(b.c.id)
    return sqlcore.run(cur, q.limit(limit) if limit else q).fetchall()


def _lab_ids(cur, limit):
    t = sm.patient_lab_uploads
    q = sa.select(t.c.id).where(t.c.archivo.is_not(None), t.c.archivo_key.is_(None)).order_by(t.c.id)
    return [r["id"] for r in sqlcore.run(cur, q.limit(limit) if limit else q).fetchall()]


def _move_referral(row, counts):
    path = row["referral_path"]
    if not os.path.isfile(path):
        counts["referrals_missing"] += 1
        return
    with open(path, "rb") as f:
        data = f.read()
    counts["referral_bytes"] += len(data)
    key = referral_storage.final_key_for_name(os.path.basename(path))
    local = referral_storage.local_path(key)
    wrote = False
    if not (local and os.path.realpath(local) == os.path.realpath(path)):
        referral_storage.put(key, data, row["referral_mime"])
        if not _same(referral_storage.get(key), data):
            raise file_store.Unavailable("the store returned other bytes than were written")
        wrote = True
    b = sm.booking_requests
    with db._connect() as conn, conn.cursor() as cur:
        done = sqlcore.run(cur, sa.update(b).values(referral_key=key, referral_path=local).where(
            b.c.id == row["id"], b.c.referral_path == path, b.c.referral_key.is_(None))).rowcount
        conn.commit()
    if done:
        counts["referrals_moved"] += 1
    else:
        counts["conflicts"] += 1
        if wrote:
            referral_storage.remove(key)


def _move_lab(upload_id, counts):
    t = sm.patient_lab_uploads
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.archivo, t.c.mime, t.c.filename).where(
            t.c.id == upload_id, t.c.archivo.is_not(None), t.c.archivo_key.is_(None))).fetchone()
    if row is None:
        return
    data = bytes(row["archivo"])
    counts["lab_bytes"] += len(data)
    key = lab_storage.key_for(upload_id, data, row["mime"], row["filename"])
    lab_storage.put(key, data, row["mime"])
    if not _same(lab_storage.get(key), data):
        raise file_store.Unavailable("the store returned other bytes than were written")
    with db._connect() as conn, conn.cursor() as cur:
        done = sqlcore.run(cur, sa.update(t).values(archivo_key=key, archivo=None).where(
            t.c.id == upload_id, t.c.archivo.is_not(None), t.c.archivo_key.is_(None))).rowcount
        conn.commit()
    if done:
        counts["lab_moved"] += 1
    else:
        counts["conflicts"] += 1
        lab_storage.discard(key)


def _account_photos(limit):
    from app.cuentas import account_photo
    base = account_photo.PHOTOS_DIR
    if not os.path.isdir(base):
        return []
    found = []
    for name in sorted(os.listdir(base)):
        dni, _dot, ext = name.partition(".")
        path = os.path.join(base, name)
        if ext in account_photo._EXTS and account_photo._SAFE_DNI_RE.match(dni) and os.path.isfile(path):
            found.append((dni, path))
    return found[:limit] if limit else found


def _move_account_photo(dni, path, counts):
    from app.cuentas import account_photo
    counts["photo_bytes"] += os.path.getsize(path)
    ids = account_photo.user_ids(dni)
    if not ids:
        counts["photos_orphan"] += 1
        return
    if account_photo.adopt_legacy(ids[0], path):
        os.remove(path)
        counts["photos_moved"] += 1
    else:
        counts["photos_not_a_photo"] += 1


def _catalog_photos(limit):
    from app.patient_web import doctor_photos
    found = [(ent, mid) for ent in ("doctors", "centers") for mid in sorted(doctor_photos.legacy_ids(ent))]
    return found[:limit] if limit else found


def migrate(*, apply=False, limit=None):
    """Counts (and, with `apply`, moves) the old files. Returns the counts; a store that fails stops the
    run with `file_store.Unavailable` and what moved stays moved."""
    counts = {"referrals": 0, "referrals_sample": 0, "referral_bytes": 0, "referrals_missing": 0, "referrals_moved": 0,
              "lab": 0, "lab_bytes": 0, "lab_moved": 0, "conflicts": 0,
              "photos": 0, "photo_bytes": 0, "photos_moved": 0, "photos_orphan": 0, "photos_not_a_photo": 0}
    photos = _account_photos(limit)
    counts["photos"] = len(photos)
    catalog_photos = _catalog_photos(limit)
    counts["catalog_photos"], counts["catalog_photos_moved"] = len(catalog_photos), 0
    with db._connect() as conn, conn.cursor() as cur:
        referrals = _referrals(cur, limit)
        lab_ids = _lab_ids(cur, limit)
        if not apply:
            t = sm.patient_lab_uploads
            counts["lab_bytes"] = int(sqlcore.run(cur, sa.select(
                sa.func.coalesce(sa.func.sum(sa.func.octet_length(t.c.archivo)), 0).label("n")).where(
                t.c.archivo.is_not(None), t.c.archivo_key.is_(None))).fetchone()["n"])
    owned = [r for r in referrals if not referral_storage.is_sample({"orden_path": r["referral_path"]})]
    counts["referrals_sample"] = len(referrals) - len(owned)
    referrals = owned
    counts["referrals"], counts["lab"] = len(referrals), len(lab_ids)
    if not apply:
        for row in referrals:
            path = row["referral_path"]
            if os.path.isfile(path):
                counts["referral_bytes"] += os.path.getsize(path)
            else:
                counts["referrals_missing"] += 1
        counts["photo_bytes"] = sum(os.path.getsize(p) for _dni, p in photos)
        return counts
    for row in referrals:
        _move_referral(row, counts)
    for upload_id in lab_ids:
        _move_lab(upload_id, counts)
    for dni, path in photos:
        _move_account_photo(dni, path, counts)
    from app.patient_web import doctor_photos
    for ent, mid in catalog_photos:
        if doctor_photos.adopt_legacy(mid, ent):
            counts["catalog_photos_moved"] += 1
    return counts
