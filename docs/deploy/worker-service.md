# The queue worker as its own service, with the file store inside the installation

Generic runbook for Coolify and Railway (2026-12-01). The web app and the queue worker run as two services
of the same image; the patient files live in an S3-compatible store that runs as a third service inside the
installation (SeaweedFS `weed mini`, never a public bucket). Nothing here is specific to one installation.

Why: heavy work (reading an order with the AI, OCR of a masked copy, a lab file) never runs in the web's
process or container, and on Railway a volume attaches to one service only, so the worker cannot share the
web's disk — the files go to the store both services reach.

## What runs where

| Service | Command | Volume | Public domain |
|---|---|---|---|
| web | the image's default (`python3 -m app`) | `/app/data` (as today) | yes |
| worker | `python3 -m app.worker_service` | none | none |
| file store | SeaweedFS `weed mini` | `/data` | none — internal network only |

`TURNOS_QUEUE_WORKER=service` on **both** web and worker: the web then queues the sweeps and the heavy jobs
and spawns no worker; the worker service runs one process per group of `TURNOS_WORKER_GROUPS` (default
`periodic:1,heavy:2,bulk:1`; `bulk` runs the long staff jobs — a translation, a group move, invitations, an
import, the HSI resolver, a patient's zip — so they never hold the slots a patient's order or DNI waits for;
one more Python process: ~100 MB resident idle, measured 2026-12-01, more while a job runs) and restarts each
with backoff. The worker service refuses to start (exit 2) with
any other value, or without `TURNOS_FILES_BACKEND=s3`.

## Step 1 — The file store

A service of its own, from the official image with a **pinned** tag you have tested (for example
`chrislusf/seaweedfs:4.56`; never `latest`), a persistent volume at `/data`, no public domain, and no port
published outside the platform's private network. A compose for Coolify («Docker Compose» resource):

```yaml
services:
  files:
    image: chrislusf/seaweedfs:4.56
    restart: unless-stopped
    environment:
      AWS_ACCESS_KEY_ID: ${FILES_ACCESS_KEY_ID}
      AWS_SECRET_ACCESS_KEY: ${FILES_SECRET}
      S3_BUCKET: turnos-files
      WEED_S3_SSE_KEK: ${FILES_SSE_KEK}
    volumes:
      - files_data:/data
    expose:
      - "8333"
volumes:
  files_data:
```

- The image's default command is `weed mini`: one process with the S3 endpoint on port 8333 and the bucket
  created at start. With an access key set there is no anonymous access.
- `WEED_S3_SSE_KEK` (`openssl rand -hex 32`) is the key that encrypts the objects at rest (SSE-S3). Keep a
  second copy where you keep the backup recovery key ([../operations/backup-and-restore.md](../operations/backup-and-restore.md)):
  without it the volume's objects cannot be read. The full backup holds the files decrypted inside its own
  encrypted archive, so a restore does not need this key.
- The admin UI of `weed mini` binds to loopback unless an admin password is set: leave it so.
- On Railway: an empty service from the same image and tag, the same variables, a volume at `/data`, no
  public networking. Its endpoint is `http://<service>.railway.internal:8333`.

## Step 2 — Files into the store (web still as it is)

On the web service set, and redeploy:

- `TURNOS_FILES_BACKEND=s3`, `TURNOS_FILES_S3_ENDPOINT` (`http://files:8333` on Coolify — the compose
  service name — or the `railway.internal` name), `TURNOS_FILES_S3_BUCKET=turnos-files`,
  `TURNOS_FILES_S3_KEY_ID` and `TURNOS_FILES_S3_SECRET` (the access key above). `TURNOS_FILES_S3_SSE`
  stays at its default (on).

Then, in the web container: `python3 -m app.manage files migrate` (counts only), then the same with
`--apply` (moves what predates the store; it can stop and run again). Take a full backup and its restore
test before you go on (`python3 -m app.manage backup verify --restore-test`).

## Step 3 — The worker service

1. On the web service set `TURNOS_QUEUE_WORKER=service` and redeploy. From now until step 3.3 the queued
   work waits in Postgres; nothing is lost. At its start the web publishes the installation's own packs and
   their boot keys to the store (`packs/`) for the worker.
2. Create the worker service from the same source/image: the **same** environment as the web (Coolify: copy
   the variables; Railway: shared variables), the same `TURNOS_QUEUE_WORKER=service`, start command
   `python3 -m app.worker_service`, no domain, no volume. The image's health check probes `/health` on
   `PORT` there too: the worker service answers 200 while every group's process runs.
   **Restart policy: always.** The service exits 1 while the packs are not in the store yet or the store is
   down, and relies on the platform to start it again: Coolify restarts an application unless it was
   stopped; on Railway set the service's restart policy to «Always» (with «On Failure» it gives up after its
   retry limit).
3. Deploy it. Its log says `paquetes de la instalación: …`, then each group's `worker '…' corriendo
   (colas: …)`. `/health` lists the groups.

Keys that the web keeps in its env file on the volume (`TURNOS_ENV_FILE`, `/app/data/turnos.env`) are not
seen by the worker: the backup recovery key and the old keys' secret go in **both** services' environment
(the panel refuses to save them while `TURNOS_QUEUE_WORKER=service`). The worker compares its key's
fingerprint with the web's (published with the packs, never the key) and refuses to start (exit 2) when
they differ. The pack keys travel with the packs: the worker's `TURNOS_PRIVATE_PACKS_DIR` is always its own
copy, and `TURNOS_REQUIRED_PACKS` / `PACK_CHAIN` come from the web unless the worker's environment sets them
to a non-empty value. The web publishes at its start, retries while the store is down, and looks again
every 10 minutes; a worker that started before a pack changed takes the new one at its next start.

## Health and logs

- web: `/health` as always; the worker never makes it unhealthy.
- worker: `/health` on its `PORT` — 200 with `{"groups": {"periodic": true, "heavy": true}}`; 503 names the
  group that is down. Each process also has its loopback health port (`TURNOS_WORKER_HEALTH_PORT`, +1 for
  `heavy`).
- A worker that cannot fetch the packs (the web not deployed yet, the store down) exits 1 and the platform
  restarts it; a wrong mode or a local file store exits 2 with the reason in one line.

## Rollback

- Worker only: set `TURNOS_QUEUE_WORKER=1` on the web and redeploy it (it spawns its own worker processes
  again), then stop the worker service. The files stay in the store; the web reads them there.
- Heavy jobs back into the request without touching the services: `TURNOS_WORKER_GROUPS=periodic:1` on both.

## See also

- [coolify-reference.md](coolify-reference.md) — the base Coolify walkthrough.
- [../architecture/deploy.md](../architecture/deploy.md) — the worker topology and its flags.
