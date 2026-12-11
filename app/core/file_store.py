"""file_store.py — the one place patient files are kept.

The owner's rules (2026-11-30): files are never kept in Postgres, and the web and a separate worker
service reach the same files, inside the installation. A file is named by a KEY, a relative name with
no personal data in it (`ordenes/<request id>.<ext>`, `lab/<upload id>.<ext>`); the database holds the
key, never a path or the bytes.

Two backends, one contract (`tests/test_file_store.py`):

- `LocalStore` — the data volume (`<checkout>/data`), the default: tests, development, and an
  installation that has no store yet keep working as before.
- `S3Store` — an S3-compatible server inside the installation (SeaweedFS on Railway and Coolify,
  docs/decisions 2026-11-30). It speaks through `core.backup_s3`'s transport with its own policy:
  plain HTTP only on internal names (`*.railway.internal`, a compose service name, loopback),
  not stopped by `TURNOS_OUTBOUND_KILL` (the store is not outbound traffic, and the worker arms the
  switch itself), not under `core.backup_lock` (that lock is about backups; retention and erasure
  must delete patient files). Every object is written with SSE-S3 unless `TURNOS_FILES_S3_SSE=0`.

`store()` picks the backend from `core.settings.FilesSettings` (`TURNOS_FILES_*`). Programs that run
pdftoppm or tesseract on a file take `local_copy(key)`: a temporary file that is removed when the
block ends.
"""
import contextlib
import ipaddress
import os
import re
import tempfile
import urllib.parse
from pathlib import Path

from app.core import backup_s3
from app.core import paths
from app.core import settings

_KEY = re.compile(r"[A-Za-z0-9_~-][A-Za-z0-9._~-]*(/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*")

# The short-lived areas: a file kept only until a background job takes it (minutes), then removed by the
# job, a sweep after an hour taking what a job never took. They are never backed up — with S3 they are
# not among ops/files_backup.PREFIXES; with the local store they stay on the data volume (a job queued
# before a deploy still finds its file) and both backups skip them by name (ops/data_backups,
# ops/backup_archive). tests/test_transient_areas.py pins the three.
TRANSIENT = (
    "dni/",
    "voz/",
    "whatsapp/",
    "imports/",
    "exports/",
    "fotos-subidas/",
    "gravatar/",
    "retratos-subidos/",
)


class Missing(LookupError):
    """No file under that key."""


class Misconfigured(ValueError):
    """TURNOS_FILES_* do not describe a usable store (no value in the message)."""


class Unavailable(OSError):
    """The store did not answer, or refused (no URL, credential or body in the message). An OSError,
    so the callers that already survive a disk error survive the store being down the same way."""


@contextlib.contextmanager
def _transport():
    try:
        yield
    except backup_s3.S3Error as exc:
        raise Unavailable(str(exc)) from None


def check_key(key):
    """`key` if it is a safe relative name (segments of letters, digits and `._~-`, none starting with a
    dot — a token of `secrets.token_urlsafe` may start with `-` or `_` —, no empty segment), else
    ValueError — before any I/O."""
    if not isinstance(key, str) or not _KEY.fullmatch(key) or ".." in key.split("/"):
        raise ValueError("Unsafe file key")
    return key


def _check_prefix(prefix):
    if prefix:
        check_key(prefix.rstrip("/"))
    return prefix


def validate_endpoint(endpoint):
    """`endpoint` if usable by the store: HTTPS anywhere, or plain HTTP to a name that only exists inside
    the installation — loopback, `*.railway.internal`, or a one-label service name (no IP literal).
    No credentials, path, query or fragment."""
    p = urllib.parse.urlsplit(endpoint or "")
    if (p.scheme not in ("http", "https") or not p.hostname or p.username or p.password
            or p.query or p.fragment or p.path not in ("", "/")):
        raise ValueError("Use an S3 endpoint without credentials, path, query or fragment")
    try:
        p.port
    except ValueError:
        raise ValueError("Invalid S3 endpoint port") from None
    if p.scheme == "http" and not _internal(p.hostname):
        raise ValueError("Plain HTTP only to a name inside the installation")
    return endpoint.rstrip("/")


def _internal(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    return host == "localhost" or host.endswith(".railway.internal") or "." not in host


FILES = backup_s3.Policy(validate=validate_endpoint, outbound_guard=False, backup_lock=False, test_seam=False)


class LocalStore:
    """Files under `root`, one file per key."""

    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        return self.root / check_key(key)

    def put(self, key, data, mime=None):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".put-")
        completed = False
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            os.replace(tmp, path)
            completed = True
        finally:
            if not completed:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
                self._prune(path)

    def get(self, key):
        try:
            return self._path(key).read_bytes()
        except (FileNotFoundError, IsADirectoryError):
            raise Missing(key) from None

    def exists(self, key):
        return self._path(key).is_file()

    def delete(self, key):
        path = self._path(key)
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        self._prune(path)

    def _prune(self, path):
        """A folder a key leaves empty goes too (an account's, a photo version's), up to the root."""
        for parent in path.parents:
            if parent == self.root or self.root not in parent.parents:
                break
            try:
                parent.rmdir()
            except OSError:
                break

    def keys(self, prefix=""):
        base = self.root / _check_prefix(prefix).rstrip("/") if prefix else self.root
        if not base.is_dir():
            return
        for path in sorted(base.rglob("*")):
            if path.is_file() and not path.name.startswith("."):
                key = path.relative_to(self.root).as_posix()
                if key.startswith(prefix):
                    yield key

    def entries(self, prefix=""):
        """(key, last modified as epoch seconds) under `prefix`."""
        for key in self.keys(prefix):
            try:
                yield key, (self.root / key).stat().st_mtime
            except OSError:
                continue

    @contextlib.contextmanager
    def local_copy(self, key):
        with _temporary(key) as tmp:
            tmp.write_bytes(self.get(key))
            yield tmp

    def download(self, key, target):
        """Writes the file under `key` to the path `target` (the backup's staging copy)."""
        Path(target).write_bytes(self.get(key))


