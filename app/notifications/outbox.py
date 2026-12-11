"""outbox.py — the patient's notices through an outbox (the owner, 2026-11-30: heavy work never in the web
process; the heavy-jobs plan, stage 3).

`send.py` builds a notice (to whom, what) as it always did and hands it to `email()` or `whatsapp()` here
instead of calling the transport. Without the heavy-queue worker (`core.jobs.queued_mode`) they call the
transport at once, as before. With it they write a row of `notice_outbox` (revision 0073) and ask the job
`notice.send` for it: the request answers without waiting for a provider.

- Order: the notices of one request carry `seq` (1, 2, … in the order written) and share one procrastinate
  lock (`notice:<request id>`), and a notice whose request has an earlier one still to send waits for it
  (`HOLD_S`): «we got your request» never arrives after «your appointment is confirmed».
- Retry: a provider failure (`mail.FAILED`, a WhatsApp the provider did not take) is tried again after
  `BACKOFF_S` — the relay (`relay()`, every minute in the worker's maintenance) asks the notices due again;
  after `MAX_ATTEMPTS` the notice is failed. A notice the configuration keeps from leaving (no provider,
  mail off, the outbound kill switch) is `skipped` and never retried — the day-before reminders' rule.
- Personal data: `payload` holds the address or phone and the text; it is blanked when the notice ends
  (sent, skipped or failed), and the housekeeping removes rows after `KEEP_DAYS`.
"""
import sys

import sqlalchemy as sa

from app.core import db, jobs, log_pii, sqlcore
from app.core import schema_model as sm

MAX_ATTEMPTS = 5
BACKOFF_S = (60, 300, 1800, 7200)
HOLD_S = 30
KEEP_DAYS = 30


def _log(msg):
    print(f"[notificaciones] {msg}", file=sys.stderr, flush=True)


def email(row, to, subject, text, html=None):
    """An email notice about request `row`: sent now without the worker (the transport's answer), else
    written and queued (True)."""
    from app.notifications import mail
    if not jobs.queued_mode():
        return mail.send(to, subject, text, html=html)
    return _enqueue(row, "email", {"to": to, "subject": subject, "text": text, "html": html})


def whatsapp(row, tel, texto, plantilla=None, params=None):
    """A WhatsApp notice about request `row` (`otp_send.enviar_notificacion`'s arguments): sent now without
    the worker, else written and queued (True)."""
    from app.notifications import otp_send
    if not jobs.queued_mode():
        return otp_send.enviar_notificacion(tel, texto, plantilla, params)
    return _enqueue(row, "whatsapp", {"to": tel, "text": texto, "template": plantilla, "params": params})


def _lock(request_id):
    return f"notice:{request_id}" if request_id else None


def _enqueue(row, channel, payload):
    t = sm.notice_outbox
    request_id = (row or {}).get("id")
    request_id = int(request_id) if str(request_id or "").isdigit() else None
    nxt = sa.select(sa.func.coalesce(sa.func.max(t.c.seq), 0) + 1).where(t.c.request_id == request_id)
    with db._connect() as conn, conn.cursor() as cur:
        oid = sqlcore.run(cur, sa.insert(t).values(
            request_id=request_id, seq=nxt.scalar_subquery() if request_id else 1, channel=channel,
            payload=payload).returning(t.c.id)).fetchone()["id"]
        conn.commit()
    _ask(oid, request_id)
    return True


def _ask(oid, request_id):
    jobs.submit("notice.send", str(oid), lock=_lock(request_id), limit=False)


@jobs.body("notice.send")
def _send_job(subject):
    """The job: one notice sent, or held behind an earlier one of its request, or given another try later."""
    t = sm.notice_outbox
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t).where(t.c.id == int(subject))).fetchone()
        if row is None or row["state"] != "queued":
            return {"state": row["state"] if row else None}
        earlier = row["request_id"] is not None and sqlcore.run(cur, sa.select(t.c.id).where(
            t.c.request_id == row["request_id"], t.c.id < row["id"], t.c.state == "queued").limit(1)).fetchone()
        if earlier:
            sqlcore.run(cur, sa.update(t).values(next_at=sa.func.now() + _seconds(HOLD_S)).where(t.c.id == row["id"]))
            conn.commit()
            return {"held": True}
    outcome = _deliver(row["channel"], row["payload"] or {})
    _finish(row, outcome)
    return {"state": outcome}


def _deliver(channel, payload):
    """`sent`, `skipped` (the configuration keeps it from leaving) or `failed` (the provider)."""
    if channel == "email":
        from app.notifications import mail
        return mail.deliver(payload.get("to"), payload.get("subject"), payload.get("text"), html=payload.get("html"))
    from app.core import outbound_guard
    from app.notifications import otp_send
    if otp_send.enviar_notificacion(payload.get("to"), payload.get("text"), payload.get("template"),
                                    payload.get("params")):
        return "sent"
    return "failed" if otp_send.wa_provider() and not outbound_guard.armed() else "skipped"


def _seconds(n):
    return sa.func.make_interval(0, 0, 0, 0, 0, 0, int(n))


def _finish(row, outcome):
    t = sm.notice_outbox
    attempts = int(row["attempts"] or 0) + 1
    values = {"attempts": attempts}
    if outcome in ("sent", "skipped"):
        values.update(state=outcome, payload={}, sent_at=sa.func.now() if outcome == "sent" else None)
    elif attempts >= MAX_ATTEMPTS:
        values.update(state="failed", payload={}, error_code="proveedor")
        _log(f"aviso {row['id']} de la solicitud {row['request_id']} no salio tras {attempts} intentos")
    else:
        values.update(next_at=sa.func.now() + _seconds(BACKOFF_S[min(attempts, len(BACKOFF_S)) - 1]))
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.update(t).values(**values).where(t.c.id == row["id"], t.c.state == "queued"))
        conn.commit()


def relay(limit=200):
    """Every minute (the worker's maintenance): the notices due again — after a failure, or held behind an
    earlier one — are asked once more. Returns how many were asked."""
    t = sm.notice_outbox
    with db._connect() as conn, conn.cursor() as cur:
        due = sqlcore.run(cur, sa.select(t.c.id, t.c.request_id).where(
            t.c.state == "queued", t.c.next_at <= sa.func.now()).order_by(t.c.id).limit(int(limit))).fetchall()
    n = 0
    for r in due:
        if jobs.any_live("notice.send", [str(r["id"])]):
            continue
        try:
            _ask(r["id"], r["request_id"])
            n += 1
        except Exception as exc:  # noqa: BLE001 — the next minute asks again
            _log(f"aviso {r['id']} no reencolado: {log_pii.exc(exc)}")
    return n


def purge(days=KEEP_DAYS):
    """Removes the notices written more than `days` ago (the housekeeping). Returns how many."""
    t = sm.notice_outbox
    with db._connect() as conn, conn.cursor() as cur:
        n = sqlcore.run(cur, sa.delete(t).where(
            t.c.created_at < sa.func.now() - sa.func.make_interval(0, 0, 0, int(days)))).rowcount
        conn.commit()
    return n
