"""ai_client.py — single AI inference HTTP call path for every AI caller.

Before this module, four call sites (`ai_referral.py`, `chat_agent.py`,
`prompts.py`, `ocr_dni.py` — the last one reuses ai_referral's) each opened
their own `urllib.request` to OpenRouter with their own headers/body shape.
This module owns ONLY the wire-level POST + the backup-key failover; each
caller keeps building its own request body (different `response_format`,
`max_tokens`, `tools`, `X-Title`) and its own model-level fallback (the
":free" model ai_referral/ocr_dni retry when the paid one has no readings —
that stays where it is, it's a MODEL choice, not a transport concern).

Backup key failover (the product owner's item 6, 2026-07-30): OpenRouter keys carry a
spend cap; when the active key hits it, OpenRouter answers 402 ("requires
balance") or 403 ("Key limit exceeded"). Those two codes — and ONLY those —
are worth retrying with a second key (`OPENROUTER_API_KEY_BACKUP`, admin-
settable via config.py same as the primary). Everything else that ai_health
already treats as "the service is down" (401/408/409/429/5xx, timeouts,
network) would fail the SAME way on a second key, so it is not retried here
— that stays ai_health's job to detect and degrade gracefully.

Sticky active key (avoids double-hitting a dead key on every single call):
once a call proves the primary is out of quota, subsequent calls go straight
to the backup for `_STICKY_TTL` seconds instead of re-trying the primary
first every time. After the TTL, the primary is tried again (a daily cap
resets at some point; there's no cheaper way to notice than trying).

TURNOS_FAKE_AI short-circuits stay in each caller (they return BEFORE even
building a request body, since the shapes differ) — this module is only ever
reached with a real network call in mind.
"""

import ipaddress
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from app.core import ai_policy, config

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_PROFILES = frozenset({"cloud_shared", "hosted_jurisdiction", "self_hosted_vllm"})

# 402 "requires at least $X in balance" / 403 "Key limit exceeded" — the
# KEY's own quota/auth, worth trying a second key. Broader outage codes
# (429/5xx/etc) are ai_health's "service is down" concern, not a key switch.
_KEY_FAILOVER_CODES = frozenset({402, 403})

_STICKY_TTL = 300.0  # 5 min

# A provider rate limit or a 5xx is usually gone in seconds: the call waits and retries on the same key before
# giving up (the callers' health accounting sees only the final outcome). Emptied in tests.
_RETRY_CODES = frozenset({429, 500, 502, 503, 504})
_RETRY_DELAYS = (1.0, 3.0)
_RETRY_AFTER_CAP = 5.0  # a provider's Retry-After is honoured up to this many seconds
_sleep = time.sleep

# OpenRouter's provider routing for the shared cloud profile (TURNOS_AI_PROVIDER_PIN, on unless 0): only
# Google Vertex serves the request, OpenRouter never falls back to another provider, only endpoints with
# zero data retention, and none that may collect the data. Checked live on pinamar and the demo
# (2026-11-19): Gemini 3 Flash answers with provider "Google". A model no pinned endpoint serves (the
# ":free" variants, served by AI Studio) answers 404 instead of going elsewhere.
# The pinned provider depends on the model: Google Vertex for the Gemini/Claude family below, and for the
# open model the owner chose (GLM 5.3 Flash, 2026-11-28) Fireworks alone: its documented default is zero data
# retention on open models ("does not log or store prompt or generation data ... without explicit user
# opt-in", https://docs.fireworks.ai/guides/security_compliance/data_handling), and OpenRouter lists its GLM
# 5.3 Flash endpoint among the ZDR ones.
PINNED_PROVIDER = "google-vertex"
# 2026-12-02: Fireworks alone answered 429 for hours while the same call without the pin answered 200, and the
# chat went dark. The open model now asks Fireworks first (`order`) and may fall back ONLY to the other providers
# listed here, each one among OpenRouter's ZDR endpoints for this model; `zdr` + `data_collection: deny` stay on
# every call, so no endpoint without zero retention can serve it. The legal texts name the same list.
OPEN_MODEL_PROVIDERS = {"z-ai/glm-5.3-flash": ("fireworks", "together", "deepinfra")}