class S3Store:
    """Files as objects of one bucket of an S3-compatible server inside the installation."""

    def __init__(self, endpoint, bucket, key_id, secret, region="auto", *, sse=True):
        self.client = backup_s3.S3(endpoint, bucket, key_id, secret, region, policy=FILES)
        self.sse = sse

    def put(self, key, data, mime=None):
        extra = {}
        if mime:
            extra["Content-Type"] = mime
        if self.sse:
            extra["x-amz-server-side-encryption"] = "AES256"
        with _transport():
            self.client.request("PUT", check_key(key), data=bytes(data), extra=extra or None)

    def get(self, key):
        with self.local_copy(key) as tmp:
            return tmp.read_bytes()

    def exists(self, key):
        try:
            self.client.request("HEAD", check_key(key))
        except backup_s3.S3Error as exc:
            if exc.status == 404:
                return False
            raise Unavailable(str(exc)) from None
        return True

    def delete(self, key):
        try:
            self.client.request("DELETE", check_key(key))
        except backup_s3.S3Error as exc:
            if exc.status != 404:
                raise Unavailable(str(exc)) from None

    def keys(self, prefix=""):
        with _transport():
            rows = list(self.client.list(_check_prefix(prefix)))
        for row in rows:
            yield row["key"]

    def entries(self, prefix=""):
        """(key, last modified as epoch seconds; 0 when the server did not say) under `prefix`."""
        import datetime as dt
        with _transport():
            rows = list(self.client.list(_check_prefix(prefix)))
        for row in rows:
            try:
                when = dt.datetime.fromisoformat(row.get("modified", "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                when = 0.0
            yield row["key"], when

    def download(self, key, target):
        """Writes the object under `key` to the path `target` (the backup's staging copy)."""
        try:
            self.client.request("GET", check_key(key), output=target)
        except backup_s3.S3Error as exc:
            if exc.status == 404:
                raise Missing(key) from None
            raise Unavailable(str(exc)) from None

    @contextlib.contextmanager
    def local_copy(self, key):
        check_key(key)
        with _temporary(key) as tmp:
            try:
                self.client.request("GET", key, output=tmp)
            except backup_s3.S3Error as exc:
                if exc.status == 404:
                    raise Missing(key) from None
                raise Unavailable(str(exc)) from None
            yield tmp


@contextlib.contextmanager
def _temporary(key):
    """A private temporary file with the key's extension (pdftoppm and tesseract look at it)."""
    suffix = Path(key).suffix
    fd, name = tempfile.mkstemp(prefix="hr-file-", suffix=suffix)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


class Area:
    """The files of one kind, by NAME (relative to the kind): with the local store they are files of
    `local_dir()` — a callable, so a test that points the module's directory elsewhere is followed; with
    S3 they are the objects under `prefix`. `key(name)` is the store-wide key (`purged_files`, backups)."""

    def __init__(self, prefix, local_dir):
        self.prefix = _check_prefix(prefix)
        self._local_dir = local_dir

    def _at(self):
        st = store()
        if isinstance(st, LocalStore):
            return LocalStore(self._local_dir()), ""
        return st, self.prefix

    def key(self, name):
        return check_key(self.prefix + name)

    def put(self, name, data, mime=None):
        st, prefix = self._at()
        st.put(check_key(prefix + name), data, mime)

    def get(self, name):
        st, prefix = self._at()
        return st.get(check_key(prefix + name))

    def exists(self, name):
        st, prefix = self._at()
        return st.exists(check_key(prefix + name))

    def delete(self, name):
        st, prefix = self._at()
        st.delete(check_key(prefix + name))

    def names(self, sub=""):
        """The names under `sub` (a relative prefix ending in "/", or ""), sorted."""
        st, prefix = self._at()
        return sorted(k[len(prefix):] for k in st.keys(prefix + sub))

    def entries(self):
        """(name, last modified as epoch seconds) of every file of the kind."""
        st, prefix = self._at()
        return [(k[len(prefix):], when) for k, when in st.entries(prefix)]


def store():
    """The store this process uses, from `TURNOS_FILES_*` (core.settings.FilesSettings)."""
    cfg = settings.FilesSettings.current()
    if cfg.backend == "local":
        return LocalStore(paths.project_path("data"))
    if cfg.backend != "s3":
        raise Misconfigured("TURNOS_FILES_BACKEND must be local or s3")
    if not all((cfg.s3_endpoint, cfg.s3_bucket, cfg.s3_key_id, cfg.s3_secret)):
        raise Misconfigured("TURNOS_FILES_BACKEND=s3 needs TURNOS_FILES_S3_ENDPOINT, _BUCKET, _KEY_ID and _SECRET")
    try:
        return S3Store(cfg.s3_endpoint, cfg.s3_bucket, cfg.s3_key_id, cfg.s3_secret, cfg.s3_region,
                       sse=cfg.s3_sse)
    except ValueError as exc:
        raise Misconfigured(str(exc)) from None
