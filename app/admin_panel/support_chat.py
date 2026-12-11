"""support_chat.py — the staff's «Ayuda» button: questions from doctors and the
desk about the system go to a Chatwoot inbox (Icons8's support desk,
chat.icons8.com), where the support team answers them.

Panel only: the patient site keeps its own booking chat (modules/chat) and
never loads this.

On or off, per installation
---------------------------
The button exists only when BOTH settings are filled in Settings › API keys:
`TURNOS_SUPPORT_CHAT_URL` (the Chatwoot address) and
`TURNOS_SUPPORT_CHAT_TOKEN` (the inbox's website token, masked like every
secret there). Either one empty — no button, no request to Chatwoot, nothing
else changes (degrade, never fail).

On the municipal installation (`config.government_installation()`, a
`*.gob.ar` origin: salud.pinamar.gob.ar) it is OFF whatever the settings say:
the staff's names would leave for a server of Icons8, and the municipality has
not agreed to that external service yet. The marker comes from the process
environment only, so nothing saved from the panel can turn it on there; the
Settings card is not shown there either. Turning it on there is a code change
after the municipality agrees (docs/decisions/2026-11.md, 24.11).

Identity validation: with the inbox's secret in the process environment or the
env file (`TURNOS_SUPPORT_CHAT_HMAC_KEY`, never the database or Settings), the payload also carries
`identifier_hash` = HMAC-SHA256(key, identifier), which the browser hands
`$chatwoot.setUser`. No key → no hash, nothing fails.

What travels to Chatwoot
------------------------
Only what support needs to answer: the staff member's name (the linked
doctor's catalog name, else the username), the role, the installation (its
host), the screen where the button was pressed (the `/admin/<screen>` path,
no query — the browser adds it) and the language of the panel (the inbox's
automatic translation reads it). Never a patient's data: every value also
passes the generic sweep of `core/pii.py`, so a DNI, a phone or an email that
sits in a username leaves as a label. The contact identifier is an HMAC of
installation + username under the installation's own secret (the access
log's key, its own domain): the same person keeps one conversation history,
and nobody holding the inbox's public website token can compute another
staff member's identifier to be merged into their contact. Without a secret
of its own or a public origin there is no identifier (an anonymous contact
per browser, the name as an attribute). Chatwoot itself records the page's
address as where a conversation started: panel addresses carry screen,
doctor, catalog or report ids, never a patient's data. On the demo the logins are shared
by every visitor, so there is no identifier (each browser its own contact)
and both settings are env-only (`demo_installation._ENV_ONLY`): the demo's
admin is public, and a visitor's own Chatwoot address must never get in.
"""

import hashlib
import hmac
import re
from urllib.parse import urlsplit

from app.core import config, i18n, pii

URL_KEY = "TURNOS_SUPPORT_CHAT_URL"
TOKEN_KEY = "TURNOS_SUPPORT_CHAT_TOKEN"
HMAC_KEY = "TURNOS_SUPPORT_CHAT_HMAC_KEY"  # env only: Chatwoot's identity-validation secret

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


def base_url():
    """The Chatwoot address, normalized to `https://host[:port]` — '' when the
    setting is empty or not a plain https origin (an http address, a path or
    userinfo would put the staff's names on a channel we did not mean)."""
    raw = str(config.get(URL_KEY, "") or "").strip().rstrip("/")
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or not host or parts.username or parts.password \
            or parts.path or parts.query or parts.fragment:
        return ""
    return f"https://{host}" + (f":{port}" if port else "")


def website_token():
    raw = str(config.get(TOKEN_KEY, "") or "").strip()
    return raw if _TOKEN_RE.match(raw) else ""


def allowed_here():
    """False on the municipal installation, whatever the settings say."""
    return not config.government_installation()


def _settings_if_on():
    """(base_url, website_token) when the button is on here, else None.
    Never raises — a broken setting reads as «off»."""
    try:
        if not allowed_here():
            return None
        url, token = base_url(), website_token()
        return (url, token) if url and token else None
    except Exception:  # noqa: BLE001 — the panel renders without the button
        return None


def enabled():
    """The button shows: allowed on this installation and both settings set."""
    return _settings_if_on() is not None


