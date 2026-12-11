"""patient_web/site_schedule.py — Opening hours and dates of the public site.

Weekly schedule text, hour windows, friendly dates and appointment formatting.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import re

from app.core import format as fmt
from app.core import i18n

from app.patient_web import site_base


def _days_text(dias):
    """[1,2,3] -> "Lunes a miércoles" ("Monday to Wednesday"); [1,4] -> "Lunes
    y jueves" ("Monday and Thursday"). Days arrive in `Date.getDay()`
    convention (0=Sunday) like the rest of the project; the week reads Monday
    to Sunday, the way a person reads it. Consecutive runs of 3 or more
    contract with the range connector.

    The connector and the mid-phrase lowercase are LANGUAGE-DEPENDENT (same
    rule as `_horario_display()` above and listing.js's withWeekdayArticle():
    Spanish joins with "a"/"y" and lowercases the day AFTER the first one
    mid-sentence; English always capitalizes and joins with "to"/"and").
    This function hardcoded the Spanish shape unconditionally until the
    live-browser i18n audit caught it, 2026-08-05: the doctor page's own
    "Cuándo atiende" table (`_schedule_table_html()`) kept saying "Monday a
    friday" in English, because `_horario_display()`'s fix never reached this
    SEPARATE day-range renderer — that one only feeds the workshops page's
    free-text `horario`, this one builds the doctor table's day column from
    structured day numbers."""
    lang = i18n.active()
    lowers_midphrase = lowers_weekdays(lang)
    to_word = i18n.t_or("date.to", "a ", lang).strip()
    and_word = i18n.t_or("date.and", "y ", lang).strip()
    pos = sorted({(int(d) + 6) % 7 for d in (dias or []) if str(d).lstrip("-").isdigit()})
    if not pos:
        return ""
    tramos, actual = [], [pos[0]]
    for p in pos[1:]:
        if p == actual[-1] + 1:
            actual.append(p)
        else:
            tramos.append(actual)
            actual = [p]
    tramos.append(actual)
    partes = []
    for t in tramos:
        if len(t) >= 3:
            last = _day_name(t[-1])
            if lowers_midphrase:
                last = last.lower()
            partes.append(f"{_day_name(t[0])} {to_word} {last}")
        else:
            partes += [_day_name(x) for x in t]
    if lowers_midphrase:
        partes = [p if i == 0 else p[0].lower() + p[1:] for i, p in enumerate(partes)]
    if len(partes) == 1:
        return partes[0]
    return ", ".join(partes[:-1]) + f" {and_word} " + partes[-1]


def _to_min(hhmm):
    try:
        h, mm = str(hhmm).split(":")[:2]
        return int(h) * 60 + int(mm)
    except (ValueError, AttributeError):
        return None


def _day_hours_text(tramos):
    """One day's hours as shown in a block: overlapping or contained windows
    collapse into their union (a doctor loaded "08:00-14:00" AND "10:00-12:00"
    for the same Wednesday must read once, "08:00 – 14:00"); separate windows
    join with a comma, never a dash."""
    return ", ".join(t for t, _ in _day_hours(tramos))


def _day_hours(tramos):
    """The pieces of `_day_hours_text`, in the order of the clock:
    `(text, is_window)` — False for an hour that opens and names no closing
    time."""
    rangos, puntuales = [], set()
    for desde, hasta in tramos:
        a, b = _to_min(desde), _to_min(hasta)
        if a is None:
            continue
        if b is None or b <= a:
            puntuales.add(a)
        else:
            rangos.append([a, b])
    rangos.sort()
    unidos = []
    for a, b in rangos:
        if unidos and a <= unidos[-1][1]:
            unidos[-1][1] = max(unidos[-1][1], b)
        else:
            unidos.append([a, b])
    # The hour as every client grid prints it, «09:00» (format.hour_text, twin
    # of hours.mjs `hora`): the strip said «9:00 – 12:00» (demo, 2026-11-16).
    partes = [(a, fmt.hour_window(a, b), True) for a, b in unidos]
    partes += [(a, fmt.hour_text(a), False) for a in puntuales
               if not any(x <= a < y for x, y in unidos)]
    return [(t, ventana) for _, t, ventana in sorted(partes)]


def _one_start(tramos):
    """True when a day's hours are ONE hour that opens with no closing time:
    the line that reads «Martes, a las 13:00» (`_line_phrase`)."""
    partes = _day_hours(tramos)
    return len(partes) == 1 and not partes[0][1]


def _line_phrase(li, day=None, hours=None):
    """One line of `_week_lines` as a phrase: «Lunes a viernes, de 8 a 12», and
    for one hour with no closing time the catalog's whole phrase `date.day_at`
    («Martes, a las 13:00») — the key the weekly card of a service reads too
    (platform/week.mjs `render`), never a translated word glued to an hour.
    `day` / `hours`: what stands for the label and the hours when the caller
    wraps them in markup."""
    day = li["label"] if day is None else day
    hours = li["horas"] if hours is None else hours
    if li.get("solo"):
        return i18n.t_or("date.day_at", "{day}, a las {time}", i18n.active(), day=day, time=hours)
    return f"{day}, {hours}"


def _week_lines(filas, hoy_pos, under_week=False):
    """The days the doctor works, one line per set of hours: days with the
    SAME hours share a line whether they follow each other or not
    («Lunes y miércoles»), lines in the order of their first day. A day off
    has no line at all — a day not listed is a day without patients (the
    product owner, 2026-11-16: «when he does not see patients, show nothing»). `hoy` is
    «Hoy» on the line that holds today, else ''."""
    por_dia = [[] for _ in range(7)]
    por_fecha = {}
    for f in filas:
        if f.get("fecha"):
            # a one-off later day is named by its date, after the week
            por_fecha.setdefault(f["fecha"], []).append((f["desde"], f["hasta"]))
            continue
        for d in f["dias"]:
            por_dia[(d + 6) % 7].append((f["desde"], f["hasta"]))
    por_horas = {}
    for pos, tramos in enumerate(por_dia):
        txt = _day_hours_text(tramos)
        if txt:
            por_horas.setdefault((txt, _one_start(tramos)), []).append(pos)
    hoy_word = i18n.t_or("date.today", "Hoy", i18n.active())
    lineas = [{"label": _days_text([(p + 1) % 7 for p in pos]), "horas": txt, "pos": pos,
               "hoy": hoy_word if hoy_pos in pos else "", "solo": solo}
              for (txt, solo), pos in por_horas.items()]
    # `under_week`: the caller prints these dates under a weekly grid of its
    # own (the service page's «Cuándo se atiende», round 21 J7)
    semana = bool(lineas) or under_week
    for fecha in sorted(por_fecha):
        txt = _day_hours_text(por_fecha[fecha])
        if txt:
            # under the week a one-off date says it is an extra day (usability
            # round 20, J5): «Además, el miércoles 9 de diciembre»
            label = (i18n.t_or("doctor.agenda_also_on", "Además, {when}", i18n.active(),
                               when=_friendly_date_with_article(fecha)) if semana else _friendly_date(fecha))
            lineas.append({"label": label, "horas": txt, "pos": [], "hoy": "",
                           "fecha": fecha, "solo": _one_start(por_fecha[fecha])})
    return lineas


def _week_lines_html(filas, hoy_pos, under_week=False):
    """«Lunes a viernes, 14:00 – 18:00, Hoy», one line each. The comma sticks
    to the text before it, so a wrapped phone line never opens with a sign."""
    lineas = []
    for li in _week_lines(filas, hoy_pos, under_week):
        hoy = (f'; <span class="mp-ag-hoy">{site_base._esc(li["hoy"])}</span>'
               if li["hoy"] else "")
        # the phrase is the catalog's: its own text is escaped, then the two
        # pieces take their markup
        dia_html = f'<span class="mp-ag-d">{site_base._esc(li["label"])}</span>'
        horas_html = f'<span class="mp-ag-h">{site_base._esc(li["horas"])}</span>'
        frase = site_base._esc(_line_phrase(li, "\x00", "\x01"))
        frase = frase.replace("\x00", dia_html).replace("\x01", horas_html)
        lineas.append(f'<div class="mp-ag-l">{frase}{hoy}</div>')
    return '<div class="mp-ag-week">' + "".join(lineas) + "</div>"


_DAYS_ABBR = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
_MONTH_ABBR = ["ene", "feb", "mar", "abr", "may", "jun",
             "jul", "ago", "sep", "oct", "nov", "dic"]


def _fmt_appointment(dia, hora):
    """'2026-07-27','08:00' -> 'lun 27/07 08:00' (best-effort)."""
    try:
        import datetime
        d = datetime.date.fromisoformat(str(dia)[:10])
        return f"{_DAYS_ABBR[d.weekday()]} {d.day:02d}/{d.month:02d}" + (f" {hora}" if hora else "")
    except Exception:
        return str(dia or "")


_DAYS_FULL = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _day_name(index):
    """Weekday name in the visitor's language. The DATA always says the
    Spanish one — hours.mjs and platform/week.mjs parse Spanish day names out of a
    pack's `horario` — so the translation happens here, at render."""
    return i18n.t_or(f"date.day.{_DAY_KEYS[index]}", _DAYS_FULL[index],
                     i18n.active())


