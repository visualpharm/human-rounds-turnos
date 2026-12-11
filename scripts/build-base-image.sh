#!/usr/bin/env bash
# Builds the `base` stage of the Dockerfile (Python, apt packages, requirements)
# and pushes it to the registry the two test sites pull from. Run it when
# requirements.txt, scripts/base-packages.txt or the Python pin change, or to
# pick up system security updates — never on an ordinary deploy.
#
#   scripts/build-base-image.sh                  build and push with local docker
#   TURNOS_BASE_BUILD_HOST=<ssh host> scripts/build-base-image.sh
#                                                same, on that host over SSH
#   scripts/build-base-image.sh --tag            only print the tag
#   TURNOS_BASE_IMAGE_REPO=turnos-base TURNOS_BASE_PUSH=0 scripts/build-base-image.sh
#                                                local image, no registry
#
# The tag is <first 12 of sha256 over requirements.txt + scripts/base-packages.txt
# + the PYTHON_IMAGE line of the Dockerfile>, so one input set is one tag and
# tests/test_dockerfile_layers.py can tell a stale pin from a fresh one. The
# last line of output is the pinned reference (tag@digest): write it to
# scripts/base-image.ref and set it as the build variable BASE_IMAGE of the
# Coolify apps (docs/architecture/deploy.md). Docker on the build host must
# already be logged in to the registry; this script never reads a credential.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO="${TURNOS_BASE_IMAGE_REPO:-registry.brieflysites.com/turnos-base}"
HASH="$( { cat requirements.txt scripts/base-packages.txt; grep -F 'ARG PYTHON_IMAGE=' Dockerfile; } | shasum -a 256 | cut -c1-12)"
IMAGE="${REPO}:${HASH}"

if [[ "${1:-}" == "--tag" ]]; then echo "$HASH"; exit 0; fi

run() {
  if [[ -n "${TURNOS_BASE_BUILD_HOST:-}" ]]; then
    ssh -o BatchMode=yes "$TURNOS_BASE_BUILD_HOST" "$@"
  else
    "$@"
  fi
}

# The context is the three files the stage reads, sent as a tar on stdin
# together with the Dockerfile; no repository checkout travels.
CTX="$(mktemp)"
trap 'rm -f "$CTX"' EXIT
tar -cf "$CTX" Dockerfile requirements.txt scripts/base-packages.txt
run nice docker build --platform linux/amd64 --pull=false --target base -t "$IMAGE" - < "$CTX"
if [[ "${TURNOS_BASE_PUSH:-1}" == "0" ]]; then echo "$IMAGE"; exit 0; fi
# The digest is read from the push output: `docker inspect --format` loses its
# quotes over ssh.
PUSHED="$(run docker push "$IMAGE" | tee /dev/stderr)"
DIGEST="$(printf '%s\n' "$PUSHED" | sed -n 's/.*digest: \(sha256:[0-9a-f]*\).*/\1/p' | tail -1)"
if [ -z "$DIGEST" ]; then
  echo "build-base-image: the push printed no digest; not printing a reference" >&2
  exit 1
fi
# A garbage collection of the registry once left the tag in place and deleted
# the child manifests and layers under it (2026-12): the push looked fine and
# the next pull failed. The check runs on the registry host, only when the
# build host is that host; a failure fails the build.
if [[ -n "${TURNOS_BASE_BUILD_HOST:-}" ]]; then
  run registry-integrity /data/build-registry/data/docker/registry/v2 "$(basename "$REPO")" >&2 \
    || { echo "build-base-image: registry-integrity failed for $(basename "$REPO")" >&2; exit 1; }
fi
echo "${IMAGE}@${DIGEST}"
