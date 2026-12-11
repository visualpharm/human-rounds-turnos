"""patient_web/site_page_doctors.py — The doctor pages of the public site.

The cluster page, the doctors list and the page of one doctor.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import urllib.parse

from app.patient_web import doctor_photos
from app.core import i18n
from app.patient_web import seo
from app.core import site_identity
from app.core import static_fingerprint
from app.core import theme

from app.patient_web import site_availability
from app.patient_web import site_doctor_schedule
from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_doctors
from app.patient_web import site_listing
from app.patient_web import site_page_centers
from app.patient_web import site_preparation
from app.patient_web import site_shell
from app.patient_web import site_studies


@site_catalog.notices_once
def _center_rows_from_doctors(svs, doc_rows, doc_servicios):
    """The «where to be seen» rows of a specialty page, read from the same
    doctors the table below lists (demo review 2026-11-15, P2/P3: a CAPS row
    offered a cardiology turno where no cardiologist below works, and the
    hospital row said «Sin orden — 26 de noviembre» over cardiologists seen
    on the 19th, two of them «Con orden»).

    A bookable service row keeps only when a listed doctor books into it; its
    first turno, booking link and «orden» are those doctors' (the soonest
    one's turno; «orden» only when they all agree, else the cell stays
    empty). A walk-in row stays as it is — nobody books it. With no doctor
    listed at all the rows are the services' own, as before."""
    rows = []
    for s in svs:
        row = site_listing._service_center_row(s)
        if not doc_rows or s.get("modo") in site_catalog._NO_APPOINTMENT_MODES:
            rows.append(row)
            continue
        suyos = [r for r, sv in zip(doc_rows, doc_servicios) if (sv or {}).get("id") == s.get("id")]
        if not suyos:
            continue
        primero = site_listing._soonest_first(suyos)[0]
        row["proximo"] = primero["proximo"]
        for k in ("slot_href", "info_href", "turno_href"):
            row.pop(k, None)
            if primero.get(k):
                row[k] = primero[k]
        row.setdefault("info_href", f'/service/{s["id"]}')
        ordenes = {r.get("orden") for r in suyos}
        row["orden"] = ordenes.pop() if len(ordenes) == 1 else None
        rows.append(row)
    return rows


def _clave(texto):
    return " ".join(str(texto or "").split()).casefold()


def _catalogs(svs):
    # the untranslated catalog by id (keys) and the visible one (titles)
    return ({s.get("id"): s for s in site_catalog._services(localize=False)},
            {s.get("id"): s for s in svs})


def _same_thing(svs):
    """The key of «the same thing in another place» for a row: its group and
    sub-heading, read like `_service_groups` does; a row whose service can't
    be named is only itself — by its link, never its name (two services
    nobody can name are not one)."""
    canon, vis = _catalogs(svs)

    def key(row):
        sid = (row.get("href") or "").rsplit("/", 1)[-1]
        c = canon.get(sid) or vis.get(sid) or {}
        clave = _clave(c.get("grupo") or c.get("nombre"))
        return (clave, _clave(c.get("variante"))) if clave else ("", row.get("href") or id(row))
    return key


def _service_groups(svs, rows):
    """The «where to be seen» rows of a specialty page cut into groups (the
    product owner, 2026-11-19: «Medicina general» once, its centers under
    it, then the next popular specialty the same way).

    A service's group is its pack field `grupo`, else its own name; `variante`
    puts it under a sub-heading inside the group. Both are read from the
    untranslated catalog (a key never depends on the visitor's language) and
    shown translated. A group needs two rows. Returns ([(title, rows)],
    other_rows), groups by size then by their soonest time; a page whose
    rows all fall in one group has no groups (it stays one table)."""
    canon, vis = _catalogs(svs)
    grupos, otras = {}, []
    for row in rows:
        sid = (row.get("href") or "").rsplit("/", 1)[-1]
        c, s = canon.get(sid) or vis.get(sid) or {}, vis.get(sid) or {}
        clave = _clave(c.get("grupo") or c.get("nombre"))
        if not clave:
            # a row whose service can't be named never makes an untitled section
            otras.append(row)
            continue
        g = grupos.setdefault(clave, {"titulo": s.get("grupo") or s.get("nombre") or "", "subs": {}})
        sub = g["subs"].setdefault(_clave(c.get("variante")), {"titulo": s.get("variante") or "", "rows": []})
        sub["rows"].append(row)

    def pronto(rs):
        # the same key as _soonest_first
        return min(str((r.get("proximo") or {}).get("sort") or "9") for r in rs)

    def soonest(rs):
        # a section keeps this order: the center the page was opened from
        # first (`lead`, round 6 #39), then soonest first
        rs = site_listing._soonest_first(rs)
        return [r for r in rs if r.get("lead")] + [r for r in rs if not r.get("lead")]

    secciones = []
    for g in grupos.values():
        subs = [(k, sub["titulo"], soonest(sub["rows"])) for k, sub in g["subs"].items()]
        if sum(len(rs) for _, _, rs in subs) < 2:
            otras.extend(r for _, _, rs in subs for r in rs)
            continue
        # the group's own rows first, then its sub-headings by size and time
        subs.sort(key=lambda x: (x[0] != "", -len(x[2]), pronto(x[2])))
        filas = []
        for k, titulo, rs in subs:
            for r in rs:
                filas.append(dict(r, grupo={"id": k, "primary": titulo}) if k else r)
        secciones.append((g["titulo"], filas))
    if len(secciones) == 1 and not otras:
        return [], rows
    secciones.sort(key=lambda x: (-len(x[1]), pronto(x[1])))
    return secciones, soonest(otras)