def lowers_weekdays(lang=None):
    """True when the language writes a weekday in lower case inside a
    sentence («Lunes a viernes», «lundi et mardi»), False when it keeps the
    capital («Monday to Friday», «Montag, Mittwoch und Freitag»). The
    catalog says it — `date.day_in_sentence` is a weekday as written mid-
    sentence — never the presence of an article: German has «am» and still
    capitalises its weekdays, and the hours said «Montag, mittwoch und
    freitag» (usability round 32, J7). Mirrored by week.mjs `lowersWeekdays`."""
    muestra = i18n.t_or("date.day_in_sentence", "lunes", lang or i18n.active())
    return muestra[:1].islower()


_H24 =r"(?:las\s+)?24\s*(?:horas|hs|h)\b\.?"
_TODOS = r"todos\s+los\s+d[ií]as"
# the whole string, in either order: «24 hs», «Las 24 horas, todos los días»,
# «Todos los días, las 24 horas»
_ALL_DAY_EVERY_DAY = re.compile(
    rf"\s*(?:{_H24}(?:\s*,?\s*{_TODOS})?|{_TODOS}\s*,?\s*{_H24})\s*\.?\s*", re.I)


def round_the_clock(horario):
    """True when a pack `horario` says open 24 hours every day and nothing
    else («Las 24 horas, todos los días», the reverse order, or «24 hs»
    alone). The pack's value is the wire datum, read whole: «Todos los días de
    8 a 24 h», hours of some days only, a second sentence with other hours or
    prose that mentions 24 hours are not it and are printed as written."""
    return bool(_ALL_DAY_EVERY_DAY.fullmatch(str(horario or "")))