def provider_pin(profile_name=None, model=None):
    """The `provider` object every OpenRouter call carries, or None when nothing is restricted (the pin is
    off, or the profile is not OpenRouter's: a hosted or self-hosted endpoint is its own provider). `only`
    names the providers pinned for `model` (Google Vertex unless the model is one of OPEN_MODEL_PROVIDERS)."""
    from app.core import settings
    profile_name = profile() if profile_name is None else profile_name
    if profile_name != "cloud_shared" or not settings.AiSettings.current().provider_pin:
        return None
    only = list(OPEN_MODEL_PROVIDERS.get(_plain_model(model)) or (PINNED_PROVIDER,))
    pin = {"only": only, "allow_fallbacks": False, "zdr": True, "data_collection": "deny"}
    if len(only) > 1:
        # first choice first, then the rest of the list; never a provider outside `only`
        pin = {"order": list(only), **pin, "allow_fallbacks": True}
    return pin


# The chat models OpenRouter served through Google Vertex on 2026-11-20 (its public
# /api/v1/models/<id>/endpoints, provider "google-vertex"). Read from this list, never asked of
# OpenRouter at run time; a model outside it is reported as failing under the pin (the register,
# the startup log) — after a model change, check its endpoints and add it here. OpenRouter's ":free"
# variants, the Gemini 2.5 family and the "-preview" names other than these are AI Studio only.
VERTEX_MODELS = frozenset((
    "google/gemini-3-flash-preview", "google/gemini-3.1-pro-preview", "google/gemini-3.1-flash-lite",
    "google/gemini-3.5-flash", "google/gemini-3.5-flash-lite", "google/gemini-3.6-flash",
    "google/gemini-3.7-flash", "google/gemini-3.8-flash", "google/gemini-4-argon", "google/gemini-4-carbon",
    "google/gemini-4-hydrogen", "google/gemini-4-neon", "google/gemma-4-26b-a4b-it",
    "anthropic/claude-haiku-4.5", "anthropic/claude-sonnet-4.5", "anthropic/claude-opus-4.5",
    "anthropic/claude-sonnet-4.6", "anthropic/claude-opus-4.6", "anthropic/claude-opus-4.7",
    "anthropic/claude-opus-4.8", "anthropic/claude-sonnet-5", "anthropic/claude-opus-5",
    "anthropic/claude-fable-5", "anthropic/claude-fable-5.1", "anthropic/claude-fable-5.2",
    "anthropic/claude-haiku-5.5", "anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5",
    "deepseek/deepseek-v4.1-flash", "openai/gpt-oss-120b",
))


def model_served_under_pin(model):
    """False for a model the pin leaves without an endpoint (each call answers 404): one not in
    VERTEX_MODELS — OpenRouter's ":free" variants are served by Google AI Studio's free tier, never by
    Vertex with zero retention."""
    return provider_pin() is None or pin_serves(model)


# OpenRouter shortcuts that only sort or extend the same endpoints (price, speed, web search):
# the model behind them is the plain id. ":free" is another variant with endpoints of its own.
_ROUTING_SUFFIXES = (":nitro", ":floor", ":online")


def _plain_model(model):
    name = str(model or "").strip().lower()
    for suffix in _ROUTING_SUFFIXES:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    return name


def vertex_serves(model):
    """Whether OpenRouter serves `model` on Google Vertex (the 2026-11-20 snapshot VERTEX_MODELS)."""
    return _plain_model(model) in VERTEX_MODELS


def pin_serves(model):
    """Whether a provider pinned for `model` serves it: Google Vertex (VERTEX_MODELS) or, for the open
    models of OPEN_MODEL_PROVIDERS, their own provider."""
    return vertex_serves(model) or _plain_model(model) in OPEN_MODEL_PROVIDERS

_lock = threading.Lock()
_active = {"kind": "primary", "since": 0.0}


def profile():
    """The selected inference profile, or ``""`` for invalid runtime config.

    An installation with none of the Tier 6 fields continues on cloud_shared.
    Invalid environment configuration fails closed rather than repointing a
    credential at an unexpected destination.
    """
    value = (config.get("AI_INFERENCE_PROFILE") or "cloud_shared").strip().lower()
    return value if value in _PROFILES else ""


def _is_private_http_host(host):
    """Whether ``host`` is a non-public destination safe for plain HTTP.

    Do not accept arbitrary names here: resolving an internal hostname before
    connecting leaves a DNS-rebinding gap. ``localhost`` and literal loopback
    or RFC1918 addresses have a stable, local-only meaning for this transport.
    """
    if (host or "").lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    return (isinstance(address, ipaddress.IPv4Address) and
            (address in ipaddress.ip_network("10.0.0.0/8") or
             address in ipaddress.ip_network("172.16.0.0/12") or
             address in ipaddress.ip_network("192.168.0.0/16")))


