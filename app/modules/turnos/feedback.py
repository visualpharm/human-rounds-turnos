"""feedback.py — «Tu opinión»: what hospital staff write when something is missing (Pinamar Turnos).

One short form inside the panel (`/admin/opinion`, an item of the menu for every staff role): the person
writes what is missing or what they would like the system to do; nothing else is asked. The author is the
signed-in account — login, role and centres come from the session, never from the form — and the screen
they wrote from rides along. Nobody reads the messages in the panel: they are for us (the hub reads the
mail copy and acts on it). The patient form that used to live on the public site is retired.

  POST /api/admin/opinion   {message, page?, screenshot?} — any signed-in staff role.

The same form opens on every screen from the floating «Tu opinión» button beside «Ayuda» (2026-11-29,
templates/admin/base.html): there `page` is the screen itself, path and query, and `screenshot` is a
picture of what the person saw (a data URL the browser drew, static/platform/screen-shot.mjs), sent unless
they untick it. The picture is kept in core/file_store under `feedback/<name>` (`SCREENSHOTS_DIR` with the
local store), named in the row, removed after `SCREENSHOT_DAYS` by the housekeeping and with its row by an
erasure; it may show patient data, so it NEVER travels by mail — the mail says only that there
is one, and carries the screen's path without its query (a query can hold a DNI).

The message is stored in `feedback_messages` (core/db_feedback.py) and ALWAYS mailed to `forward_to()`:
`TURNOS_FEEDBACK_FORWARD_TO` (Ajustes), else `DEFAULT_TO`; `off` stops the mail. The municipal installation
(`*.gob.ar`) sends it too — through the municipality's own mail provider — because the text is the staff's
own words about the system, never patient data (the form says so). A message is never lost to a mail
failure: the row is written first, the forward is a best effort.

No AI reads it (salud has no written municipal yes for AI on free text).

Anti-abuse: an own sliding window per login: `TURNOS_FEEDBACK_PER_HOUR` (default 5), a day cap of 4x that.
The public demo's one-click logins are shared by every visitor (and by the owner's recorded walkthroughs),
so they get `DEMO_PER_HOUR` (30) instead.
"""
import base64
import binascii
import json
import os
import re
import secrets
import time

from app.core import clock, config, db
from app.core import db_feedback
from app.core import paths
from app.core import rate_window

MAX_MESSAGE = 2000
MIN_MESSAGE = 3
MAX_PAGE = 400
MAX_SCREENSHOT = 3 * 1024 * 1024   # decoded bytes; a 1440x900 JPEG of the panel is ~200 KB
MAX_BODY = 5 * 1024 * 1024         # the whole request: the picture as base64 plus the words
SCREENSHOT_DAYS = 90               # a picture is read within days; none is kept longer
# The picture is kept in core/file_store under `feedback/<name>` (2026-11-30: the worker is a service of its
# own and no file lives on one process's disk); with the local store, this directory (tests point it elsewhere).
SCREENSHOTS_DIR = os.path.join(paths.PROJECT_ROOT, "data", "feedback")
SCREENSHOT_PREFIX = "feedback/"
_IMAGE_KINDS = (("data:image/jpeg;base64,", b"\xff\xd8\xff", "jpg"),
                ("data:image/png;base64,", b"\x89PNG\r\n\x1a\n", "png"))
DEFAULT_PER_HOUR = 5
DEMO_PER_HOUR = 30                 # the demo's one-click logins are shared by every visitor
DEFAULT_TO = "hello@humanrounds.org"   # the Human Rounds team's mailbox; the hub reads it
SUBJECT_TAG = "[Opinion del personal]"  # the hub's watcher searches the mailbox for this tag
_HOUR = 3600
_DAY = 86400

_HOURLY = rate_window.Hits(_HOUR)
_DAILY = rate_window.Hits(_DAY)


def _is_demo_login(author):
    from app.ops import demo_installation
    return bool(author) and demo_installation.enabled() and author in demo_installation.demo_session_users()