def _order_note_said(rows):
    """The order note a list above already says for all of `rows` («No hace
    falta orden médica.» when no row needs one, «Hace falta orden médica.»
    when every one of several does): a later list of the same page whose
    rows collapse into the same note leaves it out (`notesSaid`), so the page
    says it once (usability round 12, /d/cardiologia said it twice)."""
    vals = [r.get("orden") for r in rows]
    if vals and all(v is False for v in vals):
        return ["sin_orden"]
    if len(vals) > 1 and all(v is True for v in vals):
        return ["con_orden"]
    return []


def _cluster_service_blocks(titulo_pagina, svs, rows, search_opts):
    """The services of a specialty page: one table as before, or — when its
    services make groups — one section per group plus «Otros servicios»,
    every one filtered by the page's single search box (the first holds it)."""
    # A page whose every service is of a center that sees animals never names the medical order.
    orden = () if svs and all(site_centers.sees_animals(s.get("centro")) for s in svs) else ("orden",)

    def cols_for(rs):
        # Two names in one table: the service's name is the link, or two rows
        # of one center look the same and the click is a lottery.
        if len({r["nombre"] for r in rs}) > 1:
            return site_listing._cols("servicio", "centro", "proximo", *orden)
        return site_listing._place_cols("proximo", *orden)

    # A row without a turno points to another place of the same thing only
    # (`_same_thing`): a sub-heading's rows to each other («Medicina general»
    # never sends to «Anticoncepción»), a row of «Otros servicios» to its own
    # service — on a page of one table too.
    misma = _same_thing(svs)

    def remedies(rs):
        tramos = {}
        for r in rs:
            tramos.setdefault(misma(r), []).append(r)
        for t in tramos.values():
            site_availability._with_remedies(t, by="centro")
        return rs

    base = {"rowHref": "href", "searchGroup": "cluster"}
    secciones, otras = _service_groups(svs, rows)
    if not secciones:
        rows = remedies(rows)
        return site_listing._listing_block("cluster-centros", cols_for(rows), rows,
                                           dict(base, search=True, **search_opts))
    secciones = [(t, remedies(rs)) for t, rs in secciones]
    otras = remedies(otras)
    # A group is one thing in several places (the pack says so, or the name
    # is the same): its rows name only the center, its sub-headings the
    # variant — unless one center shows twice under one heading, then the
    # service's name tells the two apart. «Otros servicios» mixes services.
    def cols_grupo(rs):
        lugares = [((r.get("grupo") or {}).get("id"), r.get("centro_href") or r.get("centro"),
                    r.get("centro_sub") or "") for r in rs]
        return cols_for(rs) if len(set(lugares)) < len(lugares) else site_listing._place_cols("proximo", *orden)

    bloques = [(t, cols_grupo(rs), rs) for t, rs in secciones]
    if otras:
        # no heading names them: a lone row still needs its service's name
        bloques.append((i18n.t_or("page.cluster.other_services", "Otros servicios", i18n.active()),
                        site_listing._cols("servicio", "centro", "proximo", *orden), otras))
    html = []
    for n, (titulo, cols, rs) in enumerate(bloques):
        opts = dict(base, section=True)
        # the page's h1 already says it
        if _clave(titulo) != _clave(titulo_pagina):
            opts["title"] = titulo
        # one search box per page: a long later section only listens to it
        opts.update(dict(search=True, **search_opts) if n == 0 else {"search": False})
        mount = "cluster-centros" if n == 0 else f"cluster-servicios-{n}"
        html.append(site_listing._listing_block(mount, cols, rs, opts))
    return "\n".join(html)


def _lead_center(rows, center):
    """Marks `lead` the rows of `center` (a slug): a specialty opened from that
    center's page lists its offers first (usability round 6, #39; the link is
    `site_catalog._cluster_href(cid, center)`). Nothing is marked — and the page
    stays the plain one — for no center, an unknown one, or one with no row here."""
    if not center or center not in site_centers._centers_by_slug():
        return rows
    # The center's one address (an informational page may own it), and a unit
    # hosted by the main center too: `center_cell` writes the HOST into
    # `centro_href` and the unit's own page into `centro_sub_href`.
    href = site_centers.center_href(center)

    def mine(r):
        return href in (r.get("centro_href"), r.get("centro_sub_href"))

    if not any(mine(r) for r in rows):
        return rows
    return [dict(r, lead=True) if mine(r) else r for r in rows]