# Chatwoot's widget names a few languages by region; the rest match our codes.
_CHATWOOT_LOCALE = {"zh": "zh_CN", "pt": "pt_BR"}


def _request_host(request_host):
    try:
        return (urlsplit("//" + str(request_host or "")).hostname or "").lower()
    except ValueError:
        return ""


def _installation(request_host=""):
    return config.public_host() or _request_host(request_host)


def _has_own_secret():
    return bool(config.get("TURNOS_ACCESS_LOG_KEY") or config.get("TURNOS_ADMIN_SECRET"))


def _identifier(usuario):
    """HMAC of host + username under the installation's own secret, or None
    (an anonymous contact per browser) when there is nothing to key it on:
    no secret of its own (the access log's fallback key is public) or no
    public origin (the host would come from the request's Host header)."""
    host = config.public_host()
    if not host or not usuario or not _has_own_secret():
        return None
    from app.core import access_log
    msg = f"support-chat${host}\n{usuario}".encode("utf-8")
    return hmac.new(access_log._key(), msg, hashlib.sha256).hexdigest()[:32]


def _hmac_key():
    """The inbox's secret: the process environment first, then the env file
    (TURNOS_ENV_FILE / .env), never the database. A key written with its
    quotes (`KEY="abc"`; the file parser reads values literally) loses them:
    the quotes would sign a different secret and Chatwoot would drop the hash
    silently. Whether the key is the inbox's own cannot be checked from here."""
    key = config.environ_text(HMAC_KEY) or str(config.dotenv_values().get(HMAC_KEY) or "").strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in "\"'":
        key = key[1:-1].strip()
    return key


def identifier_hash(identifier):
    """Chatwoot's identity validation: HMAC-SHA256 (hex) of the contact
    identifier under the inbox's secret key `TURNOS_SUPPORT_CHAT_HMAC_KEY`.
    The key is read from the process environment and the env file (never the
    database or the panel's Settings) and never leaves the server. None — no
    hash, the widget identifies without one — when there is no key or no
    identifier."""
    key = _hmac_key()
    if not key or not identifier:
        return None
    return hmac.new(key.encode("utf-8"), str(identifier).encode("utf-8"), hashlib.sha256).hexdigest()


def _display_name(usuario):
    """The linked doctor's catalog name, else the username."""
    try:
        from app.core import db_operators
        from app.patient_web import catalog
        medico_id = db_operators.operator_doctor_id(usuario)
        if medico_id:
            nombre = catalog.doctor_name(medico_id)
            if nombre:
                return str(nombre)
    except Exception:  # noqa: BLE001 — the username is a fine name for support
        pass
    return str(usuario or "")


def _shared_logins():
    try:
        from app.ops import demo_installation
        return bool(demo_installation.enabled())
    except Exception:  # noqa: BLE001 — unknown reads as shared: no identifier
        return True


def _clean(value):
    """The generic sweep of pii.py: a DNI, phone or email left in a value
    goes out as its label, never as itself."""
    return pii.Scrubber().scrub(str(value or ""), generico=True).strip()[:120]


def payload(identity, request_host=""):
    """What the browser hands Chatwoot for this staff member, or None when the
    button is off. `identity` is the verified gate identity (usuario, rol)."""
    on = _settings_if_on()
    if on is None:
        return None
    url, token = on
    usuario = str((identity or {}).get("usuario") or "")
    installation = _installation(request_host)
    # The demo's logins are shared by every visitor: one identifier would put
    # strangers into one Chatwoot contact and one history. There each browser
    # stays its own anonymous contact (no identifier, the name as an attribute).
    identifier = None if _shared_logins() else _identifier(usuario)
    name = _clean(_display_name(usuario))
    lang = i18n.active() or "es"
    attributes = {
        "role": _clean((identity or {}).get("rol")),
        "installation": _clean(installation),
        "ui_language": lang,
    }
    if identifier is None:
        attributes["staff_name"] = name
    return {
        "base_url": url,
        "website_token": token,
        "identifier": identifier,
        "identifier_hash": identifier_hash(identifier),
        "name": name,
        "locale": _CHATWOOT_LOCALE.get(lang, lang),
        "attributes": attributes,
    }
