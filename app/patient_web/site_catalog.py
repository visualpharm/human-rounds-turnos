"""patient_web/site_catalog.py — The catalog read model of the public site.

The memoised service list, services, clusters, doctors and preparations with their overlay, the walk-in services and the study classification.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import contextvars
import functools
import re
import unicodedata
import urllib.parse

from app.core import data_packs
from app.core import format
from app.core import i18n
from app.core import pack_l10n
from app.core import site_identity

from app.patient_web import site_base
from app.patient_web import site_centers


def _doctor_clusters(m):
    """Every cluster a doctor belongs to (catalog.doctor_clusters); the catalog
    module is imported lazily, as everywhere else in this file."""
    from app.patient_web import catalog
    return catalog.doctor_clusters(m)


# ---------------------------------------------------------------- services memo
#
# A page pair calls _services() hundreds of times — once per slot
# computation, per candidate service, per section. Every call used to redo
# the WHOLE pipeline: the overlay merge (~80 dict copies plus the rows_by_id
# index — only the raw DB read underneath is TTL-cached in catalog.py), the
# "clínica médica" normalization and, off the pack language, the
# localization pass. That work is identical whenever the inputs didn't move,
# and within a request they almost never do.
#
# So the final list is memoized per (localize, lang) and re-validated on
# EVERY call against a fingerprint of everything the pipeline reads:
#
#   source  — the very object `_load` handed back. Its mtime cache re-parses
#             an edited pack file into a NEW object and a pack-chain change
#             resolves to a different path (different object); both flip this
#             leg. (It also means a test monkeypatching `_load` is picked up
#             for free: a fresh object per call simply never hits.)
#   overlay — catalog.overlay_state(): the admin-overlay snapshot, so an
#             admin write (catalog.invalidate()), a TTL expiry or a DB
#             failure/cooldown flips it too — a fallback-to-base result is
#             never served past the DB's own recovery.
#   l10n    — pack_l10n.localize_state(): the translation-memo snapshot, so a
#             cache-fill or invalidate_memo() shows up exactly as soon as
#             pack_l10n's own 30 s bound says it should — no longer.
#   seams   — the identity of _with_overlay / catalog.merge_with_overlay /
#             pack_l10n.localize themselves, so a swapped implementation
#             (tests patch these constantly; production swaps them in a
#             deploy) never serves the previous implementation's output.
#
# EVERY return is mutation-isolated — hits, published misses, and the
# uncached paths alike (unreadable fingerprint, sustained churn
# fallthrough) — WITHOUT a per-hit recursive copy: published rows are
# FROZEN once (_freeze_jsonish: nested lists/dicts become _FrozList/
# _FrozDict, whose mutators raise) and every hand-out thaws to fresh
# shallow row dicts (_thaw_rows). So a caller's top-level field writes die
# with its own call, and a nested mutation RAISES instead of silently
# reaching the memo or the source/overlay caches the raw pipeline output
# shares its nested fields with — read-only sharing, fail-closed. (Before
# the memo the nested lists were shared straight out of the mtime cache
# with no protection at all, so this is strictly safer than what shipped;
# a per-hit deep copy of the whole catalog was tried first and was SLOWER
# than the legacy pipeline on the real 120-row pack — 0.847 s vs 0.210 s
# per 2,000 calls, 2026-08-16 review — which is why the boundary is
# freeze/thaw and not copy-on-hit.)
#
# Any leg that cannot be read (catalog import blowing up, servicios.json
# missing entirely) bypasses the memo: compute and return, never store —
# unfingerprintable means unverifiable, and unverifiable must not be cached.
# Publishing is additionally gated on pre/post stability and on both legs
# carrying deadline-bearing state (see _services_fingerprint_publishable):
# a result is only ever stored under a fingerprint its own pipeline observed
# unchanged, never under a transient snapshot no later hit would refresh.

_SERVICES_MEMO = {}  # (localize, lang) -> (fingerprint, frozen rows)


class _FrozList(list):
    """A list that refuses mutation — the memo's storage format for a row's
    nested lists (`palabras`, `jobs`...). Instances are built once at publish
    time and SHARED by every hit: reads go through the plain C list ops at
    full list speed, while the mutation surface a caller would need to poison
    the memo (or the mtime/overlay caches) raises instead. Copying idioms
    stay fine and return ordinary lists: `list(x)`, `x + [...]`, `sorted(x)`.
    Unpickles as a plain list — nothing downstream ever needs it frozen."""
    __slots__ = ()

    def _readonly(self, *args, **kwargs):
        raise TypeError(
            "a memoized pack row's nested list is read-only — copy it first (list(x))")

    append = extend = insert = remove = pop = clear = sort = reverse = _readonly
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _readonly

    def __reduce__(self):
        return (list, (list(self),))


class _FrozDict(dict):
    """The same contract as _FrozList for every dict in the stored value —
    the row dicts included (the hit path's `dict(r)` copies those into
    ordinary per-call dicts anyway) and the nested ones especially (`info`,
    `ayuno`...), which are shared across hits as-is. Reads at full dict
    speed, writes raise. `dict(x)` / `{**x}` copy it into an ordinary
    mutable dict."""
    __slots__ = ()

    def _readonly(self, *args, **kwargs):
        raise TypeError(
            "a memoized pack row's nested dict is read-only — copy it first (dict(x))")

    __setitem__ = __delitem__ = clear = pop = popitem = update = setdefault = _readonly
    # `|=` is its own C-level slot inherited from dict (NOT routed through
    # update()/__setitem__), so without this line an in-place merge silently
    # mutated the shared memo storage — the one mutator the review found open.
    __ior__ = _readonly

    def __reduce__(self):
        return (dict, (dict(self),))


def _freeze_jsonish(value):
    """Publish-time storage conversion: list -> _FrozList of frozen
    children, dict -> _FrozDict of frozen children, leaf scalars pass
    through. Every container the stored value reaches becomes read-only,
    because every one of them below the row level is SHARED by every later
    hand-out (_thaw_rows copies only the row dicts). One recursive walk per
    PUBLISH, never per hit — a per-hit recursive copy of the whole catalog
    is what made the memo slower than the legacy pipeline it replaced
    (2026-08-16 review: 0.847 s vs 0.210 s per 2,000 calls on the real
    120-row pack). Unknown object types pass through SHARED — pack data is
    JSON-shaped (json.load / jsonb), the same assumption every mtime cache
    here has always made."""
    if isinstance(value, list):
        return _FrozList(_freeze_jsonish(v) for v in value)
    if isinstance(value, dict):
        return _FrozDict({k: _freeze_jsonish(v) for k, v in value.items()})
    return value


def _thaw_rows(frozen_rows):
    """Hit-time hand-out: a fresh list of fresh shallow copies of the frozen
    rows. The row dicts are new, so a caller's TOP-LEVEL field writes
    (`row["nombre"] = ...`) die with its own call — exactly like the fresh
    dicts the legacy pipeline built on every call; the nested values are the
    shared read-only _FrozList/_FrozDict instances. That split keeps a hit at
    ~one C dict copy per row instead of a recursive walk, and still leaves no
    path for a caller mutation to reach the memo or the source caches."""
    return [dict(r) for r in frozen_rows]


def _services_fingerprint(source, lang):
    """The memo's validation token, or None when a leg can't be read (then
    the caller must not use NOR fill the memo). Shape:
    (source, _with_overlay, catalog.merge_with_overlay, pack_l10n.localize,
     overlay_snapshot, l10n_snapshot)."""
    try:
        from app.patient_web import catalog
        overlay = catalog.overlay_state("servicios")
        l10n = pack_l10n.localize_state("servicios", lang) if lang else ("off", None)
    except Exception:  # noqa: BLE001  (same tolerance as _with_overlay)
        return None
    return (source, site_base._with_overlay, catalog.merge_with_overlay,
            pack_l10n.localize, overlay, l10n)


def _services_fingerprint_eq(a, b):
    # Payloads inside the snapshots are compared by IDENTITY (labels by ==):
    # each is the very object its cache holds, so a refill always produces a
    # different one — and `==` on a rows list would deep-compare the whole
    # catalog on every call, the exact cost this memo exists to skip.
    return (a is not None and b is not None
            and a[0] is b[0]              # the loaded source doc object
            and a[1] is b[1]              # _with_overlay (module global)
            and a[2] is b[2]              # catalog.merge_with_overlay
            and a[3] is b[3]              # pack_l10n.localize
            and a[4][0] == b[4][0] and a[4][1] is b[4][1]   # overlay snapshot
            and a[5][0] == b[5][0] and a[5][1] is b[5][1])  # l10n snapshot


def _services_fingerprint_publishable(fp):
    """True only when both cache legs carry information with a DEADLINE:
    overlay 'live'/'db-fail' (both age out or cool down by themselves) and
    l10n 'canonical'/'live'/'off'. The informationless transients — overlay
    'none' (right after catalog.invalidate()) and 'expired', l10n 'absent' —
    must never OWN a memo entry: a hit never re-runs the pipeline, so a value
    published under one of those would sit there with nothing to expire it
    and pin whatever was computed (2026-08-16 review: a value published under
    'none' served the pre-invalidate DB rows indefinitely)."""
    return fp[4][0] in ("live", "db-fail") and fp[5][0] in ("canonical", "live", "off")


def services_state(lang):
    """An opaque token of everything `_services(localize=False)` and
    `_services(localize=True)` under `lang` read — the services memo's own
    fingerprints, both legs — for a caller that memoizes something derived
    from those rows (`site_identity._chips_from_corpus`). None when a leg
    can't be read or carries no deadline: then the caller must neither use
    nor fill its memo, same publishing discipline as `_SERVICES_MEMO`."""
    d = site_base._load("servicios.json") or {}
    if not d:
        return None
    canon, loc = _services_fingerprint(d, None), _services_fingerprint(d, lang)
    if canon is None or loc is None:
        return None
    if not (_services_fingerprint_publishable(canon) and _services_fingerprint_publishable(loc)):
        return None
    return (canon, loc, site_identity._load())


def services_state_eq(a, b):
    """Token equality for `services_state` (identity-compared payloads)."""
    return (a is not None and b is not None
            and _services_fingerprint_eq(a[0], b[0])
            and _services_fingerprint_eq(a[1], b[1])
            and a[2] is b[2])


def _services(localize=True):
    """The catalog's services. The patient-facing (localized) rows carry
    their `{{sitio.*}}` placeholders resolved — the Guardia's «llamá al
    {{sitio.emergency_number}}» says the installation's own number. After the
    memo, so a Settings change shows on the next request; the canonical rows
    (`localize=False`, what the translation sweep hashes) keep the
    placeholder. Thawed rows are fresh dicts: top-level writes are safe."""
    rows = _services_rows(localize)
    if localize:
        for row in rows:
            for k, v in row.items():
                if isinstance(v, str) and "{{sitio." in v:
                    row[k] = site_identity.expand(v)
    return rows


def _services_rows(localize=True):
    lang = i18n.active() if localize else None
    key = (localize, lang)
    # Publishing discipline (2026-08-16 review): a computed result may only
    # be cached under a fingerprint that was IDENTICAL before and after the
    # pipeline that produced it (pre/post stability check). Equal snapshots
    # mean no input moved while the merge/localize ran — and every payload
    # inside them is a unique-per-refill object, so a leg cannot change away
    # and back (no ABA) without being caught. Anything else — the pack file
    # replaced, an admin write, a DB recovery, a translation refresh landing
    # mid-pipeline — discards the attempt; ONE retry recomputes under
    # whatever moved, and a second move serves that result uncached. A
    # result is never cached under state it did not read, and never under a
    # state nothing would ever refresh.
    for _attempt in (0, 1):
        d = site_base._load("servicios.json") or {}
        fp = _services_fingerprint(d, lang) if d else None
        if fp is not None:
            hit = _SERVICES_MEMO.get(key)
            if hit is not None and _services_fingerprint_eq(hit[0], fp):
                return _thaw_rows(hit[1])
        out = site_base._with_overlay("servicios", d.get("servicios", []))
        normalizados = []
        for s in out:
            if str(s.get("nombre") or "").strip().casefold() in ("clínica médica", "clinica medica"):
                s = dict(s, nombre="Medicina General",
                         palabras=list(s.get("palabras") or []) + ["clínica médica", "médico clínico"])
            normalizados.append(s)
        result = pack_l10n.localize("servicios", normalizados) if localize else normalizados
        if fp is None:
            # unreadable legs / missing file: honest, uncached — but the SAME
            # isolation contract as a hit. `result` still shares its nested
            # lists/dicts with the source/overlay caches, so it must never
            # leave this function unfrozen.
            return _thaw_rows(_freeze_jsonish(result))
        post = _services_fingerprint(site_base._load("servicios.json") or {}, lang)
        if (post is not None and _services_fingerprint_eq(post, fp)
                and _services_fingerprint_publishable(fp)):
            if len(_SERVICES_MEMO) >= 16:  # paranoia: langs come from the bounded
                _SERVICES_MEMO.clear()     # enabled set, never the visitor's whim
            frozen = _freeze_jsonish(result)
            _SERVICES_MEMO[key] = (post, frozen)
            # thawed on the miss path too: this very object now lives in the
            # memo, so the caller must not get to mutate it
            return _thaw_rows(frozen)
        # a leg moved mid-pipeline (or the state is unpublishable) — loop
        # around ONCE and recompute under what moved; a second move falls
        # through and serves the result uncached. That fallthrough result is
        # a raw pipeline output too (nested fields shared with the caches —
        # and, localized, with pack_l10n's own memo), so it gets the same
        # freeze/thaw treatment: no path out of here may let a caller's
        # mutation reach the caches or later memoized reads.
    return _thaw_rows(_freeze_jsonish(result))


# stopwords to dedupe facts against what the page already shows
_FACT_STOP = {"de", "la", "el", "los", "las", "un", "una", "y", "con", "en", "del",
              "al", "a", "se", "su", "sus", "para", "por", "o", "e", "que", "es",
              "son", "the", "of", "lo", "les", "tu", "vos"}


def _fact_tokens(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return [t for t in re.findall(r"[a-z0-9]+", s) if len(t) > 1 and t not in _FACT_STOP]


def _dedupe_facts(datos, corpus, thresh=0.7):
    """Drops a fact if its meaningful words are already said in `corpus`
    (lede + jobs + service names): never repeat a fact on screen."""
    cset = set(_fact_tokens(corpus))
    out = []
    for d in datos:
        toks = set(_fact_tokens(d))  # unique: don't inflate by repeated words
        if not toks:
            continue
        cov = sum(1 for t in toks if t in cset) / len(toks)
        if cov >= thresh:
            continue
        out.append(d)
    return out


def _service_by_id(sid):
    for s in _services():
        if s.get("id") == sid:
            return s
    return None


def _service_href(s):
    """The ONE address of a service's information page (`/service/<id>`): the
    listings' service cell and every sentence that names the service link here."""
    return "/service/" + urllib.parse.quote(str(s.get("id") or ""), safe="")