def _horario_display(texto):
    """A pack `horario` ("Miércoles de 13 a 14 h") shown to a visitor.

    The stored string stays canonical because it is PARSED (pack_l10n.py's
    fourth rule), so translating it in the data would break the weekly grid.
    Here it is only being printed, so the day name and the two connectors get
    swapped for the visitor's language and nothing else is touched — a
    substitution narrow enough that a schedule it doesn't recognise comes out
    exactly as it went in."""
    texto = str(texto or "")
    if not texto or i18n.active() == i18n.CANONICAL_LANG:
        return texto
    lang = i18n.active()
    if round_the_clock(texto):
        # The one schedule that is a phrase, not days and hours (the guardia):
        # a whole entry of the catalog, one key for every way a pack writes it.
        return i18n.t_or("date.round_the_clock", "Las 24 horas, todos los días", lang)
    out = texto
    # Castellano baja el SEGUNDO día de un rango a minúscula mid-frase ("Lunes
    # a viernes"); inglés capitaliza los dos siempre ("Monday to Friday") —
    # misma regla que platform/week.mjs/bloques() (responsable del producto, 2026-08-04). Sin este flag el
    # segundo día heredaba la minúscula del castellano de origen ("viernes"
    # -> "friday" en vez de "Friday"): gramática prestada, no la del idioma
    # de salida (bug real, demo, 2026-08-05).
    lowers_midphrase = lowers_weekdays(lang)
    # El conector entre DOS NOMBRES DE DÍA — "a" para un RANGO ("Lunes a
    # viernes") e "y" para una LISTA ("Martes y jueves", "Lunes, martes y
    # miércoles de…", ambos reales en el pack) — se traduce ANTES de
    # reemplazar los días: el lookahead de dígito de más abajo es para horas
    # ("a las 10"), nunca matchea el "a"/"y" que separa un día de otro, así
    # que ese conector quedaba en castellano aunque los dos días ya
    # estuvieran traducidos (bug real, demo, 2026-08-05: "Monday a friday";
    # revisión de código el mismo día encontró que "y" — más común que "a"
    # en el pack real, "Martes y jueves de…" — tenía el mismo agujero).
    day_alt = "|".join(re.escape(d) for d in _DAYS_FULL)
    _CONECTORES = {"a": "date.to", "y": "date.and"}

    def _conector(m):
        clave = _CONECTORES[m.group(3).lower()]
        defecto = "a " if clave == "date.to" else "y "
        return m.group(1) + m.group(2) + i18n.t_or(clave, defecto, lang).strip() + m.group(4)
    out = re.sub(
        rf"\b((?:{day_alt})s?)\b(\s+)(a|y)(\s+)(?=(?:{day_alt})s?\b)",
        _conector, out, flags=re.IGNORECASE)
    # «… 8 a 12 h y domingos de 9 a 12 h»: an «y» right before a day name is
    # always the list connector, whatever stands before it
    out = re.sub(
        rf"(\s)y(\s+)(?=(?:{day_alt})s?\b)",
        lambda m: m.group(1) + i18n.t_or("date.and", "y ", lang).strip() + m.group(2),
        out, flags=re.IGNORECASE)
    for n, day in enumerate(_DAYS_FULL):
        translated = _day_name(n)
        if translated == day:
            continue
        low_translated = translated.lower() if lowers_midphrase else translated
        # the pack also writes weekends in the plural («Sábados y domingos»,
        # as hours.mjs reads them): the plural prints as the day's name
        out = re.sub(rf"\b{day}s?\b", translated, out)
        out = re.sub(rf"\b{re.escape(day.lower())}s?\b", low_translated, out)
    # "de 13 a 14" / "a las 10:30": el campo horario nunca es prosa libre
    # (siempre `Servicio.horario`, pack_l10n.py regla 4), así que un walk-in
    # SIN día ("14:00 a 18:00") es tan legítimo como uno con día — una guarda
    # vieja ("sólo si ya apareció un día") lo dejaba intacto (bug real, demo,
    # 2026-08-05). Pero sacarla del todo (cualquier "de"/"a" seguido de un
    # dígito) traducía también prosa ajena a un horario ("Servicio de 24
    # horas" -> "Servicio from 24 horas", visto en revisión de código): el
    # reemplazo ahora exige el RANGO completo "de HH(:MM) a HH(:MM)" como una
    # sola unidad, que es la única forma que aparece en `horario` de verdad.
    _HORA = r"\d{1,2}(?:[.:]\d{2})?"

    def _rango_horas(m):
        de = i18n.t_or("date.from", "de ", lang)
        a = i18n.t_or("date.to", "a ", lang).strip()
        return f"{de}{m.group(1)} {a} {m.group(2)}"
    out = re.sub(rf"\bde\s+({_HORA})\s*a\s+({_HORA})", _rango_horas, out)
    # El mismo rango SIN "de" adelante ("14:00 a 18:00", un walk-in sin día)
    # es igual de legítimo — corre DESPUÉS del anterior: para cuando llega
    # acá, un "de X a Y" ya perdió su "a" bajo _rango_horas, así que esto
    # sólo agarra los rangos que nunca tuvieron "de".
    out = re.sub(rf"\b({_HORA})\s+a\s+({_HORA})\b",
                 lambda m: f"{m.group(1)} {i18n.t_or('date.to', 'a ', lang).strip()} {m.group(2)}",
                 out)
    out = re.sub(r"\ba\s+las\s+(?=\d)",
                 i18n.t_or("date.at", "a las ", lang), out)
    return out
