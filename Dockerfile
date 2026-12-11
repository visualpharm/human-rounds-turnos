# Human Rounds — native FastAPI/uvicorn transport; the stdlib server is retired.
# Production and demo both require TURNOS_ASGI=1;
# see asgi_main.py and docs/architecture/deploy.md. The auth layer adds
# itsdangerous/pyotp/webauthn/cryptography: all four install standard manylinux
# wheels on this image (`python:3.12-slim`, x86_64/arm64), with no new system
# library.
#
# Two parts, so a deploy ships only what changed (docs/decisions/2026-12.md,
# "Imagen base"):
#
#  1. `base` — the system and Python layer: Python, the apt packages
#     (scripts/base-packages.txt) and requirements.txt. It changes only with
#     those two files. This file builds it inline, so the DEFAULT build is
#     self-contained (it needs nothing but Docker Hub): that is what the
#     municipality's build of salud.pinamar.gob.ar does, from the repository
#     alone, with no access to our registry.
#     Our two test sites do not rebuild it: scripts/build-base-image.sh builds
#     it once on the build server, pushes it, and the Coolify apps set the
#     build variable BASE_IMAGE to its reference pinned by digest
#     (scripts/base-image.ref holds the reference; a test ties it to the two
#     files above). BuildKit skips a stage nothing uses, so with BASE_IMAGE set
#     the inline stage costs nothing.
#  2. The application, laid out by how often each thing changes — heavy and
#     rarely touched first, the code last. A COPY layer is rebuilt only when
#     its own files change, so an ordinary code commit pulls the code layer and
#     nothing else. There is deliberately no RUN after the base: the platform
#     injects a different `ARG` list into each app's build, and a RUN would
#     take it into its cache key and into `docker history`. tests/test_dockerfile_layers.py
#     keeps every tracked path in exactly one place.
ARG BASE_IMAGE=base
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

FROM ${PYTHON_IMAGE} AS base
WORKDIR /app

# poppler-utils converts referral PDFs to PNG before model processing; ffmpeg
# handles the bounded voice preprocessing path; tesseract (spa + eng) is the
# local OCR that blacks out the patient's data before a scan goes to an
# external AI (app/core/scan_mask.py); postgresql-client is for the backups.
# The list lives in scripts/base-packages.txt so the base image's tag can hash it.
COPY scripts/base-packages.txt /tmp/base-packages.txt
RUN apt-get update \
 && xargs -a /tmp/base-packages.txt apt-get install -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* /tmp/base-packages.txt

# Postgres, referral-image normalization before model processing, and segno
# for intake door-poster QR codes. requirements.txt is the single pinned
# dependency source for Docker and CI.
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# /app/data is the container's persistent volume (runtime): uploads
# (data/ordenes), the install-owned packs the first-run wizard scaffolds
# (data/packs — see docs/architecture/setup-wizard.md), and the installation's
# CANONICAL config. It survives an image rebuild PROVIDED the deploy mounts a
# volume over /app/data — docker-compose.yml does (app_data:/app/data) and
# Coolify must be configured the same way; the ops repo humanrounds-pinamar is
# where that configuration is attested.
RUN mkdir -p /app/data /app/data/ordenes /app/logs

FROM ${BASE_IMAGE} AS runtime
WORKDIR /app

# Heavy media, one layer per directory, rarely touched. The humor images are
# ~24 MB and nearly never change.
COPY static/humor /app/static/humor
COPY static/consejos /app/static/consejos
COPY static/fonts /app/static/fonts
COPY static/brand /app/static/brand
COPY static/icons /app/static/icons
COPY static/animals /app/static/animals

# The data pack (packs/, plus webdata/ for legacy installs using
# TURNOS_WEBDATA_DIR) ships baked into the image — see
# docs/architecture/data-packs.md. The app never writes install-owned packs
# here: setup._scaffold_pack puts them in data/packs (the volume), not packs/
# (the image), precisely so they survive a rebuild.
COPY packs /app/packs
COPY vendor /app/vendor
COPY extensions /app/extensions
COPY locales /app/locales

# The code: what an ordinary commit changes. Everything else tracked at the
# root is documentation, tests or tooling that never runs in the container
# (.dockerignore).
COPY static/platform /app/static/platform
COPY static/root /app/static/root
COPY static/vendor /app/static/vendor
COPY static/islands /app/static/islands
COPY static/animations /app/static/animations
COPY static/*.* /app/static/
COPY alembic /app/alembic
COPY templates /app/templates
COPY scripts /app/scripts
COPY app /app/app
COPY webdata /app/webdata
COPY alembic.ini asgi_main.py manage.py worker.py LICENSE CHANGELOG.md README.md package.json .env.example /app/

# The build's git commit. At runtime Coolify sets SOURCE_COMMIT in the
# container's environment, which wins over this default; the build argument
# (when the platform passes it or a manual build gives it) is the fallback and
# the image label. `/health` answers it as "version" (app/core/version.py,
# "unknown" without it). Last on purpose: it changes with every commit and
# must never invalidate a layer above it. Railway injects
# RAILWAY_GIT_COMMIT_SHA at runtime, read the same way.
ARG SOURCE_COMMIT
ENV SOURCE_COMMIT=${SOURCE_COMMIT}
LABEL org.opencontainers.image.revision=${SOURCE_COMMIT}

# TURNOS_ENV_FILE is the SINGLE effective .env path that config._env_path()
# consults (never an overlay, never a fallback to a second file). The image
# default points it ON THE VOLUME — /app/data/turnos.env — so the boot keys
# the installer writes (TURNOS_PRIVATE_PACKS_DIR / TURNOS_REQUIRED_PACKS /
# PACK_CHAIN, via config.save_env_keys) survive a redeploy like the
# install-owned packs do. Without this, those keys were written to
# config.ENV_PATH (/app/.env), which .dockerignore EXCLUDES from the image —
# so save_env_keys created it at RUNTIME in the ephemeral container filesystem,
# and the next build wiped it: the pack was on the volume but unreachable
# (validate-private, resolve-public).
#
# This is an image DEFAULT: an explicit override in the process (compose
# `environment:`, Coolify env, `docker run -e`) always wins, and direct local
# development through `asgi_main.py` without TURNOS_ENV_FILE reads the checkout
# .env as before — see app/core/config.py and docs/architecture/deploy.md.
ENV HOST=0.0.0.0 \
    PORT=7700 \
    TURNOS_ASGI=1 \
    PYTHONUNBUFFERED=1 \
    TURNOS_ENV_FILE=/app/data/turnos.env

EXPOSE 7700

# Liveness for the orchestrator (Docker, Coolify, Traefik): without it the
# container is reported "running" with health unknown, and a deploy swaps the
# old container out before knowing the new one answers. `/health` is
# process-up only — no database, exempt from the site Basic-Auth gate — so a
# down Postgres never takes the container out of rotation. The probe follows
# HOST (scripts/healthcheck.py): Coolify binds 0.0.0.0, Railway binds :: and
# there 127.0.0.1 is refused. Tolerant on purpose: five consecutive
# misses (~50 s) before "unhealthy", and the boot's schema check is covered by
# the start period.
HEALTHCHECK --interval=10s --timeout=5s --start-period=90s --retries=5 \
  CMD ["python3", "/app/scripts/healthcheck.py"]

# Production and demo require TURNOS_ASGI=1. Clearing it refuses startup;
# there is no same-revision legacy rollback. The entrypoint is the application
# package (app/asgi_main.py); `python3 asgi_main.py` keeps working through the
# root shim until no installation starts it that way (docs/LAYOUT.md).
CMD ["python3", "-m", "app"]
