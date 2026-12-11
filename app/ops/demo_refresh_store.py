"""demo_refresh_store.py — the demo refresher's persistence boundary.

`demo_refresh.py` owns the policy: WHEN a refresh runs, which phases are
required, and what counts as success, partial, or failure.  This module
owns every byte that touches Postgres on its behalf — the pooled
connection, the marker query that reads a seeded day back, the one-row
completion ledger, and the session-scoped advisory lock that serializes a
refresh across a rolling deploy's two web processes.

The lock frame is ONE pooled session held for the whole attempt: the
try-lock, the phase runs, the read-back verification, and the completion
write all happen while THAT session owns the lock, and the unlock always
follows the write — behind a rollback first when the write itself aborted
the transaction, because a session in that state rejects the unlock too,
and a rejected unlock strands the session-scoped lock on a healthy pooled
connection (independent review, 2026-08-16).  `exclusive_refresh()` below
is the only shape that guarantee survives in; yielding the connection
(and ``None`` when another process owns the refresh — that process writes
the shared completion record itself) keeps the phases callable as plain
orchestrator functions on their own connections, exactly as before.

No phase ordering, outcome computation, or daemon lives here.  Beyond the
stdlib and SQLAlchemy Core this module imports `core.db` (the pool), `core.sqlcore`
and `core.schema_model`; the seed's marker constant is still resolved lazily at
query time.

Query style (2026-10-25, SQLAlchemy Core stage 2): the marker read and the lock
statements are Core constructs run on the pooled cursor; behavior is pinned in
`tests/test_demo_refresh_store_db.py` and `tests/test_demo_refresh_completion.py`.
"""
import os
import time
from contextlib import contextmanager

from sqlalchemy import BigInteger, cast, delete, false, func, literal_column, or_, select

from app.core import db, sqlcore
from app.core import db_backup
from app.core.schema_model import booking_requests

# One advisory-lock name shared by every demo-refresh process; `hashtext`
# maps it onto the bigint key the lock functions take.  SESSION-scoped
# (`pg_try_advisory_lock`, not its `_xact_` twin) on purpose: the phases
# between acquire and unlock run on their own connections, so the lock
# must outlive any single transaction on the holding session.
LOCK_KEY = "turnos:demo_refresh"


def day_already_seeded(dia):
    """Does the demo's own data already cover that day?

    Lets a container restart at 3 pm leave the day alone instead of wiping
    the attendance a visitor just ticked, while a restart after midnight
    (or a deploy) still refreshes it.  Reads on its own short-lived pooled
    connection — it is also the read-back proof after a reseed, which must
    not depend on anything still held open by the seeding itself.

    Only the day's QUEUE counts (`seed_demo_all.cola_del_dia`): the featured
    patient's next visit may sit on a day the seed has not built yet (09.11).
    """
    return day_queue_size(dia) > 0


def day_queue_size(dia):
    """How many of the demo's queue appointments fall on that day."""
    import scripts.seed_demo_all as seed_demo_all
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001 — durable operational ledger
        return sqlcore.run(cur, select(func.count().label("n")).select_from(booking_requests).where(
            *seed_demo_all.cola_del_dia(dia),
        )).fetchone()["n"]


