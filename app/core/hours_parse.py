"""Server twin of static/platform/hours.mjs: a pack's `horario` text ("Lunes a
viernes de 8 a 13 h") read as a weekly schedule, and what it says about the
installation's clock right now — open now (until when) or the next opening.

The listing's walk-in cells ("Atiende ahora hasta las 13:00" / "Mañana de 8 a
13") are drawn by the server since 2026-11-17 (app/patient_web/
site_listing_render.py) with the same words the browser's listing.mjs would
write, so this reads the text the same way: same regexes, same day tables,
same monthly rules. `tests/test_hours_parse.py` runs both on one list of
texts and one list of instants and compares them. A schedule the text does
not give is None: the caller shows the raw text, never a guess.

Days are numbered like JS getDay(): 0 = Sunday … 6 = Saturday.
"""
import calendar
import datetime
import re
import unicodedata

from app.core import format as fmt

# JS `\s` also takes the no-break and the typographic spaces
_S = r"[\s   -     　﻿]"

_DAY_WORDS = {"domingo": 0, "lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4,
              "viernes": 5, "sabado": 6, "domingos": 0, "sabados": 6}
_DAY_ABBR = {"do": 0, "lu": 1, "ma": 2, "mi": 3, "ju": 4, "vi": 5, "sa": 6}
_SINGLE_NAME = {"d": "domingo", "l": "lunes", "m": "martes", "x": "miercoles",
                "j": "jueves", "v": "viernes", "s": "sabado"}
_ABBR_OUT = ["do", "lu", "ma", "mi", "ju", "vi", "sá"]
_ORDER = [1, 2, 3, 4, 5, 6, 0]

_DAYS = "lunes|martes|miercoles|jueves|viernes|sabados|sabado|domingos|domingo|lu|ma|mi|ju|vi|sa|do"
_HH = r"\d{1,2}(?:[:.]\d{2})?"

_RE = re.compile(
    rf"\b({_DAYS}){_S}*(?:a|al|-|—|hasta){_S}*({_DAYS})\b"
    rf"|(?:de{_S}*)?({_HH}){_S}*(?:a|-|—|al){_S}*({_HH}){_S}*h?"
    rf"|a{_S}*las?{_S}*({_HH}){_S}*h?"
    rf"|\b({_DAYS})\b"
    rf"|({_HH})"
    rf"|(§+)", re.ASCII)
# «Lunes de 8Hs (odontopediatría)»: a word in brackets, never an hour, says who
# that opening is for (usability round 21, J4); it rides on the opening
_NOTE = re.compile(r"\(([^()0-9]{1,60})\)")
_SINGLE_RANGE = re.compile(rf"\b([lmxjvsd]){_S}*-{_S}*([lmxjvsd])\b", re.ASCII)
_TIME = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?$", re.ASCII)
_MONTHLY = re.compile(
    rf"\b(primer|primero|1er|segundo|2do|tercer|tercero|3er|cuarto|4to|ultimo|ultima){_S}+"
    rf"(dia{_S}+habil|dia|{_DAYS}){_S}+(?:de{_S}+cada|del|de{_S}+el){_S}+mes\b", re.ASCII)
_MONTHLY_AT = re.compile(rf"a{_S}*las?{_S}*({_HH}){_S}*h?\b", re.ASCII)

# Fixed national holidays (month-day), as hours.mjs FERIADOS
_FERIADOS = {(1, 1), (3, 24), (4, 2), (5, 1), (5, 25), (6, 20), (7, 9), (12, 8), (12, 25)}
_NTH = {"primer": 1, "primero": 1, "1er": 1, "segundo": 2, "2do": 2, "tercer": 3,
        "tercero": 3, "3er": 3, "cuarto": 4, "4to": 4, "ultimo": -1, "ultima": -1}


def _norm(value):
    text = "" if value is None else str(value)
    return re.sub("[̀-ͯ]", "", unicodedata.normalize("NFD", text.lower()))


def _day_index(tok):
    if tok in _DAY_WORDS:
        return _DAY_WORDS[tok]
    return _DAY_ABBR.get(tok)


