"""worker_supervisor.py — runs and watches the queue worker's processes, one per group of
TURNOS_WORKER_GROUPS (`worker.py --group <g> --concurrency <n>`).

Two callers, one loop: the web process when the worker is its child (`TURNOS_QUEUE_WORKER=1`,
asgi_main.py) and the worker's own service (`TURNOS_QUEUE_WORKER=service`, worker_service.py).
Each group has its own thread: restart with exponential backoff (1 s -> 60 s, reset after a run
that lived >= 60 s), no restart after exit 2 (worker.py's EXIT_CONFIG: a restart cannot fix
configuration). The shutdown hook SIGTERMs every child first, then waits them out within one
SIGKILL budget (queue_infra.supervisor_sigkill_budget).
"""
import os
import sys
import threading

from app.core import log_pii
from app.core import paths

ROOT = paths.PROJECT_ROOT
# The queue worker's own process, by its file path as before the layout move, so a process
# table still names it (the suite's worker-leak gate, an operator's `ps`).
WORKER_ARGV = (sys.executable, os.path.join(paths.CODE_ROOT, "worker.py"))


class _Supervision:
    """What `start` returns: calling it stops every child (idempotent); `alive()` says, per group,
    whether its child is running now."""

    def __init__(self, stop, estado, candado, grupos):
        self._stop, self._estado, self._candado, self._grupos = stop, estado, candado, grupos

    def __call__(self):
        self._stop()

    def alive(self):
        with self._candado:
            procs = dict(self._estado["procs"])
        return {g: procs.get(g) is not None and procs[g].poll() is None for g in self._grupos}


def start(grupos, _log):
    """Starts one supervising thread per `(group, concurrency)` of `grupos`; `_log(msg)` writes the
    caller's log line. Returns the `_Supervision` (also registered with atexit)."""
    import atexit
    import subprocess
    import time

    # El candado serializa (chequeo de stop + Popen + registrar el hijo)
    # contra _apagar: sin él, atexit podía correr ENTRE el chequeo y el
    # Popen y el hijo recién nacido quedaba huérfano (revisión Fable
    # 2026-08-08, hallazgo 3; cerrado con candado por pedido del responsable del producto en vez
    # de aceptar el residuo). proc.wait() largo queda FUERA del candado.
    candado = threading.Lock()
    estado = {"procs": {}, "stop": False}

    def _terminar(procs):
        # The SIGTERM→SIGKILL wait covers the longest interruptible phase,
        # procrastinate's async-pool close, core.db's atexit pool close, and
        # the final supervisor margin. It is computed in ONE place,
        # queue_infra.supervisor_sigkill_budget(), so the real-subprocess
        # test harness (WorkerProc.stop) reads the SAME ceiling and can't
        # re-derive the undersized 25s that SIGKILLed a worker mid-pool-open
        # (Fable 2026-08-08 hallazgo 4 + round-9 POOL_OPEN_TIMEOUT_S
        # finding — full rationale lives at that function). Un operador que
        # suba TURNOS_WORKER_GRACEFUL_TIMEOUT no debe ver a su worker
        # SIGKILLeado a mitad del drain; the single margin
        # (SUPERVISOR_SIGKILL_MARGIN_S) is the same one worker.py uses to
        # bound its own post-run_worker_async hsi_sync startup drain.
        # Every child gets its SIGTERM first, so their drains overlap inside the one budget.
        from app.core import queue_infra as _queue_infra
        for proc in procs:
            proc.terminate()
        budget = _queue_infra.supervisor_sigkill_budget()
        limite = time.monotonic() + budget
        for i, proc in enumerate(procs):
            try:
                proc.wait(budget if i == 0 else max(0.1, limite - time.monotonic()))
            except subprocess.TimeoutExpired:
                proc.kill()

    def _supervisar(grupo, concurrencia):
        argv = list(WORKER_ARGV) + ["--group", grupo, "--concurrency", str(concurrencia)]
        # backoff arranca en 0.5 y se DUPLICA antes de cada espera — la
        # primera espera real es 1 s, como promete el doc ("1 s → 60 s").
        backoff = 0.5
        while True:
            t0 = time.monotonic()
            proc = None
            with candado:
                if estado["stop"]:
                    return
                try:
                    proc = subprocess.Popen(argv, cwd=ROOT)
                except Exception as e:  # noqa: BLE001 — el web sigue sirviendo igual
                    backoff = min(max(backoff * 2, 1), 60)
                    _log(f"no pude lanzar worker.py ({grupo}): {log_pii.exc(e)} — reintento en {backoff:.0f}s")
                else:
                    estado["procs"][grupo] = proc
            if proc is not None:
                _log(f"worker de cola {grupo} lanzado (pid {proc.pid})")
                code = proc.wait()  # fuera del candado — puede ser horas
                with candado:
                    estado["procs"].pop(grupo, None)
                    if estado["stop"]:
                        return
                if code == 2:
                    # Contrato de worker.py (EXIT_CONFIG): configuración
                    # permanente inválida — reintentar no la arregla y un
                    # loop de reinicios cada 60 s sólo ensucia los logs
                    # (ronda Codex 2026-08-08). El web sigue sirviendo; los
                    # barridos NO corren hasta corregir la config y
                    # redeployar.
                    _log(f"worker {grupo} salió con configuración inválida (exit 2) — "
                         "NO reintento; corregí la config y redeployá")
                    return
                vivio = time.monotonic() - t0
                backoff = 1 if vivio >= 60 else min(max(backoff * 2, 1), 60)
                _log(f"worker {grupo} terminó (exit={code}, vivió {vivio:.0f}s) — reinicio en {backoff:.0f}s")
            for _ in range(max(1, int(backoff))):
                if estado["stop"]:
                    return
                time.sleep(1)

    def _apagar():
        # Bajo el candado: o el supervisor todavía no spawneó (verá stop y
        # no spawnea nunca más), o ya spawneó y registró el hijo (lo vemos
        # acá y lo bajamos). No queda ventana intermedia.
        with candado:
            estado["stop"] = True
            procs = list(estado["procs"].values())
        vivos = [proc for proc in procs if proc.poll() is None]
        if vivos:
            _terminar(vivos)

    atexit.register(_apagar)
    for grupo, concurrencia in grupos:
        threading.Thread(target=_supervisar, args=(grupo, concurrencia),
                         name=f"queue-worker-supervisor-{grupo}", daemon=True).start()
    # Devuelve el hook de apagado (idempotente) — atexit ya lo tiene; los
    # tests lo usan para apagar sin esperar la salida del proceso.
    return _Supervision(_apagar, estado, candado, [g for g, _n in grupos])

