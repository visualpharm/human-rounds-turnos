"""patient_web/site_news.py — News and the informational pages of the public site.

The news items (kept in `site_news_items._NEWS`) with their translation, news search results, telemedicine, zoonosis and blood donation.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import html as _html
import re

from app.core import data_packs
from app.core import format
from app.core import i18n
from app.core import pack_l10n
from app.core import site_identity
from app.core import static_fingerprint
from app.core import theme
from app.core import translate

from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_news_items
from app.patient_web import site_page_centers
from app.patient_web import site_preparation
from app.patient_web import site_schedule
from app.patient_web import site_shell


# The pack of the reference deployment (salud.pinamar.gob.ar and
# pinamar.humanrounds.org). Legacy single-dir mode has no chain; there the
# installation's own city decides.
REFERENCE_PACK = "ar-b-pinamar"


def _reference_deployment():
    chain = data_packs.active_chain()
    if chain is not None:
        return REFERENCE_PACK in chain
    return "Pinamar" in str(site_identity.get("city") or "")


def _public(item, reference, off=frozenset()):
    """Does this item belong on the patient page of this installation?
    `off` = the flags of `site_shell.portal_off_features()`."""
    if getattr(item, "staff", False) or getattr(item, "retired", False):
        return False
    if any(getattr(item, flag, False) for flag in off):
        return False
    return reference or not getattr(item, "reference", False)


# Machine translation of the changelog entries (translate.py, not i18n.py —
# this is long-tail editorial prose, not a short curated UI string). Entries
# carry inline <b>/<a href> markup; asking a model to reproduce it verbatim
# drifts sooner or later, so every tag is swapped for an opaque [[N]] token
# before the text goes to the translator and swapped back after. A response
# that lost or reordered a token is easy to detect and never ships as broken
# markup — it degrades to the Spanish original, same as a cold cache
# (the product owner's decision, 2026-08-04: translate everything, machine + cache, never
# hide the page).
NEWS_SOURCE_LANG = "es"  # _NEWS is literal Spanish in the code, independent
# of whatever language the active data pack itself happens to be written in.

_NEWS_TAG_RE = re.compile(r"<[^>]+>")


def _news_tokenize(html_text):
    """'<b>Hola</b>' -> ('[[1]]Hola[[2]]', ['<b>', '</b>'])."""
    tags = []

    def _stash(m):
        tags.append(m.group(0))
        return f"[[{len(tags)}]]"

    return _NEWS_TAG_RE.sub(_stash, html_text), tags


def _news_detokenize(text, tags):
    for n, tag in enumerate(tags, 1):
        text = text.replace(f"[[{n}]]", tag)
    return text


_NEWS_TOKEN_RE = re.compile(r"\[\[(\d+)\]\]")


def _news_tokens_intact(text, count):
    """Every token present EXACTLY once, in the SAME order as the original
    — not just "each number appears somewhere". A model that drops a token
    is the obvious failure; one that duplicates or reorders one is just as
    dangerous (a duplicated `[[4]]` would detokenize into two closing
    `</b>`s; a swapped `[[1]]`/`[[4]]` would open a tag where it should
    close one) and a simple membership check would miss both."""
    found = [int(n) for n in _NEWS_TOKEN_RE.findall(text)]
    return found == list(range(1, count + 1))


def news_translation_entries():
    """[(source_key, tokenized_text)] for every _NEWS item — swept by
    scripts/translate_pack.py and translate_warmup.py to fill translate.py's
    cache. Keyed by date slug + position within that date's list: stable
    across a text EDIT (the row gets replaced, not orphaned), which holds
    because novedades entries are appended, never reordered within a date —
    see the novedades-changelog skill; the 2026-07-08 entry is explicitly
    frozen."""
    out = []
    for fecha, items in site_news_items._NEWS:
        slug = site_base._slug(fecha)
        for idx, item in enumerate(items):
            tokenized, _tags = _news_tokenize(item)
            out.append((f"news.entry.{slug}.{idx}", tokenized))
    return out


def _news_localized(fecha, idx, item, lang):
    """One changelog entry in the visitor's language. Reads ONLY the cache
    (translate.cached_text — never localized_text: ~150 sequential model
    calls would sit in front of the first byte). A request for the source
    language, a cold cache, or a translation that lost a token all degrade
    to the Spanish original — never to broken markup."""
    def deployment_text(text):
        # This changelog predates white-label packs and retains three
        # historical reference-deployment nouns. Render those through the
        # active installation instead of publishing Pinamar metadata from a
        # fresh checkout.
        city = _html.escape(str(site_identity.get("city") or "la localidad"))
        hospital = _html.escape(str(
            site_identity.get("hospital") or "el hospital"
        ))
        brand = theme.brand_name()
        if brand.strip().lower() == "human rounds":
            # The site IS branded with the platform's name: «la plataforma
            # detrás de Human Rounds» says nothing, so the site gets named
            # by what it is instead.
            brand = i18n.t_or("news.site_phrase", "los turnos de salud de {city}",
                              lang, city=city)
        else:
            brand = _html.escape(brand)
        # Last line: whatever translation spelled the place differently
        # («Pinamar Hospital») still never names it on another installation.
        return (str(text)
                .replace("Pinamar Turnos", brand)
                .replace("Hospital de Pinamar", hospital)
                .replace("Pinamar", city))

    if lang == NEWS_SOURCE_LANG:
        return deployment_text(item)
    key = f"news.entry.{site_base._slug(fecha)}.{idx}"
    tokenized, tags = _news_tokenize(item)
    translated = translate.cached_text(key, tokenized, lang, pack_lang=NEWS_SOURCE_LANG)
    if translated == tokenized or not _news_tokens_intact(translated, len(tags)):
        return deployment_text(item)
    return deployment_text(_news_ui_labels(_news_detokenize(translated, tags), lang))


# Names of screens and buttons the changelog quotes. The translator keeps
# them in Spanish (they are quoted names), but the visitor's screen carries
# them in its own language: the entry says what the page really shows.
_NEWS_UI_LABELS = (
    ("Mis turnos", "nav.my_appointments"),
    ("Mi cuenta", "nav.my_account"),
    ("Confirmá", "service.step.confirm_short"),
)


def _news_ui_labels(text, lang):
    for spanish, key in _NEWS_UI_LABELS:
        if spanish in text:
            text = text.replace(spanish, i18n.t_or(key, spanish, lang))
    return text


# "4 de agosto de 2026" -> "August 4, 2026" for a non-Spanish visitor. Reuses
# the SAME date.month_full.<n> catalog i18n.py already keeps for
# _friendly_date() (one formatter per datum — no second month-name table),
# and the Spanish page never calls this at all (early return below), so its
# date headers stay the literal cache key, byte for byte.
_NEWS_FECHA_RE = re.compile(r"(\d{1,2}) de (\w+) de (\d{4})")


def _news_fecha_localized(fecha, lang):
    if lang == NEWS_SOURCE_LANG:
        return fecha
    m = _NEWS_FECHA_RE.match(fecha)
    if not m:
        return fecha
    day, mes, year = m.groups()
    try:
        month_num = site_schedule._MONTH_FULL.index(mes) + 1
    except ValueError:
        return fecha
    month = i18n.t_or(f"date.month_full.{month_num}", mes, lang)
    # Default here is dead in practice (the `lang == NEWS_SOURCE_LANG` early
    # return above always wins for Spanish), but kept as "<castellano>" per
    # every other t_or() call site in this file.
    return i18n.t_or("news.date_long", "{day} de {month} de {year}", lang,
                      month=month, day=day, year=year)


def _news_tabs(solo_pedidos, lang):
    """Todas | A pedido: two real pages (/news, /news/pedidos), so two plain
    links with aria-current, the same `.subtabs` the centers page uses —
    not a checkbox that navigates (demo review 2026-11-15)."""
    tabs = ((False, "/news", i18n.t_or("news.filter.all", "Todas", lang)),
            (True, "/news/pedidos", i18n.t_or("news.filter.requested", "A pedido", lang)))
    links = "".join(
        f'<a href="{href}"' + (' aria-current="page"' if key == solo_pedidos else "")
        + f">{site_base._esc(label)}</a>" for key, href, label in tabs)
    return (f'<nav class="subtabs nv-tabs" aria-label="'
            f'{site_base._esc(i18n.t_or("news.tabs", "Filtrar novedades", lang))}">'
            f"{links}</nav>")


def _news_section(fecha, indexed, lang):
    """One date. A single item is a paragraph, not a one-bullet list."""
    texts = [_news_localized(fecha, idx, item, lang) for idx, item in indexed]
    if len(texts) == 1:
        inner = f"<p>{texts[0]}</p>"
    else:
        inner = "<ul>" + "".join(f"<li>{t}</li>" for t in texts) + "</ul>"
    return f'<section class="nv"><h2>{_news_fecha_localized(fecha, lang)}</h2>{inner}</section>'


# How many items the open part of /news shows at least before the older
# months fold away. The whole history open was ~40,000 px on a phone: a
# full-page capture of it at 3x came out garbled (demo review 2026-11-15,
# P9/D4), and nobody scrolls four months of entries to reach the footer.
_NEWS_OPEN_MIN_ITEMS = 8


def _news_month_label(fecha, lang):
    m = _NEWS_FECHA_RE.match(fecha)
    if not m:
        return fecha
    _day, mes, year = m.groups()
    try:
        month_num = site_schedule._MONTH_FULL.index(mes) + 1
    except ValueError:
        return fecha
    month = i18n.t_or(f"date.month_full.{month_num}", mes, lang)
    label = i18n.t_or("news.month_long", "{month} de {year}", lang,
                      month=month, year=year)
    return label[:1].upper() + label[1:]


def _news_months(fechas, lang, open_all=False):
    """Dates grouped by month, newest first. The newest month stays open
    (and the next ones while fewer than _NEWS_OPEN_MIN_ITEMS items show);
    each older month is one closed <details> the visitor opens."""
    months = []
    for fecha, indexed in fechas:
        key = _NEWS_FECHA_RE.match(fecha)
        key = key.group(2, 3) if key else fecha
        if not months or months[-1][0] != key:
            months.append((key, fecha, []))
        months[-1][2].append((fecha, indexed))
    out = []
    shown = 0
    for _key, first_fecha, dates in months:
        html = "".join(_news_section(f, ix, lang) for f, ix in dates)
        if open_all or shown < _NEWS_OPEN_MIN_ITEMS:
            out.append(html)
            shown += sum(len(ix) for _f, ix in dates)
        else:
            label = site_base._esc(_news_month_label(first_fecha, lang))
            out.append(f'<details class="nv-mes"><summary>{label}</summary>{html}</details>')
    return "".join(out)


def _page_news(solo_pedidos=False):
    # «A pedido» has its own URL (/news/pedidos) so the link can be shared
    # already filtered. Deliberately terse: says what it filters without
    # explaining who the request came from (the product owner, 2026-07-27).
    lang = i18n.active()
    reference = _reference_deployment()
    off = site_shell.portal_off_features()
    fechas = []
    any_requested = False
    for fecha, items in site_news_items._NEWS:
        # Keep the ORIGINAL position: it is the item's translation key.
        indexed = [(i, it) for i, it in enumerate(items) if _public(it, reference, off)]
        any_requested = any_requested or any(
            getattr(it, "requested", False) for _i, it in indexed)
        if solo_pedidos:
            indexed = [(i, it) for i, it in indexed if getattr(it, "requested", False)]
        if indexed:
            fechas.append((fecha, indexed))
    secs = _news_months(fechas, lang, open_all=solo_pedidos)
    # A lone tab is not a choice: no requested item, no tab bar.
    tabs = _news_tabs(solo_pedidos, lang) if any_requested else ""
    body = (
        '<section class="sec nv-page">'
        f'<h1>{i18n.t_or("news.h1", "Novedades", lang)}</h1>'
        f"{tabs}{secs}</section>"
    )
    return site_shell._shell(
        f'{i18n.t_or("news.title", "Novedades", lang)} | {theme.brand_name()}', "", body,
        desc=i18n.t_or(
            "news.desc",
            "Historia de actualizaciones de {brand}: qué agregamos y mejoramos, semana a semana.",
            lang, brand=theme.brand_name()),
        canonical="/news/pedidos" if solo_pedidos else "/news",
        # Never indexed (SEO audit 2026-10-01, Pinamar item 4): a changelog
        # has no search demand. Reachable from the footer, out of the index
        # and of the sitemap. Panel-only entries are marked S(...) and stay
        # off this page (demo review 2026-11-15).
        index=False,
    )


# ---- informational search results (2026-08-27 hospital meeting) -----------
#
# Telemedicina / Zoonosis / Donar sangre: plain informational pages the
# search box can lead to (catalogo-y-datos.md's "enlaces" pack file). Each
# page's CONTENT (what the service is, who it's for) comes from that entry's
# `pagina` object in the active pack — the reference-deployment counterpart can edit the words with no
# deploy, same spirit as estudios-preparacion.json. Chrome strings (headings,
# the "not for emergencies" label, generic CTA text) go through i18n with a
# Spanish fallback, same as every other page in this file; a pack that hasn't
# supplied a `pagina` yet still renders a sensible page off those fallbacks.

def _facts_html(items):
    return '<ul class="facts">' + "".join(f"<li>{site_base._esc(p)}</li>" for p in items) + "</ul>"


def _emergency_notice_html(lang, text=""):
    """«No es para emergencias», with the installation's ONE emergency number
    (`site_identity.emergency_number()`, the footer's) as a tap-to-call link.
    `text` is the pack's own wording (`no_es`, placeholders already resolved
    by `_links`); without it the engine's sentence carries `{number}`. The
    notice is in the theme's own text colour on a panel — never brown on
    yellow (demo review 2026-11-15, D10/D32)."""
    number = site_identity.emergency_number()
    if not text:
        text = i18n.t_or("telemedicine.emergency_call",
                         "Si es una urgencia, andá a la guardia del hospital o llamá al {number}.",
                         lang, number=number)
    body = site_base._esc(text)
    if number:
        esc_number = site_base._esc(number)
        link = f'<a class="stz-link" href="tel:{site_base._esc(format.tel_href(number))}">{esc_number}</a>'
        body = re.sub(r"(?<!\d)" + re.escape(esc_number) + r"(?!\d)", lambda _m: link, body, count=1)
    label = i18n.t_or("telemedicine.not_for_label", "No es para emergencias.", lang)
    return f'<p class="info-alert"><b>{site_base._esc(label)}</b> {body}</p>'


def _real_target(href):
    """An absolute https target that is not a placeholder domain (`.example`,
    RFC 2606), or a `tel:` with digits: the only kinds of link a page may
    turn into a button (plain http is refused: a patient's consultation does
    not go over an unencrypted link)."""
    href = str(href or "").strip()
    if href.startswith("tel:"):
        digitos = format.tel_href(href[len("tel:"):])
        return "tel:" + digitos if len(digitos.lstrip("+")) >= 3 else ""
    if not href.startswith("https://"):
        return ""
    host = href[len("https://"):].split("/", 1)[0].split(":", 1)[0].lower()
    return "" if (not host or host.endswith(".example")) else href


def _page_telemedicine():
    """/telemedicine. Order (demo review 2026-11-15, D16/D32): what it is in
    one sentence, then «No es para emergencias» with the footer's number —
    above the fold on a phone, before any action — then who may use it and
    what it costs when the pack says so, then the button (only when the pack
    names a real target: the demo has none, so it shows none), then when to
    use it and when not. One name, «telemedicina»; no footnote under the
    button — a requirement the pack states (`cta_nota`) is one more fact."""
    lang = i18n.active()
    pagina = (site_centers._link_by_id("telemedicina") or {}).get("pagina") or {}
    h1 = i18n.t_or("telemedicine.h1", "Telemedicina", lang)
    lede = pagina.get("lede") or i18n.t_or(
        "telemedicine.lede_default",
        "Una consulta por videollamada con un médico generalista, las 24 horas.",
        lang)
    para = [p for p in (pagina.get("para") or []) if p]
    no_para = [p for p in (pagina.get("no_para") or []) if p]
    pasos = [p for p in (pagina.get("pasos") or []) if p]
    datos = [str(pagina.get(k) or "").strip() for k in ("quien", "costo", "cta_nota")]
    datos = [d for d in datos if d]
    cta_href = _real_target(pagina.get("cta_href"))
    cta_texto = pagina.get("cta_texto") or i18n.t_or("telemedicine.cta", "Consultá por telemedicina", lang)

    secs = ""
    if para:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("telemedicine.for_h", "Cuándo usarla", lang)}</h2>'
                 + _facts_html(para) + "</section>")
    if no_para:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("telemedicine.not_for_h", "Cuándo necesitás atención presencial", lang)}</h2>'
                 + _facts_html(no_para) + "</section>")
    if pasos:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("telemedicine.how_h", "Cómo funciona", lang)}</h2>'
                 '<ol class="campaign-steps">' + "".join(f"<li>{site_base._esc(p)}</li>" for p in pasos) + "</ol></section>")
    notice = _emergency_notice_html(lang, str(pagina.get("no_es") or "").strip())
    datos_html = _facts_html(datos) if datos else ""
    cta = (f'<div class="campaign-action"><a class="stz-cta" href="{site_base._esc(cta_href)}" target="_blank" rel="noopener">{site_base._esc(cta_texto)}</a></div>'
           if cta_href else "")

    body = f"""
  <div class="campaign-page">
  <h1 class="h1">{site_base._esc(h1)}</h1>
  <p class="lede">{site_base._esc(lede)}</p>
  {notice}{datos_html}{cta}
{secs}
  </div>