def _parse_time(text):
    mt = _TIME.match(str(text))
    if not mt:
        return None
    hours, minutes = int(mt.group(1)), int(mt.group(2)) if mt.group(2) else 0
    if hours > 23 or minutes > 59:
        return None
    return hours * 60 + minutes


def _range_days(a, b):
    if a not in _ORDER or b not in _ORDER:
        return [a]
    ia, ib = _ORDER.index(a), _ORDER.index(b)
    if ib < ia:
        ib += 7
    return [_ORDER[i % 7] for i in range(ia, ib + 1)]


def parse(text):
    """{getDay: [{start, end[, nota]}]} or None, as hours.mjs parse(). A
    bracketed word after an hour («8Hs (odontopediatría)») becomes that
    opening's `nota`, as written."""
    if text is None:
        return None
    notes = []

    def mark(m):
        notes.append(m.group(1).strip())
        return " " + "§" * len(notes) + " "
    s = _norm(_NOTE.sub(mark, str(text)))
    if not s:
        return None
    s = _SINGLE_RANGE.sub(lambda m: f"{_SINGLE_NAME[m.group(1)]} a {_SINGLE_NAME[m.group(2)]}", s)
    week = {}
    recent = []  # the openings the last hour added: a note right after is theirs

    def add(days, start, end):
        # Only what THIS hour created: an earlier hour of the same days, or a plain
        # opening written before, keeps no note that comes after another hour.
        recent.clear()
        for day in days:
            slots = week.setdefault(day, [])
            if any(x["start"] == start and x["end"] == end for x in slots):
                continue
            op = {"start": start, "end": end}
            slots.append(op)
            recent.append(op)

    pd, last_was_time, saw_any = [], False, False
    for m in _RE.finditer(s):
        if m.group(8) is not None:
            nota = notes[len(m.group(8)) - 1] if len(m.group(8)) <= len(notes) else ""
            for op in recent:
                if nota and not op.get("nota"):
                    op["nota"] = nota
            recent.clear()
            continue
        if m.group(1) is not None and m.group(2) is not None:
            a, b = _day_index(m.group(1)), _day_index(m.group(2))
            if a is None or b is None:
                continue
            if last_was_time:
                pd = []
            pd = pd + _range_days(a, b)
            last_was_time = False
            recent.clear()
        elif m.group(3) is not None and m.group(4) is not None:
            s1, e1 = _parse_time(m.group(3)), _parse_time(m.group(4))
            if s1 is None or e1 is None or e1 <= s1:
                continue
            add(pd, s1, e1)
            last_was_time = saw_any = True
        elif m.group(5) is not None:
            t = _parse_time(m.group(5))
            if t is None:
                continue
            add(pd, t, None)
            last_was_time = saw_any = True
        elif m.group(6) is not None:
            d6 = _day_index(m.group(6))
            if d6 is None:
                continue
            if last_was_time:
                pd = []
            pd.append(d6)
            last_was_time = False
            recent.clear()
        elif m.group(7) is not None:
            t2 = _parse_time(m.group(7))
            if t2 is None:
                continue
            add(pd, t2, None)
            last_was_time = saw_any = True
    if not saw_any:
        return None
    return week if any(week.values()) else None


def _js_day(date):
    return (date.weekday() + 1) % 7


def _is_business_day(date, closed=frozenset()):
    return (1 <= _js_day(date) <= 5 and (date.month, date.day) not in _FERIADOS
            and date.isoformat() not in closed)


def _closed_set(closed):
    return frozenset(str(x)[:10] for x in (closed or ()))


def _parse_monthly(norm_text):
    m = _MONTHLY.search(norm_text)
    if not m:
        return None
    what = re.sub(rf"{_S}+", " ", m.group(2))
    rule = {"nth": _NTH[m.group(1)], "habil": what == "dia habil", "dow": None, "min": None}
    if not rule["habil"] and what != "dia":
        rule["dow"] = _day_index(what)
        if rule["dow"] is None:
            return None
    mt = _MONTHLY_AT.search(norm_text)
    if mt:
        rule["min"] = _parse_time(mt.group(1))
    return rule


