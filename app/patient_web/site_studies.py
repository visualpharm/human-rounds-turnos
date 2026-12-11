"""patient_web/site_studies.py — Studies of the public site.

Grouping of a study, call-to-action labels, the studies table and listing, and the study page.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

from app.core import i18n
from app.core import site_identity
from app.core import theme

from app.patient_web import site_availability
from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_listing
from app.patient_web import site_preparation
from app.patient_web import site_schedule
from app.patient_web import site_shell


@site_catalog.notices_once
def _page_study(cid, slug):
    """A study's detail: where to get it done and when. Lists one row per
    center (status + schedule), each one goes to that center's service page.
    Sorted by next availability: the center that sees you SOONER goes on
    top, not the closest one (see `_CHOOSE_BY_WAIT`)."""
    cl = site_catalog._cluster_by_id(cid)
    if not cl:
        return None
    group = [s for s in site_catalog._services()
             if s.get("cluster") == cid and site_base._slug(s.get("nombre")) == slug]
    if not group:
        return None
    nombre = group[0]["nombre"]
    # One row per center — the row CHOOSES the center (same listing.js
    # component). The center, the row's only name, opens the study at that
    # center (round 40, J6); the action lives in the combined Appointment
    # column + the whole row (rowHref).
    rows = [site_listing._service_center_row(s) for s in group]
    cols = site_listing._place_cols("proximo", "orden")
    # the title in the page's language, the whole row opens its link (code
    # review of round 40, 9: the two were swapped)
    opts = {"title": i18n.t_or("page.study.where", "Dónde te lo hacés", i18n.active()), "rowHref": "href"}
    listado = site_listing._listing_block("estudio-centros", cols, rows, opts, in_column=True)
    # The wait-vs-travel tip only makes sense if there's MORE THAN ONE center
    # to choose from; with just one there's nothing to compare and it'd be noise.
    elegir = site_listing._CHOOSE_BY_WAIT if len(group) > 1 else ""
    body = f"""
  <h1 class="h1">{site_base._esc(nombre)}</h1>
  <p class="lede">Dónde te hacés {site_base._esc(nombre.lower())} en el sistema público de {site_identity.get("city")} y cuándo.</p>
{elegir}
{listado}
{site_listing._LISTING_SCRIPT}
"""
    # "estudios" section in the nav, NOT "centros": this is a study's page.
    # It used to flag "Centros de salud" — exactly the item the product owner wanted to
    # demote in favor of Estudios (2026-07-12).
    return site_shell._shell(f'{nombre} en {site_identity.get("city")} | {theme.brand_name()}', "estudios", body,
                  f'{nombre} en el {site_identity.get("network")}: dónde te lo hacés y cuándo.',
                  canonical=f"/study/{cid}/{slug}")


_GROUP_KEYS = [
    ("Cardiología", ("electrocardiograma", "ecocardiograma", "ergometria", "holter",
                     "ecodoppler", "cardio", "presurometr", "mapa")),
    ("Laboratorio", ("laboratorio", "extraccion", "extracciones", "analisis", "sangre",
                     "testeo", "hisopado", "glucemia", "hemograma", "perfil lipid",
                     "creatinin", "uricemia", "hemoglobina glicosilada")),
    ("Audiología", ("audiometria", "otoemision", "otoemisiones", "impedanciometr")),
    ("Imagen", ("ecografia", "radiografia", "mamografia", "tomografia", "resonancia",
                "doppler", "densitometr", "ecodoppler")),
]


# The abbreviations a pack may name a study by, as whole words.
_GROUP_WORDS = (("Cardiología", ("ecg",)), ("Imagen", ("rx", "eco", "tac", "rmn")))
_GROUP_OTHER = "Otros estudios"
# The area's i18n key: the facet shows it in the visitor's language.
_GROUP_I18N = {"Cardiología": "listing.study_area.cardiology", "Laboratorio": "listing.study_area.laboratory",
               "Audiología": "listing.study_area.audiology", "Imagen": "listing.study_area.imaging",
               _GROUP_OTHER: "listing.study_area.other"}


def _study_group(nombre):
    """A study's area, by its PACK-LANGUAGE name (the stems are Spanish) — the
    canonical Spanish label, a value to compare; `_study_area_label` shows it."""
    t = site_base._norm_name(nombre)
    for grupo, keys in _GROUP_KEYS:
        if any(k in t for k in keys):
            return grupo
    palabras = site_catalog.name_words(t)
    for grupo, keys in _GROUP_WORDS:
        if palabras.intersection(keys):
            return grupo
    return _GROUP_OTHER


def _study_area_label(grupo):
    key = _GROUP_I18N.get(grupo)
    return i18n.t_or(key, grupo, i18n.active()) if key else grupo


def _book_label(px, hoy=None):
    """The appointment button of a next-slot cell `px` ({dia, hora, v}):
    `_get_label` over the day as a button says it — within the week without
    the month ('Sacar el viernes 20, 15:20', `_friendly_date(week=True)`),
    further on the full date. The service band, the doctor's band and the
    offer page read it from here."""
    px = px or {}
    v = site_schedule._friendly_date(px.get("dia"), px.get("hora"), hoy, week=True) if px.get("dia") else ""
    return _get_label(v or px.get("v"))


def _book_label_short(px, hoy=None):
    """The list's form of the same button ('Sacar el mar 24 nov, 17:00',
    'Sacar mañana, 09:00', `_short_date_in_phrase`): what a band says on a
    phone so a far date stays on one line (ui review 2026-11-17). '' without
    a day."""
    px = px or {}
    when = site_schedule._short_date_in_phrase(px.get("dia"), px.get("hora"), hoy) if px.get("dia") else ""
    return f'{i18n.t_or("date.book_verb", "Sacar", i18n.active())} {when}' if when else ""


def _book_label_html(px):
    """`_book_label` as the band's escaped markup: the full date, and when
    the list's short form differs, both — `.mp-when-l` from 601px,
    `.mp-when-s` on a phone (site_shell). Only the shown one is read out
    (`display:none` drops the other from the accessibility tree). ONE today
    for both, so the two never name different days around midnight.

    With a day, a third form: the bare date ('Hoy, 12:15', `_short_date`),
    `.mp-when-b`, shown only where the label would wrap beside «Más
    horarios» (`.mp-cta--bare`, site_shell `_BAND_FIT_JS`): the two buttons
    stay on one row and the time button says less instead (the product
    owner, 2026-11-18: «no pongas los botones en 2 renglones»)."""
    hoy = site_base._today_art()
    full, short = _book_label(px, hoy), _book_label_short(px, hoy)
    px = px or {}
    bare = site_schedule._short_date(px.get("dia"), px.get("hora"), hoy, week=True) if px.get("dia") else ""
    bare_html = f'<span class="mp-when-b">{site_base._esc(bare)}</span>' if bare else ""
    if not short or short == full:
        if not bare_html:
            return site_base._esc(full)
        return f'<span class="mp-when-f">{site_base._esc(full)}</span>{bare_html}'
    return (f'<span class="mp-when-l">{site_base._esc(full)}</span>'
            f'<span class="mp-when-s">{site_base._esc(short)}</span>{bare_html}')


def _get_label(v):
    """Appointment button with a VERB — same grammar as timePill
    (listing.js): 'Hoy, 14:40' -> 'Sacar hoy, 14:40'; 'Viernes 17 de julio,
    13:00' -> 'Sacar el viernes 17 de julio, 13:00' in Spanish, 'Book Friday,
    17 July, 13:00' in English. A button says what it does.

    The article and the lowercase-first-letter used to be bolted onto the
    ALREADY-TRANSLATED string with a Spanish-only rule — that's exactly how
    the demo rendered 'Sacar el tomorrow, 07:00' (the product owner, 2026-08-04): `v` was
    correctly translated, but the grammar wrapped around it wasn't. English
    (and any future language with the same rule) never gets an inserted
    article and never has its capitalisation touched — the catalog already
    gives weekday/month names the right case for that language."""
    lang = i18n.active()
    v = (v or "").strip()
    if not v:
        return i18n.t_or("date.book_turno", "Sacar turno", lang)
    verb = i18n.t_or("date.book_verb", "Sacar", lang)
    if lang != i18n.CANONICAL_LANG:
        # «Today» / «Tomorrow» go lower in every language, as in the band's
        # short form (`_short_date_in_phrase`): the two forms of one button
        # said «Book Today» and «Book today».
        first = v.split(",", 1)[0].strip()
        if first in (i18n.t_or("date.today", "Hoy", lang), i18n.t_or("date.tomorrow", "Mañana", lang)):
            v = v[0].lower() + v[1:]
        return f"{verb} {v}"
    low = v[0].lower() + v[1:]
    primera = low.split(",", 1)[0].strip()
    art = "" if primera in ("hoy", "mañana") else "el "
    return f"{verb} {art}{low}"


def _habilita_text(ap):
    """The sentence under «No hay turnos disponibles» for an
    ``apertura`` from `_next_opening` — the date turnos get enabled; empty
    when there is none (the headline already says it, never twice)."""
    lang = i18n.active()
    if (ap or {}).get("estado") == "fecha" and ap.get("dia"):
        # A sentence of its own, not a list's column: the date whole, with its
        # month — «el mar 1, 08:00» read as an abbreviation with no month
        # (usability round 14, J6); the lists keep their short date (P21).
        when = site_schedule._friendly_date_with_article(ap["dia"], ap.get("hora") or None)
        return i18n.t_or("service.noslots.opens_from_when", "Se habilitan desde {when}", lang, when=when)
    return ""


def _same_care_html(otros, nombre_propio=""):
    """One line per other service that does the same and has a turno
    (`site_listing._same_care_sooner`), each a link to that turno."""
    lang = i18n.active()
    propio = site_base._norm_name(nombre_propio)
    out = []
    for o in otros or []:
        if o.get("centro") and site_base._norm_name(o.get("nombre")) == propio:
            texto = i18n.t_or("service.noslots.sooner_at", "Hay turno en {centro} {when}", lang,
                              centro=o["centro"], when=o.get("when") or "")
        elif o.get("centro"):
            texto = i18n.t_or("service.noslots.sooner_service_at", "Hay turno de {servicio} en {centro} {when}",
                              lang, servicio=o.get("nombre") or "", centro=o["centro"], when=o.get("when") or "")
        else:
            texto = i18n.t_or("service.noslots.sooner_service", "Hay turno de {servicio} {when}",
                              lang, servicio=o.get("nombre") or "", when=o.get("when") or "")
        out.append(f'<div class="mp-band-sub mp-band-alt"><a href="{site_base._esc(o.get("href") or "")}">'
                   f'{site_base._esc(texto.strip())}</a></div>')
    return "".join(out)


def _habilita_band(ap, case_href, extra="", otros=None, nombre_propio=""):
    """Band of a service with no open turnos: the message INSTEAD of a
    «Sacar turno» that dead-ends (the reference-deployment counterpart, 19/10). The way to write the case
    stays as a quiet link, never named «Sacar turno». `otros`: services that
    do the same and have a turno, each a line linking to it (round 21, J3)."""
    lang = i18n.active()
    when = _habilita_text(ap)
    when_html = f'<div class="mp-band-sub">{site_base._esc(when)}</div>' if when else ""
    when_html += _same_care_html(otros, nombre_propio)
    return (
        f'<div class="mp-band mp-band--off">'
        f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
        f'<div class="mp-band-txt">'
        f'<div class="mp-band-k">{i18n.t_or("service.noslots.when_label", "No hay turnos disponibles", lang)}{extra}</div>'
        f'{when_html}'
        f'<div class="mp-band-sub">{i18n.t_or("service.noslots.urgency", "Si es una urgencia, llamá al 107 o acercate a la guardia.", lang)}</div></div>'
        f'<div class="mp-band-actions">'
        f'<a class="mp-more" href="{case_href}">{i18n.t_or("service.noslots.case_label", "Contanos tu caso", lang)}</a>'
        f'</div></div>')


def _cta_bucket(dia):
    """Same rule as ORDEN.bucket (listing.mjs): every slot is green, the wait
    only shifts it toward blue in 11 steps of 3 days — 'w0' (today/tomorrow)
    … 'w10' (30+ days). The band's button is painted like the listing cell's.
    No date → 'w0' (the old default 'ya')."""
    import datetime
    try:
        dd = (datetime.date.fromisoformat(str(dia)[:10]) - site_base._today_art()).days
    except Exception:
        return "w0"
    return "w%d" % max(0, min(10, int(dd / 3 + 0.5)))


def _studies_place(group):
    """Studies table's "Centro" cell: WHERE you get it done — a link to the
    center's page, just like Especialidad/Centro in Médicos (responsable del producto,
    2026-07-18: "3 centros" doesn't help, and in Médicos that column is
    already a link; here it was plain text). One center → its name, linked.
    Several → the center with MOST weekly hours linked (the one most likely
    to see you sooner), + the rest in `lugar_mas` (also sorted by hours
    desc) for the "+N" that opens "También se hace en" — the whole row still
    leads to the full wait comparison (`/study/<cid>/<slug>`), this is just
    the cell."""
    centros = site_centers._centers_by_slug()
    ordenado = sorted(group, key=lambda s: site_availability._week_hours(s), reverse=True)
    principal = centros.get(ordenado[0].get("centro")) or {}
    nombre = principal.get("name") or ""
    href = f'/center/{principal["slug"]}' if principal.get("slug") else ""
    mas = []
    vistos = {principal.get("slug")}
    for s in ordenado[1:]:
        c = centros.get(s.get("centro")) or {}
        if not c.get("slug") or c["slug"] in vistos:
            continue
        vistos.add(c["slug"])
        mas.append({"nombre": c.get("name") or "", "href": f'/center/{c["slug"]}'})
    return nombre, href, mas


# Each study row carries its own Icons8 glyph (ios-glyphs, the home page's
# family) in a round chip before the name (owner, 2026-11-29). A pack may name
# one per service (`icon`: a path like the clusters' own, or a bare name of a
# file under /static/icons/studies/); otherwise the
# PACK-LANGUAGE name picks one by keyword — most specific first.
_STUDY_ICONS = (
    ("monitoreo fetal", "heart-monitor"), ("obstetric", "embryo"), ("mamari", "bra"),
    ("mamograf", "cancer-ribbon"), ("abdominal", "stomach"), ("renal", "kidney"),
    ("hepatic", "liver"), ("tomograf", "body-scan"), ("resonancia", "body-scan"),
    ("densitometr", "skeleton"), ("radiograf", "xray"), ("rayos", "xray"),
    ("electrocardio", "heart-with-pulse"), ("ecocardio", "heart-with-pulse"),
    ("ergometr", "heart-with-pulse"), ("holter", "heart-monitor"),
    ("doppler", "ultrasound"), ("ecograf", "ultrasound"), ("espirometr", "lungs"),
    ("audiometr", "hearing"), ("otoemision", "hearing"), ("endoscop", "endoscope"),
    ("colonoscop", "endoscope"), ("papanicol", "uterus"), ("colposcop", "uterus"),
    ("laboratorio", "blood-sample"), ("extraccion", "blood-sample"),
    ("analisis", "test-tube"), ("hisopado", "test-tube"), ("microbiolog", "microscope"),
    ("biopsia", "microscope"),
)
# Abbreviations (a pack that says «Rx de tórax», «ECG»): whole words only, and
# after the keywords — «Eco abdominal» is still the abdomen's glyph.
_STUDY_ICON_WORDS = (
    ("rx", "xray"), ("ecg", "heart-with-pulse"), ("eco", "ultrasound"),
    ("tac", "body-scan"), ("rmn", "body-scan"), ("pap", "uterus"),
)
_STUDY_ICON_DEFAULT = "lab-items"


def _study_icon(group):
    own = next((s.get("icon") for s in group if s.get("icon")), "")
    if own:
        own = str(own).strip()
        if own.startswith("/"):
            return own
        return f"/static/icons/studies/{site_base._slug(own.removesuffix('.png'))}.png"
    canon = site_base._norm_name(
        site_preparation._service_canonical_name(group[0].get("id")) or group[0].get("nombre") or "")
    name = next((ico for kw, ico in _STUDY_ICONS if kw in canon), "")
    if not name:
        palabras = site_catalog.name_words(canon)
        name = next((ico for kw, ico in _STUDY_ICON_WORDS if kw in palabras), _STUDY_ICON_DEFAULT)
    return f"/static/icons/studies/{name}.png"


@site_catalog.notices_once
def _studies_table_data(cid):
    """Studies table rows (one study = one row), enriched with the next
    online appointment, where it's done, group, audience and sex
    restriction. A single piece of data per column."""
    # Collecting results is an errand, not a study: it stays on its centre's
    # page and in the search, never in the studies table (owner, 2026-11-29).
    # Asked of the PACK-LANGUAGE name: `nombre` arrives translated.
    svs = [s for s in site_catalog._services() if s.get("cluster") == cid
           and not site_preparation.picks_up_results(
               site_preparation._service_canonical_name(s.get("id")) or s.get("nombre") or "")]
    grupos = {}
    for s in svs:
        grupos.setdefault(s["nombre"], []).append(s)
    rows = []
    for nombre in sorted(grupos, key=str.lower):
        group = grupos[nombre]
        modos = {s.get("modo") for s in group}
        needs_orden = any(site_catalog.requires_referral(m) for m in modos)
        href = (f'/service/{group[0]["id"]}' if len(group) == 1
                else f'/study/{cid}/{site_base._slug(nombre)}')
        turno_href = (site_listing._appointment_href(group[0]) if len(group) == 1 else href)
        px = site_availability._group_next(group)
        lugar_nombre, lugar_href, lugar_mas = _studies_place(group)
        # Area, sex and audience are read off the PACK-LANGUAGE names (the
        # stems are Spanish): `nombre` arrives translated, and on an English
        # page the filters used to miss («Obstetric ultrasound» for everyone).
        canon = [dict(s, nombre=site_preparation._service_canonical_name(s.get("id")) or s.get("nombre") or "")
                 for s in group]
        row = {
            "nombre": nombre,
            "icono": _study_icon(group),
            # facet filter data, not a visible column; shown in the visitor's language
            "area": _study_area_label(_study_group(canon[0]["nombre"])),
            "sexo": site_catalog._study_sex(canon[0]["nombre"]),
            "publico": site_catalog._study_audience(canon),
            "lugar": lugar_nombre,
            "lugar_href": lugar_href,
            "lugar_mas": lugar_mas,
            "orden": needs_orden,
            # honest 'Próximo turno' cell (real appointment / walk-in today /
            # the center confirms it) — NEVER 'Con turno'. Uses the group's best slot.
            "proximo": px,
            "href": href,
            "turno_href": turno_href,
            # "more times" (the next pill's secondary link, product owner 2026-07-12):
            # group of 1 → the service's info page; grouped → same
            # destination as href, suppressed on the client.
            "info_href": (f'/service/{group[0]["id"]}' if len(group) == 1 else href),
            "n_centros": len(group),
            # study popularity = sum of hours across all its venues (a study
            # offered in more centers / more hours ranks higher).
            "horas": sum(site_availability._week_hours(s) for s in group),
        }
        # Group of 1: the pill carries THAT appointment to the wizard
        # (?slot=…) and "more times" to the grid. Grouped, no — the shown
        # appointment might be from a different center than the one the
        # patient chooses.
        if len(group) == 1:
            row.update(site_listing._slot_fields(group[0], px))
        rows.append(row)
    return rows


# Loses "area" (the product owner, 2026-07-12: explicit request — the row still carries
# "area" as DATA for the facet filter, it just stops being a visible column)
# and "turno" (dead combined column, see _COL_PRESETS).
# Gains "lugar" (2026-07-12): with no WHERE, the table doesn't answer the
# question the patient came to ask ("which center do I get it done at and
# which sees me sooner?") — `lugar` says the center, or "3 centros" when
# there's a choice of where.
#
# NOT a module-level constant on purpose (same bug as `_DOCTORS_COLS` before
# it, fixed 2026-08-04 → `_centro_medicos_cols()`; this one shipped after
# that fix and froze the same way): `_cols()` resolves each label against
# `i18n.active()`, which at import time is always the canonical language —
# a frozen `_STUDIES_COLS` rendered Spanish headers on every `/d/<cluster>`
# studies table regardless of the visitor's language. Compute it per call.
def _studies_cols():
    return site_listing._cols("estudio", "lugar", "orden", "proximo")


def _by_center(rows):
    """The studies cut by the center that does them (the product owner,
    2026-11-29: «Diagnostic Center» on every row says nothing — the center
    once, as a heading, its studies under it; «Con orden» in that heading
    when all of them need one). Returns (rows, cols): every row carries its
    `grupo`, the larger center first, inside it the usual popularity order.

    Only when every study is done in ONE center: a study with a choice of
    centers has no single heading to go under, and the table stays as it
    was (None)."""
    if not rows or any(r.get("n_centros") != 1 or not r.get("lugar") for r in rows):
        return None
    por_centro = {}
    for r in rows:
        por_centro.setdefault(r.get("lugar_href") or r["lugar"], []).append(r)
    # «Con orden» goes to the headings only when it is true of each whole
    # center; one mixed center keeps the column for every row.
    uniformes = all(len({bool(r.get("orden")) for r in rs}) == 1 for rs in por_centro.values())
    con_orden = i18n.t_or("listing.order.with", "Con orden", i18n.active())
    out = []
    for clave, rs in sorted(por_centro.items(), key=lambda kv: (-len(kv[1]), kv[1][0]["lugar"].lower())):
        grupo = {"id": clave, "primary": rs[0]["lugar"], "head": True}
        if rs[0].get("lugar_href"):
            grupo["href"] = rs[0]["lugar_href"]
        # only the presence is said: a center that asks for no order has a
        # bare heading, never «Sin orden» (the product owner, 2026-12-01)
        if uniformes and rs[0].get("orden"):
            grupo["secondary"] = con_orden
        for r in sorted(rs, key=lambda r: (-(r.get("horas") or 0), r["nombre"].lower())):
            out.append(dict(r, grupo=grupo))
    cols = site_listing._cols("estudio", "proximo") if uniformes else site_listing._cols("estudio", "orden", "proximo")
    return out, cols


def _studies_listing(cid, extra=None):
    rows = _studies_table_data(cid)
    cols = _studies_cols()
    agrupado = _by_center(rows)
    opts = {
        # No title: the page's h1 and the nav item already say «Estudios»
        # (the product owner, 2026-11-29).
        "searchPlaceholder": i18n.t_or("page.cluster.search_study", "Buscar estudio, médico o localidad", i18n.active()),
        # search ALWAYS: listing.js only shows it on its own past >15 rows
        # and there are exactly 15 studies, so the search box this table
        # already had configured NEVER got drawn. The product owner explicitly asked to
        # be able to search the study ("people can search for the study
        # they want", 2026-07-12): here the search box doesn't depend on
        # how many rows there are.
        "search": True,
        "urlState": True,
        "filters": [
            # misma clave que la línea ~2569 (centro-medicos): un solo lugar
            # para "Área" del facet, no dos literales que puedan divergir.
            {"t": "facet", "key": "area",
             "label": i18n.t_or("listing.col.area", "Área", i18n.active())},
            {"t": "publico"},
            {"t": "sexo"},
        ],
        "rank": "popularidad",
    }
    if extra:
        opts.update(extra)
    if agrupado:
        rows, cols = agrupado
        # the headings keep the page's order: no popularity re-rank, no sort
        opts.pop("rank", None)
        opts["groupHeads"] = True
    return site_listing._listing_block("estudios-tabla", cols, rows, opts)