@contextmanager
def exclusive_refresh():
    """Own the demo refresh's advisory lock on one pooled session.

    Yields the lock-holding connection for the body to run its phases and
    record the completion on, or ``None`` when another process already
    holds the lock (a busy caller must write nothing — not the ledger, not
    the seed).  The unlock runs in a ``finally`` on the same session, so
    it follows the completion write on both the success and the failure
    path.  On the failure path the body's aborted transaction is rolled
    back FIRST — a session that just rejected a ledger write also rejects
    the unlock, and a rejected unlock strands the session-scoped lock on a
    healthy pooled connection.  When the body AND the unlock both fail,
    the BODY's exception is the one that propagates (the unlock failure
    rides along as its implicit context, never masking the write that
    died); an unlock failure on a body that succeeded stays the frame's
    own error, because a frame that did not unlock reports no success.
    The pooled connection's own ``__exit__`` still commits or rolls back
    afterwards, unchanged from the pre-extraction shape.
    """
    with db._connect() as conn:  # noqa: SLF001 — durable operational ledger
        with conn.cursor() as cur:
            acquired = bool(sqlcore.run(cur, select(func.pg_try_advisory_lock(
                cast(func.hashtext(LOCK_KEY), BigInteger)).label("acquired"))).fetchone()["acquired"])
        if not acquired:
            yield None
            return
        body_error = None
        try:
            yield conn
        except BaseException as exc:
            body_error = exc
            # The completion write may have died mid-transaction; until
            # rollback the server rejects EVERY statement on this session,
            # the unlock included.  Rolling back here is what the pooled
            # connection's own ``__exit__`` would do anyway once the
            # exception propagates — only the order changes, so a clean
            # success path still commits untouched.
            conn.rollback()
            raise
        finally:
            try:
                with conn.cursor() as cur:
                    sqlcore.run(cur, select(func.pg_advisory_unlock(
                        cast(func.hashtext(LOCK_KEY), BigInteger))))
            except Exception:
                # An unlock that STILL fails must not hand a lock-holding
                # session back to the pool: close the raw connection so
                # ``putconn`` discards it (the same hardening rekick()
                # already carries in connectors/hsi/hsi_sync_queue.py; a
                # dead socket has released the lock server-side on its
                # own).
                try:
                    conn.close()
                except Exception:  # noqa: BLE001 — already failing
                    pass
                if body_error is None:
                    # The body completed; the unlock failure IS the
                    # frame's error (a frame that did not unlock reports
                    # no success).
                    raise
                # The body failed too: re-raise ITS exception, so the
                # orchestrator sees the write that died, not the cleanup
                # that failed after it — the unlock failure stays chained
                # onto it as implicit context.
                raise body_error


def record_completion(conn, outcome, day):
    """Persist the attempt's outcome on the lock-holding session.

    The one-row ledger (`demo_refresh_completion`) is only ever green when
    the orchestrator says ``success`` after its full asset/referral/
    current-day contract; a partial or failed attempt still overwrites
    the previous outcome so an old success cannot stay visually green.
    Writing on ``conn`` — the session `exclusive_refresh()` yielded — is
    what makes the record part of the same serialized attempt.
    """
    db_backup.demo_refresh_completion(outcome, day, conn=conn)


# ---- what visitors upload (the volume since 2026-12-02) -------------------------------------------------
#
# The demo's `/app/data` is a persistent volume on a shared host disk: an order or a lab result a visitor
# uploads must not wait the 180 days of a real installation's retention. The daily refresh removes them
# after `UPLOAD_DAYS`, together with their rows, children first (Alembic 0032: the database refuses a
# parent with rows under it). The seed's own people are left alone: the seed deletes and recreates them.

UPLOAD_DAYS = 3


def _older_than(path, days):
    try:
        return os.path.getmtime(path) < time.time() - float(days) * 86400
    except OSError:
        return False