def _monthly_occurrence(rule, year, month, closed=frozenset()):
    """A site holiday is not a business day; any other rule's occurrence that
    falls on one does not happen that month (as hours.mjs ocurrenciaMensual)."""
    days = []
    for dd in range(1, calendar.monthrange(year, month)[1] + 1):
        d = datetime.date(year, month, dd)
        if rule["habil"]:
            if not _is_business_day(d, closed):
                continue
        elif rule["dow"] is not None and _js_day(d) != rule["dow"]:
            continue
        days.append(d)
    if not days:
        return None
    if rule["nth"] == -1:
        hit = days[-1]
    else:
        hit = days[rule["nth"] - 1] if rule["nth"] - 1 < len(days) else None
    if hit is not None and not rule["habil"] and hit.isoformat() in closed:
        return None
    return hit


def _monthly_state(rule, now, closed=frozenset()):
    today = now.date()
    now_min = now.hour * 60 + now.minute
    for k in range(15):
        index = today.month - 1 + k
        year, month = today.year + index // 12, index % 12 + 1
        d = _monthly_occurrence(rule, year, month, closed)
        if d is None:
            continue
        off = (d - today).days
        if off < 0:
            continue
        if off == 0 and rule["min"] is not None and now_min >= rule["min"]:
            continue
        return {"abierto": False,
                "proxima": _ABBR_OUT[_js_day(d)] + (" " + fmt.hour_text(rule["min"]) if rule["min"] is not None else ""),
                "dia": _js_day(d), "min": rule["min"], "off": off, "fecha": d.isoformat()}
    return None


def notas(text):
    """The notes of a weekly sign's openings («odontopediatría»), in the order
    of the week, each once: the groups of patients some of its hours are for.
    [] for a sign with no note or no weekly hours. Twin of hours.mjs notas()."""
    week, out = parse(text) or {}, []
    for day in (1, 2, 3, 4, 5, 6, 0):  # getDay numbering, read Monday first
        for op in week.get(day, []):
            if op.get("nota") and op["nota"] not in out:
                out.append(op["nota"])
    return out


# A note for children, read as the home search reads one (search.mjs
# DE_CHICOS; tests/test_usability_round37_chat.py pins the two equal), and
# the age under which a person is a child for it (search.mjs porEdad: a row
# that starts at 15 is an adults' row).
CHILDREN_NOTE = re.compile(r"infantil|infanto|pediatr|\bnin[oa]s?\b|adolesc|juvenil|\bbebes?\b")
CHILD_UNDER = 15


def children_note(text):
    """The group of a weekly sign that is for children («odontopediatría»),
    or None (usability round 37, P2)."""
    for nota in notas(text):
        plano = "".join(c for c in unicodedata.normalize("NFD", nota.lower()) if not unicodedata.combining(c))
        if CHILDREN_NOTE.search(plano):
            return nota
    return None


def estado(text, now, closed=(), off=(), nota=None):
    """Open now / next opening of the schedule `text` at `now` (naive datetime
    on the installation's clock); None when the text is not a schedule. The
    same dict hours.mjs estado() returns.

    `closed`: the site holidays (ISO dates, site_holidays.by_date()). A holiday
    keeps the sign's SUNDAY hours («domingos y feriados»): a weekday-only
    walk-in is closed that day and the next open day is given; an opening 7
    days or more away also carries `fecha`.

    `off`: days the sign's own source is shut (a doctor's leave, ISO dates): the
    day keeps NO hours at all, not even Sunday's, and pushes the horizon like a
    holiday. Only the weekly hours read it, not a monthly recurrence.

    `nota`: only the openings of that group («odontopediatría») — the next
    window of the patients they are for (usability round 36, J4); None when
    the sign has none."""
    closed = _closed_set(closed)
    off = _closed_set(off)
    rule = _parse_monthly(_norm(text))
    if rule:
        monthly = _monthly_state(rule, now, closed)
        if monthly:
            return monthly
    week = parse(text)
    if not week:
        return None
    nm = now.hour * 60 + now.minute
    if nota is not None:
        return _estado_pass(week, now, nm, closed, nota, off)

    # An opening with a `nota` («odontopediatría») is for some patients only:
    # the sign says the plain hours first, the noted ones only when there are
    # no others, and then with the note (usability round 21, J4).
    for plain in (True, False):
        out = _estado_pass(week, now, nm, closed, plain, off)
        if out is not None:
            return out
    return {"abierto": False, "proxima": None}