def _fold_chars(text):
    """`text` lowercased and without accents, one character per character of
    `text`, so a match's span in the folded string is its span in the original."""
    return "".join((unicodedata.normalize("NFKD", ch)[:1] or ch).lower()[:1] or ch for ch in text)


def _specialty_names():
    """The names of the specialty catalog (especialidades.json), e.g.
    «Psicología», «Odontología»; empty when it cannot be read."""
    from app.patient_web import catalog
    try:
        rows = catalog.specialties() or []
    except Exception:  # noqa: BLE001 — a center page never fails for its links
        return []
    return [str(r.get("nombre") or "") for r in rows if isinstance(r, dict) and r.get("nombre")]


def _cluster_href(cid, center=None):
    """The specialty page (`/d/<cluster>`), as the service page links its cluster.
    From a center's page it carries that `center` (`?center=<slug>`), and the
    specialty lists that center's offers first (usability round 6, #39)."""
    href = "/d/" + urllib.parse.quote(str(cid or ""), safe="")
    return href + "?center=" + urllib.parse.quote(str(center), safe="") if center else href


def _fold_key(label):
    return " ".join(_fold_chars(str(label or "")).split())


def _center_name_targets(services, center=None):
    """{folded name: href} of the names a center's text may use for its own
    `services` (the center's services, nothing else of the catalogue); a
    specialty page's link carries `center`, the slug of the page's center.
    Specialty-catalog names are canonical Spanish; cluster names are localized.

    A name opens a SERVICE's page only when it is that service's own full
    public name (two services sharing it stay text — there is no way to tell
    which one is meant). Every other name the center's services answer to
    opens the specialty's page (`/d/<cluster>`), where the patient sees the
    real names — never a service that merely contains the word («nutrición»
    is not «Nutrición infantil»). In this order, the first that knows a name
    owns it:
    1. the name of a specialty page (a cluster, «Salud mental», in the
       visitor's language) the center has services in;
    2. the name of a group of services («Odontología» over «Odontología
       general» and «Urgencias odontológicas»);
    3. a name of the specialty catalog that a service's name or group
       mentions, at the same word boundaries as prose («Psicología» in
       «Psicología (adultos)»).
    Services of 2 and 3 spread over several specialty pages, or filed under
    the catch-all, stay text. A compound name whose parts are each a service
    of the center («Ginecología y obstetricia») is left out, so the two exact
    links stand."""
    def add(table, key, s):
        if s.get("id") and len(key) >= 3:
            table.setdefault(key, {})[s["id"]] = s

    full, by_cluster, groups, specialties = {}, {}, {}, {}
    known = _link_clusters()
    for s in services:
        add(full, _fold_key(s.get("nombre")), s)
        add(groups, _fold_key(s.get("grupo")), s)
        if s.get("cluster") in known:
            add(by_cluster, _fold_key(known[s["cluster"]].get("nombre")), s)
    labels = [(s, _fold_key(s.get("nombre")), _fold_key(s.get("grupo"))) for s in services]
    for name in _specialty_names():
        key = _fold_key(name)
        if len(key) < 3 or key in specialties:
            continue
        mention = _names_pattern([key])
        for s, nombre, grupo in labels:
            if mention.search(nombre) or mention.search(grupo):
                add(specialties, key, s)

    out = {key: _service_href(next(iter(found.values()))) if len(found) == 1 else None
           for key, found in full.items()}
    for level in (by_cluster, groups, specialties):
        for key, found in level.items():
            if key not in out:
                cids = {s.get("cluster") for s in found.values()}
                cid = next(iter(cids))
                out[key] = _cluster_href(cid, center) if len(cids) == 1 and cid in known else None
    for key in list(out):
        parts = [p for p in _NAME_PARTS.split(key) if p]
        if key not in full and len(parts) > 1 and all(len(full.get(p, ())) == 1 for p in parts):
            del out[key]
    return {k: v for k, v in out.items() if v}