def purge_visitor_uploads(days=UPLOAD_DAYS, limit=500):
    """Removes the orders (with their request) and the lab results a visitor uploaded more than `days`
    days ago, and the lab files no row names any more. A file goes first, journaled in `purged_files`; one
    that cannot be removed keeps its row for the next day. Returns (orders, lab files)."""
    import scripts.seed_demo_all as seed_demo_all
    from app.core import db_values, file_store, lab_storage, referral_storage
    from app.core import schema_model as sm

    cutoff = db_values._days_ago(int(days))  # noqa: SLF001
    br, iv, wl, up = sm.booking_requests, sm.interviews, sm.waitlist, sm.patient_lab_uploads
    orders = lab = 0
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        rows = sqlcore.run(cur, select(
            br.c.id, br.c.referral_path.label("orden_path"), br.c.referral_key.label("orden_key")).where(
            or_(br.c.referral_path.is_not(None), br.c.referral_key.is_not(None)),
            # `IS FALSE` over a COALESCE, not NOT: a row with no contact and no DNI makes the marker test NULL
            func.coalesce(seed_demo_all._marcada(br), false()).is_(false()),  # noqa: SLF001
            br.c.created < cutoff,
            # the packs' sample orders are reference data (`referral_storage.is_sample`): out of the window
            func.coalesce(br.c.referral_path, "").not_like("%/packs/%"),
            # a future appointment of a visitor is not an old upload
            or_(br.c.appointment_at.is_(None), br.c.appointment_at < func.now()),
        ).order_by(br.c.id).limit(int(limit))).fetchall()
        gone, files = [], []
        for row in rows:
            if referral_storage.is_sample(row):
                continue
            try:
                name = referral_storage.journal_key(row, lambda p: "ordenes/" + p.rsplit("/", 1)[-1])
                if name:
                    db_backup.purged_file_record(name, "demo-upload")
            except Exception:  # noqa: BLE001 — one row never blocks the others
                continue
            gone.append(row["id"])
            files.append(row)
        if gone:
            interviews = select(iv.c.id).where(iv.c.request_id.in_(gone)).correlate(None)
            waits = select(wl.c.id).where(wl.c.request_id.in_(gone)).correlate(None)
            cm = sm.chat_messages
            sqlcore.run(cur, delete(cm).where(
                cm.c.channel == literal_column("'interview'"),
                cm.c["key"].in_(select(iv.c.session_key).where(iv.c.id.in_(interviews)).correlate(None))))
            sqlcore.run(cur, delete(sm.consultations).where(sm.consultations.c.interview_id.in_(interviews)))
            sqlcore.run(cur, delete(sm.patient_health_profile).where(
                sm.patient_health_profile.c.source_interview_id.in_(interviews)))
            sqlcore.run(cur, delete(iv).where(iv.c.id.in_(interviews)))
            sqlcore.run(cur, delete(sm.appointment_offers).where(sm.appointment_offers.c.waitlist_id.in_(waits)))
            sqlcore.run(cur, delete(wl).where(wl.c.id.in_(waits)))
            for child in (sm.attendance_events, sm.appointment_events, sm.slot_holds):
                sqlcore.run(cur, delete(child).where(child.c.request_id.in_(gone)))
            sqlcore.run(cur, delete(br).where(br.c.id.in_(gone)))
            orders = len(gone)
        # The rows first, committed; then the files: a failure in between leaves a file nobody names,
        # never a row whose file is gone.
        conn.commit()
        for row in files:
            try:
                referral_storage.delete(row)
            except Exception:  # noqa: BLE001
                pass

        for row in sqlcore.run(cur, select(up.c.id, up.c.archivo_key).where(
                up.c.created < cutoff, up.c.archivo_key.is_not(None)).order_by(up.c.id).limit(int(limit))).fetchall():
            try:
                lab_storage.remove(row["archivo_key"], "demo-upload")
            except Exception:  # noqa: BLE001
                continue
            sqlcore.run(cur, delete(up).where(up.c.id == row["id"]))
            lab += 1
        # The files of rows the daily reseed deleted with their account (`_delete_marked`): no row names them.
        local = isinstance(file_store.store(), file_store.LocalStore)
        named = {r["archivo_key"] for r in sqlcore.run(cur, select(up.c.archivo_key).where(
            up.c.archivo_key.is_not(None))).fetchall()}
        for key in (list(lab_storage.keys()) if local else ()):
            path = lab_storage.local_path(key)
            if key in named or not path or not _older_than(path, 1 / 24):
                continue
            try:
                lab_storage.remove(key, "demo-upload")
                lab += 1
            except Exception:  # noqa: BLE001
                continue
        conn.commit()
    return orders, lab
