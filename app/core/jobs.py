"""jobs.py — on-demand background jobs: a request asks, the heavy-queue worker does, the web reads the result.

The owner's rule (2026-11-30): heavy work runs as procrastinate jobs, «by the book». procrastinate keeps
no result, so every on-demand job has a row in `job_results` (revision 0068): its `public_id` (the opaque
name a browser polls by), its `kind` (a closed list, `KINDS`), its `subject` (a token, a request id — never
personal data), its `state` (queued -> running -> done | failed, each step a compare-and-set) and its
`result_json`.

- `submit(kind, subject, args)` writes the row and defers the job in ONE transaction (the caller's
  connection when it passes one, `configure(connection=...)`, procrastinate >= 3.8): a row never exists
  without its job, nor a job without its row. At most one live row per kind and subject: a second
  submit gets the job already there (`ON CONFLICT DO NOTHING` on `job_results_live_idx`) — the
  queueing lock of procrastinate only covers jobs still waiting, so the table is the guard.
- Mode. Where the worker runs with a `heavy` process (`TURNOS_QUEUE_WORKER=1`, `heavy` in
  `TURNOS_WORKER_GROUPS`, the default) the job goes to the queue `heavy`; anywhere else (an installation
  without a worker — salud today, tests, development) the same body runs inline in the request and the
  row is written done or failed: the API answers the same in both (Ivan's hub, 2026-11-30: «degrade,
  never fall over»; the inline mode goes when every installation runs the worker).
- Limits. Above `TURNOS_HEAVY_MAX_QUEUED` jobs waiting, a new one is not queued: its row is written
  failed `cola_llena` at once and the caller takes its "later" path (the order `pendiente_ia`, the lab
  file `sin_lectura`), never the web doing the work. A job running longer than its ceiling
  (`MAX_RUNTIME_S`) is failed `timeout` by the worker's maintenance and its procrastinate job is asked to
  abort; a result that comes after is never written.
- A body is registered per kind (`body(kind)`); the worker's one task `jobs.run` runs any of them
  (`run(job_result_id)`), retried by procrastinate on a `Transient` error only. A body returns the
  result (a dict) or raises `Failed(code)` with a code from a closed list — never an exception text.
"""
import secrets

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as _pg

from app.core import db, settings, sqlcore
from app.core import schema_model as sm

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve', 'export.zip', 'door.pdf',
         'photo.normalize', 'gravatar.fetch', 'photo.portrait', 'avatar.assets')
QUEUE = "heavy"
TASK = "jobs.run"
# The long staff jobs (minutes to an hour: their own ceilings in MAX_RUNTIME_S) go to the queue of the `bulk`
# process where one is configured (core/queue_infra.bulk_group), so they never hold the heavy slots a patient's
# job waits for; without a `bulk` process they go to QUEUE, as before.
BULK_QUEUE = "bulk"
BULK_KINDS = ("prompt.translate", "prompt.save", "resched.apply", "invites.send", "doctors.import", "hsi.resolve",
              "export.zip")

_BODIES = {}


