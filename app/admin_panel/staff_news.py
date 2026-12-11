"""staff_news.py — «Novedades» of the panel: what changed, told only to the staff it touches (2026-11-26).

One source, no second mechanism: the staff items of `patient_web/site_news_items._NEWS` that carry an audience
(`S("…", to=…, area=…, key=…, link=…)`). An item without `to` is history and is never announced. Which
text goes to whom is decided at each release (docs/decisions/2026-11.md).

Who sees an entry:
  - its `to` names the person's role (or is `"*"`), AND
  - when it has an `area` (a word of a center's slug, «zoonosis»): the person works in such a center; the
    admin, who works in all of them, always sees it.

What was read is kept on the server, in the account's own preferences (`news.read`, the keys read so far),
never in the browser: opening the screen marks what the person can see as read, and the menu badge counts
the rest. Every failure degrades to «nothing new» — a news list never stops a screen from opening.
"""

import datetime
import re

from app.admin_panel import admin_preferences
from app.core import db_operators
from app.core import i18n
from app.core import screen_nav
from app.patient_web import site_news
from app.patient_web import site_news_items
from app.patient_web import site_schedule

READ_KEY = "news.read"
_MAX_READ = 400  # the preference holds at most this many keys (newest kept)

_DATE_RE = re.compile(r"(\d{1,2}) de (\w+) de (\d{4})")


def _date(fecha):
    m = _DATE_RE.match(fecha)
    if not m:
        return datetime.date.min
    day, mes, year = m.groups()
    try:
        return datetime.date(int(year), site_schedule._MONTH_FULL.index(mes) + 1, int(day))
    except ValueError:
        return datetime.date.min


def all_entries():
    """Every announced item, newest first: [{key, fecha, idx, item, to, area, link, date}]."""
    out = []
    for fecha, items in site_news_items._NEWS:
        for idx, item in enumerate(items):
            panel = getattr(item, "panel", None)
            if panel and not getattr(item, "retired", False):
                out.append(dict(panel, fecha=fecha, idx=idx, item=item, date=_date(fecha)))
    out.sort(key=lambda e: e["date"], reverse=True)  # stable: the file's order inside a date
    return out


def _centers(usuario):
    try:
        return [str(s).lower() for s in (db_operators.operator_get(usuario) or {}).get("centros") or [] if s]
    except Exception:  # noqa: BLE001  (an unreadable account sees the entries of its role only)
        return []


def _sees(entry, role, centers):
    if "*" not in entry["to"] and role not in entry["to"]:
        return False
    area = entry["area"]
    if not area:
        return True
    if role == "admin":  # the admin works in every center
        return True
    return any(area in slug for slug in centers)


def visible(identity):
    """The entries that touch this person (newest first)."""
    role = str((identity or {}).get("rol") or "")
    centers = _centers((identity or {}).get("usuario"))
    return [e for e in all_entries() if _sees(e, role, centers)]


def _read_keys(usuario):
    stored = admin_preferences.get_items(usuario).get(READ_KEY)
    return {str(k) for k in stored} if isinstance(stored, list) else set()


def unread_count(identity):
    """The badge of the menu entry; 0 on any failure."""
    try:
        usuario = (identity or {}).get("usuario")
        if not usuario:
            return 0
        entries = visible(identity)
        if not entries:
            return 0
        read = _read_keys(usuario)
        return sum(1 for e in entries if e["key"] not in read)
    except Exception:  # noqa: BLE001
        return 0


def mark_read(identity, entries=None):
    """Everything this person can see is now read (opening the screen). Returns the keys newly read."""
    usuario = (identity or {}).get("usuario")
    entries = visible(identity) if entries is None else entries
    if not usuario or not entries:
        return []
    read = _read_keys(usuario)
    fresh = [e["key"] for e in entries if e["key"] not in read]
    if fresh:
        kept = [e["key"] for e in all_entries() if e["key"] in read | set(fresh)][:_MAX_READ]
        admin_preferences.save_item(usuario, READ_KEY, kept)
    return fresh


def view(identity, entries=None):
    """What the screen draws: [{key, date, text, link}] newest first, texts in the active language,
    and the link only where this role can open it."""
    lang = i18n.active()
    allowed = {item["href"] for item in screen_nav.nav_items(str((identity or {}).get("rol") or ""))}
    rows = []
    for e in (visible(identity) if entries is None else entries):
        rows.append({
            "key": e["key"],
            "date": site_news._news_fecha_localized(e["fecha"], lang),
            "text": site_news._news_localized(e["fecha"], e["idx"], e["item"], lang),
            "link": e["link"] if e["link"] in allowed else "",
        })
    return rows