def _per_hour(author=""):
    if _is_demo_login(author):
        return DEMO_PER_HOUR
    try:
        return max(1, int(config.get("TURNOS_FEEDBACK_PER_HOUR") or DEFAULT_PER_HOUR))
    except (TypeError, ValueError):
        return DEFAULT_PER_HOUR


def allowed(key, author=""):
    """True while `key` (the login) is inside its hourly and daily cap; records the try."""
    per_hour = _per_hour(author)
    if not _HOURLY.allow(key, per_hour):
        return False
    return _DAILY.allow(key, per_hour * 4)


def forward_to():
    """The address each message is mailed to; '' when the installation switched it off (`off`)."""
    addr = str(config.get("TURNOS_FEEDBACK_FORWARD_TO", "") or "").strip()
    if not addr:
        return DEFAULT_TO
    if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", addr):
        return addr
    # `off` — and anything else that is not an address — switches the mail off: a typo never sends
    # the staff's words somewhere the installation did not choose.
    return ""


def _clean(value, limit):
    return re.sub(r"[ \t]+", " ", str(value or "").replace("\r", "")).strip()[:limit]


def _page(value):
    """The screen the person was on: a panel path with its query, never a URL of another host."""
    value = str(value or "").strip()
    if not re.fullmatch(r"/(?![/\\])[^\\\x00-\x1f\x7f?#]*(\?[^\\\x00-\x1f\x7f#]*)?", value):
        return ""
    return value[:MAX_PAGE]


def _image(value):
    """`(bytes, extension)` of a JPEG or PNG data URL the browser drew, or None: anything else, an
    oversized one or bytes that are not that image are dropped (the message is kept without it)."""
    if not isinstance(value, str):
        return None
    for prefix, magic, ext in _IMAGE_KINDS:
        if not value.startswith(prefix):
            continue
        encoded = value[len(prefix):]
        if len(encoded) > MAX_SCREENSHOT * 4 // 3 + 4:
            return None
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            return None
        if len(data) > MAX_SCREENSHOT or not data.startswith(magic):
            return None
        return data, ext
    return None


def _screenshot_name(name):
    """`name` when it is one of ours (`<message id>-<16 hex>.<jpg|png>`), else ''."""
    return name if re.fullmatch(r"\d+-[0-9a-f]{16}\.(jpg|png)", str(name or "")) else ""


def _screenshot_store(name):
    """(store, name in it) of a picture: the local directory, or `feedback/<name>` in an S3 store."""
    from app.core import file_store
    st = file_store.store()
    if isinstance(st, file_store.LocalStore):
        return file_store.LocalStore(SCREENSHOTS_DIR), name
    return st, SCREENSHOT_PREFIX + name


def screenshot_bytes(name):
    """The picture named in a row, or None (a name that is not ours, or no such file)."""
    from app.core import file_store
    name = _screenshot_name(name)
    if not name:
        return None
    st, key = _screenshot_store(name)
    try:
        return st.get(key)
    except file_store.Missing:
        return None


def remove_screenshot(name, reason):
    """Journals the picture in `purged_files` and deletes it (a missing one is not an error). OSError
    when the store does not answer: the caller keeps the row's name for the next pass."""
    from app.core import db_backup
    name = _screenshot_name(name)
    if not name:
        return
    st, key = _screenshot_store(name)
    db_backup.purged_file_record(SCREENSHOT_PREFIX + name, reason)
    st.delete(key)


def purge_old_screenshots(days=SCREENSHOT_DAYS):
    """A picture is read within days and can show patients: none is kept past `days` — removed and its
    row's name cleared (the housekeeping, daily). A picture the store cannot remove now waits for the
    next pass. Returns how many went."""
    n = 0
    for message_id, name in db_feedback.screenshots_older_than(days):
        try:
            remove_screenshot(name, "retention")
        except Exception:  # noqa: BLE001 — the store or the journal: the next pass
            continue
        db_feedback.set_screenshot(message_id, "")
        n += 1
    return n