# «Ginecología y obstetricia», «Endocrinología, diabetes y nutrición»: the
# parts of a compound name (folded).
_NAME_PARTS = re.compile(r"\s*[,/]\s*|\s+(?:y|e|o)\s+")


def _names_pattern(keys):
    """Whole-word matcher of folded names over folded text, plural ending
    included, the longest name first."""
    return re.compile(
        r"(?<!\w)(" + "|".join(r"\s+".join(map(re.escape, k.split()))
                               for k in sorted(keys, key=len, reverse=True))
        + r")(?:e?s)?(?!\w)")


def _link_clusters():
    """{id: cluster} of the specialty pages a name may open (never the
    catch-all); empty when the catalog cannot be read."""
    try:
        rows = _clusters() or []
    except Exception:  # noqa: BLE001 — a center page never fails for its links
        return {}
    return {c["id"]: c for c in rows if isinstance(c, dict) and c.get("id") and not c.get("catch_all")}


class _CenterLinks:
    """The names of one center's services and where each links, resolved and
    compiled ONCE for every text of that center's page."""

    def __init__(self, services, center=None):
        self.names, self.whole, self.pattern = {}, {}, None
        try:
            services = list(services or [])
            names = _center_name_targets(services, center)
            short_names = format.service_short_names(services)
            short = {}
            for s in services:
                key = _fold_key(short_names.get(s.get("id")))
                if s.get("id") and len(key) >= 3:
                    short.setdefault(key, {})[s["id"]] = s
            # A whole-text bullet that is a service's own (unique here) short
            # name is that service, before any wider name of the table.
            whole = dict(names)
            whole.update({k: _service_href(next(iter(v.values()))) for k, v in short.items() if len(v) == 1})
            pattern = _names_pattern(names) if names else None
        except Exception:  # noqa: BLE001 — a center page never fails for its links
            return
        self.names, self.whole, self.pattern = names, whole, pattern

    def html(self, text):
        text = str(text or "")
        item = self.whole.get(_fold_key(text))
        if item:
            return f'<a href="{site_base._esc(item)}">{site_base._esc(text)}</a>'
        if not self.pattern or not text:
            return site_base._esc(text)
        out, pos = [], 0
        for m in self.pattern.finditer(_fold_chars(text)):
            out.append(site_base._esc(text[pos:m.start()]))
            out.append(f'<a href="{site_base._esc(self.names[" ".join(m.group(1).split())])}">'
                       f'{site_base._esc(text[m.start():m.end()])}</a>')
            pos = m.end()
        out.append(site_base._esc(text[pos:]))
        return "".join(out)