@site_catalog.notices_once
def _page_cluster(cid, center=None):
    """Specialty/cluster page: the patient CHOOSES THE PROVIDER here — the
    same specialty across different centers (with its schedule on the left)
    or a doctor of that specialty. The referral, if needed, gets uploaded on
    the next step (the service's page). `center` (`?center=<slug>`, from a
    center's page) puts that center's rows first in every table."""
    cl = site_catalog._cluster_by_id(cid)
    if not cl:
        return None
    if cid == "grupos":
        return site_page_centers._page_workshops(cl, center=center)
    if cl.get("kind") == site_catalog._WALKIN_KIND:
        return site_page_centers._page_walkin(cl)
    svs = sorted((s for s in site_catalog._services() if s.get("cluster") == cid),
                 key=lambda s: (s.get("modo") != "walkin", s["nombre"].lower()))
    # Doctors of another specialty whose schedule names a service of this
    # one (a cardiologist who also does Cirugía) are listed here too, with
    # that service's next time and booking link.
    meds, extra = site_doctors._cluster_doctors(cid)
    if not svs and not meds:
        return None
    # each doctor's row once: the doctors' table below and the per-center
    # summary above read the same rows
    canon = site_listing.canonical_doctors()
    doc_rows = [site_listing._doctor_listing_row(m, extra.get(id(m)), canon=canon) for m in meds]
    doc_servicios = [extra.get(id(m)) or site_doctors._doctor_service(m) for m in meds]

    # In "Estudios" (diagnostics/imaging) the catalog is studies, not
    # providers: they're grouped by name (one study = one row) and choosing
    # it shows where and when. In specialty clusters the row is still by
    # center/provider.
    es_estudios = cid == "diagnostico"

    # This cluster's own search examples (locality · the name of a
    # doctor on the page · a distinctive service). There's ONE search box
    # and it filters BOTH tables (searchGroup): so the doctor example
    # falls on the doctors table and the service example on the one above —
    # see listing.js.
    _centro_nombres = [(site_centers._centers_by_slug().get(s.get("centro")) or {}).get("name") or ""
                       for s in svs]
    _ejemplos = site_listing._example_dedup(site_listing._example_locality(_centro_nombres), site_listing._example_doctor(meds),
                          site_listing._example_service(svs, cl["nombre"]))

    opciones = ""
    if svs and es_estudios:
        # no match in this area: the whole site and the area unfiltered
        # (usability round 14, J3)
        opciones = site_studies._studies_listing(cid, {"searchGroup": "cluster", "searchExamples": _ejemplos,
                                                      "searchAllHref": "/", "scopeName": cl["nombre"]})
    elif svs:
        # "Where to be seen": same specialty across different centers — the
        # center IS a column (you choose where to go; wait + travel
        # together). Sorted by appointment. If the cluster's services have
        # different names (e.g. three variants in Ostende), the service's
        # name is the link — otherwise two rows of the same center look
        # indistinguishable and the click is a lottery.
        rows = _lead_center(_center_rows_from_doctors(svs, doc_rows, doc_servicios), center)
        # The center opens the row's service at that center when it is the
        # row's only name, else its own page (round 40, J6) — never straight
        # to booking; the action is the Next-availability pill-button + the whole row.
        opciones = "" if not rows else _cluster_service_blocks(
            cl["nombre"], svs, rows,
            {"searchPlaceholder": i18n.t_or("page.cluster.search_placeholder", "Médico, servicio o centro", i18n.active()),
             "searchLabel": i18n.t_or("page.cluster.search_label", "Buscar servicio, centro, médico o localidad", i18n.active()),
             "searchExamples": _ejemplos,
             "searchAllHref": "/", "scopeName": cl["nombre"]})

    # the order note the services' list above says for the whole page; a
    # page of sections says none (a section folds no column), so the
    # professionals' list keeps its own
    nota_dicha = (_order_note_said(rows) if (svs and not es_estudios and opciones
                                              and not _service_groups(svs, rows)[0]) else [])
    meds_html = ""
    if meds:
        rows = _lead_center(site_availability._with_remedies(site_listing._soonest_first(doc_rows)), center)
        # Although the cluster shares a general area, each professional can
        # have a different specialty. Match /doctors; at narrow widths,
        # listing.js moves this same cell below the name.
        # "orden" here too (the product owner, 2026-07-12: missing on EVERY doctors
        # table, no exception) — a separate call site, not _DOCTORS_COLS.
        # Centro and Orden stay on a phone too, as one compact line under the
        # name (review 2026-11-15, P6/D17); listing.js collapses a center or
        # specialty shared by every row.
        # A cluster whose every service is of a center that sees animals (Zoonosis) lists
        # veterinarians, and has no «Orden» column: no order exists there.
        animals = bool(svs) and all(site_centers.sees_animals(s.get("centro")) for s in svs)
        meds_title, wording = site_centers.professionals_wording(animals)
        cols = (site_listing._cols("medico", "especialidad", "centro", "proximo", **wording) if animals
                else site_listing._cols("medico", "especialidad", "centro", "orden", "proximo"))
        # Listener of the same group: the search box above also filters it;
        # if the query matches no doctor, this whole section hides.
        meds_html = site_listing._listing_block("cluster-medicos", cols, rows,
                                   {"title": meds_title,
                                    "rowHref": "href",
                                    **({"notesSaid": nota_dicha} if nota_dicha else {}),
                                    # soonest first, then name — no popularity
                                    # rank (demo review 2026-11-15, P20)
                                    "searchGroup": "cluster" if svs else None})

    # R4: general entry point to "Cómo prepararte" from the studies cluster —
    # here the patient is still choosing the study, so no ?servicio.
    prep_line = site_preparation._prep_teaser_html() if es_estudios else ""

    body = f"""
  <h1 class="h1">{site_base._esc(cl["nombre"])}</h1>
  {prep_line}
{opciones}
{meds_html}
{site_listing._LISTING_SCRIPT}
"""
    # the nav flags its item: /d/diagnostico is "Estudios" (Talleres is no
    # longer a menu item — it lives as a card in the home page's "Más buscadas")
    section = "estudios" if es_estudios else ""
    return site_shell._shell(f'{cl["nombre"]} | {theme.brand_name()}', section, body,
                  f'{cl["nombre"]} en el {site_identity.get("network")}: dónde atenderte, con quién y cómo sacar turno.',
                  canonical=f"/d/{cid}")


