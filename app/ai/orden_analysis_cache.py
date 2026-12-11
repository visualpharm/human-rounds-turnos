"""Bounded, content-addressed cache for expensive referral AI reads.

The cache contains only the structured AI result — never an uploaded file, token, account id or request
metadata — but that result is what was read off the order, so it CAN hold the patient's name, DNI and
what the order asks for: personal data, kept 24 hours at most, removed by an erasure with the person's
order (`forget_order`), and never in a backup. A caller still gets a fresh pending token and file, and
account-specific reconciliation runs again. The key includes the document bytes, selected service and
analysis contract.

Kept in core/file_store under `cache/orden-analysis/` (2026-11-30): the reading job runs in the queue
worker and the reprocess in the web, so both read the same cache. With the local store the files live in
`TURNOS_ORDEN_ANALYSIS_CACHE_DIR`, else a private folder of the system's temporary directory — never the
code tree nor the backed-up data volume. Redis is not a runtime dependency. Bounded in count.
"""

import copy
import hashlib
import json
import os
import tempfile
import time

from app.core import config
from app.core import file_store


_FORMAT = "orden-analysis-cache-v1"
_DEFAULT_TTL_SECONDS = 24 * 60 * 60
_DEFAULT_MAX_ENTRIES = 512
_KEY_LEN = 64


def _root():
    configured = str(config.get("TURNOS_ORDEN_ANALYSIS_CACHE_DIR", "") or "").strip()
    if configured:
        return configured
    return os.path.join(tempfile.gettempdir(), "hr-orden-analysis-cache")


def _area():
    return file_store.Area("cache/orden-analysis/", _root)


def _bounded_int(name, default, minimum, maximum):
    try:
        value = int(config.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _ttl_seconds():
    return _bounded_int("TURNOS_ORDEN_ANALYSIS_CACHE_TTL_SECONDS", _DEFAULT_TTL_SECONDS,
                        60, 7 * 24 * 60 * 60)


def _max_entries():
    return _bounded_int("TURNOS_ORDEN_ANALYSIS_CACHE_MAX_ENTRIES", _DEFAULT_MAX_ENTRIES,
                        1, 4096)


def key_for(orden_bytes, orden_mime, servicio_id, analysis_contract):
    """Opaque SHA-256 key. No original filename or patient data is retained."""
    digest = hashlib.sha256()
    for part in (_FORMAT, str(orden_mime or "").lower().strip(), str(servicio_id or "").strip(),
                 str(analysis_contract or "")):
        digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    digest.update(bytes(orden_bytes or b""))
    return digest.hexdigest()


def _name(key):
    if not isinstance(key, str) or len(key) != _KEY_LEN or any(c not in "0123456789abcdef" for c in key):
        return None
    return f"{key}.json"


def _is_cacheable(ai_json):
    if not isinstance(ai_json, dict):
        return False
    # Temporary provider failures must not become durable cache entries.
    if ai_json.get("verdict") in {"pendiente_ia", "revision_manual"}:
        return False
    if not ai_json.get("pases"):
        return False
    return str(ai_json.get("modelo") or "") != "fake"


def get(key, now=None):
    """Return a detached cached AI result, or ``None`` when absent/expired."""
    name = _name(key)
    if not name:
        return None
    now = time.time() if now is None else now
    try:
        payload = json.loads(_area().get(name))
        if payload.get("format") != _FORMAT or payload.get("key") != key:
            return None
        if now - float(payload.get("created") or 0) > _ttl_seconds():
            _area().delete(name)
            return None
        result = payload.get("ai")
        if not _is_cacheable(result):
            return None
        return copy.deepcopy(result)
    except (OSError, ValueError, TypeError, AttributeError, file_store.Missing):
        return None


def put(key, ai_json, now=None):
    """Best-effort private write. Returns whether a cacheable result was kept."""
    name = _name(key)
    if not name or not _is_cacheable(ai_json):
        return False
    now = time.time() if now is None else now
    try:
        if isinstance(file_store.store(), file_store.LocalStore):
            os.makedirs(_root(), mode=0o700, exist_ok=True)
            os.chmod(_root(), 0o700)
        # Cached results must never be interpreted as the cost of this upload.
        result = copy.deepcopy(ai_json)
        result["costo_usd"] = 0.0
        payload = {"format": _FORMAT, "key": key, "created": now, "ai": result}
        _area().put(name, json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                    "application/json")
        cleanup(now)
        return True
    except (OSError, TypeError, ValueError):
        return False


def forget(key):
    """Removes the entry under `key` (an erasure); a missing one is not an error."""
    name = _name(key)
    if name:
        _area().delete(name)


def cleanup(now=None):
    """Remove expired entries and cap storage by least-recently-written files."""
    now = time.time() if now is None else now
    try:
        area = _area()
        entries = []
        for name, when in area.entries():
            if not name.endswith(".json") or _name(name[:-5]) is None:
                continue
            try:
                if when and now - when > _ttl_seconds():
                    area.delete(name)
                else:
                    entries.append((when, name))
            except OSError:
                continue
        for _when, name in sorted(entries)[:-_max_entries()]:
            try:
                area.delete(name)
            except OSError:
                pass
    except OSError:
        pass