def _estado_pass(week, now, nm, closed, plain, shut=frozenset()):
    def hours_of(day, regular=False):
        # `regular`: the weekday's own hours, as if the day were not closed
        if not regular and day.isoformat() in shut:
            return []
        ops = week.get(0 if not regular and day.isoformat() in closed else _js_day(day), [])
        if isinstance(plain, str):  # one group's openings (round 36, J4)
            return [op for op in ops if op.get("nota") == plain]
        return [op for op in ops if not op.get("nota")] if plain else ops

    for op in hours_of(now.date()):
        if op["end"] is not None and op["start"] <= nm < op["end"]:
            out = {"abierto": True, "proxima": None, "hasta": op["end"]}
            if op.get("nota"):
                out["nota"] = op["nota"]
            return out
    # Day by day from today; each holiday on the way pushes the horizon one day.
    # The first closed day that held a window of its own weekday is `salta`:
    # the sign names it before the window it reads instead, «Lun 7 cerrado;
    # Mié 9 de 8 a 11:30» (usability round 37, J8: Monday 7 was skipped
    # silently, as if Mondays had no hours). EVERY such day on the way is in
    # `saltas`, in date order — «Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9
    # de 11:30 a 12» (usability round 50, J1: Tuesday 8, a holiday, was
    # dropped after Monday 7); `salta` stays the first.
    best, horizon, off, saltas = None, 7, 0, []

    def skipped(day, off):
        # a closed day that held a window of its own weekday (today: a window
        # not over yet, its end or else its start)
        return (day.isoformat() in closed or day.isoformat() in shut) and any(
            not (off == 0 and (op["start"] if op["end"] is None else op["end"]) <= nm)
            for op in hours_of(day, regular=True))

    while off <= horizon and best is None:
        day = now.date() + datetime.timedelta(days=off)
        cerrado = day.isoformat() in closed or day.isoformat() in shut
        if cerrado and horizon < 60:
            horizon += 1
        for op in hours_of(day):
            t = op["start"]
            if off == 0 and t <= nm:
                continue
            if best is None or t < best["t"]:
                best = {"off": off, "t": t, "d": _js_day(day), "fecha": day, "end": op["end"],
                        "nota": op.get("nota")}
        if best is None and skipped(day, off):
            saltas.append(off)
        off += 1
    # That horizon can end before the first window: a Tuesday-only sign read
    # on a Friday with Monday and Tuesday closed, a Friday-only one across two
    # closed Fridays. Go on to the first window, at most 60 days ahead
    # (usability round 38, J5). Twin of hours.mjs pasada().
    while best is None and off <= 60:
        day = now.date() + datetime.timedelta(days=off)
        for op in hours_of(day):
            if best is None or op["start"] < best["t"]:
                best = {"off": off, "t": op["start"], "d": _js_day(day), "fecha": day, "end": op["end"],
                        "nota": op.get("nota")}
        if best is None and skipped(day, off):
            saltas.append(off)
        off += 1
    if best is None:
        return None
    out = {"abierto": False, "proxima": _ABBR_OUT[best["d"]] + " " + fmt.hour_text(best["t"]),
           "dia": best["d"], "min": best["t"], "off": best["off"]}
    if saltas:
        out["salta"], out["saltas"] = saltas[0], saltas
    if best["off"] >= 7:  # a weekday name alone would name this week's day
        out["fecha"] = best["fecha"].isoformat()
    if best["end"] is not None:  # when that opening closes (2026-11-24)
        out["fin"] = best["end"]
    if best["nota"]:
        out["nota"] = best["nota"]
    return out
