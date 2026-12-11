"""order_pairing.py — «Sacale una foto con el celular»: a computer on the order step hands the photo to a phone.

A patient at a computer who holds a PAPER order sees a QR code and a short link on «Subí tu orden». The phone
opens the same step, uploads the photo through the ordinary `/api/analyze-order` (Turnstile, limits, the same
pending store), and attaches the resulting order token to the pairing; the computer, polling, adopts that
token exactly like its own upload.

Two secrets, so the code on the screen can never read anything:
  - `code`  — 8 characters of an unambiguous alphabet, in the QR and the link. It allows ONE attach and
              nothing else; it never returns an order.
  - `desk`  — a 32-byte random token only the computer holds (kept as its SHA-256). Reading the attached
              order needs it; its holder is answered the same order on every poll until the pairing
              expires, so an answer lost on the way (the step was left, the network dropped) costs nothing.

A pairing is a row of `order_pairings` (Alembic 0070, TTL `TTL_S`; 2026-11-30: before, a JSON file in
`data/ordenes/pending/pairs/` on one container's disk, and its one attach an `O_EXCL` marker beside it). The
one attach is a compare-and-set on the row (`order_token IS NULL`), so two phones racing on any machine of
the installation get one 200 and one 409. The order-token readers (`_load_pending`, the preview) never reach
a pairing.
"""

import hashlib
import hmac
import re
import secrets
import time

import sqlalchemy as sa

from app.core import db, i18n, rate_window, sqlcore
from app.core import schema_model as sm
from app.modules.turnos import booking_referrals

TTL_S = 15 * 60
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_CODE_LEN = 8
_CODE_RE = re.compile(r"^[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{8}$")
_DESK_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")

# Sliding windows per caller (`abuse_guard.identity`: the signed-in patient, else this browser, else the IP).
_CREATE_HITS = {}
_ATTACH_HITS = {}
_STATUS_HITS = {}
_HOUR = 3600
CREATE_PER_HOUR = 60
ATTACH_PER_HOUR = 30
# The computer polls every 3 s while the code is on screen (1200 an hour per tab): five tabs' worth,
# so ordinary use never reaches it and a loop still does.
STATUS_PER_HOUR = 6000


def normalize(code):
    """The code as typed or scanned: case and spaces do not matter; anything else that is not the
    alphabet is no code at all."""
    code = re.sub(r"[\s-]", "", str(code or "")).upper()
    return code if _CODE_RE.match(code) else None


def _hash(desk):
    return hashlib.sha256(desk.encode("ascii")).hexdigest()


def _doc(row):
    return {"desk": row["desk_hash"], "servicio_id": row["servicio_id"], "created": row["created"],
            "expires": row["expires"],
            "order": {"token": row["order_token"], "confirmed": bool(row["order_confirmed"])}
            if row["order_token"] else None}


def _read(code):
    t = sm.order_pairings
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.select(t).where(t.c.code == code)).fetchone()
    return _doc(row) if row else None


def _remove(code):
    t = sm.order_pairings
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.delete(t).where(t.c.code == code))


def _live(code, now):
    """The pairing behind `code` while it has not expired, else None (an expired one is removed)."""
    doc = _read(code)
    if not doc:
        return None
    if float(doc.get("expires") or 0) <= now:
        _remove(code)
        return None
    return doc


def cleanup(now=None):
    """Removes every pairing past its TTL; how many. Run on every create."""
    now = time.time() if now is None else now
    t = sm.order_pairings
    with db._connect() as conn, conn.cursor() as cur:
        return sqlcore.run(cur, sa.delete(t).where(t.c.expires <= now)).rowcount


def expired_message():
    return i18n.t_or("service.pair.expired",
                     "Ese código venció. Volvé a la computadora y escaneá el nuevo.", i18n.active())


def create_allowed(key):
    return rate_window.allow(_CREATE_HITS, key, CREATE_PER_HOUR, _HOUR)