def guides_named(text):
    """The hrefs of the installation's guides (sitio.json `info_links`) that
    `text` names, whole words, accents, case and a plural ending ignored, in
    the order they appear. `text` and the labels are both the PACK's own
    words: a guide and a centre are related through the pack, never through
    two translations that rarely coincide (code review of round 49, R1). A
    centre's job naming the CUD guide opens it, and the guide lists that
    centre (usability round 49, J3/J4). [] when nothing is named or the
    guides cannot be read."""
    try:
        targets = {}
        for guide in site_identity.info_links(localized=False):
            key = _fold_key(guide.get("label"))
            if len(key) >= 3:
                targets.setdefault(key, guide["href"])
        if not targets or not text:
            return []
        out = []
        for m in _names_pattern(targets).finditer(_fold_chars(str(text))):
            href = targets[" ".join(m.group(1).split())]
            if href not in out:
                out.append(href)
        return out
    except Exception:  # noqa: BLE001 — a page never fails for a guide link
        return []


def centers_naming(name):
    """The slugs of the centres whose jobs, jtbd or description name `name`
    (a pack link's own `nombre`), whole words, accents, case and a plural
    ending ignored, in pack order — the relation `guides_named` reads, the
    other way round, in the PACK's words on both sides. The blood-donation
    page finds its centre this way when its link names no `lugar` (usability
    round 50, J2). [] when nothing names it or the centres cannot be read."""
    key = _fold_key(name)
    if len(key) < 3:
        return []
    try:
        pattern = _names_pattern([key])
        out = []
        for c in site_centers._centers(localize=False):
            jobs = c.get("jobs") if isinstance(c.get("jobs"), list) else []
            texts = [str(t or "") for t in jobs + [c.get("jtbd"), c.get("description")]]
            if c.get("slug") and any(pattern.search(_fold_chars(t)) for t in texts):
                out.append(c["slug"])
        return out
    except Exception:  # noqa: BLE001 — a page never fails for a relation
        return []


