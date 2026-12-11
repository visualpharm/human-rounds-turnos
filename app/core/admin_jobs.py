"""admin_jobs.py — a staff action whose work is heavy (a model call, a paragraph-by-paragraph translation)
as a background job of the heavy queue, answered by polling (the owner, 2026-11-30: heavy work never in
the web process; the heavy-jobs plan, stage 4).

The action keeps its route, its checks and its answer. `run()` is where it hands the work over: without
the heavy-queue worker (`jobs.queued_mode`) the work runs here and its `(status, body)` is the answer, as
always; with it the job of the action's kind is asked — named by the action's subject AND the account,
so two accounts never share one — and the answer is `{"estado": "trabajando", "lectura": <the job's opaque
id>}`. A body registered with `body(kind)` returns the same `(status, body)` the request answered; the job
keeps it with the account that asked. `GET /api/admin/trabajos/<id>` (`state()`) answers «trabajando»
while it runs, then exactly that status and body — only to that account (another's, or not a staff job:
404). With the heavy queue full: 503 `ocupado`, never the web doing the work.

A job whose answer is a file (the patient-data zip, the door poster's PDF) keeps it with `keep_file()` in the
file store (`exports/<token>.<ext>`) and answers its name; `GET /api/admin/trabajos/<id>/archivo` hands it
to the job's owner once (`take_file()`) and removes it. One nobody takes is swept after an hour
(`purge_files()`: the next kept file and the housekeeping); no backup holds them.
"""
import contextvars
import secrets
import time

from app.core import file_store, jobs, paths

KINDS = ("prompt.translate", "prompt.save", "knowledge.properties", "settings.probe", "hsi.retry",
         "resched.apply", "invites.send", "doctors.import", "hsi.resolve", "export.zip", "door.pdf",
         "photo.portrait")
FILES_DIR = paths.project_path("data", "exports")
_FILES = file_store.Area("exports/", lambda: FILES_DIR)
_FILES_LEFTOVER_S = 3600
_CURRENT = contextvars.ContextVar("admin_job", default=None)
_BUSY = {"error": "ocupado", "mensaje": "El sistema está ocupado. Probá de nuevo en un rato."}
_FAILED = {"error": "no_disponible", "mensaje": "No se pudo terminar. Probá de nuevo."}


def _owner(identity):
    return str((identity or {}).get("usuario") or "")


def run(kind, subject, args, identity, inline):
    """`inline()` → (status, body) without the worker; with it, the job and «trabajando»."""
    if kind not in KINDS:
        raise ValueError(f"not a staff job kind: {kind!r}")
    if not jobs.queued_mode():
        return inline()
    owner = _owner(identity)
    from app.core import i18n
    st = jobs.submit(kind, f"{subject}@{owner}", dict(args, owner=owner, lang=i18n.active()))
    if st["state"] == "failed":
        return 503, dict(_BUSY)
    return 200, {"estado": "trabajando", "lectura": st["public_id"]}


def body(kind):
    """Decorator: `fn(**args) -> (status, body)` becomes the job of `kind`; the job keeps both with its owner."""
    if kind not in KINDS:
        raise ValueError(f"not a staff job kind: {kind!r}")

    def register(fn):
        @jobs.body(kind)
        def _job(subject, owner="", lang=None, **args):
            from app.core import i18n
            token = _CURRENT.set((kind, subject))
            bound = i18n.bind_lang(lang)[1] if lang else None  # the messages in the language of the request
            try:
                status, out = fn(**args)
            finally:
                if bound is not None:
                    i18n.unbind(bound)
                _CURRENT.reset(token)
            return {"status": int(status), "body": out, "owner": owner}
        return fn
    return register


def progress(done, total):
    """Inside a staff job: how far it got (`hecho` of `total`), for the poll. Outside one: nothing."""
    current = _CURRENT.get()
    if current is None:
        return
    import json
    import sqlalchemy as sa
    from sqlalchemy.dialects.postgresql import JSONB
    from app.core import db, sqlcore
    from app.core import schema_model as sm
    t = sm.job_results
    kind, subject = current
    step = json.dumps({"progress": {"hecho": int(done), "total": int(total)}})
    mark = sa.func.coalesce(t.c.result_json, sa.cast(sa.literal("{}"), JSONB)).op("||", return_type=JSONB)(
        sa.cast(sa.literal(step), JSONB))
    try:
        with db._connect() as conn, conn.cursor() as cur:
            sqlcore.run(cur, sa.update(t).values(result_json=mark).where(
                t.c.kind == kind, t.c.subject == subject, t.c.state == "running"))
            conn.commit()
    except Exception:  # noqa: BLE001 — the progress is a courtesy; the work goes on
        pass


def keep_file(data, filename, mime, ext):
    """Inside a staff job: keeps `data` for its owner's one download; the part of the job's answer that names
    it (`archivo`, and the `nombre` and `tipo` the download carries)."""
    _purge_files_quietly()
    name = secrets.token_urlsafe(16) + "." + ext
    _FILES.put(name, data, mime)
    return {"archivo": name, "nombre": filename, "tipo": mime}


def take_file(name):
    """A kept file and the one-shot removal to run after it was sent: (bytes, remove). file_store.Missing
    when it is gone."""
    data = _FILES.get(name)

    def remove():
        try:
            _FILES.delete(name)
        except OSError:  # the store down: the sweep takes it later
            pass
    return data, remove


def purge_files(max_age_s=_FILES_LEFTOVER_S):
    """Kept files nobody took within `max_age_s`. Returns how many went."""
    cutoff, n = time.time() - max_age_s, 0
    for name, when in _FILES.entries():
        if when is not None and when < cutoff:
            try:
                _FILES.delete(name)
                n += 1
            except OSError:
                continue
    return n


def _purge_files_quietly():
    try:
        purge_files()
    except Exception:  # noqa: BLE001 — a sweep that fails now runs at the next kept file
        pass


def staff_identity(identity):
    """The staff identity as a job's argument: its plain values (a set becomes a sorted list)."""
    out = {}
    for key, value in (identity or {}).items():
        if isinstance(value, (set, frozenset)):
            value = sorted(value)
        if isinstance(value, (str, int, float, bool, list, type(None))):
            out[key] = value
    return out


def state(lectura, identity):
    """(status, body) of a staff job by its id, for the account that asked it."""
    st = jobs.status(str(lectura or ""))
    if st is None or not _of_staff(lectura):
        return 404, {"error": "no_encontrado"}
    if st["state"] in ("queued", "running"):
        return 200, dict({"estado": "trabajando"}, **_progress_of(lectura))
    result = st["result"] or {}
    if st["state"] == "done" and result.get("owner") == _owner(identity):
        return int(result.get("status") or 200), result.get("body") or {}
    if st["state"] == "done":
        return 404, {"error": "no_encontrado"}
    return 503, dict(_FAILED)


def _progress_of(lectura):
    import sqlalchemy as sa
    from app.core import db, sqlcore
    from app.core import schema_model as sm
    t = sm.job_results
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.result_json).where(t.c.public_id == str(lectura))).fetchone()
    p = ((row or {}).get("result_json") or {}).get("progress") if row else None
    return {"hecho": int(p["hecho"]), "total": int(p["total"])} if isinstance(p, dict) else {}


def _of_staff(lectura):
    """Whether the job is one of the staff's kinds and still names its owner (queued rows keep it in the
    arguments)."""
    import sqlalchemy as sa
    from app.core import db, sqlcore
    from app.core import schema_model as sm
    t = sm.job_results
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.kind).where(t.c.public_id == str(lectura))).fetchone()
    return bool(row) and row["kind"] in KINDS