@site_catalog.notices_once
def _page_doctors():
    # ONE single table of every professional (table-design skill: >15 rows →
    # sort + search + profiled filter). Médico (with avatar) | Especialidad |
    # Centro | Turno | Próxima disponibilidad; the row goes to the doctor's page.
    # Without the animal centers' own people: the veterinarian is listed on the
    # Zoonosis pages, never among the hospital's doctors (2026-11-27).
    meds = sorted(site_catalog._hospital_professionals(), key=lambda m: m["nombre"])
    # Visible order: soonest availability first, then name (demo review
    # 2026-11-15, P20: the hours-per-week popularity rank read as no order at
    # all). The client keeps it: with no `rank` it sorts by the Próximo
    # column, stable over this name order.
    canon = site_listing.canonical_doctors()
    rows = site_availability._with_remedies(
        site_listing._soonest_first([site_listing._doctor_listing_row(m, canon=canon) for m in meds]))
    # Centro column (the product owner, 2026-07-23): on /doctors the center is NOT
    # redundant (unlike a center's own page) — it says where each one sees
    # patients and enables searching by locality. On a phone it stays, with
    # Orden, as one compact line under the name (review 2026-11-15, P6/D17).
    cols = site_listing._cols("medico", "especialidad", "centro", "orden", "proximo")
    # 13 specialties → a <select> (more than 6 groups, skill).
    # Same filters as Estudios (the product owner, 2026-07-18: "unify filters between
    # Médicos y Estudios"): Especialidad is Médicos' own facet (this
    # table's "área"), + audience/sex derived from the specialty
    # (_doctor_audience_sex) so we don't show gynecology to a man nor hide
    # pediatrics from someone searching for a child.
    # Examples: locality (the Centro column makes it valid) · a doctor's
    # name · a frequent specialty (the third, "service"-type example).
    ejemplos = site_listing._example_dedup(
        site_listing._example_locality([r.get("centro") or "" for r in rows]),
        site_listing._example_doctor(meds),
        site_listing._example_specialty(meds))
    # "rowHref" es el NOMBRE de la clave de cada fila que lleva el link, no
    # texto de interfaz: quedó envuelto en i18n.t_or por error (la clave
    # "page.center.search_doctor" en inglés vale "Search doctor or
    # specialty") y en el sitio en inglés el click en la fila se rompía
    # entero. Un literal fijo, nunca traducido.
    opts = {"searchPlaceholder": i18n.t_or("doctor.search_placeholder", "Buscar médico o especialidad", i18n.active()),
            "rowHref": "href",
            # No silent preload of «Adultos» / «Para mujeres» from the account
            # (demo review 15.11): it hid every pediatrician, so «Pediatra» in
            # the specialty list and the «Sánchez» example both came up empty.
            # The visitor sets the audience filters here; every row shows.
            "profile": False,
            "urlState": True, "searchExamples": ejemplos,
            "filters": [
                {"t": "facet", "key": "especialidad",
                 "label": i18n.t_or("listing.col.especialidad", "Especialidad", i18n.active()),
                 "widget": "select"},
                {"t": "publico"},
                {"t": "sexo"},
            ]}
    listado = site_listing._listing_block("medicos-tabla", cols, rows, opts)
    body = f"""
  <h1 class="h1">{site_base._esc(i18n.t_or("page.doctors.title", "Médicos y profesionales", i18n.active()))}</h1>
{listado}
{site_listing._LISTING_SCRIPT}
"""
    return site_shell._shell(f'{i18n.t_or("page.doctors.tab", "Médicos del {network}", i18n.active(), network=site_identity.get("network"))} | {theme.brand_name()}', "medicos", body,
                  i18n.t_or("doctor.doctors_meta_desc",
                            "Médicos y profesionales del sistema público de salud de {city}, por especialidad, centro y próxima disponibilidad.",
                            i18n.active(), city=site_identity.get("city")),
                  canonical="/doctors")

# Updates the walk-in band with its live status (hours.mjs:frase): "Atiende
# ahora hasta las 12:00" (green), "Atiende el jueves, 08:00" or — monthly
# recurrences — "Lunes 3 de agosto"; the sign's full schedule drops to a
# sub-line. If the schedule can't be parsed, the band keeps the sign's text
# as-is (never guesses).
# NOTE: the JS block below is embedded product output served byte-for-byte
# to the browser — its internal Spanish comments are page content, not
# module documentation, and are intentionally left as-is.
_BAND_SCHEDULE_JS = """
document.addEventListener("DOMContentLoaded",function(){
  var band=document.querySelector(".mp-band[data-horario]");
  var hoursUrl=window.SANA_STATIC&&window.SANA_STATIC["platform/hours.mjs"];
  if(!band||!hoursUrl)return;
  import(hoursUrl).then(function(H){
  var raw=band.getAttribute("data-horario");
  var off=(band.getAttribute("data-cerrado")||"").split(" ").filter(Boolean);
  var e=H.estado(raw,undefined,undefined,off);
  var txt=H.frase(e);
  if(!txt)return;
  if(e.abierto)band.classList.add("mp-band--open");
  var v=band.querySelector(".mp-band-v");
  v.textContent=txt;
  // el horario crudo baja a una sub-línea SOLO si la grilla semanal no puede
  // dibujarlo (p.ej. recurrencia mensual: parse() null pero frase() sí).
  if(!H.parse(raw)){
    var sub=document.createElement("div");
    sub.className="mp-band-sub";
    sub.textContent=raw;
    v.parentNode.appendChild(sub);
  }
  });
});
"""

