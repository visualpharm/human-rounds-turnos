"""The public listings' table, drawn by the server — the Python twin of the
markup builders of static/platform/listing.mjs (toolsHtml, tableHtml, cellHtml
and what they call).

Since 2026-11-17 the page arrives with the SAME table the browser would draw,
at every width, so listing.mjs only brings it to life: it builds its own markup
from the payload, compares it with what the server wrote and, when they agree,
keeps the DOM as it is (`data-ssr-match="1"` on the slot) — no second draw, no
shift. When they disagree (a `?q=`, a facet in the URL, the signed-in profile
picking an age or sex filter, a clock that moved between the cache and the
visit) it draws as it always did, so an inexact port costs a shift, never a
broken list. `tests/e2e/catalog-listing-layout-shift.spec.mjs` loads the real
pages and asserts data-ssr-match=1; `tests/test_listing_ssr_numbers.py`
pins the two show rules equal.

Same words as the module on purpose: every string goes through the catalog key
and the Spanish default listing.mjs uses. A change to one side is a change to
the other.
"""
import datetime
import re
import unicodedata

from app.core import format as fmt
from app.core import hours_parse
from app.core import i18n
from app.patient_web import site_base
from app.patient_web import site_schedule

# Above how many rows a list gets its own search box, and on a phone a sort
# select (listing.mjs `RULES`, the single place both sides read)
_PLACE_COLS = ("area", "centro", "lugar")
_PLACE_NOWRAP_CHARS = 40
SEARCH_ABOVE = 15
PHONE_SORT_ABOVE = 5

_KIND = {"turno": "strong", "ok": "ok", "green": "ok", "verde": "ok",
         "solicitud": "muted", "walkin": "muted", "gray": "muted", "muted": "muted",
         "amber": "warn", "warn": "warn", "accent": "accent", "strong": "strong"}
_COLAPSA = ("solicitud", "walkin")
_AV_TRACK = {"nombre": "minmax(150px,1.25fr)", "centro": "minmax(96px,.78fr)",
             "orden": "minmax(72px,.55fr)", "proximo": "minmax(max-content,1.45fr)",
             "_": "minmax(96px,.78fr)"}
_DAY_KEYS_SUN_FIRST = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
_DAYS_SUN_FIRST = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def _t(key, default, **variables):
    return i18n.t_or(key, default, i18n.active(), **variables)


def esc(value):
    text = "" if value is None else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def nofollow(href):
    """robots.txt closes /service/*/book: a link to a booking step is drawn
    rel=nofollow (twin of nofollow() in listing.mjs)."""
    return ' rel="nofollow"' if href and "/book" in href else ""


def norm(value):
    text = str(value or "").lower()
    return re.sub("[̀-ͯ]", "", unicodedata.normalize("NFD", text))


def _today():
    return site_base._today_art()


def _parse_iso(value):
    m = _ISO.match(str(value or ""))
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _dias_hasta(iso):
    d = _parse_iso(iso)
    return None if d is None else (d - _today()).days


def _bucket(days):
    return "w" + str(10 if days is None else max(0, min(10, round_half_up(days / 3))))


