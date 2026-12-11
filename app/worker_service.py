"""worker_service.py — the queue worker as its own service (TURNOS_QUEUE_WORKER=service; the owner,
2026-11-30: «all separate» — the heavy work and the sweeps leave the web's container).

The same image as the web, another command: `python3 -m app.worker_service`. It runs the worker's process
groups (TURNOS_WORKER_GROUPS, default `periodic:1,heavy:2,bulk:1`) under the same supervisor the web uses with
`TURNOS_QUEUE_WORKER=1` (app/worker_supervisor.py); with `service` the web spawns nothing and the two
coordinate through Postgres and the file store alone. Before it starts:

- it refuses (exit 2) unless TURNOS_QUEUE_WORKER=service and the files are in the S3 store
  (TURNOS_FILES_BACKEND=s3): a worker on a disk of its own would read no order and back up nothing;
- it pulls the installation's own packs and their boot keys from the store (core/pack_mirror.py, the web
  publishes them at its start and then every few minutes) and checks the required ones exactly as the web
  does (`data_packs.verify_required_packs`); not there yet or not valid is exit 1, and the platform
  restarts it;
- the backups run here, so its backup recovery key must be the web's: a different fingerprint is exit 2.

`/health` on HOST:PORT (the image's HEALTHCHECK, unchanged) answers 200 while every group's process runs,
503 otherwise, with the groups' state. SIGTERM/SIGINT stops every process within one SIGKILL budget and
exits 0.
"""
import json
import signal
import socket
import sys
import threading

from app.core import log_pii
from app.core import settings

EXIT_TRANSIENT = 1
EXIT_CONFIG = 2


def _log(msg):
    print(f"[worker_service] {msg}", file=sys.stderr, flush=True)


def _preflight():
    """None when the service may start, else its exit code (after one log line)."""
    from app.core import data_packs, pack_mirror, queue_infra
    if queue_infra.worker_mode() != "service":
        _log(f"TURNOS_QUEUE_WORKER={settings.ProcessSettings.current().queue_worker!r}: este servicio sólo corre "
             "con 'service' (y el web con el mismo valor) — configuración inválida (exit 2)")
        return EXIT_CONFIG
    if settings.FilesSettings.current().backend != "s3":
        _log("TURNOS_FILES_BACKEND no es s3: un worker con disco propio no ve los archivos del web — "
             "configuración inválida (exit 2)")
        return EXIT_CONFIG
    try:
        boot = pack_mirror.pull_install_packs()
        data_packs.verify_required_packs()
    except pack_mirror.NotPublished:
        _log("paquetes de la instalación todavía no publicados (o a medio publicar) en el almacén — "
             "el web los publica al arrancar (exit 1)")
        return EXIT_TRANSIENT
    except data_packs.RequiredPackError:
        _log("un paquete requerido (TURNOS_REQUIRED_PACKS) no pasa la verificación en la copia del "
             "almacén (exit 1)")
        return EXIT_TRANSIENT
    except Exception as e:  # noqa: BLE001 — the store down: the platform restarts the service
        _log(f"no pude traer los paquetes de la instalación: {log_pii.exc(e)} (exit 1)")
        return EXIT_TRANSIENT
    # The backups run here: the recovery key must be the web's (fingerprints only, never the key).
    if boot.get("backup_key_id") != pack_mirror.backup_key_id():
        _log("la clave de recuperación de los respaldos de este servicio no es la del web "
             "(TURNOS_BACKUP_RECOVERY_KEY en el entorno de los dos servicios) — configuración inválida (exit 2)")
        return EXIT_CONFIG
    _log(f"paquetes de la instalación: {', '.join(sorted(boot.get('packs') or {})) or 'ninguno propio'}")
    return None


def _health_server(supervision):
    """`/health` on HOST:PORT for the platform's probe: 200 while every group's process runs."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if ":" in settings.ServerSettings.current().host else socket.AF_INET

        def server_bind(self):
            from socketserver import TCPServer
            TCPServer.server_bind(self)  # no reverse DNS at start (worker.py does the same)

    class _Health(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/health":
                code, body = 404, {"ok": False}
            else:
                groups = supervision.alive()
                ok = bool(groups) and all(groups.values())
                code, body = (200 if ok else 503), {"ok": ok, "groups": groups}
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):  # noqa: ANN002 — every probe is not a log line
            pass

    server = settings.ServerSettings.current()
    host = server.host
    httpd = _Server((host, server.port), _Health)
    threading.Thread(target=httpd.serve_forever, name="worker-service-health", daemon=True).start()
    _log(f"salud en http://{host}:{httpd.server_address[1]}/health")
    return httpd


def main():
    stop = threading.Event()
    previous = {sig: signal.signal(sig, lambda *_: stop.set()) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        code = _preflight()
        if code is not None:
            return code
        from app import worker_supervisor
        from app.core import queue_infra
        supervision = worker_supervisor.start(queue_infra.worker_groups(), _log)
        httpd = _health_server(supervision)
        while not stop.wait(1):
            pass
        _log("apagando: SIGTERM a cada proceso del worker")
        supervision()
        httpd.shutdown()
        return 0
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    log_pii.install()
    sys.exit(main())