def _center_links(services, center=None):
    """The link table of a center's `services`, built once per page render
    and handed to every `_service_names_linked` call of that page; `center`
    is the page's center, carried by its specialty links."""
    return _CenterLinks(services, center)


def _service_names_linked(text, services, links=None):
    """HTML of `text` with every name of one of `services` linked to its page.

    A center's prose (lede, «what you can do here», facts, neighbors' tips)
    names its services inside sentences — «Sacar turno de ginecología o de
    odontología». Each whole-word mention of a name the center's services
    answer to (`_center_name_targets`: a service's own name, else its
    specialty), accent- and case-insensitive and with a plural ending,
    becomes a link (usability round 2026-11-27, finding 22; round 5, #33).
    The longest name wins. The rest of the text is escaped.

    The short name the listings show (a group's sub-type, «Adultos») is an
    ordinary word inside a sentence («vacunas para adultos mayores»), so it
    links only when it is the WHOLE text: the list item that is a service.

    `links` is the page's `_center_links(services)`; without it the table is
    built for this one text."""
    return (links if links is not None else _center_links(services)).html(text)


def _can_change_center(servicio):
    """True only when the catalogue contains a genuinely equivalent centre."""
    return bool(_equivalent_services(servicio))


def _equivalent_services(servicio):
    """The same service at OTHER centres: same mode, same age range, same
    name, same cluster when both have one: the wizard's «cambiar de centro»."""
    edad = servicio.get("edad") or {}
    firma_edad = (edad.get("min"), edad.get("max"))
    out = []
    for candidato in _services():
        c_edad = candidato.get("edad") or {}
        if candidato.get("id") == servicio.get("id"):
            continue
        if candidato.get("centro") == servicio.get("centro"):
            continue
        if candidato.get("modo") != servicio.get("modo"):
            continue
        if (c_edad.get("min"), c_edad.get("max")) != firma_edad:
            continue
        if site_base._norm_name(candidato.get("nombre")) != site_base._norm_name(servicio.get("nombre")):
            continue
        if (servicio.get("cluster") and candidato.get("cluster")
                and candidato.get("cluster") != servicio.get("cluster")):
            continue
        out.append(candidato)
    return out


def canonical_rows(kind):
    """The rows `pack_l10n.localize()` is handed for `kind`, WITHOUT
    localization — i.e. exactly the text the translation cache must be keyed
    on. The sweeps (scripts/translate_pack.py, translate_warmup.py) go through
    here rather than reading the pack files themselves.

    They used to read the raw JSON, and that produced a silent half-translated
    page: `_doctors()` rewrites "Clínica médica" to "Medicina general" before
    localizing, so the sweep cached a translation of the raw text and the
    render then looked it up by the hash of the rewritten text and missed
    (2026-08-04 — a specialty filter listing both "Cardiólogo" and
    "Cardiology"). One function, one answer, no drift."""
    if kind == "servicios":
        return _services(localize=False)
    if kind == "centros":
        return site_centers._centers(localize=False)
    if kind == "medicos":
        return _doctors(localize=False)
    if kind == "clusters":
        return data_packs.compose("clusters.json")
    if kind == "preparaciones":
        return _preparations(localize=False)
    if kind == "enlaces":
        return site_centers._links(localize=False)
    return []


def _clusters():
    """The directory's cluster catalog — a COMPOSABLE file (data_packs.py's
    compose registry, phase 3 2026-07-30): merged across the active pack
    chain by `id`, not a whole-file override — see data_packs.py's module
    docstring."""
    return pack_l10n.localize("clusters", data_packs.compose("clusters.json"))