class Failed(Exception):
    """A job that cannot succeed; `code` goes to `job_results.error_code` (a closed list, no text)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Transient(Exception):
    """A failure worth a retry (the network, a 5xx, a timeout): procrastinate runs the job again."""


def body(kind):
    """Decorator: the function that does a job of `kind` — `fn(subject, **args) -> dict`."""
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind!r}")

    def register(fn):
        _BODIES[kind] = fn
        return fn
    return register


# Seconds a job may run before the maintenance fails it `timeout` (`expire_overdue`): an order is three
# model calls and the OCR of a few pages, a person's lab analysis reads all their reports in batches.
MAX_RUNTIME_S = {"lab.analyze": 600,
                 # Staff actions whose work took minutes in the request (tests/test_staff_job_ceilings.py).
                 "prompt.translate": 900, "prompt.save": 900,
                 "resched.apply": 1800, "invites.send": 3600, "doctors.import": 3600,
                 "hsi.resolve": 1800, "export.zip": 900}
MAX_RUNTIME_DEFAULT_S = 180

# Seconds a row lives where two days (the table's default) is too long for what it holds: the reading of a
# DNI photo is a person's name, number and address, polled for a minute (`dni.read`); a dictated message
# is what the patient said (`voice.transcribe`); a code or a recovery waits with the number or the DNI.
# A chart summary's job says for ten minutes that the stored summary is fresh (`summary.generate`), a
# gravatar's job holds the picture ten minutes, the cache it replaces (`gravatar.fetch`).
RETENTION_S = {"dni.read": 900, "voice.transcribe": 900, "otp.send": 900, "account.recover": 900,
               "summary.generate": 600, "export.zip": 3600, "door.pdf": 3600, "photo.normalize": 900,
               "gravatar.fetch": 600}


def queued_mode():
    """The heavy queue is used where the worker runs a `heavy` process (TURNOS_QUEUE_WORKER `1` or `service`,
    and `heavy` in TURNOS_WORKER_GROUPS); elsewhere jobs run inline."""
    from app.core import queue_infra
    return bool(queue_infra.worker_mode()) and queue_infra.heavy_group() > 0


def _row_values(kind, subject, request_id):
    values = {"public_id": secrets.token_urlsafe(16), "kind": kind, "subject": str(subject),
              "request_id": request_id}
    if kind in RETENTION_S:
        values["expires_at"] = sa.func.now() + sa.func.make_interval(0, 0, 0, 0, 0, 0, RETENTION_S[kind])
    return values


def submit(kind, subject, args=None, *, request_id=None, conn=None, defer=None, lock=None, limit=True):
    """Asks for a job; returns its state as `status()` does. `conn`: the caller's open psycopg
    connection, inside its transaction (the caller commits); without it the row and the job get a
    transaction of their own. `defer(job_result_id, conn)` replaces the procrastinate defer (tests).
    `lock`: procrastinate's lock — the jobs sharing it run one at a time, in the order they were asked
    (never personal data in clear). `limit=False`: queued even above `TURNOS_HEAVY_MAX_QUEUED` (work that
    nobody would ask again, a patient's WhatsApp message)."""
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind!r}")
    args = dict(args or {})
    if not queued_mode():
        return _run_inline(kind, subject, args, request_id)
    t = sm.job_results
    values = _row_values(kind, subject, request_id)
    insert = _pg.insert(t).values(**values, state="queued", result_json={"args": args})
    insert = insert.on_conflict_do_nothing(
        index_elements=[t.c.kind, t.c.subject],
        index_where=t.c.state.in_([sa.literal_column("'queued'"), sa.literal_column("'running'")]))

    def work(c):
        with c.cursor() as cur:
            if limit and _queue_full(cur):
                return _refused(cur, kind, subject, request_id)
            row = sqlcore.run(cur, insert.returning(t.c.id, t.c.public_id)).fetchone()
            if row is None:  # a live job of this kind and subject is already there
                return _live(cur, kind, subject)
            job_id = (defer or _defer)(row["id"], c, **({"lock": lock} if lock else {}))
            if job_id is not None:
                sqlcore.run(cur, sa.update(t).values(procrastinate_job_id=job_id).where(t.c.id == row["id"]))
            return {"public_id": row["public_id"], "state": "queued", "result": None, "error": None}

    if conn is not None:
        return work(conn)
    with db._connect() as own:
        out = work(own)
        own.commit()
        return out


def _queue_full(cur):
    t = sm.job_results
    row = sqlcore.run(cur, sa.select(sa.func.count().label("n")).select_from(t).where(t.c.state == "queued")).fetchone()
    return row["n"] >= settings.ProcessSettings.current().heavy_max_queued


def _refused(cur, kind, subject, request_id):
    """The queue is full: the row is written failed `cola_llena` (a live job of the same kind and subject is
    returned instead, as a second submit would get it)."""
    live = _live(cur, kind, subject)
    if live is not None:
        return live
    t = sm.job_results
    values = _row_values(kind, subject, request_id)
    sqlcore.run(cur, sa.insert(t).values(**values, state="failed", error_code="cola_llena",
                                         finished_at=sa.func.now()))
    return {"public_id": values["public_id"], "state": "failed", "result": None, "error": "cola_llena"}