_MONTH_FULL = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
             "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _friendly_date(dia, hora=None, hoy=None, week=False, year=False):
    """Date/time IN TEXT the way a person would say it (wizard-design,
    2026-07-10): 'Hoy, 14:40' / 'Mañana, miércoles 11, 14:40' / 'Martes 14 de julio, 14:40'
    (year only if not the current one). Twin of dates.mjs — same contract. ''
    if the day doesn't parse.

    `week=True` (a button's label, ui review 2026-11-16): a day of the next six
    drops its month like tomorrow does — 'Viernes 20, 15:20' — so «Sacar el
    viernes 20, 15:20» fits a phone's button; the weekday and the number
    already name the day without doubt. One month rule on the whole public
    site: twin of dates.mjs diaSemana()/amigableSemana(); the short form is
    `_short_date(week=True)` / `Dates.cortaSemana`.

    `year=True` writes the year of a day that is not today or tomorrow even
    in the current year — the same `date.long_year` form another year gets;
    the chat's list of a patient's past appointments (code review of
    usability round 29)."""
    import datetime
    try:
        d = datetime.date.fromisoformat(str(dia)[:10])
    except Exception:
        return ""
    hoy = hoy or site_base._today_art()
    lang = i18n.active()
    if d == hoy:
        base = i18n.t_or("date.today", "Hoy", lang)
    elif d == hoy + datetime.timedelta(days=1):
        # Tomorrow always carries its weekday and number: a bare «Mañana»
        # over the morning hours reads as «in the morning» (2026-11-10).
        # Twin of dates.mjs diaFechado().
        day = _day_name(d.weekday())
        base = i18n.t_or("date.tomorrow_dated", "Mañana, {day_lower} {n}", lang,
                         day=day, day_lower=day[:1].lower() + day[1:], n=d.day)
    elif week and hoy < d <= hoy + datetime.timedelta(days=6) and d.month == hoy.month:
        # a day of next month keeps its month: on 29 Nov «Martes 1» read as
        # a day of November (usability round 16, J4; twin of enSemana)
        base = i18n.t_or("date.weekday_n", "{day} {n}", lang,
                         day=_day_name(d.weekday()), n=d.day)
    else:
        # The whole shape is one catalog string, not day + " de " + month
        # (+ " de " + year): a language that puts the month first, or has no
        # preposition, needs to move the PIECES, not just translate the
        # words — the year suffix used to be bolted on with a hardcoded
        # " de {year}" (Spanish, always), which is the same bug class as
        # _get_label's article (the product owner, 2026-08-04).
        day = _day_name(d.weekday())
        month = i18n.t_or(f"date.month_full.{d.month}",
                          _MONTH_FULL[d.month - 1], lang)
        if d.year != hoy.year or year:
            base = i18n.t_or("date.long_year", "{day} {n} de {month} de {year}",
                              lang, day=day, n=d.day, month=month, year=d.year)
        else:
            base = i18n.t_or("date.long", "{day} {n} de {month}", lang,
                              day=day, n=d.day, month=month)
    h = str(hora or "").strip()
    return f"{base}, {h}" if h else base