def _doctor_avatar_html(m, nombre):
    """The doctor's portrait on the page, and the portrait's inline style ('' without a photo)."""
    # Portrait: the admin's upload, otherwise the sprite (positioned in %,
    # works at any size), otherwise initials in a circle. With a photo it's
    # clickable → enlarges the photo in HIGH resolution (photo-zoom.mjs) —
    # the admin's upload IS ALREADY that high resolution (foto_full = the
    # same URL); the sprite instead is a 128px tile, looks pixelated
    # enlarged, so its high resolution lives separately in
    # webdata/medico-photos/. A doctor has a single photo: the viewer opens
    # with NO navigation arrows (no data-photozoom-group).
    mid_ = m.get("id") or ""
    ph = site_doctors._photo_style(mid_)
    if ph:
        # The hero paints its own 224 px thumbnail (avatar_thumb.py), not a
        # crop of the whole-roster sprite: that sprite was 525 KB on every
        # doctor page and put mobile LCP at 4.1-4.3 s (2026-09-17). Without a
        # thumbnail the old background style stays as the fallback.
        from app.patient_web import avatar_thumb
        thumb = avatar_thumb.url(mid_)
        img_attr = (f'><img class="mp-av-img" src="{site_base._esc(thumb)}" alt="" width="112" height="112" decoding="async"'
                    if thumb else f' style="{ph}"')
        foto_full = doctor_photos.photo_url(mid_) or f'/webdata/medico-photos/{urllib.parse.quote(mid_)}.webp'
        avatar = (f'<a href="{site_base._esc(foto_full)}" target="_blank" rel="noopener" class="mp-av mp-av--ph" aria-label="Ampliar foto de {site_base._esc(nombre)}" '
                  f'data-photozoom data-photozoom-src="{site_base._esc(foto_full)}" data-photozoom-alt="{site_base._esc(nombre)}" '
                  f'{img_attr}></a>')
    else:
        ini = site_doctors._avatar(nombre)[0]
        avatar = (f'<div class="mp-av" role="img" aria-label="{site_base._esc(nombre)}">'
                  f'{site_base._esc(ini)}</div>')
    return avatar, ph


def _doctor_walkin_band(px, agenda_html):
    """The band of a doctor who sees patients walk-in, and the script that keeps its opening live."""
    # Walk-in: there's no appointment to book — no button (the product owner,
    # 2026-07-10: "there should not be a button to get a turno if you
    # don't need it"). The band states the opening: hours.mjs turns it
    # into "Atiende ahora hasta las 12:00" or "Atiende el jueves, 08:00"
    # live; with no JS the sign's schedule stays.
    horario = px.get("horario") or ""
    if px.get("admision"):
        # the appointment is handed out at an admission desk: the band says
        # where, with no live «Atiende ahora»; the week below is when the
        # doctor then sees people
        semana = px.get("horario_ref") or ""
        # the desk's center is a link to its page (the address), 2026-11-16
        v_html = site_catalog.admission_link(px.get("v"), px.get("admision_centro") or "", px.get("admision_href") or "")
        band = (
            f'<div class="mp-band mp-band--off">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CLOCK_ICON_LG}</span>'
            f'<div class="mp-band-txt"><div class="mp-band-v">{v_html}</div></div>'
            f'</div>'
            + ('' if agenda_html or not semana else
               site_listing._week_markup(semana, i18n.t_or("doctor.agenda_heading", "Cuándo atiende", i18n.active())))
        )
        return band, (site_listing._WEEK_SCRIPT if semana and not agenda_html else "")
    band = (
        f'<div class="mp-band mp-band--off mp-band--horario" data-horario="{site_base._esc(horario)}"'
        # the days the doctor is on leave: the live line skips them like the listings
        + (f' data-cerrado="{" ".join(px["cerrado"])}"' if px.get("cerrado") else '') + '>'
        f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CLOCK_ICON_LG}</span>'
        f'<div class="mp-band-txt"><div class="mp-band-k">{site_base._esc(px.get("nota") or i18n.t_or("doctor.no_appointment_fallback", "Sin turno", i18n.active()))}</div>'
        f'<div class="mp-band-v">{site_base._esc(horario or px.get("v") or "")}</div></div>'
        f'</div>'
        # weekly grid (platform/week.mjs, "store hours" style): the whole week in
        # blocks with matching days merged — replaces the gray sub-line
        # of a raw schedule (the product owner, 2026-07-10: "avoid such low contrast text").
        + ('' if agenda_html else
           site_listing._week_markup(horario, i18n.t_or("doctor.agenda_heading", "Cuándo atiende", i18n.active())))
    )
    horario_script = site_listing._WEEK_SCRIPT + f'<script>{_BAND_SCHEDULE_JS}</script>'
    return band, horario_script


def _doctor_next_heading(m, s):
    """The band's label. A doctor who books into several services names the
    one the button books (hr-patient review #4b, 15.11: «Sacar mañana…» did
    not say for which of four services)."""
    propios = [t for t in site_doctors._doctor_tagged_services(m) if t.get("id")]
    if len(propios) > 1 and s and s.get("nombre"):
        return site_base._esc(i18n.t_or("doctor.next_slot_heading_service", "Primer turno libre en {service}",
                                         i18n.active(), service=s["nombre"]))
    return i18n.t_or("doctor.next_slot_heading", "Primer turno libre", i18n.active())


def _doctor_centers(m):
    """The distinct centers a professional sees patients at, main one first."""
    out = []
    for slug in [m.get("centro")] + [x.get("centro") for x in (m.get("centros") or []) if isinstance(x, dict)]:
        if slug and slug not in out:
            out.append(slug)
    return out