def _live(cur, kind, subject):
    t = sm.job_results
    row = sqlcore.run(cur, sa.select(t.c.public_id, t.c.state, t.c.result_json, t.c.error_code).where(
        t.c.kind == kind, t.c.subject == str(subject),
        t.c.state.in_([sa.literal_column("'queued'"), sa.literal_column("'running'")]))).fetchone()
    return _shape(row)


def _shape(row):
    if row is None:
        return None
    result = row["result_json"] if row["state"] == "done" else None
    return {"public_id": row["public_id"], "state": row["state"], "result": result, "error": row["error_code"]}


_APP = {}


def _app():
    """The web's procrastinate App: a sync connector, used only to defer on the caller's connection."""
    if "app" not in _APP:
        import procrastinate
        _APP["app"] = procrastinate.App(connector=procrastinate.SyncPsycopgConnector(
            conninfo=db._db_url(), min_size=1, max_size=1))
        _APP["app"].open()
    return _APP["app"]


def queue_of(kind):
    """The procrastinate queue a job of `kind` is deferred to."""
    from app.core import queue_infra
    return BULK_QUEUE if kind in BULK_KINDS and queue_infra.bulk_group() > 0 else QUEUE


def _defer(job_result_id, conn, lock=None):
    t = sm.job_results
    with conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.kind).where(t.c.id == int(job_result_id))).fetchone()
    queue = queue_of(row["kind"] if row else None)
    return _app().configure_task(name=TASK, queue=queue, connection=conn, lock=lock).defer(
        job_result_id=int(job_result_id))


def status(public_id, kind=None):
    """{"public_id", "state", "result", "error"} of a job, or None (unknown, or not of `kind` when given —
    the caller answers 404)."""
    t = sm.job_results
    where = [t.c.public_id == str(public_id or "")]
    if kind is not None:
        where.append(t.c.kind == kind)
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.public_id, t.c.state, t.c.result_json, t.c.error_code).where(
            *where)).fetchone()
    return _shape(row)


def status_of(kind, subject):
    """The latest job of `kind` for `subject` (a token), as `status()`; None when there is none, or when it
    ended and its row has expired (the housekeeping has not removed it yet)."""
    t = sm.job_results
    live = sa.or_(t.c.state.in_([sa.literal_column("'queued'"), sa.literal_column("'running'")]),
                  t.c.expires_at > sa.func.now())
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t.c.public_id, t.c.state, t.c.result_json, t.c.error_code).where(
            t.c.kind == kind, t.c.subject == str(subject), live).order_by(t.c.id.desc()).limit(1)).fetchone()
    return _shape(row)


def any_live(kind, subjects):
    """Whether a job of `kind` for any of `subjects` is still queued or running."""
    subjects = [str(s) for s in subjects or ()]
    if not subjects:
        return False
    t = sm.job_results
    with db._connect() as conn, conn.cursor() as cur:
        return sqlcore.run(cur, sa.select(t.c.id).where(
            t.c.kind == kind, t.c.subject.in_(subjects),
            t.c.state.in_([sa.literal_column("'queued'"), sa.literal_column("'running'")])).limit(1)).fetchone() is not None


def _run_inline(kind, subject, args, request_id):
    t = sm.job_results
    values = _row_values(kind, subject, request_id)
    state, result, code = _call(kind, subject, args)
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.insert(t).values(**values, state=state, result_json=result, error_code=code,
                                             attempts=1, started_at=sa.func.now(), finished_at=sa.func.now()))
        conn.commit()
    return {"public_id": values["public_id"], "state": state, "result": result if state == "done" else None,
            "error": code}


# The modules that register a body (`@body(kind)`): a worker process imports them before it runs a job,
# whatever it imported at its start (core never imports a module at load time).
BODY_MODULES = ("app.modules.turnos.booking_referrals", "app.ai.lab_results", "app.ai.lab_analysis",
                "app.cuentas.ocr_dni", "app.modules.intake.analysis", "app.modules.intake.case_chat",
                "app.modules.chat.voice", "app.modules.chat.whatsapp_chat", "app.notifications.outbox",
                "app.cuentas.accounts", "app.ai.chart_summary", "app.ai.prompts", "app.admin_panel.admin_content",
                "app.admin_panel.settings_admin", "app.modules.turnos.hsi_journal", "app.modules.turnos.booking_emr",
                "app.modules.turnos.group_resched", "app.admin_panel.admin_users", "app.admin_panel.doctor_import",
                "app.core.subject_export", "app.modules.intake.intake_admin", "app.cuentas.account_photo",
                "app.patient_web.doctor_photos", "app.patient_web.avatar_sprite")