def round_half_up(x):
    """JS Math.round: halves go up."""
    return int(x // 1 + (1 if x - x // 1 >= 0.5 else 0))


def _dia(iso):
    """dates.mjs dia(): «Hoy» / «Mañana» / the long date; '' if no date."""
    d = _parse_iso(iso)
    if d is None:
        return ""
    hoy = _today()
    if d == hoy:
        return _t("date.today", "Hoy")
    if d == hoy + datetime.timedelta(days=1):
        return _t("date.tomorrow", "Mañana")
    day = site_schedule._day_name(d.weekday())
    month = _t(f"date.month_full.{d.month}", site_schedule._MONTH_FULL[d.month - 1])
    if d.year != hoy.year:
        return _t("date.long_year", "{day} {n} de {month} de {year}",
                  day=day, n=d.day, month=month, year=d.year)
    return _t("date.long", "{day} {n} de {month}", day=day, n=d.day, month=month)


def _fecha_en_frase(iso, hora, hoy=None):
    return site_schedule._short_date_in_phrase(iso, hora, hoy or _today())


def _fecha_corta(iso, hora):
    w = _fecha_en_frase(iso, hora)
    return _t("listing.book_verb", "Sacar") + " " + w if w else ""


def _fecha_sola(iso, hora):
    """'Vie 20, 08:00': the time button without its verb, where «Sacar …»
    would push «Más horarios» past the row (site_shell `_FIT_JS`). Twin of
    listing.mjs fechaSola()."""
    return site_schedule._short_date(iso, hora, _today(), week=True) or ""


def _with_weekday_article(day):
    if not _t("date.article", "el"):
        return _t("date.weekday_with_article", "{day}", day=day)
    # the language's own case of a weekday: «am Montag», never «am montag»
    # (round 32, J7; twin of listing.mjs withWeekdayArticle)
    lowered = day[:1].lower() + day[1:] if site_schedule.lowers_weekdays() else day
    return _t("date.weekday_with_article", "el {day}", day=lowered)


def _kind_cls(kind):
    return _KIND.get(kind, "muted")


def icon(name, cls=""):
    return f'<span class="lst-ico lst-ico--{name}{" " + cls if cls else ""}" aria-hidden="true"></span>'


def sid(col):
    return col.get("id") or col.get("key")


# ---- the small pieces ------------------------------------------------------

def time_pill(bucket, dow, fecha, hora, href, short_label, bare_label=""):
    d = str(dow or "")
    relative = d in (_t("date.today", "Hoy"), _t("date.tomorrow", "Mañana"))
    dl = d[:1].lower() + d[1:] if d else d
    when = dl if relative else (_with_weekday_article(d) if d else d)
    full = (_t("listing.book_verb", "Sacar") + " " + when
            + (" " + fecha if fecha else "") + (", " + hora if hora else ""))
    label = short_label or full
    bare = f' data-bare="{esc(bare_label)}"' if bare_label and bare_label != label else ""
    return f'<a class="lst-time lst-time--{bucket}" href="{esc(href or "#")}"{nofollow(href)}{bare}>{esc(label)}</a>'


def hours_link(p, href):
    """The whole week of a walk-in row with hours: its page (2026-11-24)."""
    if not p or not p.get("horario") or not href:
        return ""
    h = href if "#" in href else href + "#horarios"
    return f' <a class="stz-link lst-hours" href="{esc(h)}">{esc(_t("listing.walkin.hours_link", "Horarios"))}</a>'


def walkin_cell(p):
    return bool(p) and not p.get("dia") and not p.get("action") and not p.get("admision") and (
        p.get("kind") == "walkin" or bool(p.get("open")) or bool(p.get("abre")))


def grupos_walkin(rows, pcol):
    """group id -> True when every row of it is walk-in."""
    out = {}
    if not pcol:
        return out
    for r in rows:
        g = r.get("grupo")
        if not g:
            continue
        w = walkin_cell(r.get(pcol["key"]))
        out[g.get("id")] = out.get(g.get("id"), True) and w
    return out


def grupo_con_nota(g, walkin):
    if not walkin or g.get("secondary"):
        return g
    return dict(g, secondary=_t("listing.walkin.order_note", "sin turno, por llegada"))


def notice_html(p):
    """The notice a walk-in service's page opens with, the first line of its
    cell (`aviso`, the notice's title; `listing.mjs` `noticeHtml`): said WITH
    the hours, before them — a notice has no field that says the service is
    not given."""
    return f'<span class="lst-notice">{esc(p["aviso"])}</span>' if p and p.get("aviso") else ""


def open_text(text, note):
    return (f'<span class="lst-open">{esc(text)}</span>'
            + (f'<span class="lst-open-note"> {esc(note)}</span>' if note else ""))


def admision_text(p):
    v = str((p or {}).get("v") or "")
    c = str(p["admision_centro"]) if p and p.get("admision") and p.get("admision_href") and p.get("admision_centro") else ""
    i = v.find(c) if c else -1
    if i < 0:
        return ""
    return f'{esc(v[:i])}<a href="{esc(p["admision_href"])}">{esc(c)}</a>{esc(v[i + len(c):])}'


def when_or_ask(p):
    """The plain «Vení en el día» cell, and under it whom to ask the hours
    when the walk-in states none anywhere (`pregunta`, a link to the centre's
    WhatsApp or phone; usability round 56, J1). Twin of listing.mjs whenOrAsk."""
    p = p or {}
    when = f'<span class="lst-when lst-when--{_kind_cls(p.get("kind"))}">{admision_text(p) or esc(p.get("v") or "")}</span>'
    if not p.get("pregunta"):
        return when
    ask = (f'<a href="{esc(p["pregunta_href"])}">{esc(p["pregunta"])}</a>' if p.get("pregunta_href")
           else esc(p["pregunta"]))
    return f'<span class="lst-timecell">{when}<span class="lst-time-note">{ask}</span></span>'


def more_link(info_href, href, bucket):
    if not info_href or info_href == href:
        return ""
    return (f'<a class="lst-more{" lst-more--" + bucket if bucket else ""}" href="{esc(info_href)}"{nofollow(info_href)}>'
            f'{esc(_t("listing.more_times", "Más horarios"))}</a>')


def search_all_html(q, href):
    q = str(q or "").strip()
    if not q or not href:
        return ""
    import urllib.parse
    return (f'<p class="lst-empty"><a href="{esc(href + "?q=" + urllib.parse.quote(q, safe="-_.!~*()'"))}">'
            f'{esc(_t("listing.search_all", "Buscar «{q}» en todos los centros", q=q))}</a></p>')


def grupo_row_html(g, colspan):
    primary = esc(g.get("primary") or "")
    if g.get("href"):
        primary = f'<a href="{esc(g["href"])}">{primary}</a>'
    head = " lst-grp--head" if g.get("head") or g.get("href") else ""
    return (f'<tr class="lst-grp{head}"><th colspan="{colspan}"><span class="lst-grp-d">{primary}</span>'
            + (f'<span class="lst-grp-l"> {esc(g["secondary"])}</span>' if g.get("secondary") else "")
            + "</th></tr>")


def remedio_html(ap, row, path):
    rm = (ap or {}).get("remedio")
    if rm and rm.get("href") and rm.get("texto"):
        inner = (f'<span class="lst-closed-full">{esc(rm["texto"])}</span>'
                 f'<span class="lst-closed-short">{esc(rm["corto"])}</span>') if rm.get("corto") else esc(rm["texto"])
        return f' <a class="lst-closed-next" href="{esc(rm["href"])}">{inner}</a>'
    if not row:
        return ""
    esp = row.get("esp_otros_href", row.get("esp_href"))
    if esp and esp != path:
        return (f' <a class="lst-closed-next" href="{esc(esp)}">'
                f'{esc(_t("listing.noslots.other_doctors", "Otros médicos de la especialidad"))}</a>')
    if row.get("centro_href") and row["centro_href"] != path and row.get("centro"):
        return (f' <a class="lst-closed-next" href="{esc(row["centro_href"])}">'
                f'{esc(_t("listing.noslots.center", "Turnos de " + row["centro"], centro=row["centro"]))}</a>')
    return ""


def habilita_cell(ap, row, path):
    """A bookable row with nothing to book: «No hay turnos» and ONE dotted link
    that opens the rest in place (the product owner, 2026-12-01: never «Sin
    turnos, se habilitan el 22 de diciembre a las 8» in the row) — «Cuándo
    hay» when the opening date is known, «Alternativas» when there is only a
    way on, nothing when there is neither. Native <details>, no script.
    Twin of listing.mjs habilitaCell()."""
    cuando = ""
    if ap and ap.get("estado") == "fecha" and ap.get("dia"):
        w = _fecha_en_frase(ap["dia"], ap.get("hora") or "") or ap["dia"]
        cuando = _t("service.noslots.opens_from_when", "Se habilitan desde " + w, when=w)
    salida = remedio_html(ap, row, path)
    head = f'<span class="lst-closed-head">{esc(_t("service.noslots.short", "No hay turnos"))}</span>'
    if not cuando and not salida:
        return f'<span class="lst-closed">{head}</span>'
    label = (_t("listing.closed.when", "Cuándo hay") if cuando
             else _t("listing.closed.options", "Alternativas"))
    return (f'<span class="lst-closed">{head}<details class="lst-closed-more">'
            f'<summary class="link-more">{esc(label)}</summary><span class="lst-closed-body">'
            + (f'<span class="lst-closed-when">{esc(cuando)}</span>' if cuando else "")
            + salida + "</span></details></span>")


def estado_pill(bucket, dow, fecha, hora, nota):
    h = (f'<span class="lst-time lst-time--{bucket}"><span class="lst-time-d">{esc(dow)}</span>'
         + (f'<span class="lst-time-sep"> </span><span class="lst-time-f">{esc(fecha)}</span>' if fecha else "")
         + (f'<span class="lst-time-sep">, </span><span class="lst-time-h">{esc(hora)}</span>' if hora else "")
         + "</span>")
    if nota:
        h += f'<span class="lst-time-note">{esc(nota)}</span>'
    return f'<span class="lst-timecell">{h}</span>'


# ---- walk-ins: the sign's hours turned into «open now» / the next window ---

def closed_days():
    """The site holidays (site_holidays.py) a walk-in sign closes on — the same
    list the shell prints on `<html data-closed-days>` for hours.mjs. Read
    straight from modules.turnos: site_availability sits layers above this
    module, so going through it closes an import circle
    (tests/test_patient_site_domain_modules.py)."""
    try:
        from app.modules.turnos import site_holidays
        return frozenset(site_holidays.by_date())
    except Exception:  # noqa: BLE001 — degrade: the sign reads its weekly hours
        return frozenset()


def walkin_state(horario, now=None, closed=None, off=(), nota=None, edad=None):
    """What a walk-in sign says right now, in the listing's words:
    {"open": True, "hasta": "13:00"|None, "texto"} | {"open": False, "iso",
    "hora", "off", "texto": «Mañana de 8 a 13»} | None (not a schedule, or
    nothing ahead). A site holiday closes it as a Sunday does (hours_parse); `off`
    are the days the cell's own doctor is away (`cerrado` of the cell).

    A sign whose hours are partly for a group («odontopediatría») names the
    next window of each other group after its own, «Hoy de 8 a 11:30; Mié 9
    de 8 a 11:30 (odontopediatría)», in `texto` and `otros` (usability round
    36, J4: a parent read «Hoy» from the adults' morning); `nota` asks for
    one group: its window alone. The windows read as ONE line in date order,
    each closed day once and every window of each day it names
    (`_walkin_line`, usability round 49, J2); open now, that reading comes
    first and the other groups' line follows (code review of round 49, R3).

    A sign open round the clock («Las 24 horas, todos los días»,
    `site_schedule.round_the_clock`) is open now, `siempre`, and says so,
    «Abierta las 24 horas», unless its own source is shut today (usability
    round 37, J1: the Guardia said «Vení en el día», the words of a walk-in
    with no hours). Twin of listing.mjs walkinLectura().

    `edad`: the age of the person asking, when known; a child's
    (`hours_parse.CHILD_UNDER`) asks for the sign's children's group
    (`hours_parse.children_note`) when no `nota` is given (usability round
    37, P2: the chat's «para mi hijo» read the adults' morning first)."""
    if nota is None and edad is not None and edad < hours_parse.CHILD_UNDER:
        nota = hours_parse.children_note(horario)
    now = now or site_base._now_art()
    if site_schedule.round_the_clock(horario):
        if now.date().isoformat() in {str(x)[:10] for x in (off or ())}:
            return None
        return {"open": True, "hasta": None, "siempre": True, "texto": walkin_open_text({"siempre": True}),
                "paraQuien": "", "otros": ""}
    closed = closed_days() if closed is None else closed
    grupos = hours_parse.notas(horario)
    e = hours_parse.estado(horario, now, closed, off, nota=nota) if nota in grupos else None
    if e is None:
        e = hours_parse.estado(horario, now, closed, off)
        otros = [] if nota in grupos else [
            o for o in (hours_parse.estado(horario, now, closed, off, nota=n) for n in grupos if n != (e or {}).get("nota"))
            if o and (o["abierto"] or o.get("dia") is not None) and not _same_window(o, e)]
    else:
        otros = []
    w = _walkin_phrase(e, now)
    if w is None:
        return None
    # open now, the other groups follow as the same one line by date, each
    # closed day once (code review of round 49, R3)
    extra = "; " + _walkin_line(horario, otros, now, closed) if otros else ""
    w["otros"] = extra
    if w["open"]:
        w["texto"] += extra
        w["paraQuien"] += extra
    elif otros:
        # every window by date, each with its group: the sign's own never
        # before an earlier one of another group (code review of round 43,
        # finding 9); `iso`/`hora` stay the sign's own, which sort the cell
        w["texto"] = _walkin_line(horario, [e] + otros, now, closed)
    return w


def _walkin_line(horario, readings, now, closed):
    """The readings of a sign with groups (all of them when the sign is not
    open now, the other groups' after the open one, R3) as ONE line in date
    order — a reading open now first: each closed day a reading skipped said
    once, at its date, and each
    day a reading lands on with EVERY window of that day, the group's ones
    with their note — «Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a
    11:30; Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30»
    (usability round 49, J2: each group's line came glued after the other's,
    closed days out of order, and Tuesday 15's adult afternoon unnamed). Twin
    of listing.mjs walkinVentanas()."""
    hoy = now.date()
    mensual = bool(hours_parse._parse_monthly(hours_parse._norm(horario)))
    abiertas = [_walkin_phrase(v, now)["texto"] for v in readings if v.get("abierto")]
    partes, dias = {}, {}
    cerrados = set()
    for v in readings:
        if v.get("abierto"):
            continue
        cerrados.update(_skipped_days(v, hoy))
    # by date, so a day's first reading is its earliest: today, nothing before
    # it is still ahead; another day, every window of it is
    for v in _by_date([v for v in readings if not v.get("abierto")]):
        dias.setdefault(v.get("fecha") or (hoy + datetime.timedelta(days=v["off"])).isoformat(), v)
    for iso, v in dias.items():
        ops = [] if mensual or v.get("min") is None else _openings_of_day(
            horario, iso, v["min"] - 1 if v["off"] == 0 else -1, closed, todas=True)
        if not ops:
            partes[iso] = _walkin_phrase(dict(v, salta=None, saltas=None), now)["texto"]
            continue
        primera = dict(v, salta=None, saltas=None, min=ops[0]["start"], fin=ops[0]["end"], nota=ops[0].get("nota"))
        partes[iso] = _and_windows(_walkin_phrase(primera, now)["texto"], ops[1:])
    # the closed days between the days it reads, each run said once (R2)
    corrida = []
    for iso in sorted(set(partes) | cerrados) + [None]:
        if iso is not None and iso in cerrados and iso not in partes:
            corrida.append(iso)
            continue
        if corrida:
            partes[corrida[0]] = _closed_run(corrida, hoy)
            corrida = []
    return "; ".join(abiertas + [partes[iso] for iso in sorted(partes)])


# From how many closed days in a row a run reads as one range, «Lun 7
# cerrado hasta el vie 25 dic» (code review of round 50, R2: a three-week
# leave printed fifteen «cerrado» parts); fewer stay named one by one. Twin
# of listing.mjs RANGO_DESDE.
_RANGE_FROM = 3


def _closed_run(isos, hoy):
    """Consecutive closed days a reading skipped, in date order, as the
    listing says them: one by one, «Mañana, lunes 7 cerrado; Mar 8
    cerrado», or from _RANGE_FROM on as one range, «Mañana, lunes 7 cerrado
    hasta el vie 25 dic». Twin of listing.mjs cerradosTexto()."""
    if len(isos) < _RANGE_FROM:
        dias = [_walkin_day(d, hoy, False) for d in isos]
        return "; ".join(_t("listing.walkin.closed_day", f"{d} cerrado", day=d) for d in dias)
    dia = _walkin_day(isos[0], hoy, False)
    hasta = site_schedule._short_date_in_phrase(isos[-1], None, hoy)
    # {last} with its article (es «el vie 25 dic»), {last_date} bare for a
    # language whose preposition takes none (de «bis Fr. 25 Dez.»)
    return _t("listing.walkin.closed_through", f"{dia} cerrado hasta {hasta}", day=dia, last=hasta,
              last_date=site_schedule._short_date_in_phrase(isos[-1], None, hoy, article=False))


def _openings_of_day(horario, iso, desde, closed, todas=False):
    """The openings of a weekly sign on day `iso` that start after minute
    `desde`, by start; a site holiday reads Sunday's hours, as
    hours_parse.estado does. `todas`: the groups' openings too. Twin of
    hours.mjs masTarde()."""
    week = hours_parse.parse(horario) or {}
    clave = 0 if iso in hours_parse._closed_set(closed) else (datetime.date.fromisoformat(iso).weekday() + 1) % 7
    return sorted((op for op in week.get(clave, []) if (todas or not op.get("nota")) and op["start"] > desde),
                  key=lambda op: op["start"])


def _and_windows(out, ops):
    """`out` followed by each later window of its day, one whole phrase
    around the reading so far, `{when}` (code review of round 47, N1); a
    group's window with its note."""
    for op in ops:
        a_hm = fmt.hour_text(op["start"])
        a = fmt._hour_short(a_hm)
        if op["end"] is None:
            out = i18n.t_or("listing.walkin.and_from", "{when} y desde las {desde}", i18n.active(),
                            when=out, desde=a, desde_hm=a_hm)
        else:
            b_hm = fmt.hour_text(op["end"])
            out = i18n.t_or("listing.walkin.and_window", "{when} y de {desde} a {hasta}", i18n.active(),
                            when=out, desde=a, hasta=fmt._hour_short(b_hm), desde_hm=a_hm, hasta_hm=b_hm)
        if op.get("nota"):
            out += f" ({op['nota']})"
    return out


def walkin_rest_of_day(horario, w):
    """The reading of a closed sign `w` (`walkin_state`) with the later
    windows of that day, «Jue 10 de 8 a 12:30 y de 14 a 16»: the service
    page's «Próxima atención» and the chat name every window of that day, not
    only its first (usability round 47, J5). Each window is one whole phrase
    around the reading so far, `{when}` (code review of round 47, N1). Only
    for a weekly sign with no groups (a sign with groups names every window of
    each day it reads in `walkin_state` itself, `_walkin_line`, round 49 J2;
    a monthly rule names its own day, R8) and a reading with an hour; ''
    otherwise. The listing's cell says it too (`enrich_walkins`, twin of
    listing.mjs walkinCelda; usability round 48, J4)."""
    if not w or w.get("open") or not w.get("iso") or not w.get("hora") or hours_parse.notas(horario):
        return ""
    if hours_parse._parse_monthly(hours_parse._norm(horario)):
        return ""
    try:
        datetime.date.fromisoformat(w["iso"])
        h, m = str(w["hora"]).split(":")
        desde = int(h) * 60 + int(m)
    except ValueError:
        return ""
    ops = _openings_of_day(horario, w["iso"], desde, closed_days())
    return _and_windows(w.get("texto") or "", ops) if ops else ""


def _by_date(windows):
    """The windows of a sign by date: open now first, then the day ahead,
    then the hour; a tie keeps the given order (the sign's own first). Twin
    of listing.mjs porFecha()."""
    def key(v):
        return (-1 if v.get("abierto") else int(v.get("off") or 0), -1 if v.get("min") is None else v["min"])
    return sorted(windows, key=key)


# What makes two readings of one sign the same window: open or not, and every
# bound it names. Two groups open now until different hours are two windows
# (code review of round 36, finding 8: «8 a 12» and «9 a 11» read as one).
# Twin of WINDOW_KEYS in listing.mjs.
_WINDOW_KEYS = ("abierto", "off", "dia", "min", "hasta", "fin")


def _same_window(a, b):
    return bool(a and b) and all(a.get(k) == b.get(k) for k in _WINDOW_KEYS)


def _walkin_phrase(e, now):
    """One window of a sign (an hours_parse.estado) in the listing's words."""
    if not e:
        return None
    if e["abierto"]:
        hasta = None if e.get("hasta") is None else fmt.hour_text(e["hasta"])
        texto = walkin_open_text({"hasta": hasta})
        # open now for some patients only: who (code review of round 21)
        para_quien = f" ({e['nota']})" if e.get("nota") else ""
        return {"open": True, "hasta": hasta, "texto": texto + para_quien, "paraQuien": para_quien}
    if e.get("dia") is None:
        return None
    iso = e.get("fecha") or (now.date() + datetime.timedelta(days=e["off"])).isoformat()
    hora = "" if e.get("min") is None else fmt.hour_text(e["min"])
    fin = "" if not hora or e.get("fin") is None else fmt.hour_text(e["fin"])
    dia = _walkin_day(iso, now.date(), bool(hora)) or (
        _t("date.today", "Hoy") if e["off"] == 0 else _t("date.tomorrow", "Mañana") if e["off"] == 1
        else _t(f"date.day.{_DAY_KEYS_SUN_FIRST[e['dia']]}", _DAYS_SUN_FIRST[e["dia"]]))
    texto = walkin_window(dia, hora, fin)
    if e.get("nota"):  # only noted hours ahead: who they are for (round 21, J4)
        texto += f" ({e['nota']})"
    # every closed day it skipped, in date order (round 37, J8; round 50, J1)
    # a long run of them as one range (code review of round 50, R2)
    cerrados = _skipped_days(e, now.date())
    if cerrados:
        texto = _closed_run(cerrados, now.date()) + "; " + texto
    return {"open": False, "iso": iso, "hora": hora, "off": e["off"], "texto": texto}


def _skipped_days(e, hoy):
    """The closed days a reading skipped (hours_parse.estado `saltas`, else
    its one `salta`), as ISO dates in date order. Twin of listing.mjs
    saltados()."""
    offs = e.get("saltas")
    if offs is None:
        offs = [] if e.get("salta") is None else [e["salta"]]
    return [(hoy + datetime.timedelta(days=o)).isoformat() for o in offs]


def walkin_open_text(p):
    """A walk-in open now, in the listing's words — the ONE builder of the
    label every surface prints (the search and centre rows, the service
    page, the chat): «Abierta las 24 horas» for a sign open round the clock
    (`siempre`, usability round 37, J1), else «Atiende ahora» and its closing
    hour, «hasta las 13:00». `p`: {"siempre", "hasta"}. Twin of listing.mjs
    abiertaTexto()."""
    head, until = walkin_open_parts(p)
    return head + (" " + until if until else "")


def walkin_open_parts(p):
    """walkin_open_text() in its two parts, for the pill that prints them on
    two lines: (label, closing hour or '')."""
    if p.get("siempre"):
        return _t("listing.walkin.open_24h", "Abierta las 24 horas"), ""
    hasta = p.get("hasta")
    return (_t("listing.walkin.open_now", "Atiende ahora"),
            _t("listing.walkin.until", "hasta las " + hasta, hora=hasta) if hasta else "")


def _walkin_day(iso, hoy, con_hora=True):
    """The day of the next walk-in window: the short date of the booking
    buttons («Hoy», «Lun 7»), and tomorrow with its weekday and number plus
    the separator the short date puts before an hour — «Mañana, viernes 4,»
    — since a bare «Mañana de 8 a 13» read as «mornings» (usability round
    35, F8). The separator only when an hour follows (`con_hora`): a window
    with no hour ends at the number, «Mañana, viernes 4» (code review of
    round 35, finding 7). Twin of listing.mjs diaWalkin()."""
    corta = site_schedule._short_date(iso, None, hoy, week=True)
    if not corta or corta != _t("date.tomorrow", "Mañana"):
        return corta
    sep = (site_schedule._shape_of(i18n.active()) or {}).get("hour", ", ").rstrip() if con_hora else ""
    return site_schedule._friendly_date(iso, None, hoy) + sep


def walkin_window(dia, desde, hasta):
    """The next walk-in window as ONE phrase: «Hoy de 18 a 21», «Mañana de 8
    a 12», «Vie 20 de 8:30 a 12»; a sign with no closing hour, «Hoy desde las
    16»; no hour at all, the day. Never «Abre …» (the product owner,
    2026-12-01: the patient reads when to come, not a verb about the place).
    Twin of listing.mjs walkinWindow()."""
    if not desde:
        return dia
    d = fmt._hour_short(desde)
    if not hasta:
        return _t("listing.walkin.window_from", f"{dia} desde las {d}", day=dia, desde=d, desde_hm=desde)
    h = fmt._hour_short(hasta)
    return _t("listing.walkin.window", f"{dia} de {d} a {h}", day=dia, desde=d, hasta=h, desde_hm=desde, hasta_hm=hasta)


def enrich_walkins(cols, rows):
    """listing.mjs enrichWalkins on COPIES of the rows (the payload stays as
    the server holds it; the browser enriches its own copy the same way)."""
    now = site_base._now_art()
    closed = closed_days()
    out = []
    for r in rows:
        copy = None
        for c in cols:
            if c.get("t") not in ("proximo", "estado"):
                continue
            p = r.get(c["key"])
            if not p or p.get("dia") or not p.get("horario"):
                continue
            w = walkin_state(p["horario"], now, closed, p.get("cerrado") or ())
            if not w:
                continue
            np = dict(p)
            if w["open"]:
                np["open"] = True
                if w["hasta"] is not None:
                    np["hasta"] = w["hasta"]
                if w.get("siempre"):
                    np["siempre"] = True
                np["paraQuien"] = w.get("paraQuien") or ""
                np["sort"] = "1!" + (p.get("sort") or "")
            else:
                # every window of that day, as the service page says it
                # (usability round 48, J4)
                np["abre"] = {"off": w["off"], "hora": "", "fecha": "",
                              "dow": walkin_rest_of_day(p["horario"], w) or w["texto"]}
                np["sort"] = "1" + w["iso"] + w["hora"]
            copy = copy or dict(r)
            copy[c["key"]] = np
        out.append(copy or r)
    return out


# ---- uniform columns -------------------------------------------------------

def _es_plano(p):
    return bool(p) and not p.get("dia") and not p.get("open") and not p.get("abre") \
        and not p.get("habilita") and not p.get("admision")


def colapso_uniforme(cols, rows, all_rows, section=False):
    skip, tipos = set(), []
    # A section folds nothing: its place is its rows' identity, and every
    # section keeps the same columns so the times line up page-wide.
    if section:
        return skip, tipos
    pagina = all_rows if all_rows else rows
    if rows:
        for i, c in enumerate(cols):
            tipo = None
            # a context column no shown row fills says nothing: not drawn
            # (usability round 50, J4; twin of listing.mjs colapsoUniforme); a
            # «+N centros» control (`extra`) fills it too (code review R5)
            if c.get("sub") and not any(r.get(c["key"]) or r.get(c["key"] + "_todas")
                                        or (c.get("extra") and r.get(c["extra"])) for r in rows):
                skip.add(i)
                continue
            if c.get("t") == "proximo":
                p0 = rows[0].get(c["key"]) or {}
                t0 = p0.get("kind") if p0.get("kind") in _COLAPSA else None
                if t0 and all(_es_plano(rows_p := (r.get(c["key"]) or {})) and rows_p.get("v") == p0.get("v")
                              for r in rows):
                    tipo = t0
            if c.get("sub") and c.get("t") in ("link", "text") and len(pagina) > 1:
                # the line under the place counts too: two venues, two places
                def _lugar_id(r, c=c):
                    return (str(r.get(c.get("same") or "") or r.get(c.get("href") or "") or r.get(c["key"]) or "")
                            + "|" + str(r.get(c["key"] + "_sub") or ""))
                p0 = pagina[0]
                id0 = (_lugar_id(p0) if (p0.get(c.get("same") or "") or p0.get(c.get("href") or "") or p0.get(c["key"]))
                       else "")
                if id0 and all(
                        not (isinstance(r.get(c["key"] + "_todas"), list) and len(r[c["key"] + "_todas"]) > 1)
                        and _lugar_id(r) == id0
                        for r in pagina):
                    skip.add(i)
                    continue
            if c.get("t") == "orden" and pagina and not any(r.get(c["key"]) for r in pagina) \
                    and any(r.get(c["key"]) is False for r in pagina):
                if all(r.get(c["key"]) is False for r in pagina):
                    tipo = "sin_orden"
                else:
                    skip.add(i)
                    continue
            # «Con orden» on every row of a page with several rows: said once
            # (twin of listing.mjs colapsoUniforme).
            if c.get("t") == "orden" and len(pagina) > 1 and all(r.get(c["key"]) is True for r in pagina):
                tipo = "con_orden"
            if tipo:
                skip.add(i)
                if tipo not in tipos:
                    tipos.append(tipo)
    return skip, tipos


def elige_lugar(cols, skip):
    """True when the list compares places: a centre/place column is DRAWN
    (not in `skip`), so the collapse note may say «Elegí dónde atenderte»
    (code review of round 50, R6: a search that dropped the empty «Centro»
    column still invited choosing a place). Twin of listing.mjs eligeLugar."""
    return any(c.get("key") in ("centro", "lugar") for i, c in enumerate(cols) if i not in skip)


def nota_colapso(tipo, n, elegir):
    if tipo == "sin_orden":
        return _t("listing.note.no_order", "No hace falta orden médica.")
    if tipo == "con_orden":
        return _t("listing.note.with_order", "Hace falta orden médica.")
    if tipo == "solicitud":
        if n > 1 and elegir:
            return _t("listing.note.request_choose",
                      "Elegí dónde atenderte: el centro te confirma la fecha y la hora del turno.")
        return _t("listing.note.request_one", "El centro te confirma la fecha y la hora del turno.")
    if n > 1:
        return _t("listing.note.walkin_many", "Se atienden sin turno, por llegada.")
    return _t("listing.note.walkin_one", "Se atiende sin turno, por llegada.")


# ---- the list ---------------------------------------------------------------

class Listing:
    """One list's state and markup; `html()` is what listing.mjs puts in the
    slot at its first draw."""

    def __init__(self, cols, rows, opts, path=""):
        self.opts = opts or {}
        self.path = path or ""
        self.cols = list(cols)
        self.ranked = self.opts.get("rank") == "popularidad"
        rows = list(rows or [])
        if self.ranked:
            rows = ordenar_por_popularidad(rows)
        self.rows = enrich_walkins(self.cols, rows)
        o = self.opts
        self.filters = o.get("filters") or []
        self.facets = [f for f in self.filters if f.get("t") == "facet"]
        n = len(self.rows)
        # opts.section (2026-11-19): one section of a grouped page — its title
        # under the page's one search box, no header row, the same column
        # widths in every section so the times line up.
        self.section = o.get("section") is True
        # opts.groupHeads: rows grouped under headings keep the page's order
        self.heads = o.get("groupHeads") is True
        self.want_sort = o.get("sort") is not False and not self.section and not self.heads
        self.want_search = o.get("search") is True or (o.get("search") is not False and n > SEARCH_ABOVE)
        self.want_filters = len(self.filters) > 0
        self.want_phone_sort = self.want_sort and n > PHONE_SORT_ABOVE
        def_key = o.get("defaultSort")
        if def_key is None and self.ranked:
            def_key = False
        if def_key is None:
            pc = next((c for c in self.cols if c.get("t") == "proximo"), None)
            def_key = sid(pc) if pc else (sid(self.cols[0]) if self.cols else None)
        self.def_key = def_key
        self.sort_key = def_key
        self.sort_dir = 1

    # state is always the default one on the server
    def _has_f(self, t):
        return any(f.get("t") == t for f in self.filters)

    def _row_facet_vals(self, r, key):
        every = r.get(key + "_todas")
        if isinstance(every, list) and every:
            return every
        return [r[key]] if r.get(key) else []

    def _facet_vals(self, key):
        seen, out = set(), []
        for r in self.rows:
            for v in self._row_facet_vals(r, key):
                if v and v not in seen:
                    seen.add(v)
                    out.append(v)
        return sorted(out)

    def _col_by_key(self, k):
        for c in self.cols:
            if sid(c) == k:
                return c
        return None

    def _sort_val(self, col, r):
        if not col:
            return ""
        if col.get("t") == "proximo":
            return (r.get(col["key"]) or {}).get("sort") or ""
        if col.get("t") == "orden":
            return 1 if r.get(col["key"]) else 0
        return norm(r.get(col["key"]) or "")

    def visible(self):
        # A section's rows come in the page's order (its sub-headings with
        # their rows, soonest first inside each): never re-sorted.
        if self.section or self.heads:
            return list(self.rows)
        col = self._col_by_key(self.sort_key)
        # At the same opening, the row a person without an order can use goes
        # first (usability study 2026-11-28, J97); mirror of listing.mjs.
        con_orden = col is not None and col.get("t") == "proximo"
        rows = sorted(self.rows, key=lambda r: (
            self._sort_val(col, r), 1 if con_orden and r.get("orden") else 0))
        # `lead` rows (the center a specialty was opened from, round 6 #39)
        # stay on top under any sort, the rest below in that sort's order
        return [r for r in rows if r.get("lead")] + [r for r in rows if not r.get("lead")]

    def _title_html(self):
        t = self.opts.get("title")
        return f'<h2 class="lst-h">{esc(t)}</h2>' if t and not self.section else ""

    def html(self):
        o = self.opts
        if not self.rows:
            return (self._title_html()
                    + f'<p class="lst-empty">{esc(o.get("empty") or _t("listing.empty", "No hay resultados."))}</p>')
        rows = self.visible()
        tools = self.tools_html() if (self.want_search or self.want_filters or self.want_phone_sort) else ""
        # A center's one search box (groupLead) searches doctors AND services:
        # it goes over both, not under «Médicos y profesionales» (usability
        # round 12, J29); mirror of listing.mjs render()
        head = tools + self._title_html() if o.get("groupLead") else self._title_html() + tools
        return (head
                + self.table_html(rows)
                + (f'<p class="lst-note">{esc(o["note"])}</p>' if o.get("note") else ""))

    # -- tools
    def tools_html(self):
        o = self.opts
        search = ""
        if self.want_search:
            examples = o.get("searchExamples") or []
            search = (
                '<div class="lst-searchgroup"><div class="lst-searchbox">' + icon("search")
                + '<input class="lst-search" type="search" inputmode="search" aria-label="'
                + esc(o.get("searchLabel") or o.get("searchPlaceholder") or _t("listing.search.aria", "Buscar"))
                + '" placeholder="'
                + esc(o.get("searchPlaceholder") or _t("listing.search.placeholder", "Servicio, estudio o especialidad"))
                # the short one for a phone of 400 px or less (usability round 30, J17)
                + ("" if o.get("searchPlaceholder") else '" data-placeholder-short="'
                   + esc(_t("listing.search.placeholder_short", "Buscar servicio")))
                + '" value="" autocomplete="off"></div>'
                + ('<p class="lst-examples"><span>' + esc(_t("listing.examples.label", "Probá:")) + "</span>"
                   + "".join(f'<a href="?q={_enc(q)}" data-search-example="{esc(q)}">{esc(q)}</a>' for q in examples)
                   + "</p>" if examples else "")
                + "</div>")
        blocks = ""
        for f in self.filters:
            t = f.get("t")
            if t == "publico":
                opts_h = "".join(
                    f'<option value="{v}"{" selected" if v == "todos" else ""}>{esc(label)}</option>'
                    for v, label in (("todos", _t("listing.age.all", "Todas las edades")),
                                     ("adultos", _t("listing.age.adults", "Adultos")),
                                     ("ninos", _t("listing.age.children", "Niños"))))
                blocks += (f'<select aria-label="{esc(_t("listing.age.aria", "Edad del paciente"))}" '
                           f'class="lst-select" data-pubk>{opts_h}</select>')
            elif t == "sexo":
                opts_h = "".join(
                    f'<option value="{v}"{" selected" if v == "" else ""}>{esc(label)}</option>'
                    for v, label in (("", _t("listing.audience.all", "Para todos")),
                                     ("F", _t("listing.audience.women", "Para mujeres")),
                                     ("M", _t("listing.audience.men", "Para varones"))))
                blocks += (f'<select aria-label="{esc(_t("listing.audience.aria", "A quién atiende"))}" '
                           f'class="lst-select" data-sexok>{opts_h}</select>')
            elif t == "facet":
                vals = self._facet_vals(f["key"])
                if len(vals) < 2:
                    continue
                opts_h = (f'<option value="">{esc(f.get("label") or "Todos")}</option>'
                          + "".join(f'<option value="{esc(v)}">{esc(v)}</option>' for v in vals))
                blocks += (f'<select aria-label="{esc(f.get("label") or "Filtrar")}" class="lst-select" '
                           f'data-facetk="{esc(f["key"])}">{opts_h}</select>')
        toggle = (f'<button type="button" class="lst-filtros" aria-expanded="false" data-filtros>{icon("filter")}'
                  f'{esc(_t("listing.filters.toggle", "Filtros"))}</button>') if blocks else ""
        sort_sel = self.sort_select_html() if self.want_phone_sort else ""
        phonebar = f'<div class="lst-phonebar">{toggle}{sort_sel}</div>' if (toggle or sort_sel) else ""
        return (f'<div class="lst-tools{" lst-tools--filters" if blocks else ""}">{search}{phonebar}'
                + (f'<div class="lst-selects">{blocks}</div>' if blocks else "") + "</div>")

    def sort_select_html(self):
        skip, _ = colapso_uniforme(self.cols, self.rows, self.rows)
        cols = [c for i, c in enumerate(self.cols)
                if i not in skip and c.get("sortable") is not False and c.get("label")]
        if not cols:
            return ""
        head = ""
        if self.def_key is False:
            head = (f'<option value=""{" selected" if self.sort_key is False else ""}>'
                    f'{esc(_t("listing.sort.suggested", "Ordenar: sugerido"))}</option>')
        body = ""
        for c in cols:
            k, col = sid(c), str(c["label"])
            lbl = col[:1].lower() + col[1:]
            full = _t("listing.sort.by", "Ordenar por " + lbl, col=lbl)
            body += (f'<option value="{esc(k)}"{" selected" if self.sort_key == k else ""} '
                     f'data-full="{esc(full)}" data-mid="{esc(_t("listing.sort.by_short", "Por " + lbl, col=lbl))}" '
                     f'data-short="{esc(col)}">{esc(full)}</option>')
        return (f'<select class="lst-select lst-sortsel" aria-label="{esc(_t("listing.sort.aria", "Ordenar la lista"))}" '
                f'data-sortsel>{head}{body}</select>')

    # -- table
    def col_cls(self, col):
        c = ["lst-td-" + ("proximo" if col.get("t") == "estado" else str(col.get("t"))),
             "lst-col-" + str(sid(col))]
        if col.get("sub"):
            c.append("lst-td-sub")
        if col.get("right"):
            c.append("lst-r")
        if col.get("hideSm"):
            c.append("lst-hide-sm")
        return f' class="{" ".join(c)}"'

    def th(self, col):
        cls = self.col_cls(col)
        if not self.want_sort or col.get("sortable") is False:
            return f'<th{cls}>{esc(col.get("label") or "")}</th>'
        on = self.sort_key == sid(col)
        caret = (" ↑" if self.sort_dir > 0 else " ↓") if on else ""
        return (f'<th{cls}><button type="button" class="lst-sort{" on" if on else ""}" '
                f'data-sort="{esc(sid(col))}">{esc(col.get("label") or "")}{caret}</button></th>')

    def table_html(self, rows):
        o = self.opts
        if not rows:
            return ('<div class="lst-body"><p class="lst-empty">'
                    + esc(o.get("emptyFilter") or _t("listing.empty_filtered", "No hay resultados. Probá quitar un filtro."))
                    + "</p></div>")
        skip, tipos = colapso_uniforme(self.cols, rows, self.rows, self.section)
        tcols = [c for i, c in enumerate(self.cols) if i not in skip]
        has_av = any(c.get("avatar") for c in tcols)
        person_sub = next((c for c in tcols if c.get("key") == "especialidad"), None) if has_av else None
        sin_fotos = has_av and not any(r.get("avatar") for r in self.rows)
        # A section's group rows are sub-headings, not lab reports: no field labels.
        has_grupos = any(r.get("grupo") for r in rows) and not self.section and not self.heads
        last_grupo = object()
        body = ""
        walkin_g = grupos_walkin(rows, next((c for c in tcols if c.get("t") == "proximo"), None))
        for i, r in enumerate(rows):
            grp = ""
            g = r.get("grupo")
            if g and g.get("id") != last_grupo:
                last_grupo = g.get("id")
                grp = grupo_row_html(grupo_con_nota(g, walkin_g.get(g.get("id"))), len(tcols))
            self._nota_en_grupo = bool(g and walkin_g.get(g.get("id")) and not g.get("secondary"))
            rh = o.get("rowHref") and r.get(o["rowHref"])
            trc = (("lst-rowlink " if rh else "") + ("lst-row-av" if has_av else "")).strip()
            tds = ""
            for ci, c in enumerate(tcols):
                label = f' data-l="{esc(c.get("label") or "")}"' if (has_grupos and ci > 0) else ""
                tds += f"<td{self.col_cls(c)}{label}>{self.cell_html(c, r, i, person_sub, sin_fotos)}</td>"
            body += (grp + "<tr" + (f' class="{trc}"' if trc else "")
                     + (f' data-href="{esc(rh)}"' if rh else "") + ">" + tds + "</tr>")
        self._nota_en_grupo = False
        # mirror of listing.mjs: results already searched carry no «no order» note
        buscado = self.opts.get("searchResults") is True
        # a note a list above on the same page already says is not said again
        dichas = self.opts.get("notesSaid") or []
        elegir = elige_lugar(self.cols, skip)
        notas = "".join(f'<p class="lst-note">{esc(nota_colapso(t, len(rows), elegir))}</p>'
                        for t in tipos if not (t == "sin_orden" and buscado) and t not in dichas)
        av_grid = ""
        if has_av:
            av_grid = " ".join(_AV_TRACK.get(sid(c), _AV_TRACK["_"]) for c in tcols if sid(c) != "especialidad")
        # listing.mjs fitPlaces() measures which place columns keep one line on desktop; the
        # server guesses from the names' length so the first frame already has that width.
        # The guess is only a starting point: the module drops or adds the same classes.
        nw = "".join(
            f" lst-nw-{sid(c)}" for c in tcols
            if sid(c) in _PLACE_COLS and rows
            and max(len(str(r.get(c.get("key")) or "")) for r in rows) <= _PLACE_NOWRAP_CHARS)
        if self.section:
            # fixed column widths: a one-line place would run over its neighbour
            title = o.get("title")
            return ('<div class="lst-body">' + (f'<h2 class="lst-h lst-h--sec">{esc(title)}</h2>' if title else "")
                    + '<div class="lst-scroll"><table class="lst-table lst-table--sec"><colgroup>'
                    + "".join(f'<col class="lst-c-{esc(sid(c))}">' for c in tcols)
                    + "</colgroup><tbody>" + body + "</tbody></table></div>" + notas + "</div>")
        return ('<div class="lst-body"><div class="lst-scroll"><table class="lst-table' + nw + '"'
                + (f' style="--lst-av-grid:{av_grid}"' if av_grid else "")
                + "><thead><tr>" + "".join(self.th(c) for c in tcols) + "</tr></thead><tbody>" + body
                + "</tbody></table></div>" + notas + "</div>")

    def _dia_parts(self, p):
        dia_txt = _dia(p["dia"])
        if not dia_txt:
            dia_txt = str(p.get("v") or "")
            ci = dia_txt.rfind(", ")
            if ci > 0 and p.get("hora"):
                dia_txt = dia_txt[:ci]
            man = _t("date.tomorrow", "Mañana")
            if dia_txt.startswith(man + ", "):
                dia_txt = man
        sp = dia_txt.find(" ")
        return (_bucket(_dias_hasta(p["dia"])),
                dia_txt[:sp] if sp > 0 else dia_txt,
                dia_txt[sp + 1:] if sp > 0 else "")

    def cell_html(self, col, r, idx, person_sub, sin_fotos):
        t, key = col.get("t"), col.get("key")
        if t == "action":
            href = r.get(col.get("href") or "accion_href") or ""
            label = r.get(key) or ""
            if not href or not label:
                return ""
            return f'<a class="lst-action" href="{esc(href)}">{esc(label)}</a>'
        if t == "estado":
            p = r.get(key) or {}
            if p.get("dia"):
                bucket, dow, fecha = self._dia_parts(p)
                return estado_pill(bucket, dow, fecha, p.get("hora") or "", "")
            nota = p.get("nota") or ""
            if p.get("open"):
                head, until = walkin_open_parts(p)
                return estado_pill("walkin", head, until + (p.get("paraQuien") or ""), "", nota)
            if p.get("abre"):
                return estado_pill("walkin", p["abre"]["dow"], p["abre"].get("fecha") or "", p["abre"].get("hora"), nota)
            return when_or_ask(p)
        if t == "proximo":
            return self._proximo_html(col, r)
        if t == "link":
            return self._link_html(col, r, person_sub, sin_fotos)
        if t == "orden":
            if r.get(key):
                return (f'<button type="button" class="lst-orden" data-orden="{idx}">'
                        f'{esc(_t("listing.order.with", "Con orden"))}{icon("info", "lst-orden-i")}</button>')
            return ""
        if t == "lugar":
            lhref = r.get(col.get("href")) or ""
            lnombre = r.get(key) or ""
            extra = r.get(col.get("extra")) or []
            if not lnombre and not extra:
                return ""
            lhtml = (f'<a class="lst-name lst-name--sub" href="{esc(lhref)}">{esc(lnombre)}</a>' if lhref
                     else f'<span class="lst-txt lst-txt--sub">{esc(lnombre)}</span>')
            if extra:
                lhtml += f' <button type="button" class="lst-masbtn" data-lugarmas="{idx}">+{len(extra)}</button>'
            return f'<span class="lst-linkcell">{lhtml}</span>'
        if t == "dot":
            dv = r.get(key) or {}
            return (f'<span class="lst-dot lst-dot--{"ok" if dv.get("ok") else "out"}">'
                    f'<span class="lst-dot-i"></span>{esc(dv.get("label") or "")}</span>')
        out_cls = " lst-txt--out" if (col.get("outKey") and r.get(col["outKey"])) else ""
        return f'<span class="lst-txt{" lst-txt--sub" if col.get("sub") else ""}{out_cls}">{esc(r.get(key) or "")}</span>'

    def _proximo_html(self, col, r):
        # the notice of its service's page when the row carries one
        # (`site_availability.with_notice`), then the cell: the notice's
        # title leads and the hours follow it (usability round 27)
        return notice_html(r.get(col["key"])) + self._proximo_cell(col, r)

    def _proximo_cell(self, col, r):
        p = r.get(col["key"]) or {}
        href =r.get("slot_href") or r.get(col.get("href") or "href") or ""
        info_href = r.get(col.get("more") or "info_href") or ""
        if p.get("action") and href:
            return ('<span class="lst-timecell">'
                    f'<a class="lst-time lst-time--ya" href="{esc(href)}"{nofollow(href)}>{esc(p["action"])}</a>'
                    + (f'<span class="lst-time-note">{esc(p["nota"])}</span>' if p.get("nota") else "")
                    + "</span>")
        if p.get("dia"):
            bucket, dow, fecha = self._dia_parts(p)
            return ('<span class="lst-timecell">'
                    + time_pill(bucket, dow, fecha, p.get("hora") or "", href, _fecha_corta(p["dia"], p.get("hora") or ""),
                                _fecha_sola(p["dia"], p.get("hora") or ""))
                    + more_link(info_href, href, bucket) + "</span>")
        order_note = "" if getattr(self, "_nota_en_grupo", False) else _t("listing.walkin.order_note", "sin turno, por llegada")
        hl = hours_link(p, info_href or href)
        if p.get("open"):
            t1 = walkin_open_text(p) + (p.get("paraQuien") or "")
            return open_text(t1, order_note) + hl
        if p.get("abre"):
            a = p["abre"]
            t2 = a["dow"] + (" " + a["fecha"] if a.get("fecha") else "") + (", " + a["hora"] if a.get("hora") else "")
            return open_text(t2, order_note) + hl
        if p.get("kind") == "solicitud" and p.get("habilita"):
            ap = dict(p["habilita"], remedio=p["remedio"]) if p.get("remedio") else p["habilita"]
            return habilita_cell(ap, r, self.path)
        if p.get("kind") == "solicitud" and href:
            return ('<span class="lst-timecell">'
                    f'<a class="lst-time lst-time--pedir" href="{esc(href)}"{nofollow(href)}>{esc(_t("listing.book", "Sacar turno"))}</a>'
                    f'<span class="lst-time-note">{esc(_t("listing.date_confirmed", "La fecha la confirma el centro"))}</span></span>')
        return when_or_ask(p)

    def _link_html(self, col, r, person_sub, sin_fotos):
        key = col["key"]
        href = r.get(col.get("href")) or ""
        name_cls = "lst-name" + (" lst-name--sub" if col.get("sub") else "")
        demo = '<span class="lst-tag lst-tag--demo">demo</span>' if r.get("demo") and col.get("avatar") else ""
        if col.get("avatar"):
            av = ""
            if r.get("avatar"):
                av = f'<span class="lst-av lst-av--ph" style="{esc(r["avatar"])}"></span>'
            elif not sin_fotos:
                ini = r["avatar_ini"] if r.get("avatar_ini") is not None and r.get("avatar_ini") != "" else fmt.initials(r.get(key))
                if ini:
                    av = f'<span class="lst-av">{esc(ini)}</span>'
            sub = (f'<span class="lst-person-specialty">{esc(r[person_sub["key"]])}</span>'
                   if person_sub and r.get(person_sub["key"]) else "")
            hint = f'<span class="lst-person-hint">{esc(r["pista"])}</span>' if r.get("pista") else ""
            return (f'<a class="lst-linkcell lst-linkcell--av" href="{esc(href or "#")}">{av}'
                    f'<span class="lst-person-copy"><span class="{name_cls}">{esc(r.get(key) or "")}</span>{sub}{hint}</span>{demo}</a>')
        # `<key>_sub` (+ `_sub_href`): the unit or venue on its own line under
        # the place, never one long line with «·» (product owner, 2026-11-24).
        sub_txt, sub_href = r.get(key + "_sub") or "", r.get(key + "_sub_href") or ""
        under = ""
        if sub_txt:
            under = (f'<a class="stz-link lst-under" href="{esc(sub_href)}">{esc(sub_txt)}</a>' if sub_href
                     else f'<span class="lst-under">{esc(sub_txt)}</span>')
        two = " lst-linkcell--two" if under else ""
        if not href:
            if not r.get(key):
                return ""
            txt = f'<span class="lst-txt{" lst-txt--sub" if col.get("sub") else ""}">{esc(r[key])}</span>'
            return f'<span class="lst-linkcell{two}">{txt}{under}</span>' if under else txt
        ext = ' target="_blank" rel="noopener noreferrer"' if r.get(str(col.get("href")) + "_ext") else ""
        link = f'<a class="{name_cls}" href="{esc(href)}"{ext}>{esc(r.get(key) or "")}</a>{under}'
        # `ico`: the row's glyph in a chip, name beside it (listing.mjs twin).
        ico = r.get(col["ico"]) if col.get("ico") else ""
        if ico:
            return (f'<span class="lst-linkcell lst-linkcell--ico"><a class="lst-glyph" href="{esc(href)}"{ext}'
                    f' tabindex="-1" aria-hidden="true"><img src="{esc(ico)}"'
                    f' alt="" width="26" height="26" loading="lazy"></a><span class="lst-linkcell{two}">{link}</span></span>')
        return f'<span class="lst-linkcell{two}">{link}</span>'


def _enc(text):
    import urllib.parse
    return urllib.parse.quote(str(text), safe="-_.!~*'()")


def ordenar_por_popularidad(rows):
    """search.mjs ordenarPorPopularidad: groups by name, the most weekly hours
    first, rows inside a group by their hours."""
    groups, order = {}, []
    for i, r in enumerate(rows):
        k = re.sub(r"\s+", " ", norm(r.get("nombre"))).strip()
        if k not in groups:
            groups[k] = {"total": 0, "items": [], "first": i}
            order.append(k)
        try:
            h = float(r.get("horas") or 0)
        except (TypeError, ValueError):
            h = 0
        groups[k]["total"] += h
        groups[k]["items"].append((r, i, h))
    out = []
    for g in sorted((groups[k] for k in order), key=lambda g: (-g["total"], g["first"])):
        for r, _i, _h in sorted(g["items"], key=lambda it: (-it[2], it[1])):
            out.append(r)
    return out


def slot_html(cols, rows, opts, path=""):
    """The inner markup of a listing's slot."""
    return Listing(cols, rows, opts, path).html()