def _doctor_band_center_html(m, s):
    """Under «Primer turno libre», the center the time is at, only for a
    professional who works at more than one: One doctor attends three CAPS and
    the band offered a bare date (usability round 13, J4)."""
    slug = (s or {}).get("centro")
    if not slug or len(_doctor_centers(m)) < 2:
        return ""
    nombre = (site_centers._centers_by_slug().get(slug) or {}).get("name") or ""
    return f'<div class="mp-band-v">{site_base._esc(nombre)}</div>' if nombre else ""


def _doctor_booking_band(m, s, px, c, centro_slug):
    """The band of a doctor who sees patients by turno: ONE primary action, to book where they see patients."""
    band_off = "" if px.get("kind") == "turno" else " mp-band--off"
    band_k = (i18n.t_or("page.band.next_slot", "Próximo turno disponible", i18n.active())
              if px.get("kind") == "turno"
              else i18n.t_or("page.band.appointments", "Turnos", i18n.active()))
    # ONE primary action: book where they see patients. The band speaks
    # the SAME language as the service's and the listing cell's (the product owner,
    # 2026-07-14, "make the interface consistent in general"): with a
    # concrete appointment → green verb button ("Sacar el viernes 17 de
    # julio, 13:00", ?slot= skips the grid; an invalid slot degrades to
    # the grid) + "Más horarios"; bookable with no date → ink-colored
    # "Sacar turno" button + note "La fecha la confirma el centro". With
    # no bookable service, the destination is the center's page (worded accordingly).
    con_orden_m = bool(s and s.get("modo") == "solicitud_con_orden")
    # misma clave que la columna "Orden" de las tablas (listing.js) —
    # una sola traducción para la misma palabra en todo el sitio.
    orden_badge = (f'<span class="mp-band-badge">{i18n.t_or("listing.order.with", "Con orden", i18n.active())}</span>'
                   if con_orden_m else "")
    doctor_q = urllib.parse.quote(str(m.get("id") or ""))
    if (s and px.get("kind") == "turno" and px.get("dia") and px.get("hora")
            and s.get("modo") in ("solicitud_con_orden", "solicitud")):
        cta_href = site_listing._appointment_href(s)
        return (
            f'<div class="mp-band mp-band--turno">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
            f'<div class="mp-band-txt">'
            f'<div class="mp-band-k">{_doctor_next_heading(m, s)}{orden_badge}</div>'
            f'{_doctor_band_center_html(m, s)}'
            f'</div>'
            f'<div class="mp-band-actions">'
            f'<a class="mp-cta mp-cta--{site_studies._cta_bucket(px.get("dia"))}" '
            f'href="{site_base._esc(cta_href)}?slot={site_base._esc(px["dia"])}T{site_base._esc(px["hora"])}'
            f'&amp;medico={doctor_q}">'
            f'{site_studies._book_label_html(px)}</a>'
            f'<a class="mp-more mp-more--btn" href="{site_base._esc(cta_href)}?slots=1'
            f'&amp;medico={doctor_q}">{i18n.t_or("listing.more_times", "Más horarios", i18n.active())}</a>'
            f'</div></div>')
    elif s and site_availability._offers_appointments(s) and site_availability._habilita(s, str(m.get("id") or "")):
        return site_studies._habilita_band(
            site_availability._habilita(s, str(m.get("id") or "")),
            # ?slots=1: the case first, the referral optional after it (round 14, J5)
            f'{site_base._esc(site_listing._appointment_href(s))}?slots=1&amp;medico={doctor_q}', orden_badge)
    elif s:
        return (
            f'<div class="mp-band mp-band--off">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
            f'<div class="mp-band-txt">'
            f'<div class="mp-band-note">{i18n.t_or("listing.date_confirmed", "La fecha la confirma el centro", i18n.active())}{orden_badge}</div></div>'
            f'<div class="mp-band-actions">'
            f'<a class="mp-cta mp-cta--ink" href="{site_base._esc(site_listing._appointment_href(s))}'
            f'?medico={doctor_q}">'
            f'{i18n.t_or("listing.book", "Sacar turno", i18n.active())}</a></div>'
            f'</div>')
    else:
        cta_href, cta_label = ((f'/center/{centro_slug}',
                        i18n.t_or("page.cta.how_to_be_seen", "Ver cómo atenderte", i18n.active()))
                               if centro_slug else
                               ("/centers", i18n.t_or("doctor.cta_see_centers", "Ver los centros", i18n.active())))
        return (
            f'<div class="mp-band{band_off}">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
            f'<div class="mp-band-txt"><div class="mp-band-k">{band_k}</div>'
            f'<div class="mp-band-v">{site_base._esc(px.get("v") or "")}</div></div>'
            f'<div class="mp-band-actions">'
            f'<a class="mp-cta" href="{site_base._esc(cta_href)}">{cta_label} {site_shell._ARROW_ICON}</a></div>'
            f'</div>'
        )