def load_bodies():
    import importlib
    for name in BODY_MODULES:
        importlib.import_module(name)


def _call(kind, subject, args):
    fn = _BODIES.get(kind)
    if fn is None:
        load_bodies()
        fn = _BODIES.get(kind)
    if fn is None:
        return "failed", None, "no_body"
    try:
        return "done", fn(subject, **args), None
    except Failed as e:
        return "failed", None, e.code


def run(job_result_id):
    """The worker's side: claims the row, runs its body, records the end. The claim takes a queued row, or
    a running one: procrastinate hands a job to one worker at a time, so a running row reaching `run` again
    is the job of a worker that died mid-way, requeued by the stalled-job recovery. A finished row (a retry
    after the end, a job failed `timeout`) is left alone, and a result is written only while the row is
    still running. A `Transient` error puts the row back to queued and re-raises, so procrastinate's retry
    runs it again."""
    t = sm.job_results
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.update(t).values(
            state="running", attempts=t.c.attempts + 1, started_at=sa.func.now()).where(
            t.c.id == int(job_result_id),
            t.c.state.in_([sa.literal_column("'queued'"), sa.literal_column("'running'")])).returning(
            t.c.kind, t.c.subject, t.c.result_json)).fetchone()
        conn.commit()
    if row is None:
        return None
    args = (row["result_json"] or {}).get("args") or {}
    try:
        state, result, code = _call(row["kind"], row["subject"], args)
    except Transient:
        with db._connect() as conn, conn.cursor() as cur:
            sqlcore.run(cur, sa.update(t).values(state="queued").where(
                t.c.id == int(job_result_id), t.c.state == "running"))
            conn.commit()
        raise
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.update(t).values(state=state, result_json=result, error_code=code,
                                             finished_at=sa.func.now()).where(
            t.c.id == int(job_result_id), t.c.state == "running"))
        conn.commit()
    return state


def register(app):
    """Registers the worker's one task for on-demand jobs on `app` (the heavy-queue worker)."""
    import procrastinate

    @app.task(name=TASK, queue=QUEUE, pass_context=False,
              retry=procrastinate.RetryStrategy(max_attempts=3, exponential_wait=2, retry_exceptions={Transient}))
    def _jobs_run(job_result_id):
        run(job_result_id)
    return _jobs_run


def expire_overdue():
    """Fails `timeout` every running job past its ceiling (`MAX_RUNTIME_S`); returns the procrastinate job
    ids to abort. The compare-and-set on `running` keeps a result that ends meanwhile."""
    t = sm.job_results
    limit = sa.case(*[(t.c.kind == k, v) for k, v in sorted(MAX_RUNTIME_S.items())], else_=MAX_RUNTIME_DEFAULT_S)
    overdue = t.c.started_at < sa.func.now() - sa.func.make_interval(0, 0, 0, 0, 0, 0, limit)
    with db._connect() as conn, conn.cursor() as cur:
        rows = sqlcore.run(cur, sa.update(t).values(state="failed", error_code="timeout",
                                                    finished_at=sa.func.now()).where(
            t.c.state == "running", overdue).returning(t.c.procrastinate_job_id)).fetchall()
        conn.commit()
    return [r["procrastinate_job_id"] for r in rows if r["procrastinate_job_id"] is not None]


def purge_expired(limit=1000, kind=None):
    """Removes expired rows that are done or failed (the housekeeping; with `kind`, only those — a caller
    sweeping its own short-lived rows). Returns how many."""
    t, due = sm.job_results, sm.job_results.alias("due")
    ended = [due.c.expires_at < sa.func.now(),
             due.c.state.in_([sa.literal_column("'done'"), sa.literal_column("'failed'")])]
    if kind is not None:
        ended.append(due.c.kind == kind)
    with db._connect() as conn, conn.cursor() as cur:
        n = sqlcore.run(cur, sa.delete(t).where(t.c.id.in_(
            sa.select(due.c.id).where(*ended).limit(int(limit))))).rowcount
        conn.commit()
        return n