"""
    return site_shell._shell(f"{h1} | {theme.brand_name()}", "", body, desc=lede, canonical="/telemedicine")


def _page_zoonosis():
    lang = i18n.active()
    enlace = site_centers._link_by_id("zoonosis") or {}
    pagina = enlace.get("pagina") or {}
    # The center this page stands for (`"centro"` in enlaces.json): its
    # /center/ page answers 301 here, so its address (with the map), email
    # and photo live on this page. The page's own contact data wins; the
    # center fills what the page does not say.
    centro = site_centers._centers_by_slug().get(str(enlace.get("centro") or "").strip()) or {}
    h1 = i18n.t_or("zoonosis.h1", "Zoonosis", lang)
    lede = pagina.get("lede") or i18n.t_or(
        "zoonosis.lede_default",
        "El Centro de Salud Animal y Zoonosis de la Municipalidad.", lang)
    servicios = [p for p in (pagina.get("servicios") or []) if p]
    castracion = [p for p in (pagina.get("castracion") or []) if p]
    roedores = [p for p in (pagina.get("roedores") or []) if p]
    mordedura = pagina.get("mordedura") or ""
    if centro.get("animales"):
        # The desk gives this center's turnos (its own agenda): the page says
        # how to ask for one instead of «not through this portal».
        nota_defecto = i18n.t_or(
            "zoonosis.nota_mesa",
            "Los turnos los da la secretaría de Zoonosis, por WhatsApp o por teléfono.", lang)
    else:
        nota_defecto = i18n.t_or(
            "zoonosis.nota_default",
            "Es un servicio sanitario municipal — los turnos para mascotas no se sacan por este portal.",
            lang)
    nota = pagina.get("nota") or nota_defecto
    whatsapp = str(pagina.get("whatsapp") or centro.get("whatsapp") or "").strip()
    telefono = str(pagina.get("telefono") or centro.get("phone") or "").strip()
    direccion = str(pagina.get("direccion") or centro.get("address") or "").strip()
    email = str(centro.get("email") or "").strip()
    oficiales = [e for e in (pagina.get("enlaces_oficiales") or []) if e.get("href")]

    secs = ""
    if servicios:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("zoonosis.services_h", "Servicios para animales y vecinos", lang)}</h2>'
                  '<ul class="facts">' + "".join(f"<li>{site_base._esc(p)}</li>" for p in servicios) + "</ul></section>")
    if castracion:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("zoonosis.neuter_h", "Castrar también es cuidar el barrio", lang)}</h2>'
                  '<ul class="facts">' + "".join(f"<li>{site_base._esc(p)}</li>" for p in castracion) + "</ul></section>")
    if roedores:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("zoonosis.rodent_h", "Prevení enfermedades transmitidas por roedores", lang)}</h2>'
                  '<ul class="facts">' + "".join(f"<li>{site_base._esc(p)}</li>" for p in roedores) + "</ul></section>")
    if mordedura:
        # The same notice as telemedicine's: theme text on a panel, never
        # brown on yellow; the closing note is body text, not a boxed field
        # (demo review 2026-11-15, D10).
        secs += f'<p class="info-alert"><b>{i18n.t_or("zoonosis.bite_h", "Si te mordieron o arañaron", lang)}</b> {site_base._esc(mordedura)}</p>'
    secs += f'<section class="campaign-section"><p>{site_base._esc(nota)}</p></section>'

    contact_bits = []
    if centro.get("animales"):
        # The online booking of this center: one link per service that offers
        # appointments (dog, cat, the rabies vaccine where it is booked), by the
        # one test the listing, the band and the wizard share; a walk-in one
        # gets none (usability round 43, J1). Derived from the catalog.
        from app.patient_web import catalog, site_availability
        for svc in (catalog._merged("servicios")[0] or []):
            if (svc.get("centro") == centro.get("slug") and svc.get("id")
                    and site_availability._offers_appointments(svc)):
                nombre = translate.cached_text(pack_l10n.key("servicios", svc["id"], "nombre"), svc.get("nombre") or "", lang)
                if not nombre and svc.get("castracion"):
                    nombre = i18n.t_or("zoonosis.book_cta", "Pedir turno de castración", lang)
                if nombre:
                    contact_bits.append(
                        f'<a class="stz-cta" href="/service/{site_base._esc(svc["id"])}">{site_base._esc(nombre)}</a>')
    if whatsapp:
        wa_link = format.tel_wa(whatsapp)
        if wa_link:
            contact_bits.append(
                f'<a class="wa-action" href="https://wa.me/{wa_link}">'
                f'<img src="/static/icons/whatsapp-sf-regular.svg" alt="">'
                f'{site_base._esc(i18n.t_or("zoonosis.whatsapp_lead", "Escribir por WhatsApp", lang))} '
                f'{site_base._esc(format.tel_text(whatsapp))}</a>')
    # The landline says it is one: next to a WhatsApp number a bare number
    # read as a second WhatsApp (Pinamar press office, 2026-10-22).
    datos = []
    if telefono:
        datos.append(f'{site_base._esc(i18n.t_or("zoonosis.landline", "Teléfono fijo", lang))}: '
                     f'<a class="stz-link" href="tel:{site_base._esc(site_centers._phone_href(telefono))}">{site_base._esc(format.tel_text(telefono))}</a>')
    if direccion:
        datos.append(f'<a class="stz-link" href="{site_base._esc(site_centers._maps_url(centro))}" target="_blank" rel="noopener">{site_base._esc(direccion)}</a>'
                     if centro.get("address") or centro.get("maps_url") else site_base._esc(direccion))
    if email:
        datos.append(f'<a class="stz-link" href="mailto:{site_base._esc(email)}">{site_base._esc(email)}</a>')
    foto = site_centers._center_photo(centro["slug"]) if centro.get("slug") else ""
    # The center's gallery (the animals it sees, the yard) under its photo: /center/<zoonosis>
    # redirects here, so this is the only page that can show it — the same thumbnails and
    # viewer as a center page.
    media = ""
    if centro.get("slug"):
        from app.patient_web import site_page_centers
        grupo = "centro-" + centro["slug"]
        thumbs = site_page_centers._center_gallery_thumbs(
            centro, site_centers._centers_gallery().get(centro["slug"]) or [], grupo)
        # The photo opens the same viewer as the thumbnails, in one group, as on a center page.
        hero = site_page_centers._center_hero_html(centro, foto, grupo).replace(
            'class="hero-photo"', 'class="hero-photo zoo-photo"', 1)
        media = (hero + (f'<div class="gal-grid zoo-gal">{thumbs}</div>' if thumbs else '')
                 + (f'<script type="module" src="{static_fingerprint.url("platform/photo-zoom.mjs")}"></script>'
                    if hero or thumbs else ''))
    if contact_bits or datos:
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("zoonosis.contact_h", "Pedí información o coordiná", lang)}</h2>'
                  + (f'<div class="campaign-action">{" ".join(contact_bits)}</div>' if contact_bits else '')
                  + (f'<p>{", ".join(datos)}</p>' if datos else '')
                  + media + '</section>')
    elif media:
        secs += f'<section class="campaign-section">{media}</section>'

    if oficiales:
        links_html = "".join(
            f'<li><a class="stz-link" href="{site_base._esc(e["href"])}" target="_blank" rel="noopener">{site_base._esc(e.get("texto") or e["href"])}</a></li>'
            for e in oficiales)
        secs += (f'<section class="campaign-section"><h2>{i18n.t_or("zoonosis.official_h", "Información oficial", lang)}</h2>'
                  f'<ul class="facts">{links_html}</ul></section>')

    body = f"""
  <div class="campaign-page"><h1 class="h1">{site_base._esc(h1)}</h1>
  {site_preparation._link_announcements_html("zoonosis")}
  <p class="lede">{site_base._esc(lede)}</p>
{secs}
  </div>