def long_date(dia, hora=None, hoy=None):
    """ALWAYS absolute — 'Viernes 4 de diciembre, 08:00', never 'Mañana' —
    for a text that is stored and read days later (a request's
    `preferencia_horario`). Twin of dates.mjs larga(): the wizard and the
    chat store the same words, so the card says the same of both (usability
    round 32, J5). '' if the day doesn't parse."""
    import datetime
    try:
        d = datetime.date.fromisoformat(str(dia)[:10])
    except Exception:
        return ""
    hoy = hoy or site_base._today_art()
    lang = i18n.active()
    day = _day_name(d.weekday())
    month = i18n.t_or(f"date.month_full.{d.month}", _MONTH_FULL[d.month - 1], lang)
    if d.year != hoy.year:
        base = i18n.t_or("date.long_year", "{day} {n} de {month} de {year}",
                         lang, day=day, n=d.day, month=month, year=d.year)
    else:
        base = i18n.t_or("date.long", "{day} {n} de {month}", lang, day=day, n=d.day, month=month)
    h = str(hora or "").strip()
    return f"{base}, {h}" if h else base


def _friendly_date_in_phrase(dia, hora=None, hoy=None, week=False, year=False):
    """`_friendly_date` placed inside a sentence, after a colon: 'hoy, 17:00' /
    'mañana, martes 17, 09:00' / 'lunes 16 de noviembre, 17:00' in Spanish,
    'today, 17:00' / 'Monday 16 November, 17:00' in English. Today is the
    catalog's `date.today_lower`, tomorrow lowercase in every language; a
    weekday only where the language writes it lowercase mid-phrase — the
    catalog already says so in `date.tomorrow_dated` («{day_lower}» in es, fr,
    it, pt, ru, uk; «{day}» in en, de). `week` as in `_friendly_date`. '' if
    the day doesn't parse."""
    import datetime
    label = _friendly_date(dia, hora, hoy, week=week, year=year)
    if not label:
        return ""
    lang = i18n.active()
    d = datetime.date.fromisoformat(str(dia)[:10])
    hoy = hoy or site_base._today_art()
    h = str(hora or "").strip()
    if d == hoy:
        today = i18n.t_or("date.today_lower", "hoy", lang)
        return f"{today}, {h}" if h else today
    if d == hoy + datetime.timedelta(days=1) or \
            "{day_lower}" in i18n.t_or("date.tomorrow_dated", "Mañana, {day_lower} {n}", lang):
        return label[:1].lower() + label[1:]
    return label


def _friendly_date_with_article(dia, hora=None, hoy=None):
    """`_friendly_date_in_phrase` after a verb: 'el martes 1 de diciembre,
    08:00' / 'mañana, martes 1, 08:00' / 'hoy, 08:00' in Spanish ('Tuesday 1
    December, 08:00' in English) — the language's article before a weekday,
    none before today or tomorrow. The raw day when it does not parse
    (usability round 14, J6)."""
    import datetime
    when = _friendly_date_in_phrase(dia, hora, hoy)
    if not when:
        return str(dia or "")
    lang = i18n.active()
    hoy = hoy or site_base._today_art()
    d = datetime.date.fromisoformat(str(dia)[:10])
    if d in (hoy, hoy + datetime.timedelta(days=1)) or not i18n.t_or("date.article", "el", lang):
        return when
    return i18n.t_or("date.weekday_with_article", "el {day}", lang, day=when)