def _doctor_place_html(m, c, centro_nombre):
    """Where they see patients: the center with its address, phone and schedule TOGETHER and visible (not in a
    fold) — the "where" is part of deciding on the appointment. The address
    opens the center's page, not Google Maps (the product owner, 2026-11-19):
    the route lives there."""
    # The block describes the center(s) of the schedule SHOWN above, not the
    # doctor's primary center: the table lists only the windows that are open
    # in the coming week, so a doctor whose primary center is closed that week
    # (vacation, mirror closure) used to get the closed center's address under
    # the other center's schedule. Several centers → one block each, named,
    # in the table's order (2026-11-28).
    by_slug = site_centers._centers_by_slug()
    slugs = []
    for f in site_doctor_schedule._schedule_lines(m):
        if f["centro"] and f["centro"] not in slugs:
            slugs.append(f["centro"])
    centers = [by_slug[s] for s in slugs if by_slug.get(s)]
    if not centers:
        if not centro_nombre:
            return ""
        centers = [c]
    multi = len(centers) > 1
    blocks = []
    for cc in centers:
        ref = []
        if cc.get("address") and cc.get("slug"):
            ref.append(
                f'<div class="ci"><a class="stz-link ci-ico" href="{site_base._esc(site_centers.center_href(cc["slug"]))}">'
                f'{site_shell._PIN_ICON}{site_base._esc(cc["address"])}</a></div>')
        elif cc.get("address"):
            ref.append(f'<div class="ci"><span class="ci-ico">{site_shell._PIN_ICON}{site_base._esc(cc["address"])}</span></div>')
        ref.extend(f'<div class="ci">{a}</div>' for a in site_centers._center_call_links(cc, "stz-link ci-ico"))
        if cc.get("horario"):
            ref.append(f'<div class="ci"><span class="ci-k">{i18n.t_or("page.hours.time", "Horario", i18n.active())}</span> {site_base._esc(cc["horario"])}</div>')
        if not ref:
            continue
        if multi and cc.get("name"):
            name = site_base._esc(cc["name"])
            link = f'<a href="{site_base._esc(site_centers.center_href(cc["slug"]))}">{name}</a>' if cc.get("slug") else name
            ref.insert(0, f'<div class="mp-lugar-h">{link}</div>')
        blocks.append(f'<div class="mp-lugar-c">{"".join(ref)}</div>')
    # ONE wrapper (one section-sized top margin) holding a block per center.
    return f'<div class="mp-lugar">{"".join(blocks)}</div>' if blocks else ""


def _doctor_service_href(m, t):
    """Where a service named on a doctor's page leads: booking that service
    with this doctor when it takes appointments, else its page."""
    if t and site_availability._offers_appointments(t):
        return f'{site_listing._appointment_href(t)}?medico={urllib.parse.quote(str(m.get("id") or ""))}'
    return f'/service/{urllib.parse.quote(str((t or {}).get("id") or ""))}'


def _doctor_schedule_href(m):
    """`_doctor_service_href` keyed by service id, for «Cuándo atiende»."""
    def href(sid):
        t = site_catalog._service_by_id(sid)
        return _doctor_service_href(m, t) if t else f'/service/{urllib.parse.quote(str(sid))}'
    return href


def _doctor_services_html(m, s):
    """The link(s) from the doctor's page to the page of the service(s) they book into."""
    # Link to the page of the service the doctor books into (the same
    # `_doctor_service` the band's button uses): a plain text link, so the
    # doctor page points to the service page and the band stays the one action.
    # A doctor who does several things lists every one of them, each linking
    # to booking that service with this doctor (on-site tester, 2026-10-21, after
    # webturnos: "aparece el listado de todo lo que hace").
    propios = [t for t in site_doctors._doctor_tagged_services(m) if t.get("id") and t.get("nombre")]
    if len(propios) > 1:
        # «Cuándo atiende» already names and links every one of them, one
        # strip each: the line would repeat the blocks (hr-patient review #23).
        filas = site_doctor_schedule._schedule_lines(m)
        en_agenda = {str(f.get("servicio_id") or "") for f in filas}
        # the strips name their service only when they show more than one
        nombrados = len({site_base._norm_name(f.get("servicio_nombre")) for f in filas
                         if f.get("servicio_nombre")}) > 1
        if nombrados and all(str(t["id"]) in en_agenda for t in propios):
            return ""
        links = ", ".join(
            f'<a class="stz-link" href="{site_base._esc(_doctor_service_href(m, t))}">{site_base._esc(t["nombre"])}</a>'
            for t in propios)
        return (f'<p class="mp-service">'
                f'{i18n.t_or("doctor.services_line", "Atiende: {services}", i18n.active(), services=links)}</p>')
    if s and s.get("id") and s.get("nombre"):
        return (
            f'<p class="mp-service"><a class="stz-link" href="/service/{site_base._esc(urllib.parse.quote(str(s["id"])))}">'
            f'{site_base._esc(i18n.t_or("doctor.service_link", "Ver el servicio: {service}", i18n.active(), service=s["nombre"]))}'
            f'</a></p>')
    return ""


def _doctor_physician_ld(m, name_full, esp, c, centro_nombre, centro_slug):
    """JSON-LD Physician of a real doctor (a demo isn't a real person, it isn't declared as a schema.org entity)."""
    ld = {
        "@context": "https://schema.org", "@type": "Physician",
        "name": name_full, "url": seo.canonical_url(f"/doctor/{m.get('id', '')}"),
        "areaServed": f'{site_identity.get("city")}, {site_identity.get("province")}, {site_base._COUNTRY["name"]}',
    }
    if esp:
        ld["medicalSpecialty"] = esp
    if centro_nombre:
        # Same type and url as that center's own page (_center_ld): the
        # hospital is a Hospital, not a MedicalClinic.
        ld["memberOf"] = {"@type": site_centers._center_schema_type(centro_slug), "name": centro_nombre,
                          "address": site_centers._center_address_ld(c)}
        if centro_slug:
            ld["memberOf"]["url"] = seo.canonical_url(f"/center/{centro_slug}")
    return f'<script type="application/ld+json">{site_base._json_inline(ld)}</script>'