"""
    return site_shell._shell(f"{h1} | {theme.brand_name()}", "", body, desc=lede, canonical="/zoonosis")


def _page_blood_donation():
    """/blood-donation (demo review 2026-11-15, D2/D10/D11/D28): what it is,
    then WHERE and WHEN — the center the pack names (`lugar`, else the
    installation's main center) with its address, the hours when the pack
    knows them, otherwise the next step in plain text — and the buttons to
    call or write, each showing exactly the number it dials, both written by
    the ONE phone formatter (`format.tel_text` / `format.tel_href`), so the
    hospital's phone reads the same here as on its center page. One body
    size; no boxed note that looks like an empty field."""
    lang = i18n.active()
    pagina = (site_centers._link_by_id("donar-sangre") or {}).get("pagina") or {}
    h1 = i18n.t_or("blood_donation.h1", "Donar sangre", lang)
    lede = pagina.get("lede") or i18n.t_or(
        "blood_donation.lede_default",
        "Cada donación puede ayudar a salvar una vida.", lang)
    cuerpo = [p for p in (pagina.get("cuerpo") or []) if p]
    antes = [p for p in (pagina.get("antes") or []) if p]
    quienes = [p for p in (pagina.get("quienes") or []) if p]
    centro, propio = _blood_center(pagina)
    horario = str(pagina.get("horario") or "").strip()
    # no hours of its own: the centre's, as its weekly card says them (round
    # 50, J2) — only a centre the page resolved to on its own; the main
    # centre it falls back to keeps its general hours to itself (code review
    # of round 50, R3)
    horas = site_page_centers.stated_hours(centro) if propio and not horario else []
    telefono = str(pagina.get("telefono") or centro.get("phone") or "").strip()
    cta_href = str(pagina.get("cta_href") or "").strip()
    # A pack whose own button is a WhatsApp link (Pinamar's Hemoterapia line)
    # names the number to write to: it outranks the center's.
    wa_pack = re.match(r"https://wa\.me/(\d{8,15})/?$", cta_href)
    whatsapp = str(pagina.get("whatsapp") or ("+" + wa_pack.group(1) if wa_pack else "")
                   or centro.get("whatsapp") or "").strip()
    if wa_pack:
        cta_href = ""

    parrafos = "".join(f'<p>{site_base._esc(p)}</p>' for p in cuerpo)
    cuerpo_html = f'<section class="campaign-section">{parrafos}</section>' if parrafos else ""

    donde = []
    if centro.get("name") and centro.get("slug"):
        sitio_html = f'<a class="stz-link" href="{site_base._esc(site_centers.center_href(centro["slug"]))}">{site_base._esc(centro["name"])}</a>'
        # the address in plain text after the center's link (its page has the
        # route); a temporary address: the place here, its date as its own
        # plain line — as on every other center surface
        lugar_dir = centro.get("address_place") if centro.get("address_until") else centro.get("address")
        if lugar_dir:
            sitio_html += f', {site_base._esc(lugar_dir)}'
        donde.append(f'<p>{sitio_html}</p>')
        if centro.get("address_until") and centro.get("address_place"):
            hasta = str(centro["address_until"])
            donde.append(f'<p>{site_base._esc(hasta[:1].upper() + hasta[1:])}</p>')
    if horario or horas:
        donde += [f'<p>{site_base._esc(h)}</p>' for h in ([horario] if horario else horas)]
    else:
        nota = pagina.get("nota") or i18n.t_or(
            "blood_donation.nota_default",
            "Consultá en el hospital por el horario de donación.", lang)
        donde.append(f'<p>{site_base._esc(nota)}</p>')

    botones = []
    if telefono and format.tel_href(telefono):
        # the button dials ONE number, so it shows that one (a field with
        # «49-1670 / 49-1671» dials the first)
        uno = telefono.split("/")[0].strip()
        botones.append(
            f'<a class="stz-cta" href="tel:{site_base._esc(format.tel_href(uno))}">'
            f'{site_base._esc(i18n.t_or("blood_donation.call", "Llamar al {phone}", lang, phone=format.tel_text(uno)))}</a>')
    wa = format.tel_wa(whatsapp) if whatsapp else ""
    if wa:
        botones.append(
            f'<a class="wa-action" href="https://wa.me/{wa}">'
            f'<img src="/static/icons/whatsapp-sf-regular.svg" alt="">'
            f'WhatsApp {site_base._esc(format.tel_text(whatsapp))}</a>')
    cta_href = _real_target(cta_href) or (cta_href if cta_href.startswith("/") else "")
    if cta_href:
        # The pack's own button (a sign-up form for a campaign day) always
        # stays; next to a call button it is the plain link, one filled
        # button per row.
        cta_texto = pagina.get("cta_texto") or i18n.t_or("blood_donation.cta", "Consultar antes de ir", lang)
        clase = "stz-link" if botones else "stz-cta"
        botones.append(f'<a class="{clase}" href="{site_base._esc(cta_href)}">{site_base._esc(cta_texto)}</a>')
    if botones:
        donde.append(f'<div class="campaign-action">{"".join(botones)}</div>')
    donde_html = (f'<section class="campaign-section"><h2>{i18n.t_or("blood_donation.where_h", "Dónde y cuándo donar", lang)}</h2>'
                  + "".join(donde) + '</section>')

    antes_html = (f'<section class="campaign-section"><h2>{i18n.t_or("blood_donation.before_h", "Antes de ir", lang)}</h2>'
                  + _facts_html(antes) + '</section>') if antes else ""
    quienes_html = (f'<section class="campaign-section"><h2>{i18n.t_or("blood_donation.who_h", "Quiénes pueden donar", lang)}</h2>'
                    + _facts_html(quienes) + '</section>') if quienes else ""
    body = f"""
  <div class="campaign-page"><h1 class="h1">{site_base._esc(h1)}</h1>
  <p class="lede">{site_base._esc(lede)}</p>
  {cuerpo_html}{donde_html}{antes_html}{quienes_html}
  </div>
"""
    return site_shell._shell(f"{h1} | {theme.brand_name()}", "", body, desc=lede, canonical="/blood-donation")


def _blood_center(pagina):
    """(centre, own) — where to donate: the link's `lugar`, else the one
    centre whose pack text names the link («Donar sangre es …» in
    Hemoterapia's jtbd, `site_catalog.centers_naming`), both `own`; else
    the main centre, not `own`: its hours are not donation hours (round 50,
    J2; code review R3)."""
    lugar = str(pagina.get("lugar") or "").strip()
    por_slug = site_centers._centers_by_slug()
    if lugar:
        centro = por_slug.get(lugar) or {}
        return centro, bool(centro)
    nombre = next((e.get("nombre") for e in site_centers._links(localize=False)
                   if e.get("id") == "donar-sangre"), "")
    nombran = [s for s in site_catalog.centers_naming(nombre) if s in por_slug]
    if len(nombran) == 1:
        return por_slug[nombran[0]], True
    return site_centers.main_center() or {}, False

