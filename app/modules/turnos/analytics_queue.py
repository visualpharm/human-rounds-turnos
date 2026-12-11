"""analytics_queue.py — the anonymous analytics stream's daily pass as a periodic task of the queue worker (the
owner, 2026-11-30: heavy work never in the web process; heavy-jobs plan, stage 4, §1E): the SAME
`analytics_export.sweep_once()` the web's `analytics-stream` thread runs every ten minutes — the public
schedule snapshot once a day after 04:00 (every doctor's agenda for 60 days) and the pruning — registered on
the worker's app. With TURNOS_QUEUE_WORKER set the web starts no thread (`analytics_export.start()`).

A sibling module, imported only by worker.py (analytics_export.py is imported by the web unconditionally).
The thread's first pass at start is preserved (`startup=True`). Exclusive: two snapshots of one day never
overlap; `db_stream.has_snapshot` makes a second one a no-op.
"""

_QUEUE = "analytics"
_TASK_NAME = "modules.turnos.analytics.daily_pass"


def register(app, interval_min, cron=None):
    """Registers the periodic task on a procrastinate App built by the caller (worker.py)."""
    from app.core import queue_infra

    def _cuerpo(timestamp):  # noqa: ANN001 — periodic tasks receive the unix ts
        from app.modules.turnos import analytics_export
        # sweep_once() never raises (its own contract): a failed snapshot is tried again on the next pass.
        if analytics_export.enabled():
            analytics_export.sweep_once()
        return {"ok": True}

    return queue_infra.register_periodic_sweep(
        app, queue=_QUEUE, task_name=_TASK_NAME,
        interval_min=interval_min, cron=cron, body=_cuerpo, exclusive=True)