def _doctor_title_and_description(name_full, esp, px):
    """The <title> and the meta description of a doctor's page."""
    # Título y descripción SEO: la frase entera es UNA entrada de catálogo
    # con {name}/{specialty}/{city} nombradas — antes se armaba por
    # concatenación en Python ("{especialidad} en {ciudad}"), lo que
    # congelaba el orden de las palabras en castellano y dejaba "en" sin
    # traducir en la página en inglés (responsable del producto/coordinador, 2026-08-04).
    title_full = (i18n.t_or("doctor.title_specialty_city", "{name} — {specialty} en {city}",
                             i18n.active(), name=name_full, specialty=esp, city=site_identity.get("city"))
                  if esp else f'{name_full} — {site_identity.get("hospital")}')
    desc_cola = (i18n.t_or("page.doctor.desc_walkin",
                            "Mirá los días y horarios en que atiende: sin turno, por llegada.",
                            i18n.active())
                 if px.get("kind") == "walkin" and not px.get("admision")
                 else px["v"] if px.get("admision")
                 else i18n.t_or("page.doctor.desc_booking",
                                "Mirá el próximo turno y sacá turno donde atiende.",
                                i18n.active()))
    desc_intro = i18n.t_or("doctor.meta_intro", "{name}, {specialty} en el sistema público de salud de {city}.",
                            i18n.active(), name=name_full, specialty=esp, city=site_identity.get("city"))
    return title_full, f'{desc_intro} {desc_cola}'


def _page_doctor(mid):
    """A professional's own page: /doctor/<id>. Large portrait, name,
    specialty · center, next-appointment band and ONE action (book where
    they see patients), with the center's reference in a fold and JSON-LD
    Physician."""
    m = site_doctors._doctor_by_id(mid)
    if not m:
        return None
    is_demo = bool(m.get("demo"))
    nombre = m.get("nombre") or ""
    sex = site_doctors._doctor_genero(m) or site_doctors._guess_sex(nombre)
    # El inglés no gendera el título ("Dr." para los dos) — ambas claves
    # existen para que el castellano siga distinguiendo "Dra."/"Dr.".
    titulo = (i18n.t_or("doctor.title_f", "Dra.", i18n.active()) if sex == "f"
              else (i18n.t_or("doctor.title_m", "Dr.", i18n.active()) if sex == "m" else ""))
    name_full = (titulo + " " + nombre).strip()
    cl = site_catalog._cluster_by_id(m.get("cluster")) or {}
    esp = m.get("especialidad") or cl.get("nombre") or ""
    c = site_centers._centers_by_slug().get(m.get("centro")) or {}
    centro_nombre = c.get("name") or ""
    centro_slug = c.get("slug") or m.get("centro") or ""
    avatar, ph = _doctor_avatar_html(m, nombre)

    # Subtitle: specialty alone — the center lives in its own block, next to
    # the address and phone (one fact, shown once). It's a link to every
    # professional of that specialty at any center (the product owner, 2026-07-11) —
    # /doctors preselects the facet via a query param.
    # A second specialty (hospital TASK-35) is one more link beside it.
    # The link carries the generic title, the value of /doctors' Especialidad
    # filter; the text is the doctor's own («Cardióloga»).
    subtitle = ", ".join(
        f'<a href="/doctors?specialty={urllib.parse.quote(clave)}">{site_base._esc(label)}</a>'
        for label, clave in zip(site_doctors._doctor_specialty_labels(m),
                                site_doctors._doctor_specialty_labels(m, gendered=False)))

    # Next-appointment band (same honest semantics as the listing row).
    px = site_availability._doctor_next(m)
    s = site_doctors._doctor_service(m)
    # "Cuándo atiende": one row per window, with THEIR office and THEIR
    # center. When it exists, it replaces the sign's weekly grid — it says
    # the same (days and hours) plus which office it is.
    agenda_html = site_doctor_schedule._schedule_table_html(m, href_for=_doctor_schedule_href(m))
    horario_script = ""
    if px.get("kind") == "walkin":
        band, horario_script = _doctor_walkin_band(px, agenda_html)
    else:
        band = _doctor_booking_band(m, s, px, c, centro_slug)

    ref_html = _doctor_place_html(m, c, centro_nombre)
    service_html = _doctor_services_html(m, s)
    ld_html = "" if is_demo else _doctor_physician_ld(m, name_full, esp, c, centro_nombre, centro_slug)

    # "demo" chip next to the name — the doctor/schedule is made up for the
    # demo, not a real hospital professional (the product owner, 2026-07-10).
    demo_chip = ' <span class="mp-demo-tag">demo</span>' if is_demo else ""
    demo_note = (f'<p class="mp-demo-note">{i18n.t_or("doctor.demo_note", "Agenda de demostración — datos no reales.", i18n.active())}</p>'
                 if is_demo else "")
    photo_zoom_script = f'<script type="module" src="{static_fingerprint.url("platform/photo-zoom.mjs")}"></script>' if ph else ""

    body = f"""
  {ld_html}
  <div class="mp-hero">
    {avatar}
    <div class="mp-hgroup">
      <h1 class="mp-h1">{site_base._esc(name_full)}{demo_chip}</h1>
      {f'<p class="mp-sub">{subtitle}</p>' if subtitle else ''}
    </div>
  </div>
  {photo_zoom_script}
  {band}
  {demo_note}
  {agenda_html}
  {ref_html}
  {service_html}
  {horario_script}
"""
    title_full, description = _doctor_title_and_description(name_full, esp, px)
    return site_shell._shell(f'{title_full} | {theme.brand_name()}', "medicos", body,
                  description, canonical=f"/doctor/{mid}")