def validate_destination(profile_name, base_url):
    """Returns a value-free validation error, or ``None`` for a safe URL.

    The configured value is a complete OpenAI-compatible chat-completions
    endpoint, never a host prefix. User info, queries and fragments have no
    safe use in that endpoint and are rejected before storage or egress.
    """
    if profile_name not in _PROFILES:
        return "AI inference profile is invalid."
    raw = str(base_url or "").strip()
    if profile_name == "cloud_shared":
        return None if not raw else "Cloud shared endpoint cannot be changed."
    parsed = urllib.parse.urlparse(raw)
    if (not raw or parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.path in ("", "/")):
        return "AI inference endpoint is invalid."
    try:
        _ = parsed.port
    except ValueError:
        return "AI inference endpoint is invalid."
    if profile_name == "hosted_jurisdiction" and parsed.scheme != "https":
        return "Hosted inference requires HTTPS."
    if profile_name == "self_hosted_vllm" and parsed.scheme == "http" and not _is_private_http_host(parsed.hostname):
        return "Self-hosted HTTP requires localhost, loopback, or RFC1918."
    return None


def _destination_for(profile_name):
    """Validated destination for one already-selected profile."""
    if not profile_name:
        raise ValueError("AI inference profile is invalid.")
    if profile_name == "cloud_shared":
        return OPENROUTER_URL
    base_url = (config.get("AI_INFERENCE_BASE_URL") or "").strip()
    error = validate_destination(profile_name, base_url)
    if error:
        raise ValueError(error)
    return base_url


def destination():
    """The selected endpoint after runtime validation, or raises safely."""
    return _destination_for(profile())


def _config_value(key):
    return (config.get(key) or "").strip()


def _keys(profile_name=None):
    """Active profile's key pair. Non-cloud profiles never see OpenRouter keys."""
    profile_name = profile() if profile_name is None else profile_name
    if profile_name == "cloud_shared":
        primary = _config_value("AI_INFERENCE_API_KEY") or _config_value("OPENROUTER_API_KEY")
        backup = _config_value("AI_INFERENCE_API_KEY_BACKUP") or _config_value("OPENROUTER_API_KEY_BACKUP")
        return primary, backup
    if profile_name in ("hosted_jurisdiction", "self_hosted_vllm"):
        return (_config_value("AI_INFERENCE_API_KEY"),
                _config_value("AI_INFERENCE_API_KEY_BACKUP"))
    return "", ""


def primary_key():
    return _keys()[0]


def backup_key():
    return _keys()[1]


def _transport_snapshot():
    """One immutable destination/key snapshot for a single outbound call."""
    profile_name = profile()
    base_url = _destination_for(profile_name)
    primary, backup = _keys(profile_name)
    return profile_name, base_url, primary, backup


def transport_snapshot():
    """One coherent inference snapshot for internal status/probe consumers.

    It is intentionally not a response payload: its key fields are only for
    the process that will make a bounded provider-status request. A caller
    must not re-read ``profile()`` or ``primary_key()`` after taking it.
    """
    try:
        profile_name, base_url, primary, backup = _transport_snapshot()
    except ValueError:
        return {"profile": "", "destination": "", "primary_key": "",
                "backup_key": "", "configured": False}
    return {"profile": profile_name, "destination": base_url,
            "primary_key": primary, "backup_key": backup,
            "configured": bool(primary or backup)}


def available():
    """True when the active profile has a safe destination and a key.

    This is the profile-neutral guard every AI caller uses before attempting a
    request. It deliberately does not consult ai_health's circuit breaker.
    """
    return not ai_policy.disabled() and bool(transport_snapshot()["configured"])


def _sticky_backup_active():
    with _lock:
        if _active["kind"] != "backup":
            return False
        return (time.time() - _active["since"]) < _STICKY_TTL


def _mark_active(kind):
    with _lock:
        if kind == "backup":
            _active["kind"] = "backup"
            _active["since"] = time.time()  # refresh stickiness on every use
        elif _active["kind"] != "primary":
            _active["kind"] = "primary"
            _active["since"] = 0.0


def active_key_kind():
    """'primary' | 'backup' | 'none' — for probes/status displays (ai_health,
    system_status). Reflects the sticky in-memory state; makes no network
    call."""
    if not available():
        return "none"
    pk, bk = primary_key(), backup_key()
    if not pk and not bk:
        return "none"
    if bk and _sticky_backup_active():
        return "backup"
    return "primary" if pk else "backup"