def _store_image(message_id, image):
    """Keep the picture and name it in its row. Never raises: a store that refuses loses the picture,
    not the words. Returns the file name or ''."""
    data, ext = image
    name = f"{int(message_id)}-{secrets.token_hex(8)}.{ext}"
    st, key = _screenshot_store(name)
    try:
        st.put(key, data, "image/png" if ext == "png" else "image/jpeg")
    except Exception:  # noqa: BLE001
        return ""
    try:
        db_feedback.set_screenshot(message_id, name)
        return name
    except Exception:  # noqa: BLE001  (a picture no row names is not kept)
        try:
            st.delete(key)
        except Exception:  # noqa: BLE001
            pass
        return ""


def centers_of(usuario):
    """The names of the centres the account works in, comma-separated; '' = all of them."""
    try:
        from app.core import db_operators
        from app.patient_web import catalog
        slugs = (db_operators.operator_get(usuario) or {}).get("centros") or []
        return ", ".join(str(catalog.center_name(s)) for s in slugs if s)
    except Exception:  # noqa: BLE001  (a missing centre never stops the message)
        return ""


def forward(message_id, text, author, role, center, lang, page, screenshot=False):
    """Mail one stored message to `forward_to()`. Never raises; marks the row on success. The screen goes
    as its path alone and the picture only as «sí»: both can hold patient data, which stays in the store."""
    page = str(page or "").split("?", 1)[0]
    to = forward_to()
    if not to:
        return False
    try:
        from app.core import config as cfg, site_identity, theme
        from app.notifications import mail
        host = cfg.public_host() or site_identity.base_url()
        body = (f"{text}\n\n"
                f"Instalación: {host}\n"
                f"Usuario: {author or '-'}\n"
                f"Rol: {role or '-'}\n"
                f"Centro: {center or 'todos'}\n"
                f"Pantalla: {page or '-'}\n"
                f"Captura: {'sí' if screenshot else 'no'}\n"
                f"Idioma: {lang or '-'}\n"
                f"Hora: {clock.now().strftime('%Y-%m-%d %H:%M')}\n"
                f"Opinión: #{message_id}\n")
        subject = f"{SUBJECT_TAG} #{message_id} — {theme.brand_name()} ({host})"
        sent = mail.send(to, subject, body)
        if sent:
            db_feedback.mark_forwarded(message_id)
        return bool(sent)
    except Exception:  # noqa: BLE001  (a mail problem never loses or fails the message)
        return False


def build_submit(identity, raw_body, lang=""):
    """Pure domain logic for `POST /api/admin/opinion`. `identity`: the verified staff identity (usuario,
    rol). Returns `(status, payload)`."""
    try:
        body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception:  # noqa: BLE001
        return 400, {"error": "JSON inválido"}
    if not isinstance(body, dict):
        return 400, {"error": "JSON inválido"}
    text = _clean(body.get("message"), MAX_MESSAGE)
    if len(text) < MIN_MESSAGE:
        return 400, {"error": "mensaje", "field": "message"}
    author = str((identity or {}).get("usuario") or "")
    role = str((identity or {}).get("rol") or "")
    if not allowed("opinion|" + (author or "rol:" + role), author):
        return 429, {"error": "demasiados"}
    center = centers_of(author)
    page = _page(body.get("page"))
    try:
        message_id = db_feedback.add(text, author=author, role=role, center=center, lang=lang, page=page)
    except db.DbUnavailable:
        raise  # the router answers the one 503 about the database (`deps.answer_db_unavailable`)
    except Exception:  # noqa: BLE001  (the person gets an honest «no se pudo enviar», not a stack trace)
        return 500, {"error": "no_guardado"}
    image = _image(body.get("screenshot"))
    stored = _store_image(message_id, image) if image else ""
    forward(message_id, text, author, role, center, lang, page, screenshot=bool(stored))
    return 200, {"ok": True}
