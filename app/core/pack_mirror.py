"""pack_mirror.py — the installation's own packs, through the file store, for a worker that runs as its own
service (TURNOS_QUEUE_WORKER=service; the owner, 2026-11-30: «all separate»).

The install-owned packs (`data_packs.install_packs_dir()`: a scaffolded town, a private pack) live on the
web's volume and the boot keys that name them (TURNOS_REQUIRED_PACKS, PACK_CHAIN) in its env file; a worker
service has neither. So the web publishes them under `packs/` of the file store — one tar per pack and
generation, `<pack>-<digest>.tar` named by the SHA-256 of its INVENTORY.json and written only when that
changed, then `boot.json` naming each pack's digest, those two keys and the fingerprint of the backup
recovery key — and the worker service pulls them into a directory of its own before it starts, pointing
TURNOS_PRIVATE_PACKS_DIR at it. A pulled pack must carry the inventory `boot.json` names (else the pull is
"not published yet" and the service retries), and `data_packs.verify_required_packs()` then checks the copy
exactly as the web checks the original (the inventory's sizes and SHA-256, no symlinks). Earlier tars stay
(packs change rarely; a worker pulling an older `boot.json` still finds its generation).

Only with the S3 store: with the local one there is no second service to feed. Nothing here is a secret —
the backup keys of the env file never leave it (core/managed_secrets.py).
"""
import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile

from app.core import config, data_packs, file_store, paths, settings

# The local directory only answers a local store, which never publishes (`_s3`).
_AREA = file_store.Area("packs/", lambda: paths.project_path("data", "packs-mirror"))
_BOOT = "boot.json"
_INVENTORY = "INVENTORY.json"


class NotPublished(RuntimeError):
    """The store holds no packs of the installation yet (the web publishes them at its start)."""


def _s3():
    return settings.FilesSettings.current().backend == "s3"


def _own_packs(root):
    """The install-owned packs under `root`: directories with a pack.json and an inventory."""
    if not root or not os.path.isdir(root):
        return []
    return [name for name in sorted(os.listdir(root))
            if not name.startswith(".")
            and os.path.isfile(os.path.join(root, name, "pack.json"))
            and os.path.isfile(os.path.join(root, name, _INVENTORY))]


def _boot_key(name):
    """A boot key as this process sees it: its environment, then the effective env file — never the DB."""
    value = os.environ.get(name)
    if value is None:
        value = config.dotenv_values().get(name)
    return (value or "").strip()


def _tar(directory):
    """The pack as a deterministic tar: regular files and directories only, sorted, no owners or times."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for current, dirs, names in os.walk(directory, followlinks=False):
            dirs.sort()
            for name in sorted(names):
                path = os.path.join(current, name)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                rel = os.path.relpath(path, directory).replace(os.sep, "/")
                info = tarfile.TarInfo(rel)
                info.size, info.mode, info.mtime = os.path.getsize(path), 0o644, 0
                with open(path, "rb") as f:
                    tar.addfile(info, f)
    return buf.getvalue()


def _read_boot():
    try:
        return json.loads(_AREA.get(_BOOT))
    except file_store.Missing:
        return None


def _tar_name(pack_id, digest):
    return f"{pack_id}-{digest[:16]}.tar"


def backup_key_id():
    """The fingerprint of the backup recovery key this process sees (never the key), or None."""
    from app.core import backup_settings
    return backup_settings.key_status().get("fingerprint")


def publish_install_packs():
    """The web's side (at its start, then every few minutes): every install-owned pack whose inventory
    changed goes to the store, then `boot.json`. Returns how many objects were written (0: nothing
    changed, or no S3 store)."""
    if not _s3():
        return 0
    root = data_packs.install_packs_dir()
    packs = {}
    for pack_id in _own_packs(root):
        with open(os.path.join(root, pack_id, _INVENTORY), "rb") as f:
            packs[pack_id] = hashlib.sha256(f.read()).hexdigest()
    boot = {"packs": packs, "TURNOS_REQUIRED_PACKS": (settings.InstallationSettings.current().required_packs or "").strip(),
            "PACK_CHAIN": _boot_key("PACK_CHAIN"), "backup_key_id": backup_key_id()}
    before = _read_boot() or {}
    written = 0
    for pack_id, digest in packs.items():
        if (before.get("packs") or {}).get(pack_id) != digest or not _AREA.exists(_tar_name(pack_id, digest)):
            _AREA.put(_tar_name(pack_id, digest), _tar(os.path.join(root, pack_id)), "application/x-tar")
            written += 1
    if boot != before:
        _AREA.put(_BOOT, json.dumps(boot, sort_keys=True).encode("utf-8"), "application/json")
        written += 1
    return written


def _extract(data, dest):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r") as tar:
        for member in tar.getmembers():
            if not (member.isfile() or member.isdir()):
                raise ValueError("pack archive holds a link or a special file")
        tar.extractall(dest, filter="data")


def pull_install_packs(dest=None):
    """The worker service's side, before it starts: the published packs into `dest` (a directory of its
    own, outside the data directory, replaced whole) and the boot keys into this process's environment:
    TURNOS_PRIVATE_PACKS_DIR always becomes `dest`; TURNOS_REQUIRED_PACKS and PACK_CHAIN are taken from the
    web unless the service's own environment sets them non-empty. Returns `boot.json` as published (the
    pack digests, the keys, the backup key's fingerprint). NotPublished when the web has not published yet,
    or a pack is not the generation `boot.json` names."""
    if not _s3():
        raise NotPublished("the worker service needs the S3 file store (TURNOS_FILES_BACKEND=s3)")
    boot = _read_boot()
    if boot is None:
        raise NotPublished("no install packs in the store yet")
    dest = dest or os.path.join(tempfile.gettempdir(), "turnos-install-packs")
    staging = tempfile.mkdtemp(prefix=".packs-", dir=os.path.dirname(dest) or None)
    done = False
    try:
        for pack_id, digest in sorted((boot.get("packs") or {}).items()):
            target = os.path.join(staging, pack_id)
            os.makedirs(target)
            try:
                _extract(_AREA.get(_tar_name(pack_id, digest)), target)
            except file_store.Missing:
                raise NotPublished(f"pack {pack_id!r} of this generation is not in the store") from None
            with open(os.path.join(target, _INVENTORY), "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != digest:
                    raise NotPublished(f"pack {pack_id!r} is not the generation boot.json names")
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(staging, dest)
        done = True
    finally:
        if not done:
            shutil.rmtree(staging, ignore_errors=True)
    os.environ["TURNOS_PRIVATE_PACKS_DIR"] = dest
    for key in ("TURNOS_REQUIRED_PACKS", "PACK_CHAIN"):
        if boot.get(key) and not os.environ.get(key):
            os.environ[key] = boot[key]
    return boot
