"""Human Rounds process entrypoint for the Tier 4 coexistence scaffold.

Rollback-artifact retirement (family W3b, 2026-08-26,
docs/roadmap/native-migration-campaign-20260826.md — see its
"Lifecycle decisions" section): this entrypoint no longer has a dark-mode
fallback. `TURNOS_ASGI=1` serves `app.app` through one Uvicorn listener on
the public `HOST:PORT` — FastAPI owns every route and the web-process
lifecycle, no internal legacy listener or server thread exists. Any other
value (unset, "0", a typo) is a hard configuration error: `main()` exits
loudly instead of silently falling back to running the pre-refactor
topology, and this module never imports the legacy entrypoint module at
all — that topology is gone from this file's call graph entirely.

The demo has used ASGI mode since 2026-08-08; on 2026-08-19 the current
Coolify configuration and exact-SHA deployments verified that production and
demo both use `TURNOS_ASGI=1` — nothing running through THIS entrypoint has
depended on the fallback for weeks. The final campaign wave then retired the
legacy `server.py` topology itself (dispatcher, transport, entrypoint): the
native composition is the only executable topology, and this file is the
one process entrypoint. Full design and risk history live in
`docs/roadmap/tier4-replatform-design.md`.
"""
import os
import sys
import threading

if not __package__:  # run as a file (`python3 app/asgi_main.py`): the project root comes first
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core import log_pii  # noqa: E402
from app.core import paths  # noqa: E402
from app.core import settings  # noqa: E402

ROOT = paths.PROJECT_ROOT


def _start_queue_worker_supervisor():
    """Tier 4 worker-topology slice (docs/roadmap/tier4-replatform-design.md,
    "Worker topology"): when TURNOS_QUEUE_WORKER=1, the queue worker runs as
    a SEPARATE OS process (`python3 worker.py` — see its docstring for the
    whole topology story) spawned and supervised from here, the process
    entrypoint — never as a daemon thread inside the web process. The web
    side then delegates the queue-owned sweeps (the migrated jobs' start()
    functions start no queue work; housekeeping.start() still keeps its
    reduced web-side disk-check thread — round-8 design). Flag unset (the
    code default; pinamar and the demo run `=1`): nothing
    happens, zero cost — this function returns before importing anything.
    A value other than "1" (the retired "external" included) is off, with
    one line saying so.

    Supervision contract: restart with exponential backoff (1s → 60s cap,
    reset after a run that lived ≥60s) if the worker dies — a worker down
    NEVER affects the web process's own serving or health (sweeps degrade
    to "delayed", the same failure shape a crashed daemon thread always
    had). Shutdown: an atexit hook SIGTERMs the child and waits out its
    graceful drain (worker.py's own TURNOS_WORKER_GRACEFUL_TIMEOUT, default
    20s) — atexit rather than a signal handler because Uvicorn owns the
    process signals and this module must not fight it. This sole process
    entrypoint owns the optional in-process supervisor.

    One child per process group of TURNOS_WORKER_GROUPS (default
    `periodic:1,heavy:2,bulk:1`; core/queue_infra.py): `worker.py --group <g>
    --concurrency <n>`, each with its own supervising thread, backoff and
    exit-2 stop, so a heavy process that keeps dying never holds back the
    sweeps. Shutdown SIGTERMs every child first, then waits them out within
    one SIGKILL budget."""
    from app.core import queue_infra
    modo = queue_infra.worker_mode()
    if modo == "service":
        # The worker is its own service (app/worker_service.py): nothing to spawn here. The install
        # packs it needs live on this volume, so they go to the file store for it.
        print("[asgi_main] TURNOS_QUEUE_WORKER=service: el worker corre en su propio servicio "
              "(python3 -m app.worker_service); no lanzo ninguno", file=sys.stderr, flush=True)
        _publish_packs_for_the_worker()
        return None
    if modo != "1":
        crudo = (settings.ProcessSettings.current().queue_worker or "").strip()
        if crudo:
            print(f"[asgi_main] TURNOS_QUEUE_WORKER={crudo!r} no es un modo válido (sólo '1' o 'service'): "
                  "los barridos corren como hilos del proceso web", file=sys.stderr, flush=True)
        return None

    def _log(msg):
        print(f"[asgi_main] {msg}", file=sys.stderr, flush=True)

    from app import worker_supervisor
    return worker_supervisor.start(queue_infra.worker_groups(), _log)


_PUBLISH_EVERY_S = 600
_PUBLISH_RETRY_S = (10, 300)


def _publish_packs_for_the_worker():
    """In its own thread, never blocking the start: the install packs and their boot keys go to the file
    store, where the worker service takes them (core/pack_mirror.py). A failure (the store down) is retried
    from 10 s up to 5 min apart; after a success it looks again every 10 minutes (a pack edited meanwhile,
    a rotated backup key) — writing only what changed."""
    import time

    def publicar():
        espera = _PUBLISH_RETRY_S[0]
        while True:
            try:
                from app.core import pack_mirror
                n = pack_mirror.publish_install_packs()
                if n:
                    print(f"[asgi_main] paquetes de la instalación publicados para el worker ({n} objetos)",
                          file=sys.stderr, flush=True)
                espera = _PUBLISH_RETRY_S[0]
                time.sleep(_PUBLISH_EVERY_S)
            except Exception as e:  # noqa: BLE001 — the worker service waits for them; retried here
                print(f"[asgi_main] no pude publicar los paquetes para el worker: {log_pii.exc(e)} — "
                      f"reintento en {espera} s", file=sys.stderr, flush=True)
                time.sleep(espera)
                espera = min(espera * 2, _PUBLISH_RETRY_S[1])
    threading.Thread(target=publicar, name="publish-install-packs", daemon=True).start()