def attach_allowed(key):
    return rate_window.allow(_ATTACH_HITS, key, ATTACH_PER_HOUR, _HOUR)


def status_allowed(key):
    return rate_window.allow(_STATUS_HITS, key, STATUS_PER_HOUR, _HOUR)


def create(servicio_id, now=None):
    """A fresh pairing for the computer: `(code, desk, expires_in)`. `desk` is returned this once."""
    now = time.time() if now is None else now
    cleanup(now)
    desk = secrets.token_urlsafe(32)
    t = sm.order_pairings
    from sqlalchemy.dialects import postgresql as _pg
    with db._connect() as conn, conn.cursor() as cur:
        for _ in range(8):
            code = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LEN))
            if sqlcore.run(cur, _pg.insert(t).values(
                    code=code, desk_hash=_hash(desk), servicio_id=str(servicio_id or ""), created=now,
                    expires=now + TTL_S).on_conflict_do_nothing(index_elements=[t.c.code])).rowcount:
                break
    return code, desk, TTL_S


def landing(code, now=None):
    """The service the phone opens for `code`, or None for a code that is wrong, expired or already used."""
    now = time.time() if now is None else now
    code = normalize(code)
    doc = _live(code, now) if code else None
    if not doc or doc.get("order"):
        return None
    return doc.get("servicio_id") or None


def attach(code, token, confirmed=False, now=None):
    """The phone attaches the order it just had analysed: `(status, payload)`. Once per code — a second
    attach is a 409; a wrong or expired code, or an order token the pending store does not know, a 404
    with the remedy. The reading and the file name come from the server's own pending record, never from
    the phone."""
    now = time.time() if now is None else now
    code = normalize(code)
    doc = _live(code, now) if code else None
    if not doc:
        return 404, {"error": "pair_expired", "mensaje": expired_message()}
    meta = booking_referrals._load_pending(token)
    if not meta:
        return 404, {"error": "order_missing", "mensaje": i18n.t_or(
            "service.pair.order_missing", "No pudimos guardar la foto. Sacala de nuevo.", i18n.active())}
    t = sm.order_pairings
    with db._connect() as conn, conn.cursor() as cur:
        done = sqlcore.run(cur, sa.update(t).where(t.c.code == code, t.c.order_token.is_(None)).values(
            order_token=str(token), order_confirmed=bool(confirmed))).rowcount
    if not done:
        return 409, {"error": "pair_used", "mensaje": expired_message()}
    return 200, {"ok": True}


def status(code, desk, now=None):
    """What the computer learns for its pairing: `waiting`, `expired` (also for a wrong code or a wrong
    desk secret — a stranger learns nothing, not even that the code exists) or `ready` with the order
    token, its reading and its file name. `ready` repeats on every poll until the pairing expires (or
    its order leaves the pending store): reading it consumes nothing."""
    now = time.time() if now is None else now
    code = normalize(code)
    if not code or not desk or not _DESK_RE.match(str(desk)):
        return {"state": "expired"}
    doc = _live(code, now)
    if not doc or not hmac.compare_digest(str(doc.get("desk") or ""), _hash(str(desk))):
        return {"state": "expired"}
    order = doc.get("order")
    if not order:
        return {"state": "waiting"}
    meta = booking_referrals._load_pending(order.get("token"))
    if not meta:
        return {"state": "expired"}
    return {"state": "ready", "token": order.get("token"), "ai": meta.get("ai"),
            "filename": meta.get("orden_filename") or "", "confirmed": bool(order.get("confirmed"))}


def qr_svg(url):
    """Inline SVG of the QR for `url` (segno, as the panel's 2FA and the intake poster), or None."""
    try:
        import segno
    except ImportError:
        return None
    import io
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", xmldecl=False, svgns=True, scale=6,
                                    dark="#111111", light=None, omitsize=True)
    return buf.getvalue().decode("utf-8")
