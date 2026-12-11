"""patient_web/site_listing.py — Listings of the public site.

Column presets, listing rows, enriched services and doctors, the directory and walk-in cards, crawlable links, the booting scripts and the per-page search examples.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import datetime
import json
import math
import os
import re
import statistics
import urllib.parse

from app.core import format
from app.core import i18n
from app.core import request_path
from app.core import site_identity
from app.core import static_fingerprint

from app.patient_web import site_availability
from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_doctors
from app.patient_web import site_listing_render
from app.patient_web import site_schedule


def _walkin_card(cl):
    """Directory entry of a walk-in cluster: no professional is promised there,
    so the card carries one description (`desc`) instead of faces."""
    svs = site_catalog._walkin_services()
    if not svs:
        return None
    # One paragraph says what the card is for (the product owner, 2026-11-13:
    # one description, not a subtitle plus a list of centers): the pack's own
    # sentence, shared with the cluster page.
    return {
        "id": cl["id"], "nombre": cl.get("nombre", cl["id"]), "top": cl.get("top"),
        "n_medicos": 0, "n_servicios": len(svs), "avatares": [],
        "walkin": True,
        "icon": cl.get("icon", ""), "pinned": cl.get("pinned"),
        "catch_all": bool(cl.get("catch_all")),
        "desc": site_catalog._walkin_description(
            cl, "directory.walkin_sub", "Sin turno, por llegada"),
    }


def _days_to_next(m, servicio, today):
    """Whole days from `today` (installation date) to the doctor's first free
    appointment — the very slot their row on /d/<cluster> offers
    (`site_availability._doctor_next`, same `servicio`) — or None when that
    row offers none (walk-in, «the center confirms it»)."""
    px = site_availability._doctor_next(m, servicio)
    if px.get("kind") != "turno" or not px.get("dia"):
        return None
    try:
        dia = datetime.date.fromisoformat(str(px["dia"]))
    except ValueError:
        return None
    return max(0, (dia - today).days)


def _cluster_wait_days(meds, extra, today):
    """The specialty's typical wait: the median, over its doctors that offer a
    free appointment, of the days until their first one (the product owner,
    2026-11-29: the card says the wait, not the number of doctors). Rounded
    up — a card never promises sooner than its doctors. None: no doctor of
    the specialty offers one."""
    days = [d for d in (_days_to_next(m, extra.get(id(m)), today) for m in meds) if d is not None]
    return math.ceil(statistics.median(days)) if days else None


def wait_phrase(days, lang=None):
    """«Turno hoy» / «Turno mañana» / «Turno en ~N días» / «Turno en ~N
    semanas» for a wait of `days` whole days (two weeks and more read in weeks)."""
    lang = lang or i18n.active()
    if days <= 0:
        return i18n.t_or("directory.wait.today", "Turno hoy", lang)
    if days == 1:
        return i18n.t_or("directory.wait.tomorrow", "Turno mañana", lang)
    if days < 14:
        return i18n.tn_or("directory.wait.days", days, "Turno en ~{n} día",
                          "Turno en ~{n} días", lang)
    return i18n.tn_or("directory.wait.weeks", math.ceil(days / 7), "Turno en ~{n} semana",
                      "Turno en ~{n} semanas", lang)


def _directory_data():
    """Directory model: clusters with counts + avatars (for the cards).
    `pinned` (listed first under «Más especialidades», ascending) and
    `catch_all` (listed last) travel as the pack set them. `espera` is the
    card's line: the specialty's typical wait (`_cluster_wait_days`)."""
    meds, svs = site_catalog._professionals(), site_catalog._services()
    contexto = site_doctors._cluster_doctors_context()
    today = site_base._now_art().date()
    out = []
    for cl in site_catalog._clusters():
        cid = cl["id"]
        if cl.get("kind") == site_catalog._WALKIN_KIND:
            card = _walkin_card(cl)
            if card:
                out.append(card)
            continue
        # the doctors /d/<cid> lists — the card's «N médicos» is that list
        # (demo review 2026-11-15, D12/P18)
        cm, extra = site_doctors._cluster_doctors(cid, contexto)
        cs = [s for s in svs if s.get("cluster") == cid]
        if not cm and not cs:
            continue
        # Real portraits only here — doctors without a photo are summed up in
        # the client-side "+N", never as an initials circle (the product owner, 2026-07-11).
        # Resolved ONCE per doctor (it used to be called twice per face, and
        # only the first 6 of each cluster are ever drawn).
        avatares = []
        for m in cm:
            if len(avatares) == 6:
                break
            ph = site_doctors._photo_style(m["id"], chico=True) if m.get("id") else ""
            if ph:
                avatares.append({"ph": ph})
        espera = _cluster_wait_days(cm, extra, today) if cl.get("top") is not None else None
        out.append({
            "id": cid, "nombre": cl.get("nombre", cid), "top": cl.get("top"),
            "n_medicos": len(cm), "n_servicios": len(cs), "avatares": avatares,
            "espera_dias": espera,
            "espera": wait_phrase(espera) if espera is not None else None,
            "icon": cl.get("icon", ""), "pinned": cl.get("pinned"),
            "catch_all": bool(cl.get("catch_all")),
        })
    return {"clusters": out, "total_medicos": len(site_catalog._hospital_professionals())}


# ---------------------------------------------------------------- listing.js:
# canonical column registry (Python mirror of listing.js's registry — same
# order/labels/types). _cols(...claves) builds a table's column list from
# these keys, ALWAYS in the canonical entity-first order (the product owner, 2026-07-12 —
# revokes the separate "Turno" column): entity (Servicio/Estudio/Médico) ·
# context (Especialidad/Área) · Centro/lugar · Orden · Próxima disponibilidad
# — regardless of the order the keys are requested in. The "proximo" pill IS
# the button when there's a bookable slot (direct link + secondary "more
# times" link); walk-in is plain green text, never clickable. `overrides`
# lets a single table make a one-off tweak (e.g. hiding "centro" on mobile
# only in the cluster's doctors table).
_COL_PRESETS = {
    "servicio":     {"t": "link", "key": "nombre", "href": "href", "label": "Servicio"},
    "estudio":      {"t": "link", "key": "nombre", "href": "href", "ico": "icono", "label": "Estudio"},
    "medico":       {"t": "link", "key": "nombre", "href": "href", "label": "Médico", "avatar": True},
    "especialidad": {"t": "link", "key": "especialidad", "href": "esp_href", "same": "esp_otros_href", "label": "Especialidad", "hideSm": True, "sub": True},
    "area":         {"t": "text", "key": "area", "label": "Área", "hideSm": True, "sub": True},
    "centro":       {"t": "link", "key": "centro", "href": "centro_href", "label": "Centro", "sub": True},
    # Studies (2026-07-18): link to the center with the most hours + "+N" for
    # the rest (popover "Also available at") — same language as
    # Especialidad/Centro in Doctors, no longer plain text or "3 centers".
    "lugar":        {"t": "lugar", "key": "lugar", "href": "lugar_href", "extra": "lugar_mas", "label": "Centro", "col_key": "centro", "sub": True},
    "estado":       {"t": "estado", "key": "estado", "label": "Estado"},
    "proximo":      {"t": "proximo", "key": "proximo", "href": "turno_href", "more": "info_href", "label": "Próxima disponibilidad"},
    "orden":        {"t": "orden", "key": "orden", "label": "Orden"},
}
_COL_ORDER = ["servicio", "estudio", "medico", "especialidad", "area",
              "centro", "lugar", "estado", "orden", "proximo"]


def _cols(*claves, **overrides):
    """The requested columns, in canonical order, with their headers resolved
    against the string catalog for THIS request's language — the same
    `listing.col.*` keys listing.js uses when it builds a table client-side,
    so a header reads the same whichever side drew it."""
    out = []
    for name in _COL_ORDER:
        if name not in claves:
            continue
        col = dict(_COL_PRESETS[name])
        col.update(overrides.get(name) or {})
        if "label" in col:
            # `lugar` is the studies table's Centro column under another
            # preset name — it borrows centro's catalog key via `col_key`
            # rather than duplicating the string.
            col["label"] = i18n.t_or(
                f'listing.col.{col.pop("col_key", name)}', col["label"],
                i18n.active())
        out.append(col)
    return out


def _place_cols(*claves):
    """The columns of a list whose rows are named only by their center (no
    «Servicio» column): the center opens that row's own page — the service at
    that center — never the center's whole page, where the person would have
    to find the service again (usability round 40, J6: «Medicina general» at
    «CAPS Valeria» on /d/clinica opened /center/caps-valeria). A table that
    names the service keeps the center's link to the center here; the home's
    and the order upload's service rows (client, `Search.servCols`) open the
    service at that center (usability round 41, J6)."""
    return _cols("centro", *claves, centro={"href": "href"})


def _appointment_href(s):
    """Destination of a row's/CTA's ACTION. Request-based services go
    STRAIGHT to the wizard (/service/<id>/book — the product owner 2026-07-12: clicking
    "Electrocardiograma" = upload the referral right away, no toll page);
    walk-ins go to their info page (/service/<id>, there's no appointment to
    book) — except the walk-in that opens its same-day listing, which does
    have an appointment to book."""
    if s.get("modo") in ("solicitud_con_orden", "solicitud") or site_availability._opens_same_day(s):
        return f'/service/{s["id"]}/book'
    return site_catalog._service_href(s)


def _slot_fields(s, px, medico_id=""):
    """Extra pill fields when the shown appointment is bookable: `slot_href`
    carries THAT appointment to the wizard (?slot=YYYY-MM-DDTHH:MM — clicking
    the time = the time is chosen, the wizard jumps straight to the next
    step) and `info_href` goes to the wizard's time grid ("more times" = see
    the times, not the info page). The product owner, 2026-07-14: "show the thing I
    already chose... only show the selection of times if I choose to see
    more times". With no real appointment (walk-in / to-confirm) it adds
    nothing."""
    if (s and px.get("kind") == "turno" and px.get("dia") and px.get("hora")
            and (s.get("modo") in ("solicitud_con_orden", "solicitud")
                 or site_availability._opens_same_day(s))):
        base = _appointment_href(s)
        medico_q = (f'&medico={urllib.parse.quote(str(medico_id))}'
                    if medico_id else "")
        # ?slots=1 on a service row too, not only a doctor's: without it a
        # service with a referral opened on «Subí tu orden» (the product
        # owner, 2026-11-18: «Más horarios» shows the calendar first, the
        # referral comes after the time).
        info_q = '?slots=1' + medico_q
        return {"slot_href": f'{base}?slot={px["dia"]}T{px["hora"]}{medico_q}',
                "info_href": base + info_q}
    return {}


def specialty_hint(names):
    """The one short line that tells a patient what a confusable specialty is
    for (front desk, 2026-12-01): Medicina general (alone or with Pediatría)
    sees every age, Pediatría is the sick child, Puericultura is the healthy
    child's growth. `names`: the PACK-LANGUAGE names of one service or of a
    doctor's specialties (a translated name matches nothing). '' when none of
    them needs it; the specialties themselves are never renamed."""
    norm = [site_base._norm_name(n).strip() for n in names if n]
    if any(n == "medicina general" or n.startswith("medicina general y ") for n in norm):
        key, es = "listing.hint.all_ages", "Todas las edades"
    elif "pediatria" in norm:
        key, es = "listing.hint.pediatrics", "Niños: consultas y control del niño sano"
    elif "puericultura" in norm:
        key, es = "listing.hint.puericulture", "Crianza y desarrollo del niño sano"
    else:
        return ""
    return i18n.t_or(key, es, i18n.active())


def _service_hint(s, names=None):
    """`specialty_hint` of a service row, asked of its pack-language name."""
    return specialty_hint([site_catalog.in_pack_language(s, names).get("nombre")])


def _service_center_row(s):
    """'Where to be seen'/'where to get it done' row — the row CHOOSES the
    center. The center links to its own page (/center/<slug>, never straight
    to booking — the product owner, 2026-07-11: the center's name USED TO BE the action,
    now it informs first); the action lives in the Next-availability
    pill-button ("Book" / green "Opens..." text for walk-in) + the whole row
    via rowHref.
    The venue reads on a second line under the center («CAPS Ostende» /
    «Sala de usos multiples»), and a unit hosted by the hospital under the
    hospital (`site_centers.center_cell`): without it two rows of the same
    service look indistinguishable; a separate "lugar" column would duplicate
    the center in every other row."""
    c = site_centers._centers_by_slug().get(s.get("centro")) or {"name": s.get("centro") or ""}
    px = site_availability._service_next(s)
    row = {
        "proximo": px,
        "nombre": s.get("nombre") or "",
        "nombre_sub": _service_hint(s),
        **site_centers.center_cell(c, s.get("sede")),
        # The entity's name opens its info. The appointment action has its
        # own destination and is never reused as the name's link.
        "href": site_catalog._service_href(s),
        "turno_href": _appointment_href(s),
        "info_href": site_catalog._service_href(s),
        "orden": site_catalog.requires_referral(s.get("modo")),
        "horas": site_availability._week_hours(s),  # popularity for listing.js's ranking
    }
    row.update(_slot_fields(s, px))
    return row


# Cluster ids that pin an audience on their own. Read BEFORE the specialty
# text because a cluster id is a wire value: it survives translation, while
# "Ginecología" becomes "Gynecology" and stops matching the Spanish stem
# below (2026-08-04, when pack content became translatable).
_CLUSTER_AUDIENCE = {
    "gineco": ("todos", "F"),
    "pediatria": ("ninos", None),
}


def _doctor_audience_sex(especialidad, cluster=None):
    """Derives `publico`/`sexo` from the specialty for /doctors' filters
    (2026-07-18: Doctors gains the same filters as Studies). CONSERVATIVE
    mapping — only restricts when the specialty makes it crystal clear; when
    in doubt, no restriction (we never hide a doctor from anyone by mistake):
    gynecology/obstetrics → sex F (they see women, not that the professional
    is one); pediatrics/"child" → children audience; the rest, all ages and
    both sexes."""
    pinned = _CLUSTER_AUDIENCE.get(str(cluster or "").strip())
    if pinned:
        return pinned
    e = (especialidad or "").lower()
    sexo = "F" if any(x in e for x in ("ginecol", "obstetr", "obstétr")) else None
    publico = "ninos" if ("pediatr" in e or "infantil" in e) else "todos"
    return publico, sexo


def canonical_doctors():
    """{doctor id: its PACK-LANGUAGE row}: the specialty text the audience
    stems read, never the translated one. A caller that builds many rows
    hands this in once."""
    return {r.get("id"): r for r in site_catalog.canonical_rows("medicos")}


def _walkin_alternatives(m, base, servicio, center, canon):
    """`sin_turno` of a doctor's row: for each walk-in service tagged on their
    schedule that is NOT the one the row books, ``{"servicio": its name,
    "fila": the fields of the row as that service draws it}`` (hospital
    report, 2026-12-01: a doctor with appointments in one service and walk-in
    hours in another was found by the walk-in service's name and shown with
    the appointment button alone, the walk-in hours nowhere). The names stay
    in the row's `palabras`; search.mjs `filasSinTurno` decides which form a
    query draws. A walk-in service named like one the doctor books is left
    out: no query could tell the two apart, and the appointment wins."""
    out = []
    tagged = site_doctors._doctor_tagged_services(m)
    reservables = {t.get("nombre") for t in tagged
                   if t.get("modo") not in site_catalog._NO_APPOINTMENT_MODES}
    if servicio:
        reservables.add(servicio.get("nombre"))
    for t in tagged:
        if (t.get("modo") not in site_catalog._NO_APPOINTMENT_MODES or not t.get("nombre")
                or t["nombre"] in reservables
                or (servicio and t.get("id") == servicio.get("id"))):
            continue
        alt = _doctor_listing_row(m, servicio=t, center=center, canon=canon, alternatives=False)
        fila = {k: v for k, v in alt.items() if k != "palabras" and base.get(k) != v}
        # a field the walk-in row does not have (the slot's link) must go
        fila.update({k: None for k in base if k not in alt})
        out.append({"servicio": t["nombre"], "fila": fila})
    return out


def _doctor_listing_row(m, servicio=None, center=None, canon=None, alternatives=True):
    """A professional's row: their own next appointment + name (with avatar)
    + their specialty + center; the link books an appointment where they see
    patients. The specialty links to its page (/d/<cluster>: same specialty
    across every center) and the center to its own (/center/<slug>) — no row
    link except the name/rowHref goes straight to booking. `servicio` builds
    the row for one of the doctor's several tagged services (its next time
    and its booking link) instead of the doctor's main one. `center` (a slug)
    is the center page the row is drawn on: its specialty links carry it, as
    that page's prose links do, so the specialty opens with that center first
    (`site_catalog._cluster_href`); every other listing passes none."""
    c = site_centers._centers_by_slug().get(m.get("centro")) or {}
    cl =site_catalog._cluster_by_id(m.get("cluster")) or {}
    # The row's link goes to the doctor's own page (/doctor/<id>), not to the
    # general service — from there the patient books where they see patients.
    href = f'/doctor/{m.get("id", "")}'
    # Two specialties restrict the audience only where they agree: a doctor
    # of Pediatría + Clínica is still for adults (never hide a doctor by mistake).
    # Read in the PACK language: the row's own specialties arrive translated.
    own = (canonical_doctors() if canon is None else canon).get(m.get("id")) or m
    cl_name = next((r.get("nombre") for r in site_catalog.canonical_rows("clusters")
                    if r.get("id") == m.get("cluster")), None) or cl.get("nombre")
    pares = [(own.get("especialidad") or cl_name or "", m.get("cluster"))]
    if own.get("especialidad_2"):
        pares.append((own["especialidad_2"], m.get("cluster_2")))
    audiencias = [_doctor_audience_sex(e, c) for e, c in pares]
    publico = audiencias[0][0] if all(a[0] == audiencias[0][0] for a in audiencias) else "todos"
    sexo = audiencias[0][1] if all(a[1] == audiencias[0][1] for a in audiencias) else None
    servicio = servicio or site_doctors._doctor_service(m)
    # The row's center is where the time it offers is: a doctor of the
    # hospital whose next time is at a CAPS said «Hospital» over a slot that
    # booked the CAPS (usability round 9, a doctor of the hospital on pinamar).
    if servicio and servicio.get("centro") and servicio.get("centro") != m.get("centro"):
        c = site_centers._centers_by_slug().get(servicio["centro"]) or c
    esp_href = site_doctors._doctor_row_specialty_href(m, servicio)
    if center and m.get("cluster") and esp_href == site_catalog._cluster_href(m["cluster"]):
        esp_href = site_catalog._cluster_href(m["cluster"], center)
    turno_href = href
    if servicio:
        turno_href = _appointment_href(servicio)
        if m.get("id") and turno_href != href:
            turno_href += f'?medico={urllib.parse.quote(str(m["id"]))}'
    row = {
        # the panel keys a doctor by id (Solicitudes' doctor filter)
        "id": m.get("id") or "",
        # a walk-in service under a notice: the doctor's hours (or today's
        # free slot, where the service books the same day) and, with the
        # hours, the notice — decided where the service's own row decides it
        "proximo": site_availability.with_notice(site_availability._doctor_next(m, servicio), servicio),
        "nombre": m.get("nombre") or "",
        # what the specialty means, one line under the name (front desk, 2026-12-01)
        "pista": specialty_hint([e for e, _ in pares]),
        "href": href,
        "turno_href": turno_href,
        "info_href": href,
        # both specialties read together; the Especialidad filter matches either
        # one through `especialidad_todas` (listing.mjs), the link is the first's page
        # or only what the row books when it is another area's («Ergometría»)
        "especialidad": site_doctors._doctor_row_specialty(m, servicio),
        # the generic title (not «Cardióloga»): one filter option per specialty
        "especialidad_todas": site_doctors._doctor_specialty_labels(m, gendered=False),
        "esp_href": esp_href,
        # «Otros médicos de la especialidad» (no slots) still opens the specialty
        "esp_otros_href": site_catalog._cluster_href(m["cluster"], center) if m.get("cluster") else "",
        **site_centers.center_cell(c),
        "demo": bool(m.get("demo")),
        # every service on the doctor's schedule is a search term too:
        # "electrocardiograma" finds the cardiologist who also does it
        # and so is the service the row books, when no hour names one («ecografía»
        # found Herrero, tagged, and not Greco, who books the same study — round 8 J105)
        "palabras": (m.get("palabras") or []) + (
            [t["nombre"] for t in site_doctors._doctor_tagged_services(m) if t.get("nombre")]
            or ([servicio["nombre"]] if servicio and servicio.get("nombre")
                and servicio.get("cluster") == "diagnostico" else [])),
        "publico": publico,
        "sexo": sexo,
        # None when it can't be determined (the product owner, 2026-07-12): the cell stays
        # empty instead of lying "No referral" — see _doctor_referral.
        "orden": site_doctors._doctor_referral(m),
        "horas": site_schedule._week_hours_doctor(m),
    }
    # Walk-in: there's no appointment to book — the Next-availability pill
    # says so in plain green text ("Opens..." + "by order of arrival").
    # Bookable with a concrete appointment: same pair as the service row —
    # the pill IS the button (slot_href → wizard with ?slot=) and info_href
    # goes to the grid, so "More times" appears (before, href and info_href
    # were both /doctor/<id> → identical → moreLink suppressed it; product owner,
    # 2026-07-17).
    row.update(_slot_fields(servicio, row["proximo"], m.get("id") or ""))
    row.update(site_doctors._doctor_avatar_fields(m))
    if alternatives:
        alts = _walkin_alternatives(m, row, servicio, center, canon)
        if alts:
            row["sin_turno"] = alts
    return row


def _soonest_first(rows):
    """Rows in the order a patient reads them: soonest availability first
    (`proximo.sort`: a real slot by date, then walk-in, then «the center
    confirms it»), the incoming order (by name) within the same value."""
    return sorted(rows, key=lambda r: str((r.get("proximo") or {}).get("sort") or "9"))


# Shared columns of the center's doctors table, in canonical entity-first
# order: doctor with portrait | specialty (link to /d/…) | Referral
# (with/without/null) | next availability (pill-button or green walk-in
# text); the whole row goes to the doctor's page (rowHref).
#
# NOT a module-level constant on purpose (bug fixed 2026-08-04): `_cols()`
# resolves each label against `i18n.active()`, which at import time is
# always the canonical language (no request bound yet) — a frozen
# `_DOCTORS_COLS` would render Spanish headers on this table forever,
# regardless of the visitor's actual language, while every other table on
# the same page (built via a fresh `_cols()` call inside the request) got it
# right. Compute it per call so it sees the request's real language.
def _centro_medicos_cols():
    return _cols("medico", "especialidad", "orden", "proximo")


def _service_area_row(s, names=None):
    """A service's row on a center's page: service (link) + area (cluster) +
    appointment/next + referral; with audience/sex for the filters. `lugar` =
    the venue if the service has one (e.g. 'Centro Cultural' in Ostende,
    where two 'Medicina general' rows are told apart by where), otherwise the
    center. `names`: `site_catalog.pack_language_names()`, handed in by a
    caller that builds many rows — audience and sex read the pack-language
    name, never the translated one."""
    c = site_centers._centers_by_slug().get(s.get("centro")) or {}
    cl = site_catalog._cluster_by_id(s.get("cluster")) or {}
    px = site_availability._service_next(s)
    canon = site_catalog.in_pack_language(s, names)
    row = {
        "proximo": px,
        "nombre": s.get("nombre") or "",
        "nombre_sub": specialty_hint([canon.get("nombre")]),
        "href": site_catalog._service_href(s),
        "turno_href": _appointment_href(s),
        "info_href": site_catalog._service_href(s),
        "area": cl.get("nombre") or "",
        "lugar": s.get("sede") or c.get("name") or "",
        "orden": site_catalog.requires_referral(s.get("modo")),
        "horas": site_availability._week_hours(s),  # popularity for listing.js's ranking
        "publico": site_catalog._study_audience([canon]),
        "sexo": site_catalog._study_sex(canon.get("nombre")),
        "palabras": list(s.get("palabras") or []) +
                    (["Medicina general"]
                     if site_base._norm_name(canon.get("nombre")) == "clinica medica" else []),
    }
    row.update(_slot_fields(s, px))
    return row


_FIT_MARKS = ("// <fit-place-cols>", "// </fit-place-cols>")
_fit_script_cache = {}


def _fit_script():
    """The classic script after a server table: listing.mjs's own
    `fitPlaceCols`, cut from the served file, run on the slot just above it
    before the first paint. A parser-inserted script waits for the listing.css
    link before it, so it measures the styled table; with the sheet not in
    (failed) it leaves the table alone and the module measures later.
    Rebuilt when the file changes (dev reloads). A file it cannot cut (marks
    gone, markup that would end the script early) gives no script: the
    module measures after the first paint, as before."""
    try:
        path = static_fingerprint._physical_path("platform/listing.mjs")
        mtime = os.path.getmtime(path)
        if _fit_script_cache.get("mtime") != mtime:
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            start, end = src.index(_FIT_MARKS[0]), src.index(_FIT_MARKS[1])
            fn = "\n".join(line for line in src[src.index("\n", start) + 1:end].splitlines()
                           if line.strip() and not line.lstrip().startswith("//"))
            html = ""
            if not re.search(r"</|<!--|/\*", fn):
                html = ("<script>(function(){" + fn +
                        "\nvar s=document.currentScript,slot=s&&s.previousElementSibling,"
                        "t=slot&&slot.querySelector('.lst-table'),"
                        "l=document.querySelectorAll('link[data-lst-css]');"
                        "for(var i=0;i<l.length;i++)if(!cssReady(l[i]))return;"
                        "if(t)fitPlaceCols(t);})();</script>")
            _fit_script_cache.update(mtime=mtime, html=html)
        return _fit_script_cache["html"]
    except (OSError, ValueError):
        return ""


# A body cell of a place column: only such a table has a one-line class to measure.
_PLACE_CELL = re.compile(r'<td class="[^"]*\blst-col-(?:area|centro|lugar)\b')


def _listing_block(mount_id, cols, rows, opts=None, in_column=False):
    """The listing's slot drawn by the server (the same table listing.mjs
    would draw, at every width: site_listing_render.py) + the JSON the module
    reads (the <script src> is added once per page).

    listing.mjs adopts that slot: it builds its own markup from the payload,
    and when both agree it keeps the DOM as it is, so nothing moves while the
    page loads (2026-11-17). `in_column`: the listing is one more block of a
    single item's page (a service, a study, a preparation) and keeps the page
    column's left edge; only a catalog's own listing breaks out to the
    viewport on desktop (listing.mjs, `.lst-in-column`). From the product
    owner's demo check 07.11: «Quién atiende» began at x≈30 under a column
    starting at x≈230."""
    opts = opts or {}
    payload = {"cols": cols, "rows": rows, "options": opts}
    inner = site_listing_render.slot_html(cols, rows, opts, request_path.current())
    sec = "sec lst-in-column" if in_column else "sec"
    return (f'<link rel="stylesheet" data-lst-css href="{static_fingerprint.url("platform/listing.css")}">'
            f'<div class="{sec}" data-listado id="{site_base._esc(mount_id)}">'
            f'<div class="lst-slot" data-ssr="1">{inner}</div>'
            f'{_fit_script() if _PLACE_CELL.search(inner) else ""}'
            f'<script type="application/json" class="lst-data">{site_base._json_inline(payload)}</script></div>')


def _crawlable_href(href):
    """A link worth printing for a visitor/crawler without JS: an own page,
    never a booking step (/book is closed in robots.txt) or a JS anchor."""
    href = str(href or "")
    return href.startswith("/") and "/book" not in href


def _tile_links(tiles):
    """Same for a tiles.mjs mosaic (render() replaces the host's innerHTML):
    one real link per tile that has a page of its own."""
    items = []
    for t in tiles:
        nombre = t.get("nombre")
        href = t.get("href") if "href" in t else (f'/center/{t["slug"]}' if t.get("slug") else "")
        if nombre and _crawlable_href(href):
            items.append(f'<li><a href="{site_base._esc(href)}">{site_base._esc(nombre)}</a></li>')
    return f'<ul class="lst-ssr">{"".join(items)}</ul>' if items else ""


_LISTING_SCRIPT = (f'<script type="module" src="{static_fingerprint.url("platform/listing.mjs")}"></script>')


_TURNOS_BOOT_JS = """
  var hostId = cfg.hostId;
  var url = cfg.url;
  var captureUpload = cfg.captureUpload;
  var uploadUrl = cfg.uploadUrl;
  var loadError = cfg.loadError;
  var reloadLabel = cfg.reloadLabel;
  var pendingFile = null;
  var captureInstalled = false;
  var shown = false;
  function hostEl() { return document.getElementById(hostId); }
  // The one line of a wizard screen whose module did not load, even after
  // its retry: the message and the site's «Recargar la página» link
  // (2026-11-18). The controller's own dependency failures end here too
  // (boot opts.loadFailed), so every turnos screen shows the same line.
  function showLoadError() {
    var host = hostEl();
    if (!host || shown) return;
    shown = true;
    if (host.classList.contains("svc-form-host--schedule-boot")) {
      // A skeleton grid is its own reservation: the message keeps its height.
      if (host.hasAttribute("data-skel")) host.style.minHeight = host.offsetHeight + "px";
      host.removeAttribute("data-skel");
      host.classList.remove("svc-form-host--schedule-boot");
      host.classList.add("svc-form-host--schedule-recovery");
    } else {
      host.classList.remove("svc-form-host--schedule-fallback", "svc-form-host--schedule-recovery");
    }
    host.innerHTML = '<div class="sec"><p class="svc-alert" role="alert">' + loadError +
      ' <a class="stz-link" href="" data-load-reload>' + reloadLabel + "</a></p></div>";
    var link = host.querySelector("[data-load-reload]");
    if (link) {
      link.href = window.location.href;
      link.addEventListener("click", function (e) { e.preventDefault(); window.location.reload(); });
    }
  }
  // The portal gateway ended the session: the page is on its way to the
  // portal sign-in and back (core/static_recover.js), so no error line.
  function leaving() {
    return window.sanaRecoverStatic ? window.sanaRecoverStatic() : Promise.resolve(false);
  }
  function importFailure(error) {
    return /dynamically imported module|importing a module script failed|failed to load module script/i
      .test(String((error && error.message) || error || ""));
  }
  // A module that did not arrive is asked for once more, a second later, at
  // its own URL with ?retry=1 (the browser keeps the failed fetch of the
  // first URL; the fingerprinted file answers the same bytes with the
  // query). A module that arrived but threw is a code error: no retry. A
  // retry that loads becomes the name's URL in window.SANA_STATIC, so a later
  // import of the same name gets the same instance.
  function importUrl(u, name) {
    if (!u) return Promise.reject(new Error("[static] " + (name || "module") + " is not in window.SANA_STATIC"));
    return import(u).catch(function (error) {
      if (!importFailure(error)) throw error;
      return leaving().then(function (away) {
        if (away) return new Promise(function () {});
        return new Promise(function (resolve) { setTimeout(resolve, 1000); }).then(function () {
          var again = u + (u.indexOf("?") < 0 ? "?" : "&") + "retry=1";
          return import(again).then(function (m) {
            var map = window.SANA_STATIC;
            if (name && map && map[name] === u) map[name] = again;
            return m;
          });
        });
      });
    });
  }
  function loadFailed(error) {
    uploadUnavailable();
    if (typeof console !== "undefined" && console.error) console.error("[turnos] module load:", error);
    leaving().then(function (away) { if (!away) showLoadError(); });
  }
  function keep(file) { if (file) pendingFile = file; }
  function onPaste(e) {
    var items = (e.clipboardData && e.clipboardData.items) || [];
    for (var i = 0; i < items.length; i++) {
      if (items[i].kind === "file" && /^image\\//.test(items[i].type || "")) {
        var f = items[i].getAsFile();
        if (f) { e.preventDefault(); keep(f); return; }
      }
    }
  }
  function onChange(e) {
    var t = e.target;
    if (t && t.id === "wz-file" && t.files && t.files[0]) keep(t.files[0]);
  }
  function onZoneClick(e) {
    var zone = e.target && e.target.closest && e.target.closest("#wz-upzone");
    if (!zone) return;
    if (zone._turnosKeyboardUntil && Date.now() < zone._turnosKeyboardUntil) {
      e.preventDefault();
      return;
    }
    var fileEl = document.getElementById("wz-file");
    if (fileEl) fileEl.click();
  }
  function onZoneKeydown(e) {
    var zone = e.target && e.target.closest && e.target.closest("#wz-upzone");
    if (!zone || (e.key !== "Enter" && e.key !== " ")) return;
    var fileEl = document.getElementById("wz-file");
    if (!fileEl) return;
    e.preventDefault();
    // A role=button div may synthesize click after Enter/Space. The click
    // listener is still required for pointer input, but must not open the
    // chooser a second time for this keyboard activation.
    zone._turnosKeyboardUntil = Date.now() + 120;
    fileEl.click();
  }
  function uninstallCapture() {
    if (!captureInstalled) return;
    document.removeEventListener("paste", onPaste);
    document.removeEventListener("change", onChange, true);
    document.removeEventListener("click", onZoneClick);
    document.removeEventListener("keydown", onZoneKeydown);
    captureInstalled = false;
  }
  // The native controller waits for its own dependencies before it mounts an
  // upload control. Keep this first-paint bridge active until that exact
  // handoff, so a paste or chooser result in the post-import gap is retained.
  function takePendingFile() {
    var file = pendingFile;
    pendingFile = null;
    uninstallCapture();
    return file;
  }
  function uploadUnavailable() {
    pendingFile = null;
    uninstallCapture();
  }
  if (captureUpload) {
    document.addEventListener("paste", onPaste);
    document.addEventListener("change", onChange, true);
    document.addEventListener("click", onZoneClick);
    document.addEventListener("keydown", onZoneKeydown);
    captureInstalled = true;
  }
  if (!url || !uploadUrl) { uploadUnavailable(); showLoadError(); return; }
  // The upload control is handed to the controller, not imported by it: a
  // relative `./wz-upload.mjs` from the controller's fingerprinted URL is
  // the unhashed file, which a rollout can swap under an old page.
  // The same goes for the wizard's pure logic (service-logic.mjs, cfg.logicUrl).
  Promise.all([importUrl(url), importUrl(uploadUrl), cfg.logicUrl ? importUrl(cfg.logicUrl) : null]).then(function (mods) {
    return mods[0].boot({ pendingFile: pendingFile, takePendingFile: takePendingFile,
      uploadUnavailable: uploadUnavailable, upload: mods[1], logic: mods[2] || undefined,
      importUrl: importUrl, loadFailed: loadFailed });
  }).catch(loadFailed);
"""


_WZ_CAMERA_ICON = ('<svg width="40" height="40" viewBox="0 0 24 24" fill="none" '
                   'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
                   'stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4h-5L8 6H4a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1h-4l-1.5-2Z"></path>'
                   '<circle cx="12" cy="13" r="3.6"></circle></svg>')


def _upload_zone_html(*, notice):
    """The order upload zone as the server paints it, the markup of
    wz-upload.mjs zoneHtml(): the wizard's first step and /upload-order open
    on the zone itself, not on an empty box the module fills later (no-flash,
    2026-11-19). The input carries data-first-paint, so the controller keeps
    it (adoptPaintedInput) when a chooser is already open on it; until the
    module loads, the boot capture (capture_upload) opens it and keeps the
    file. `notice` adds the AI line where the page does not print it itself
    — only where a referral can reach the AI (a key and
    TURNOS_AI_REFERRAL_READING on): with no reader the line would be false.
    The paste keys follow wz-upload.mjs PASTE_KEYS («⌘V» on Apple, else
    «Ctrl+V»), set inline so the line never changes when the module mounts."""
    lang = i18n.active()
    esc = site_base._esc
    if notice:
        from app.ai import ai_health
        notice = ai_health.referral_reading_configured()
    aviso = (f'<p data-ai-notice="order" data-first-paint="1" style="font-size:var(--fs-body);color:var(--text);">'
             f'{esc(i18n.t_or("ai.notice.order", "La inteligencia artificial lee tu orden. La imagen completa se envía al proveedor; el equipo revisa la solicitud.", lang))}</p>'
             if notice else "")
    return f'''{aviso}<div class="wz-uploadzone" id="wz-upzone" role="button" tabindex="0" aria-label="{esc(i18n.t_or("upload.zone.aria", "Subir la orden", lang))}">
      <input id="wz-file" type="file" accept="image/*,.pdf" style="display:none" data-first-paint="1">
      <div class="wz-cam">{_WZ_CAMERA_ICON}</div>
      <div class="wz-up-h wz-up-cta"><span class="wz-up-touch">{esc(i18n.t_or("upload.zone.heading", "Tomá una foto de la orden", lang))}</span><span class="wz-up-desk">{esc(i18n.t_or("upload.zone.heading_file", "Elegí la foto o el PDF de la orden", lang))}</span></div>
      <div class="wz-up-sub">{esc(i18n.t_or("upload.zone.sub", "o elegí un archivo: foto o PDF", lang))}</div>
      <div class="wz-up-paste" data-mac="{esc(i18n.t_or("upload.zone.paste", "También podés pegarla con {keys}", lang, keys="⌘V"))}">{esc(i18n.t_or("upload.zone.paste", "También podés pegarla con {keys}", lang, keys="Ctrl+V"))}</div>
      <script>(function(){{var p=document.currentScript.previousElementSibling;if(/Mac|iP(hone|ad|od)/.test(navigator.platform||""))p.textContent=p.getAttribute("data-mac");}})();</script>
    </div>'''


def _turnos_controller_scripts(controller, *, host_id, capture_upload=False):
    """Fingerprinted native boot for a modules/turnos controller.

    The page owns rejected-import recovery (one retry, then one line with
    «Recargar la página») and optional early paste/click capture. The
    controller never auto-boots; this script imports it and the shared
    upload control by their fingerprinted URLs and calls boot() once, handing
    it the upload module, the retrying importUrl() and loadFailed().

    The pack's phone shape is emitted HERE, not by each calling page: every
    turnos controller transitively imports platform/format.mjs, which throws
    at module load without `window.SANA_COUNTRY_PHONE` (format.mjs:85). Two
    of the three service renderers used to omit it, so format.mjs threw on
    every `/service/<id>` info page in production while the wizard — the one
    page that happened to emit it — worked. Emitting it from the single
    helper that mounts a controller is what makes that class of defect
    unrepeatable; the assignment precedes the import below, which is the
    ordering format.mjs requires.
    """
    controller_url = static_fingerprint.module_url("modules/turnos/" + controller)
    upload_url = static_fingerprint.module_url("modules/turnos/wz-upload.mjs")
    lang = i18n.active()
    cfg = json.dumps({
        "hostId": host_id,
        "url": controller_url,
        "uploadUrl": upload_url,
        **({"logicUrl": static_fingerprint.module_url("modules/turnos/service-logic.mjs")}
           if controller == "service.mjs" else {}),
        "captureUpload": bool(capture_upload),
        # HTML-escaped once here: the boot script writes them as markup.
        "loadError": site_base._esc(i18n.t_or("upload.result.load_failed", "No pudimos cargar esta pantalla.", lang)),
        "reloadLabel": site_base._esc(i18n.t_or("upload.result.reload", "Recargar la página", lang)),
    }, separators=(",", ":")).replace("</", "<\\/")
    # Where no referral reaches the AI (no key, TURNOS_AI_REFERRAL_READING=0)
    # wz-upload.mjs draws no «la inteligencia artificial lee tu orden» line:
    # this marker sits outside the host the controller repaints.
    from app.ai import ai_health
    no_reader = ("" if ai_health.referral_reading_configured()
                 else '<span data-ai-order-reading="off" hidden></span>\n')
    return (
        no_reader
        + "<script>window.SANA_COUNTRY_PHONE=" + format.country_phone_json() + ";</script>\n"
        # The phone field's example is the installation's own, '' for none
        # (usability round 55).
        + "<script>window.SANA_PHONE_HINT=" + site_identity.phone_hint_json() + ";</script>\n"
        + "<script>\n(function () {\n  var cfg = " + cfg + ";"
        + _TURNOS_BOOT_JS
        + "})();\n</script>"
    )


def _week_markup(horario, titulo, anchor=True):
    """Schedule host plus the small, server-localized native-load recovery.

    Week remains the only renderer. If its manifest import is rejected, the
    shell reveals a concise reload path instead of reviving a classic/global
    implementation and silently hiding the schedule.

    `anchor`: the host is the page's `#horarios` target. The service page
    passes False and anchors its whole «Dónde se atiende» card instead, so
    the jump shows the place before its hours (usability round 51, J7).
    """
    lang = i18n.active()
    unavailable = i18n.t_or("date.schedule_unavailable", "No pudimos cargar los horarios.", lang)
    reload_label = i18n.t_or("date.reload", "Reintentar", lang)
    # The schedule as plain text, inside the host week.mjs repaints (its
    # render() replaces innerHTML only when the string parses): a crawler
    # that runs no script — and a visitor whose module never loads — reads
    # «Lunes a viernes de 8 a 13 h» instead of an empty box (SEO audit
    # 2026-10-01, Pinamar item 9). Same <h2 class="sem-t"> week.mjs draws,
    # so the title doesn't jump. Only a string with an hour in it: walk-in
    # prose ("No necesitás turno…") is already printed by the page itself.
    texto = ""
    if re.search(r"\d", str(horario or "")):
        # an hour with no closing time is said as the card says it («Martes,
        # a las 14:00»), never the pack's raw «Martes de 14Hs»
        legible = (site_schedule.week_card_text(horario)
                   or site_schedule._horario_display(horario))
        texto = ((f'<h2 class="sem-t">{site_base._esc(titulo)}</h2>' if titulo else "")
                 + f'<p class="sem-txt">{site_base._esc(legible)}</p>')
    ancla = 'id="horarios" ' if anchor else ""
    return (f'<div {ancla}data-semana data-titulo="{site_base._esc(titulo)}" data-horario="{site_base._esc(horario)}">'
            f'{texto}'
            f'<p data-semana-error hidden role="alert">{site_base._esc(unavailable)} '
            f'<a href="">{site_base._esc(reload_label)}</a></p></div>')


_WEEK_SCRIPT = """<script type="module">
const weekUrl = window.SANA_STATIC && window.SANA_STATIC["platform/week.mjs"];
const showWeekError = () => document.querySelectorAll("[data-semana-error]").forEach((message) => { message.hidden = false; });
if (!weekUrl) showWeekError();
else import(weekUrl).catch(showWeekError);
</script>"""


# Choose by WAIT, not by distance (the product owner, 2026-07-12: "they are all ten
# minutes from one another, so it's better to drive a bit than to wait a
# couple of weeks"). The district's centers are all ~10 min apart, so the
# criterion that serves the patient is WHEN they're seen, not which one is
# closest. The table already sorts by next availability (listing.js sorts by
# the `proximo` column by default) — this line explains WHY that's the order.
# patient-flow-design rule 7: lead with the fastest, without hiding the
# closest (they're all listed, and the Centro column links to each one).
_CHOOSE_BY_WAIT = (
    '<p class="elegir-espera">Los centros están a unos 10 minutos entre sí. '
    'Primero va el que te atiende antes: si podés viajar un poco, '
    'no esperás semanas por el más cercano.</p>'
)


def _example_locality(centro_nombres):
    """Locality present among the page's centers (e.g. 'Ostende')."""
    blob = " ".join(centro_nombres).lower()
    for loc in site_centers._EXAMPLE_LOCALITIES:
        if loc.lower() in blob:
            return loc
    return None


def _example_doctor(medicos):
    """The name of a doctor present on the page, as the row shows it.

    We prefer familiar Argentine last names when available: the example must
    read instantly as a person, not as a medical practice. The whole name, not
    the last name alone: a short last name on its own («Conti») read as a chip
    cut off at the screen's edge (ui review 2026-11-15).
    """
    ms = sorted((m for m in medicos if not m.get("rol") and m.get("nombre")),
                key=lambda m: site_base._norm_name(m["nombre"]))
    if not ms:
        return None

    def last_name_of(m):
        ape = str(m.get("apellido") or "").strip()
        if ape:
            return ape.split()[-1]
        toks = [t for t in str(m["nombre"]).split() if t]
        return toks[-1] if toks else ""

    comunes = ("sanchez", "gonzalez", "rodriguez", "lopez", "perez",
               "martinez", "fernandez", "garcia", "romero", "diaz")
    por_apellido = {site_base._norm_name(last_name_of(m)): m for m in ms}
    m = next((por_apellido[a] for a in comunes if a in por_apellido), ms[0])
    # The whole name as the row shows it, without the title: the search
    # matches a contiguous phrase («Juan Coronel» would not find Juan Carlos
    # Coronel), and any cut («Carlos Coronel», «la Fuente») stops reading as a
    # person. The title is not search text a patient types.
    words = [w for w in format.person_name(m["nombre"]).split()
             if not _EXAMPLE_TITLE.match(w)]
    return " ".join(words) or None


_EXAMPLE_TITLE = re.compile(r"(?i)^(dra?|lic|prof|esp)\.?$")


def _example_service(servicios, titulo=""):
    """A page's distinctive service (e.g. 'Urgencias' from 'Odontología -
    Urgencias'): prefers a name != the cluster's title, most hours first; if
    it carries a suffix after ' - ', uses the suffix (shorter and more
    recognizable)."""
    nombres = list(dict.fromkeys(s["nombre"] for s in servicios if s.get("nombre")))
    if not nombres:
        return None
    tnorm = site_base._norm_name(titulo)
    # Never the page's own title: «Probá: Cardiología» on the cardiology page
    # finds the whole page again (demo review 2026-11-15, P24) — no chip then.
    pool = [n for n in nombres if site_base._norm_name(n) != tnorm]
    if not pool:
        return None
    best = sorted(pool, key=lambda n: (-sum(site_availability._week_hours(s) for s in servicios
                                            if s.get("nombre") == n), len(n)))[0]
    # A short, recognizable chip: the suffix after ' - ' ('Odontología -
    # Urgencias' → 'Urgencias'), or without the generic prefix 'Consultorio
    # [de] ' ('Consultorio de niño enfermo' → 'niño enfermo'). Still valid as
    # a substring.
    if site_base._norm_name(best) == "clinica medica":
        return "Medicina general"
    if " - " in best:
        return best.split(" - ")[-1].strip()
    return re.sub(r"(?i)^consultorio\s+(?:de\s+)?", "", best).strip() or best


def _example_specialty(medicos, excluir=()):
    """Most frequent specialty among the page's doctors (for /doctors, as a
    third example of the 'service' type)."""
    ex = {site_base._norm_name(e) for e in excluir}
    conteo = {}
    for m in medicos:
        e = m.get("especialidad")
        if not e or m.get("rol") or site_base._norm_name(e) in ex:
            continue
        conteo[e] = conteo.get(e, 0) + 1
    return max(conteo, key=conteo.get) if conteo else None


def _example_dedup(*vals):
    """Non-empty, non-repeated examples (by normalized name), in order."""
    out, seen = [], set()
    for v in vals:
        if v and site_base._norm_name(v) not in seen:
            seen.add(site_base._norm_name(v))
            out.append(v)
    return out


@site_catalog.notices_once
def _services_enriched():
    """Services + 'proximo' cell (for the home page's search: same first
    fact as the tables) + 'horas' (popularity signal, see _week_hours)
    + 'nombre_corto' when the service is a group's sub-type: the search rows
    name it as its center lists it («Salud de la mujer», not «Medicina
    general - Salud de la mujer»; usability study 2026-11-26, round 2).
    Only when the full name repeats the group: a row has no group heading, so
    «Urgencias odontológicas» stays whole rather than a bare «Urgencias».
    And only under general practice: there the sub-type names the care by
    itself; under a specialty it is a part of it, and a bare «Pre y
    postoperatorio» lost «Ginecología» (usability round 21, J8)."""
    out = []
    services = site_catalog._services()
    cortos = format.service_short_names(services)
    groups = _pack_groups()
    names = site_catalog.pack_language_names()
    for s in services:
        s2 = dict(s)
        s2["pista"] = _service_hint(s, names)
        s2["proximo"] = site_availability._service_next(s)
        s2["horas"] = site_availability._week_hours(s)
        if _short_in_search(s, cortos.get(s.get("id")), groups):
            s2["nombre_corto"] = cortos.get(s.get("id"))
        out.append(s2)
    return out


_GENERAL_PRACTICE = ("medicina general", "clinica medica")


def _short_in_search(s, corto, groups=None):
    """Whether a home search row names this service by its sub-type alone.
    «Under general practice» is asked of the PACK-LANGUAGE group (`groups`:
    {service id: group}, handed in by a caller building many rows): the
    row's own arrives translated («General medicine» is no stem)."""
    grupo = format._fold(s.get("grupo"))
    canon = (groups if groups is not None else _pack_groups()).get(s.get("id")) or s.get("grupo")
    return bool(corto and corto != s.get("nombre") and grupo and grupo in format._fold(s.get("nombre"))
                and site_base._norm_name(canon) in _GENERAL_PRACTICE)


def _pack_groups():
    """{service id: its PACK-LANGUAGE group}."""
    return {r.get("id"): r.get("grupo") for r in site_catalog.canonical_rows("servicios")}


@site_catalog.notices_once
def _doctors_enriched():
    """Doctor rows ready for listing.js (proximo/nombre/href/especialidad/
    centro/avatar) — consumed by the home page's doctor search."""
    canon = canonical_doctors()
    return [_doctor_listing_row(m, canon=canon)
            for m in sorted(site_catalog._hospital_professionals(), key=lambda m: m["nombre"])]


_SAME_CARE_SHARE = 0.5  # share of the service's own palabras the other one must hold
_SAME_CARE_MIN_WORDS = 4  # fewer words say too little to call two services the same


def _same_care_sooner(s, limit=3):
    """Other services that do what this slotless one does AND have a real
    turno, soonest first (usability round 21, J3: the Pap page named no other
    door): the same name at another center, or at least half of this
    service's own search words (Ginecología → Salud de la mujer); among turnos
    at the same time the one in this service's own center leads. Walk-in
    and slotless ones never come (the first time is the point); one whose
    age range shuts out this service's patients neither. Each item is
    ``{"nombre", "centro", "when", "href"}``, ``href`` the wizard with the
    time already chosen."""
    if not isinstance(s, dict):
        return []
    mine = {str(p).strip().lower() for p in (s.get("palabras") or []) if str(p).strip()}
    nombre = site_base._norm_name(s.get("nombre"))
    edad = s.get("edad") or {}
    lo, hi = edad.get("min"), edad.get("max")
    from app.patient_web import catalog
    try:
        zoo = catalog.animal_center_slugs()
    except Exception:  # noqa: BLE001 — no catalog of centers: nothing to tell apart
        zoo = set()
    cands = []
    for o in site_catalog._services():
        if o is s or o.get("id") == s.get("id") or not site_availability._offers_appointments(o):
            continue
        # a person's care and an animal's never stand in for each other
        if (o.get("centro") in zoo) != (s.get("centro") in zoo):
            continue
        oe = o.get("edad") or {}
        if (hi is not None and oe.get("min") is not None and oe["min"] > hi) or (
                lo is not None and oe.get("max") is not None and oe["max"] < lo):
            continue
        same = nombre and site_base._norm_name(o.get("nombre")) == nombre
        if not same:
            if len(mine) < _SAME_CARE_MIN_WORDS:
                continue
            theirs = {str(p).strip().lower() for p in (o.get("palabras") or [])}
            if len(mine & theirs) / len(mine) < _SAME_CARE_SHARE:
                continue
        cands.append(o)
    found = []
    for o in cands:
        px = site_availability._service_next(o)
        if px.get("kind") != "turno" or not px.get("dia"):
            continue
        found.append((f'{px["dia"]}T{px.get("hora") or ""}', o, px))
    # soonest first; at the same time, the one in this service's own center
    # leads (round 27, J8: another town was offered for an hour its own
    # center also had), then the catalog's order
    propio = s.get("centro")
    found.sort(key=lambda t: (t[0], not (propio and t[1].get("centro") == propio)))
    by_slug = site_centers._centers_by_slug()
    out = []
    for _slot, o, px in found:
        if len(out) >= limit:
            break
        # the listing's own link to that time: one rule for what is bookable
        href = _slot_fields(o, px).get("slot_href")
        if not href:
            continue
        centro = (by_slug.get(o.get("centro")) or {}).get("name") or ""
        out.append({
            "nombre": o.get("nombre") or "",
            "centro": centro,
            "when": site_schedule._short_date_in_phrase(px.get("dia"), px.get("hora")) or px.get("v") or "",
            "href": href,
        })
    return out