def _verify_required_packs():
    """Shared synchronous readiness gate for every ASGI entry path."""
    # Do not import server here: its legacy module imports can read catalog
    # data. This core-only preflight must reject a bad private pack first.
    from app.core import data_packs
    data_packs.verify_required_packs()


def _enable_web_db_limits():
    """The web process's database connections carry a statement and a lock limit
    (core/db.py, TURNOS_DB_STATEMENT_TIMEOUT / TURNOS_DB_LOCK_TIMEOUT). This is the one
    place that turns them on, reached only by `main(web_process=True)` from the `__main__`
    block below so that no test importing this module inherits them, and before any module
    can open the pool. The queue worker
    (a child process, `worker.py`), migrations, backups and scripts never reach it."""
    from app.core import db
    statement_ms, lock_ms = db.enable_web_timeouts()
    print("Límites de la base (proceso web): consulta %s, espera de bloqueo %s." % (
        "%g s" % (statement_ms / 1000) if statement_ms else "sin límite",
        "%g s" % (lock_ms / 1000) if lock_ms else "sin límite"), flush=True)


def _asgi_mode():
    """Serve the native composition on one public listener."""
    # Direct callers get the same fail-closed preflight as main(). Import the
    # composition only after the required-pack contract is known-good because
    # router imports may read pack-backed catalog data.
    _verify_required_packs()

    # Demo-sandbox safety before ANY feature module import: the retired
    # legacy dispatcher applied these env defaults at its own import, ahead
    # of the feature modules that read integration toggles at import/startup
    # time (see ops/demo_installation.apply_safety_defaults). The native
    # composition gets the same belt at the same point — before `import app`
    # pulls the routers in. A no-op outside demo mode.
    from app.ops import demo_installation
    demo_installation.apply_safety_defaults()

    import importlib
    import uvicorn
    # sys.modules first, as the old `import app` did (`from app import main` reads the package
    # attribute and would miss a composition planted in sys.modules)
    asgi_app = importlib.import_module("app.main")

    from app.cuentas import portal_identity
    from app.auth import staff_portal
    served_app = asgi_app.app
    proxy_settings = {}
    if staff_portal.enabled():
        # The staff portal login trusts nothing but the gateway boundary
        # below: without it the installation must not start at all.
        staff_portal.validate_configuration()
    portal_identity.validate_patient_login()
    from app.ops import purge_guard
    # The municipal installation may not hold the right to delete backups: the
    # lock is in ops/purge_guard (light: no database import before the packs); a request for the purge only
    # gets a loud line here (the service must start); so does the rotation of
    # the full backups switched on there (the lock is core/backup_lock).
    purge_guard.warn_purge_ignored("start")
    purge_guard.warn_rotation_ignored("start")
    from app.cuentas import test_portal
    if test_portal.enabled():
        # The test portal is the gateway, in this process: it writes the
        # peer itself, so forwarded-header handling stays as it was.
        test_portal.validate_configuration()
        portal_identity.validate_configuration()
        served_app = test_portal.TestPortalGateway(served_app)
    elif portal_identity.enabled():
        portal_identity.validate_configuration()
        served_app = portal_identity.SocketPeerApp(served_app)
        # The authentication boundary must see the socket peer, never XFF.
        proxy_settings["proxy_headers"] = False
    if demo_installation.enabled():
        # X-Robots-Tag: noindex on every demo response, not only HTML.
        served_app = demo_installation.NoindexHeaderApp(served_app)

    server = settings.ServerSettings.current()
    public_host = server.host
    public_port = server.port
    print(
        f"Human Rounds (ASGI) on http://{public_host}:{public_port}/",
        flush=True,
    )
    uvicorn.run(
        served_app,
        host=public_host,
        port=public_port,
        log_level="info",
        server_header=False,
        date_header=False,
        **proxy_settings,
    )


def main(web_process=False):
    # Neither worker supervision nor the HTTP composition may import data
    # consumers before a configured required pack is known-good.
    _verify_required_packs()
    if web_process:
        _enable_web_db_limits()
    if not settings.ProcessSettings.current().asgi:
        # No dark-mode fallback (rollback-artifact retirement, see module
        # docstring): this entrypoint refuses loudly instead of silently
        # running a topology that no longer exists. The legacy `server.py`
        # entrypoint itself was retired with the rest of the pre-refactor
        # transport (final wave of the native migration).
        raise SystemExit(
            "asgi_main.py requires TURNOS_ASGI=1 — the dark-mode fallback "
            "was retired (native-migration campaign, family W3b), and the "
            "legacy server.py topology no longer exists (final wave, "
            "docs/roadmap/native-migration-campaign-20260826.md). Set "
            "TURNOS_ASGI=1: the native composition is the only topology."
        )
    # A required-pack failure must happen before even the independent
    # worker supervisor can spawn a child. _asgi_mode repeats this for
    # direct callers and before importing the ASGI composition.
    _start_queue_worker_supervisor()
    _asgi_mode()


if __name__ == "__main__":
    # Every log record and uncaught exception of this process loses its
    # message: uvicorn's «Exception in ASGI application» included (core/log_pii).
    log_pii.install()
    main(web_process=True)