def reset_sticky_for_tests():
    """Only for tests: forces the next call() to re-try the primary key."""
    with _lock:
        _active["kind"] = "primary"
        _active["since"] = 0.0


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Keep credentials on the configured destination for every profile."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def _post(body, api_key, timeout, headers_extra=None, base_url=None):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if headers_extra:
        headers.update(headers_extra)
    req = urllib.request.Request(
        base_url or destination(), data=json.dumps(body).encode("utf-8"),
        method="POST", headers=headers,
    )
    opener = urllib.request.build_opener(_RefuseRedirects())
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# Gemini Flash 3.6+ always reason, and the reasoning tokens are billed and counted against `max_tokens`:
# the short limits tuned for Gemini 3 Flash (500-1200) cut the JSON answer off (2026-11-28, a readable
# referral came back as «revision_manual»). For these models a caller that did not choose its own
# `reasoning` gets low effort, hidden from the answer, and this much extra room for the answer.
REASONING_FLASH_MODELS = frozenset(("google/gemini-3.6-flash", "google/gemini-3.7-flash", "google/gemini-3.8-flash",
                                    "z-ai/glm-5.3-flash"))
REASONING_HEADROOM_TOKENS = 1024


def reasoning_tuned(body):
    """`body` adjusted for a reasoning Flash model, or unchanged for any other (and when the caller set `reasoning`)."""
    model = str((body or {}).get("model") or "").strip().lower()
    for suffix in _ROUTING_SUFFIXES:
        if model.endswith(suffix):
            model = model[:-len(suffix)]
    if model not in REASONING_FLASH_MODELS or "reasoning" in body:
        return body
    out = {**body, "reasoning": {"effort": "low", "exclude": True}}
    if isinstance(body.get("max_tokens"), int):
        out["max_tokens"] = body["max_tokens"] + REASONING_HEADROOM_TOKENS
    return out


def call(body, timeout=45, headers_extra=None, api_key=None):
    """POSTs `body` (the already-built OpenRouter chat/completions payload)
    with backup-key failover.

    api_key: explicit override (a caller that already resolved its own key —
    e.g. a test, or a caller migrated before this existed). None (the normal
    case) resolves from config, honoring the sticky active key so a run of
    calls while the primary is out of quota doesn't re-fail on it first.

    On a 402/403 with the key actually used, retries ONCE with
    OPENROUTER_API_KEY_BACKUP if one is configured and different from the
    key that just failed, and marks it as the sticky active key on success.

    Raises the LAST exception if every attempt fails — same contract every
    caller already had (their except/ai_health.report blocks are unchanged).

    On the shared cloud profile the body carries `provider_pin()` (both keys).
    """
    if ai_policy.disabled():
        raise ValueError("AI inference is disabled.")
    profile_name, base_url, pk, bk = _transport_snapshot()
    if not (pk or bk) and (api_key is None or profile_name != "cloud_shared"):
        raise ValueError("AI inference is not configured.")
    if api_key is not None and profile_name == "cloud_shared":
        key = api_key
    elif bk and _sticky_backup_active():
        key = bk
    else:
        key = pk or bk
    body = reasoning_tuned(body)
    pin = provider_pin(profile_name, (body or {}).get("model"))
    if pin is not None:
        # Over whatever the caller built: the backup key below sends this same body.
        body = {**body, "provider": pin}

    try:
        data = _post_retrying(body, key, timeout, headers_extra, base_url)
        _mark_active("backup" if (bk and key == bk) else "primary")
        return data
    except urllib.error.HTTPError as e:
        if e.code in _KEY_FAILOVER_CODES and bk and key != bk:
            # Swallowed here, so close it here: HTTPError is file-like and
            # keeps the response body open. The re-raise path stays open on
            # purpose — callers read e's body for the error detail.
            e.close()
            data = _post_retrying(body, bk, timeout, headers_extra, base_url)
            _mark_active("backup")
            return data
        raise


def _retry_after(error, default):
    """The wait before the next try: the provider's `Retry-After` (whole seconds) when it sent a readable one,
    never more than `_RETRY_AFTER_CAP`; otherwise `default`."""
    try:
        seconds = float(str(error.headers.get("Retry-After") or "").strip())
    except (AttributeError, ValueError):
        return default
    if not 0 <= seconds < float("inf"):
        return default
    return min(seconds, _RETRY_AFTER_CAP)


def _post_retrying(body, api_key, timeout, headers_extra, base_url):
    """`_post` plus the short retry of `_RETRY_CODES` (429/5xx): waits `_RETRY_DELAYS` between tries, then
    the last error is raised as the callers always saw it."""
    for delay in _RETRY_DELAYS:
        try:
            return _post(body, api_key, timeout, headers_extra, base_url)
        except urllib.error.HTTPError as e:
            if e.code not in _RETRY_CODES:
                raise
            delay = _retry_after(e, delay)
            e.close()
        _sleep(delay)
    return _post(body, api_key, timeout, headers_extra, base_url)