def _doctors(localize=True):
    """The public site's doctors: the pack with the admin overlay, never a test
    doctor (catalog.is_test_doctor) — every list, count, search, page and slot
    pool of the patient site reads through here."""
    from app.patient_web import catalog
    d = site_base._load("medicos.json") or {}
    out = site_base._with_overlay("medicos", d.get("medicos", []))
    rows = [
        dict(m, especialidad="Medicina general")
        if str(m.get("especialidad") or "").strip().casefold() in ("clínica médica", "clinica medica")
        else m
        for m in out
        if not catalog.is_test_doctor(m)
    ]
    return pack_l10n.localize("medicos", rows) if localize else rows


def _professionals():
    """Doctors who are PEOPLE — what the directory, center/cluster pages and
    search show. The official spreadsheet carries role-rows ("Enfermería",
    "Técnico/a", "Administrativo.") flagged `rol:true` in medicos.json: their
    time windows still feed hours and appointments (_week_hours,
    _appointments_for_service), but they aren't a professional to list."""
    return [m for m in _doctors() if not m.get("rol")]


def _hospital_professionals():
    """`_professionals()` without the people of the animal centers: what a
    GENERAL list of the hospital's doctors shows (/doctors and its specialty
    filter, the home search). The veterinarian stays on the Zoonosis pages —
    the center's, its services', its section and her own (2026-11-27)."""
    from app.patient_web import catalog
    pros = _professionals()
    try:
        zoo = catalog.animal_center_slugs()
    except Exception:  # noqa: BLE001 — no catalog of centers: nothing to tell apart
        return pros
    return [m for m in pros if not catalog.is_animal_doctor(m, zoo)] if zoo else pros


def home_sections():
    """[(id, name)] of the `/d/<id>` pages the home's browse block links to,
    straight from the pack's cluster catalog: a cluster with at least one
    service or professional (the rule `_page_cluster` uses to serve it, so no
    link is a 404), plus `grupos`, whose page lists workshops of any cluster.
    Empty when the catalog cannot be read: the block then drops the column."""
    try:
        svs = _services()
        con_contenido = {s.get("cluster") for s in svs}
        con_contenido |= {cid for m in _professionals() for cid in _doctor_clusters(m)}
        con_contenido |= {"grupos" for s in svs if s.get("categoria") == "grupos"}
        hay_walkin = bool(_walkin_services())
        visibles = [c for c in _clusters()
                    if c.get("id") in con_contenido
                    or (c.get("kind") == _WALKIN_KIND and hay_walkin)]
        # The catch-all («Otras especialidades») closes the list here too,
        # even when a pack appends its own clusters after it.
        visibles.sort(key=lambda c: bool(c.get("catch_all")))
        return [(c["id"], c.get("nombre") or c["id"]) for c in visibles]
    except Exception:  # noqa: BLE001 — the home never fails for a link block
        return []


def _cluster_by_id(cid):
    for c in _clusters():
        if c.get("id") == cid:
            return c
    return None


# A cluster with `"kind": "walkin"` (clusters.json) is not a specialty: its
# page gathers every walk-in consultorio of the installation — no order, not
# booked on the web, first come first served — center by center, after the
# informational links it names in `"links"` (Pinamar's «Demanda espontánea»:
# Telemedicina first, press office 2026-10-22). Groups and workshops are
# walk-in too but have their own page (/d/grupos), so they stay out.
_WALKIN_KIND = "walkin"
_CSS_URL_RE = re.compile(r"^/[A-Za-z0-9/_.%=&?-]+$")


def _walkin_services():
    """Walk-in consultorios ordered by center (the pack's center order, the
    main hospital first) and then by name — «ordenados por efectores»."""
    orden = {c.get("slug"): i for i, c in enumerate(site_centers._centers()) if c.get("slug")}
    svs = [s for s in _services()
           if s.get("modo") == "walkin" and not admission_center(s)
           and s.get("categoria") != "grupos" and s.get("cluster") != "grupos"]
    return sorted(svs, key=lambda s: (orden.get(s.get("centro"), len(orden)),
                                      str(s.get("nombre") or "").lower()))


def _walkin_description(cl, fallback_key, fallback):
    """The one sentence that says what the walk-in cluster is for — the pack's
    own `descripcion` on the cluster (translatable, so another installation
    summarizes ITS services), else a generic line. The directory card and the
    cluster page read this same text."""
    own = str((cl or {}).get("descripcion") or "").strip()
    return own or i18n.t_or(fallback_key, fallback, i18n.active())


def _announcements():
    """Pack-authored notices attached to one or more services or clusters."""
    doc = site_base._load("announcements.json") or {}
    rows = doc.get("announcements", []) if isinstance(doc, dict) else []
    return [row for row in rows if isinstance(row, dict) and row.get("active", True)]


# The notices read once for one piece of work (a listing build, a chat tool
# call): None outside one, where every question reads the file itself.
_NOTICES = contextvars.ContextVar("turnos_notices_once", default=None)


