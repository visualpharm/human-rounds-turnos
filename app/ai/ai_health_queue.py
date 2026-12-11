"""ai_health_queue.py — the AI backlog pass as a procrastinate periodic task
(docs/roadmap/tier4-replatform-design.md, "Worker topology"): the SAME
`ai_health.tick()` the `ai-health` daemon thread runs every
TURNOS_AI_PROBE_MIN minutes (default 3), registered on a queue app instead.

Why it left the web process: a pass analyses up to 25 saved referrals with
three AI calls each — minutes of provider waiting that held threads of the
web pool and, with two web containers, was paid twice. With
TURNOS_QUEUE_WORKER=1 the web process keeps only the probe (it owns the
in-memory up/down state the patient pages read) and this task does the
reprocessing; without a worker (salud) the thread runs the whole pass as
before — exactly one mechanism per topology (`ai_health.start()`).

Deliberately a SEPARATE sibling module from `ai_health.py`, never imported at
that module's top level — same reasoning as every other `*_queue.py` twin:
only `worker.py` imports this, and only when the worker process actually runs.

Behavior notes:

- The worker process has its own in-memory state (`ai_health.available()` is
  per process): a failed call inside the task marks the AI down THERE, and
  nothing else would bring it back, so `tick()` probes first when it is down —
  the thread's own contract, not an addition.
- Without a key (or with TURNOS_AI_DISABLED, or TURNOS_AI_FORCE=down) the pass
  is a true no-op and the referrals stay `pendiente_ia`, as with the thread.
- A worker stop ends the pass before the next referral (`core.worker_stop`);
  the rest stays `pendiente_ia` and the next pass takes it.
"""
import sys

_QUEUE = "ai_health"
_TASK_NAME = "ai.health.reprocess_pending"


def _log(msg):
    print(f"[ai_health_queue] {msg}", file=sys.stderr, flush=True)


def register(app, interval_min, cron=None):
    """Registers the periodic task on a procrastinate App built by the
    CALLER (worker.py; tests build their own). Registration mechanics live
    ONCE in `queue_infra.register_periodic_sweep` — this module only owns the
    sweep body."""
    from app.core import queue_infra

    def _cuerpo(timestamp):  # noqa: ANN001 — periodic tasks receive the unix ts
        from app.ai import ai_health
        from app.core import worker_stop
        # tick() reads and writes through best-effort DB calls that never
        # raise out of it: a DB outage returns 0 and the next pass retries.
        hechos = ai_health.tick(stop=worker_stop.check())
        if hechos:
            _log(f"pasada: {hechos} orden(es) atrasada(s) analizada(s)")
        return {"reprocesadas": hechos}

    # exclusive: the pass spends the provider's money — the native per-job
    # lock (queue_infra.task_lock_name) makes cron, startup and recovery
    # invocations wait for each other, never run alongside.
    return queue_infra.register_periodic_sweep(
        app, queue=_QUEUE, task_name=_TASK_NAME,
        interval_min=interval_min, cron=cron, body=_cuerpo, exclusive=True)