_DAYS_SHORT =["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
_MONTH_SHORT = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


# Japanese and Chinese write a short date month first and the weekday last,
# as Intl.DateTimeFormat gives it (ja «11月24日(火)», zh «11月24日周二»);
# every other language keeps «Mar 24 nov». Code, not a catalog key: the ja/zh
# catalogs are generated, and a new shape key would be re-translated for every
# language. The hour follows a space, not ', ' (Intl: «11月24日(火) 17:00»).
# Twin: dates.mjs FORMAS_CORTAS.
_SHORT_SHAPES = {
    "ja": {"month": "{month}{n}日({day})", "year": "{year}年{month}{n}日({day})", "week": "{n}日({day})",
           "hour": " "},
    "zh": {"month": "{month}{n}日{day}", "year": "{year}年{month}{n}日{day}", "week": "{n}日{day}",
           "hour": " "},
}


def _shape_of(lang):
    """The short-date shape of `lang` (None: the western order)."""
    return _SHORT_SHAPES.get(str(lang or "").split("-")[0])


def _short_shape(d, with_month=True, with_year=False):
    """'Mar 24 nov' / 'Mar 24 nov 2027' / 'Mar 24' (`with_month=False`) — the
    short date's pieces in the active language's order; twin of dates.mjs
    formaCorta(). Used by `_short_date` and the panel's day row."""
    lang = i18n.active()
    wd = d.weekday()
    day = i18n.t_or(f"date.day_short.{_DAY_KEYS[wd]}", _DAYS_SHORT[wd], lang)
    month = i18n.t_or(f"date.month.{d.month}", _MONTH_SHORT[d.month - 1], lang)
    shape = _shape_of(lang)
    if shape:
        key = "week" if not with_month else "year" if with_year else "month"
        return shape[key].format(day=day, n=d.day, month=month, year=d.year)
    if not with_month:
        return f"{day} {d.day}"
    return f"{day} {d.day} {month}" + (f" {d.year}" if with_year else "")


def _short_date(dia, hora=None, hoy=None, week=False):
    """The availability column's ONE date shape (review 2026-11-15, P21):
    'Hoy, 08:00' / 'Mañana, 08:00' / 'Mié 18 nov, 08:00' (year only if not
    the current one). Twin of dates.mjs corta() — same catalog keys
    (date.day_short.*, date.month.*). `week=True` — what the public site
    offers (ui review 2026-11-16): a day of the next six without its month,
    'Vie 20, 08:00'; twin of dates.mjs cortaSemana(). '' if the day doesn't
    parse."""
    import datetime
    try:
        d = datetime.date.fromisoformat(str(dia)[:10])
    except Exception:
        return ""
    hoy = hoy or site_base._today_art()
    lang = i18n.active()
    if d == hoy:
        base = i18n.t_or("date.today", "Hoy", lang)
    elif d == hoy + datetime.timedelta(days=1):
        base = i18n.t_or("date.tomorrow", "Mañana", lang)
    elif week and hoy < d <= hoy + datetime.timedelta(days=6) and d.month == hoy.month:
        # a day of next month keeps its month: on 29 Nov «Martes 1» read as
        # a day of November (usability round 16, J4; twin of enSemana)
        # built like the month form below (corta()'s shape), not date.weekday_n:
        # that one is for the full weekday («Freitag, 20.»), «Fr., 20.» is not
        base = _short_shape(d, with_month=False)
    else:
        base = _short_shape(d, with_year=d.year != hoy.year)
    h = str(hora or "").strip()
    sep = (_shape_of(lang) or {}).get("hour", ", ")
    return f"{base}{sep}{h}" if h else base


def _short_date_in_phrase(dia, hora=None, hoy=None, article=True):
    """`_short_date` placed inside a sentence: 'mañana, 08:00' /
    'el vie 20, 08:00' / 'el mié 2 dic, 08:00' in Spanish, 'Fri 20, 08:00'
    in English (no article, case kept), 'am Fr. 20, 08:00' in German (the
    weekday lowered only where the catalog writes it lowercase mid-phrase,
    `date.tomorrow_dated`, as `_friendly_date_in_phrase`). Public only, so
    always the week form. `article=False`: no article, for a phrase whose
    own preposition comes before the date ('vie 25 dic', 'Fr. 25 Dez.').
    Twin of listing.mjs fechaEnFrase(). '' if the day doesn't parse."""
    import datetime
    hoy = hoy or site_base._today_art()   # ONE today for the label and the branch
    label = _short_date(dia, hora, hoy, week=True)
    if not label:
        return ""
    lang = i18n.active()
    low = label[:1].lower() + label[1:]
    d = datetime.date.fromisoformat(str(dia)[:10])
    # today and tomorrow go lower in every language ('tomorrow, 08:00')
    if d in (hoy, hoy + datetime.timedelta(days=1)):
        return low
    if not i18n.t_or("date.article", "el", lang):
        return label
    if "{day_lower}" not in i18n.t_or("date.tomorrow_dated", "Mañana, {day_lower} {n}", lang):
        low = label
    # after a preposition of the phrase's own («hasta», «bis», «jusqu'au»)
    # the date goes bare: 'vie 25 dic' (code review of round 50, R2)
    if not article:
        return low
    return i18n.t_or("date.weekday_with_article", "el {day}", lang, day=low)


def _day_month(dia, hoy=None):
    """The short form of `_friendly_date` for a run of dates in one sentence:
    '9 de noviembre' (year only if not the current one), no weekday. ''
    if the day doesn't parse."""
    import datetime
    try:
        d = datetime.date.fromisoformat(str(dia)[:10])
    except Exception:
        return ""
    hoy = hoy or site_base._today_art()
    lang = i18n.active()
    month = i18n.t_or(f"date.month_full.{d.month}", _MONTH_FULL[d.month - 1], lang)
    if d.year != hoy.year:
        return i18n.t_or("date.day_month_year", "{n} de {month} de {year}", lang,
                         n=d.day, month=month, year=d.year)
    return i18n.t_or("date.day_month", "{n} de {month}", lang, n=d.day, month=month)


def _window_hours(fr):
    """Weekly hours of ONE window {dias,desde,hasta,cada_min} (cada_min
    doesn't count, only the window's width * number of days). 0.0 if it
    doesn't parse or the window isn't positive."""
    try:
        dh, dm = (int(x) for x in (fr.get("desde") or "").split(":"))
        hh, hm = (int(x) for x in (fr.get("hasta") or "").split(":"))
    except (ValueError, AttributeError):
        return 0.0
    horas = (hh * 60 + hm - (dh * 60 + dm)) / 60.0
    if horas <= 0:
        return 0.0
    return horas * len(fr.get("dias") or [])


def _schedule_hours(agenda):
    """Total weekly hours of an `agenda` — accepts the flat form
    {dias,desde,hasta,cada_min} OR {franjas:[...]} (same duality as
    _demo_next). 0.0 if there's nothing usable."""
    if not isinstance(agenda, dict):
        return 0.0
    if "franjas" in agenda:
        return sum(_window_hours(fr) for fr in _current(agenda.get("franjas")))
    if agenda.get("dias"):
        return _window_hours(agenda)
    return 0.0


def _current(bands):
    """The bands that hold today (`schedule_policy.current`): a week's hours never add the hours
    that already ended to the ones that start later."""
    from app.modules.turnos import schedule_policy
    return schedule_policy.current(bands)


def _week_hours_doctor(m):
    """A doctor's own weekly hours: their real `agenda` if they have one,
    otherwise the sum of windows across ALL their centers (`centros[].franjas`)."""
    h = _schedule_hours(m.get("agenda") or {})
    if h:
        return h
    total = 0.0
    for c in (m.get("centros") or []):
        total += sum(_window_hours(fr) for fr in _current(c.get("franjas")))
    return total


# ---------------------------------------------------------------- weekly hours as text
_DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _hora_es(hhmm):
    """«07:00» → «7», «08:30» → «8.30»: the way a pack's `horario` writes it."""
    h, _, m = str(hhmm).partition(":")
    return str(int(h)) + ("" if m in ("", "00") else "." + m)


def weekly_hours_text(fuentes, hoy):
    """The regular windows of `fuentes` (agendas, or `{"franjas": [...]}`)
    written as a pack's Spanish `horario` («Lunes a viernes de 7 a 11 h»), the
    one text `hours_parse` / hours.mjs read: every window with its closing
    time. '' with no window. A week of regular bands from `hoy` on, so a band
    that ended earlier this week is not shown; closures and one-off days are
    not its business. Overlapping windows of two professionals read as one
    span."""
    import datetime as _dt
    from app.modules.turnos import doctor_windows, schedule_policy
    por_dia = [()] * 7
    for i in range(7):
        d = hoy + _dt.timedelta(days=i)
        tramos = set()
        for src in fuentes:
            # `_bands` also reads the older flat agenda (top-level dias/desde/hasta)
            for v in schedule_policy.bands_for_day(doctor_windows._bands(src), d) or []:
                a, b = doctor_windows.hhmm(v.get("desde")), doctor_windows.hhmm(v.get("hasta"))
                if a and b and a < b:
                    tramos.add((a, b))
        unidos = []
        for a, b in sorted(tramos):
            if unidos and a <= unidos[-1][1]:
                unidos[-1] = (unidos[-1][0], max(b, unidos[-1][1]))
            else:
                unidos.append((a, b))
        por_dia[d.weekday()] = tuple(unidos)
    grupos = {}
    for i, t in enumerate(por_dia):
        if t:
            grupos.setdefault(t, []).append(i)
    partes = []
    for tramos, dias in grupos.items():
        if len(dias) > 2 and dias == list(range(dias[0], dias[-1] + 1)):
            nombre = f"{_DIAS_ES[dias[0]]} a {_DIAS_ES[dias[-1]]}"
        elif len(dias) > 1:
            nombre = ", ".join(_DIAS_ES[d] for d in dias[:-1]) + " y " + _DIAS_ES[dias[-1]]
        else:
            nombre = _DIAS_ES[dias[0]]
        horas = " y ".join(f"de {_hora_es(a)} a {_hora_es(b)}" for a, b in tramos)
        partes.append(f"{nombre} {horas} h")
    texto = " y ".join(partes)
    return texto[:1].upper() + texto[1:]


_SOLO_HORARIO_RE = re.compile(
    r"\b(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábados?|sabados?|domingos?|de|a|las|y|e|h|hs|horas?)\b"
    # «16Hs», «8h»: the hour and its unit written together
    r"|\d{1,2}(?:[.:]\d{2})?(?:hs?\b)?|[\s,;.\-–]")


def solo_horario(texto):
    """True when a pack `horario` is only days and hours: a note a person wrote
    in it («por orden de llegada», «retiro de resultados») must not be
    overwritten by the text built from the agenda."""
    return not _SOLO_HORARIO_RE.sub("", str(texto or "").lower()).strip()


# a figure and the word right after it («18 años», «11:00 horas», «16Hs»)
_FIGURE_WORD = re.compile(r"\d(?:[.:]\d{2})?\s*([^\W\d_]+)")


def _week_card_rows(texto, only_hours=True):
    """The weekly card's rows of a text that is only days and hours
    (`solo_horario`), one per day and opening — `{"dias", "desde", "hasta"}`
    with the hours in the shared formatter — or [] for a note, a monthly rule,
    round the clock or an unreadable text. `only_hours=False` reads the
    opening of a sentence that says more than its hours («El servicio recibe
    donantes de lunes a viernes de 8:00 a 11:00 horas») — the caller picked
    that sentence because it states one (usability round 50, J2). There a
    figure followed by a word an hours text does not use is a measure, not
    an hour: «los martes de 16 a 18 años» is an age range (code review of
    round 50, R3)."""
    from app.core import hours_parse
    texto = str(texto or "").strip()
    if not texto or (only_hours and not solo_horario(texto)) or round_the_clock(texto):
        return []
    if not only_hours and any(not solo_horario(w) for w in _FIGURE_WORD.findall(texto)):
        return []
    week = hours_parse.parse(texto) or {}
    ops = [op for dia in week.values() for op in dia]
    if not ops or any(op.get("nota") for op in ops):
        return []
    return [{"dias": [dia], "desde": fmt.hour_text(op["start"]),
             "hasta": fmt.hour_text(op["end"]) if op.get("end") is not None else None}
            for dia, del_dia in week.items() for op in del_dia]


def week_phrases(texto, only_hours=True):
    """The weekly card of a text of hours as its lines, every day of it, in
    the visitor's language: «Lunes, de 16 a 17», «Jueves, de 16 a 19:40»
    (`_week_lines` grouped, each `_line_phrase`, the hours in the shared
    formatter — never the pack's «19.40»). [] for any text the card does not
    draw (`_week_card_rows`). The chat prints these lines itself when a
    patient asks when a service attends (usability round 30, J1/J11).
    `only_hours` as in `_week_card_rows`."""
    filas = _week_card_rows(texto, only_hours)
    return [_line_phrase(li) for li in _week_lines(filas, None)] if filas else []


def week_card_text(texto):
    """A pack `horario` with an hour that opens and gives no closing time
    («Martes de 13Hs», «Lunes 8Hs y Miércoles 8Hs», «Martes de 8 a 12 h y
    jueves 14Hs») as the weekly card of the service page prints it
    (platform/week.mjs `bloques` + `render`): «Martes, a las 13:00», one line
    per set of hours joined with «; », in the visitor's language. The lines
    are `_week_lines`' — the grouping the doctor's card is drawn from — and
    each is `_line_phrase`, so the day and its one hour are the catalog's
    whole phrase `date.day_at`. '' for any other text (every hour with its
    closing time, a note, a monthly rule, round the clock): the caller keeps
    what it had. Whoever says the hours outside the page says this — the chat
    told the pack's «Martes de 13Hs» beside a card that read «Martes, a las
    13:00» (usability round 27, J9)."""
    filas = _week_card_rows(texto)
    if not filas or not any(f["hasta"] is None for f in filas):
        return ""
    lowers_midphrase = lowers_weekdays()
    lineas = []
    for li in _week_lines(filas, None):
        label = li["label"]
        if lineas and lowers_midphrase:
            label = label[:1].lower() + label[1:]
        lineas.append(_line_phrase(li, day=label))
    return "; ".join(lineas)