def notices_once(fn):
    """Decorator: inside `fn` the pack's notices are read ONCE and every
    `service_announcements` asked without `rows` reads that list — a listing
    asks it for each row (and a study for each of its doors), a chat search
    for each result. Nested uses share the outermost read."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if _NOTICES.get() is not None:
            return fn(*args, **kwargs)
        token = _NOTICES.set(_announcements())
        try:
            return fn(*args, **kwargs)
        finally:
            _NOTICES.reset(token)
    return wrapper


def service_announcements(service, rows=None):
    """The active notices of one service: the pack's (by service or cluster) and its own inline one.
    `rows` lets a caller that checks many services read the pack's file once;
    without it, the list `notices_once` holds for the work in course, else the file."""
    sid = service.get("id")
    cluster = service.get("cluster")
    if rows is None:
        rows = _NOTICES.get()
    relevant = [row for row in (_announcements() if rows is None else rows)
                if sid in (row.get("service_ids") or [])
                or cluster in (row.get("cluster_ids") or [])]
    inline = service.get("announcement")
    if isinstance(inline, dict) and inline.get("active", True) and inline.get("body"):
        relevant.append(inline)
    return relevant


def notice_title(row):
    """The heading a notice is printed under: its own, else «Aviso importante»."""
    return str(row.get("title") or "").strip() or i18n.t_or(
        "service.announcement", "Aviso importante", i18n.active())


def service_notice(service):
    """`{"titulo", "texto"}` of the first notice the service's page opens with,
    None without one. A notice has no «unavailable» flag — it is a title and a
    text a person wrote — so whoever tells this service's hours away from its
    page (a listing row, the chat) says the notice's title WITH them, never
    instead of them: the row of a vaccine «temporalmente no disponible» read
    «Hoy de 9 a 13 — sin turno, por llegada» and nothing else (usability round
    26, J2). The page prints only a notice with a text, so only such a notice
    counts."""
    for row in service_announcements(service or {}):
        if row.get("body"):
            return {"titulo": notice_title(row), "texto": str(row.get("body"))}
    return None


def service_closure(service):
    """`{"titulo", "texto"}` of the notice that marks the service as TEMPORARILY
    NOT GIVEN, None otherwise. The ONE reader of that fact: a notice carries a
    structured `closed: true` (the pack's `announcements.json`, or the
    service's own inline notice from the panel's «Servicio cerrado
    temporalmente» box) — never the wording of its title. Same notices and the
    same «printed only with a text» rule as `service_notice`, so the page, the
    lists, the home, the chat and the desk all read one answer: no hours, no
    «Atiende ahora», no slot, only the notice."""
    for row in service_announcements(service or {}):
        if row.get("closed") and row.get("body"):
            return {"titulo": notice_title(row), "texto": str(row.get("body"))}
    return None


def closed_cell(service):
    """The listing cell of a service under a closing notice (`service_closure`),
    None when it is not: the notice's title and nothing else — no hours, no
    «Atiende ahora», no slot, no «Sacar turno». `kind` `cerrado` is neither
    walk-in nor request, so no engine folds it under «sin turno, por llegada»;
    both table engines print an unknown kind's `v` as plain text."""
    closure = service_closure(service)
    return {"v": closure["titulo"], "kind": "cerrado", "sort": "3"} if closure else None


_NO_APPOINTMENT_MODES = ("walkin", "walkin_con_orden")


def admission_center(s):
    """THE reader of a service's `turno_en_admision` (2026-11-16, the
    hospital's «Modalidades de turnos» paper): a service without web booking
    whose appointment is handed out at an admission desk, for another day —
    not «come in today». The field is `true` (the service's own center) or the
    id of the center whose desk gives the appointment. Returns that center, or
    None: only a no-appointment service has it, and same-day opening wins
    (there the visit IS today). It is a label, never a booking mode — nothing
    here offers an appointment."""
    if not isinstance(s, dict) or s.get("modo") not in _NO_APPOINTMENT_MODES:
        return None
    raw = s.get("turno_en_admision")
    if not raw or s.get("apertura_mismo_dia"):
        return None
    centers = site_centers._centers_by_slug()
    # A center id that names no center is not read as the service's own
    # desk: the field is ignored (the pack's data test and the validator
    # refuse it), never a wrong address.
    c = centers.get(raw) if isinstance(raw, str) else centers.get(s.get("centro"))
    return c if c and c.get("name") else None


def admission_desk(s, key="listing.next.admission", default="Pedí el turno en persona en {centro}"):
    """The admission desk of a service read by `admission_center`, in ONE
    lookup: (label «Pedí el turno en persona en <centro>», the center's name, the
    center's page). The page is where the patient finds the desk's address:
    the desk is often not where the service sees people (Fonoaudiología: seen
    at CAPS Ostende, appointment at CAPS Valeria del Mar), 2026-11-16.
    ('', '', '') when the service has none."""
    c = admission_center(s)
    if not c:
        return "", "", ""
    href = f'/center/{c["slug"]}' if c.get("slug") else ""
    return i18n.t_or(key, default, i18n.active(), centro=c["name"]), c["name"], href


def admission_label(s, key="listing.next.admission", default="Pedí el turno en persona en {centro}"):
    """«Pedí el turno en persona en <centro>» for a service read by `admission_center`, else ''."""
    return admission_desk(s, key, default)[0]


def admission_link(v, centro, href):
    """The escaped sentence `v` with the center's name inside it a link to
    `href`; just the escaped sentence when there is no link or the name is
    not in it (a translation that drops it). Twin of listing.mjs admisionText:
    the sentence stays ONE catalog entry, only the name is the link."""
    v = str(v or "")
    i = v.find(centro) if centro and href else -1
    if i < 0:
        return site_base._esc(v)
    return (site_base._esc(v[:i]) + f'<a class="stz-link" href="{site_base._esc(href)}">{site_base._esc(centro)}</a>'
            + site_base._esc(v[i + len(centro):]))


def admission_html(s, key="listing.next.admission", default="Pedí el turno en persona en {centro}"):
    """`admission_label` as HTML with the center's name a link to its page; ''
    when the service has no admission desk."""
    return admission_link(*admission_desk(s, key, default))


