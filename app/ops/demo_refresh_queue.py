"""demo_refresh_queue.py — the public demo's daily regeneration as a periodic task of the queue worker
(the owner, 2026-11-30: heavy work never in the web process; heavy-jobs plan, stage 4, §1E): the SAME
`demo_refresh.tick()` the web's `demo-refresh` thread runs every INTERVALO_S (5 min), registered on the
worker's app. With TURNOS_QUEUE_WORKER set the web starts no thread (`demo_refresh.start()`).

A sibling module, imported only by worker.py — same reasoning as chart_summary_queue.py: demo_refresh.py is
imported by the web unconditionally.

- The thread's first pass at boot is preserved: the registry entry declares `startup=True`, so the worker
  defers one immediate pass per start (a deploy restores the pack's portraits at once, not five minutes
  later).
- Exclusive: the pass already takes a Postgres session advisory lock (demo_refresh_store), so two passes
  never write together; the task's procrastinate lock also keeps a second job waiting instead of «busy».
"""
import sys

_QUEUE = "demo_refresh"
_TASK_NAME = "ops.demo_refresh.tick"


def _log(msg):
    print(f"[demo_refresh_queue] {msg}", file=sys.stderr, flush=True)


def register(app, interval_min, cron=None):
    """Registers the periodic task on a procrastinate App built by the caller (worker.py)."""
    from app.core import queue_infra

    def _cuerpo(timestamp):  # noqa: ANN001 — periodic tasks receive the unix ts
        from app.ops import demo_refresh
        # tick() never raises past its own phases (refresh_once records a failed or partial outcome and
        # the next tick retries; the keep-alive swallows its own failure) — the thread's contract.
        demo_refresh.tick()
        return {"ok": True}

    return queue_infra.register_periodic_sweep(
        app, queue=_QUEUE, task_name=_TASK_NAME,
        interval_min=interval_min, cron=cron, body=_cuerpo, exclusive=True)