def requires_referral(modo):
    """THE referral rule of the public site (hr-patient review #5, 15.11): a
    service needs a medical order exactly when its mode ends in `_con_orden`.
    The listings, the doctors' «Orden» cell and the study pages all ask here,
    so a center, its doctors and its service page cannot disagree."""
    return str(modo or "").endswith("_con_orden")


def _preparations(localize=True):
    """The base JSON with the admin's overlay on top (same pattern as
    _centers()/_services()). With no database it returns the JSON alone:
    the service page never stops saying how to prepare because of a
    connection problem.

    `localize=False` is for the sweeps (`canonical_rows("preparaciones")`):
    they need the UNTRANSLATED rows, the same text the cache is keyed on —
    same reason `_services(localize=False)` exists (2026-08-04: this surface
    had no `pack_l10n.localize()` call at all, so "Cómo prepararte" stayed in
    Spanish on an English page no matter how many languages were enabled)."""
    base = site_base._load("estudios-preparacion.json") or {}
    base = base.get("estudios", []) if isinstance(base, dict) else []
    rows = site_base._with_overlay("preparaciones", base)
    return site_identity.expand(pack_l10n.localize("preparaciones", rows)) if localize else rows
_SEX_F = ("obstetric", "gineco", "mama", "mamografia", "papanicolaou", "colposcop",
           "embarazo", "prenatal")
# Abbreviations, as whole words: «ive» is no part of «Nivel de glucosa».
_SEX_F_WORDS = ("ive", "ile", "pap")
_SEX_M = ("prostat",)


def name_words(norm):
    """The words of a normalized name, punctuation dropped: «Radiología (Rx)»
    and «TAC/RMN» carry their abbreviations as whole words."""
    return set(re.findall(r"[a-z0-9]+", norm or ""))


def _sex_of(norm):
    if any(k in norm for k in _SEX_F) or name_words(norm).intersection(_SEX_F_WORDS):
        return "F"
    if any(k in norm for k in _SEX_M):
        return "M"
    return None


def pack_language_names():
    """{service id: its PACK-LANGUAGE name} — what the name-stem rules below
    must read: a listing row's `nombre` arrives translated."""
    return {r.get("id"): r.get("nombre") or "" for r in canonical_rows("servicios")}


def in_pack_language(s, names=None):
    """The service row `s` with its PACK-LANGUAGE name (itself when the pack has none)."""
    name = (pack_language_names() if names is None else names).get(s.get("id"))
    return dict(s, nombre=name) if name else s


def _study_sex(nombre):
    """Study's sex restriction: 'F', 'M', or None (for everyone). Asked of
    the PACK-LANGUAGE name."""
    return _sex_of(site_base._norm_name(nombre))


def _study_audience(group):
    """'ninos' | 'adultos' | 'todos' for a group of services of the same study."""
    t = " ".join(site_base._norm_name(s.get("nombre")) for s in group)
    if any(k in t for k in ("infantil", "pediatr", "neonat", "nino", "del nino")):
        return "ninos"
    # reproductive / sex-restricted studies are inherently adult-only
    if _sex_of(t):
        return "adultos"
    edades = [s.get("edad") or {} for s in group]
    maxs = [e.get("max") for e in edades if e.get("max") is not None]
    mins = [e.get("min") for e in edades if e.get("min") is not None]
    if maxs and max(maxs) <= _CHILD_AGE_MAX:
        return "ninos"
    if mins and min(mins) >= 18:
        return "adultos"
    return "todos"


# The oldest age a children's service sees when it names no limit of its
# own: the packs give Pediatría `edad.max` 15. A patient of this age or
# younger is a child; an adults' service with no limit of its own starts one
# year later, so no age is both.
_CHILD_AGE_MAX = 15


def service_admits(svc, sexo, edad):
    """Whether service `svc` sees a patient of `sexo` ('F'/'M') and `edad`
    (whole years): the one rule for «who is this service for», read from the
    service's own `edad` range, the sex its name implies (`_study_sex`) and
    its audience (`_study_audience`: children's services see children,
    reproductive ones adults) — what the public listings show as the study's
    `sexo`/`publico`. The booking POST enforces only the pack's own range
    (`booking_create._out_of_range`); this adds the sex and audience the
    listings already state. Reads the UNTRANSLATED pack row — the name
    stems are Spanish. Unknown sex or age never excludes anybody."""
    edad_cfg = svc.get("edad") or {}
    mn, mx = edad_cfg.get("min"), edad_cfg.get("max")
    publico = _study_audience([svc])
    if publico == "ninos" and mx is None:
        mx = _CHILD_AGE_MAX
    if publico == "adultos" and mn is None:
        mn = _CHILD_AGE_MAX + 1
    restriccion = _study_sex(svc.get("nombre"))
    if restriccion and sexo and str(sexo).upper()[:1] != restriccion:
        return False
    if edad is None:
        return True
    return not ((mn is not None and edad < mn) or (mx is not None and edad > mx))


def room_entries():
    """[(cache_key, name)] for the sweeps: every named room of the pack's
    services, once (numbered rooms take the catalog label instead)."""
    out, seen = [], set()
    for s in canonical_rows("servicios") or []:
        v = site_centers._bare_room((s or {}).get("consultorio"))
        if v and not v[:1].isdigit() and v not in seen:
            seen.add(v)
            out.append((site_centers._room_key(v), v))
    return out
