"""test_center_service_links.py — a center page never names one of its services as bare text.

Usability round 2026-11-27, finding 22: an elderly visitor read on a CAPS page
«Sacar turno de ginecología o de odontología» and «Vacunatorio» as plain text and
could not get from there to the service. Every place of a center page that names
one of that center's services — the lede, the «what you can do here» bullets, the
facts, the neighbors' tips and the listings — is a link to the service's page
(`/service/<id>`). The server-rendered HTML (what a visitor without JS gets, and
what the JS listing takes over) is what is checked, for every center of the
default pack and, where it is configured, of the reference pack.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_center_service_links.py
"""
import html.parser
import json
import re
import unicodedata
import unittest
from unittest import mock

from app.core import format
from app.core import i18n
from app.patient_web import site_catalog, site_centers, site_page_centers
from _packtest import reference_pack_case


def _fold(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().split())


class _Page(html.parser.HTMLParser):
    """Text of <main> outside links, and every link with its text.

    Skipped: scripts and styles; the site chrome; the listings' own filter controls and area
    column (they name an AREA, which is not a service); the neighbors' quotes
    (a quotation stays what the neighbor wrote)."""

    _SKIP_CLASSES = ("lst-col-area", "lst-tools", "quotes")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth_main = 0
        self.skip = []
        self.anchor = None
        self.bare = []
        self.links = []
        self._stack = []

    def handle_starttag(self, tag, attrs):
        if tag in ("br", "img", "input", "link", "meta", "source", "hr"):
            return
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        # the site footer («Urgencias: 107») is the same on every page, not the center's
        # nor is the title: a center named after its specialty («Zoonosis Sampleton») is itself
        skipping = (tag in ("script", "style", "select", "footer", "nav", "h1")
                    or any(c in cls for c in self._SKIP_CLASSES))
        self._stack.append((tag, skipping))
        if skipping:
            self.skip.append(tag)
        if tag == "main":
            self.depth_main += 1
        if tag == "a":
            self.anchor = [a.get("href") or "", ""]

    def handle_endtag(self, tag):
        while self._stack:
            t, skipping = self._stack.pop()
            if skipping and self.skip:
                self.skip.pop()
            if t == "main":
                self.depth_main -= 1
            if t == "a" and self.anchor is not None:
                self.links.append(tuple(self.anchor))
                self.anchor = None
            if t == tag:
                break

    def handle_data(self, data):
        if not self.depth_main or self.skip or not data.strip():
            return
        if self.anchor is not None:
            self.anchor[1] += data
        else:
            self.bare.append(data)


def _mentions(text, name):
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?:e?s)?(?!\w)", _fold(text))


def _names(svs):
    """{folded name: target} of the center's services that a sentence can name.

    A service's own full public name → its id (a name two services share is
    ambiguous: no link is owed). Every other name the center's services answer
    to opens the specialty's page, "d:<cluster>", where the real names are:
    the name of a specialty page (a cluster, never the catch-all), of a group
    of services («Odontología» over «Odontología general» and «Urgencias
    odontológicas», usability round 5, #33) and of a specialty of the catalog
    that a service's name or group mentions as whole words — when those
    services sit in ONE specialty page. A compound name whose parts are each a
    service of the center («Ginecología y obstetricia») owes the two exact
    links, not one. The short name a listing shows (a group's sub-type,
    «Adultos») is an ordinary word in prose."""
    def put(table, n, s):
        if len(n) >= 3:
            table.setdefault(n, {})[s["id"]] = s

    full, by_cluster, groups, specialties = {}, {}, {}, {}
    clusters = {c["id"]: c for c in site_catalog._clusters() if c.get("id") and not c.get("catch_all")}
    for s in svs:
        put(full, _fold(s.get("nombre")), s)
        put(groups, _fold(s.get("grupo")), s)
        if s.get("cluster") in clusters:
            put(by_cluster, _fold(clusters[s["cluster"]].get("nombre")), s)
    for name in site_catalog._specialty_names():
        for s in svs:
            if _mentions(s.get("nombre"), _fold(name)) or _mentions(s.get("grupo"), _fold(name)):
                put(specialties, _fold(name), s)
    out = {n: (next(iter(f)) if len(f) == 1 else None) for n, f in full.items()}
    for level in (by_cluster, groups, specialties):
        for n, found in level.items():
            cids = {s.get("cluster") for s in found.values()}
            if n not in out:
                out[n] = "d:" + next(iter(cids)) if len(cids) == 1 and cids <= set(clusters) else None
    for n in list(out):
        parts = [p for p in re.split(r"\s*[,/]\s*|\s+(?:y|e|o)\s+", n) if p]
        if n not in full and len(parts) > 1 and all(len(full.get(p, ())) == 1 for p in parts):
            del out[n]
    return {n: t for n, t in out.items() if t}


class _CenterLinks:
    def _check_every_center(self):
        tok = i18n.bind_lang("es")[1]
        self.addCleanup(i18n.unbind, tok)
        checked = 0
        for c in site_centers._centers():
            page = site_page_centers._page_center(c["slug"])
            if page is None:
                continue
            checked += 1
            src = page.decode()
            svs = [s for s in site_catalog._services() if s.get("centro") == c["slug"]]
            ids = {s["id"] for s in svs}
            names = _names(svs)
            p = _Page()
            p.feed(src)
            with self.subTest(center=c["slug"]):
                for text in p.bare:
                    for n in names:
                        self.assertFalse(
                            _mentions(text, n),
                            f"{c['slug']}: «{n}» is bare text in «{text.strip()[:120]}»")
                hrefs = {h for h, _ in p.links}
                for raw in re.findall(r'<script type="application/json" class="lst-data">(.*?)</script>', src, re.S):
                    for r in json.loads(raw.replace("\\u003c", "<")).get("rows", []):
                        if str(r.get("href", "")).startswith("/service/"):
                            self.assertIn(r["href"], hrefs)
                for h, text in p.links:
                    m = re.fullmatch(r"/service/([^/?#]+)", h)
                    if m and not names.get(_fold(text), "d:").startswith("d:"):
                        # a link that carries one of the center's service names opens THAT service
                        self.assertEqual(m.group(1), names[_fold(text)], h)
                        self.assertIn(m.group(1), ids)
                    d = re.fullmatch(r"/d/([^/?#]+)(?:\?center=([^&#]*))?", h)
                    if d and _fold(text) in names and names[_fold(text)].startswith("d:"):
                        # a group of several of the center's services opens their
                        # specialty, this center's offers first (round 6, #39)
                        self.assertEqual("d:" + d.group(1), names[_fold(text)], h)
                        self.assertEqual(d.group(2), c["slug"], h)
        self.assertGreater(checked, 1)


class TestDefaultPackCenterPagesLinkTheirServices(_CenterLinks, unittest.TestCase):
    def test_every_service_named_on_a_center_page_is_a_link(self):
        self._check_every_center()

    def _a_center(self):
        tok = i18n.bind_lang("es")[1]
        self.addCleanup(i18n.unbind, tok)
        return next(c["slug"] for c in site_centers._centers()
                    if any(s.get("centro") == c["slug"] for s in site_catalog._services()))

    def test_a_center_page_builds_its_links_table_once(self):
        slug = self._a_center()
        with mock.patch.object(site_catalog, "_center_name_targets",
                               wraps=site_catalog._center_name_targets) as built:
            self.assertIsNotNone(site_page_centers._page_center(slug))
        self.assertEqual(built.call_count, 1)

    def test_a_center_page_never_fails_for_its_links(self):
        slug = self._a_center()
        with mock.patch.object(site_catalog, "_center_name_targets", side_effect=RuntimeError("boom")):
            page = site_page_centers._page_center(slug)
        self.assertIsNotNone(page)
        self.assertIn("<h1", page.decode())


@reference_pack_case
class TestReferencePackCenterPagesLinkTheirServices(_CenterLinks, unittest.TestCase):
    def test_every_service_named_on_a_center_page_is_a_link(self):
        self._check_every_center()


class TestLinkServiceNames(unittest.TestCase):
    """The helper that turns a sentence into text with its services linked."""

    SVS = [
        {"id": "gine", "nombre": "Ginecología", "centro": "c"},
        {"id": "odo", "nombre": "Odontología", "centro": "c"},
        {"id": "rx", "nombre": "Radiografía", "centro": "c"},
        {"id": "go", "nombre": "Ginecología y Obstetricia", "centro": "c"},
        {"id": "vac-1", "nombre": "Vacunatorio", "centro": "c"},
        {"id": "vac-2", "nombre": "Vacunatorio", "centro": "c"},
    ]

    def test_names_inside_a_sentence_become_links(self):
        out = site_catalog._service_names_linked("Sacar turno de ginecología o de odontología", self.SVS)
        self.assertEqual(
            out, 'Sacar turno de <a href="/service/gine">ginecología</a> o de '
                 '<a href="/service/odo">odontología</a>')

    def test_the_longest_name_wins_and_plurals_match(self):
        out = site_catalog._service_names_linked("Ginecología y obstetricia, radiografías", self.SVS)
        self.assertEqual(out, '<a href="/service/go">Ginecología y obstetricia</a>, '
                              '<a href="/service/rx">radiografías</a>')

    def test_an_ambiguous_name_and_a_part_of_a_word_stay_text(self):
        self.assertEqual(site_catalog._service_names_linked("Vacunatorio", self.SVS), "Vacunatorio")
        self.assertEqual(site_catalog._service_names_linked("Radiografíazo <b>", self.SVS),
                         "Radiografíazo &lt;b&gt;")

    GROUPED = SVS + [
        {"id": "mg-ad", "nombre": "Medicina General - Adultos", "grupo": "Medicina General",
         "variante": "Adultos", "centro": "c"},
        {"id": "mg-ni", "nombre": "Medicina General - Niños", "grupo": "Medicina General",
         "variante": "Niños", "centro": "c"},
    ]

    def test_a_short_name_is_an_ordinary_word_inside_a_sentence(self):
        self.assertEqual(format.service_short_names(self.GROUPED)["mg-ad"], "Adultos")
        for prose in ("Vacunas para adultos mayores", "Atención de niños y adultos, sin turno"):
            with self.subTest(prose=prose):
                self.assertEqual(site_catalog._service_names_linked(prose, self.GROUPED), prose)
        # the full public name still links there
        self.assertEqual(
            site_catalog._service_names_linked("Turnos de medicina general - adultos por la tarde", self.GROUPED),
            'Turnos de <a href="/service/mg-ad">medicina general - adultos</a> por la tarde')

    def test_the_list_item_that_is_a_service_links_by_its_short_name(self):
        self.assertEqual(site_catalog._service_names_linked("Adultos", self.GROUPED),
                         '<a href="/service/mg-ad">Adultos</a>')
        self.assertEqual(site_catalog._service_names_linked(" odontología ", self.GROUPED),
                         '<a href="/service/odo"> odontología </a>')

    # Usability round 5, #33: Riverside's «odontología» stayed text next to
    # linked «pediatría» because no service is NAMED «Odontología» — it is the
    # group of «Odontología general» and «Urgencias odontológicas». A name is
    # resolved in the CENTER's context: full name, then group, then specialty.
    CLUSTERS = [{"id": "odontologia", "nombre": "Odontología"},
                {"id": "salud-mental", "nombre": "Salud mental"},
                {"id": "clinica", "nombre": "Clínica y medicina general"},
                {"id": "otras", "nombre": "Otras especialidades", "catch_all": True}]
    SPECIALTIES = ["Odontología", "Psicología", "Psicología infantil", "Enfermería", "Medicina general"]
    CENTER = [
        {"id": "odo-gral", "nombre": "Odontología general", "grupo": "Odontología", "cluster": "odontologia"},
        {"id": "odo-urg", "nombre": "Urgencias odontológicas", "grupo": "Odontología", "variante": "Urgencias",
         "cluster": "odontologia"},
        {"id": "psico", "nombre": "Psicología adultos", "cluster": "salud-mental"},
        {"id": "psiq", "nombre": "Psiquiatría infantil", "cluster": "salud-mental"},
        {"id": "mg", "nombre": "Medicina general", "cluster": "clinica"},
        {"id": "mg-dem", "nombre": "Demanda espontánea", "grupo": "Medicina general", "cluster": "clinica"},
        {"id": "mix-1", "nombre": "Consultorio A", "grupo": "Consultorios", "cluster": "clinica"},
        {"id": "mix-2", "nombre": "Consultorio B", "grupo": "Consultorios", "cluster": "otras"},
    ]

    def _linked(self, text, services=None):
        with mock.patch.object(site_catalog, "_clusters", return_value=self.CLUSTERS), \
                mock.patch.object(site_catalog, "_specialty_names", return_value=self.SPECIALTIES):
            return site_catalog._service_names_linked(text, self.CENTER if services is None else services)

    def test_a_group_of_several_services_links_to_their_specialty_page(self):
        self.assertEqual(
            self._linked("Sacar turno de ginecología o de odontología"),
            'Sacar turno de ginecología o de <a href="/d/odontologia">odontología</a>')

    # Review of round 5: a bare specialty word linked to whichever single
    # service merely CONTAINED it («Enfermería de lunes a domingo» → «Enfermería
    # - control de presión arterial», «nutrición» → «Nutrición infantil»). The
    # word opens a service only when that is the service's own name; otherwise
    # the specialty's page, where the patient sees the real names.
    def test_a_group_of_one_service_named_otherwise_links_to_the_specialty_page(self):
        svs = [s for s in self.CENTER if s["id"] != "odo-urg"]
        self.assertEqual(self._linked("Odontología", svs), '<a href="/d/odontologia">Odontología</a>')

    def test_a_specialty_a_service_merely_contains_links_to_the_specialty_page(self):
        self.assertEqual(self._linked("Atención de psicología y vacunas"),
                         'Atención de <a href="/d/salud-mental">psicología</a> y vacunas')
        svs = self.CENTER + [
            {"id": "enf", "nombre": "Enfermería - control de presión arterial", "cluster": "clinica"},
            {"id": "nutri", "nombre": "Nutrición infantil", "cluster": "endocrino"}]
        clusters = self.CLUSTERS + [{"id": "endocrino", "nombre": "Endocrinología, diabetes y nutrición"}]
        with mock.patch.object(site_catalog, "_clusters", return_value=clusters), \
                mock.patch.object(site_catalog, "_specialty_names",
                                  return_value=self.SPECIALTIES + ["Nutrición"]):
            self.assertEqual(
                site_catalog._service_names_linked("Enfermería de lunes a domingo", svs),
                '<a href="/d/clinica">Enfermería</a> de lunes a domingo')
            self.assertEqual(
                site_catalog._service_names_linked("Consultas de nutrición", svs),
                'Consultas de <a href="/d/endocrino">nutrición</a>')
            # the service's own name still opens the service
            self.assertEqual(
                site_catalog._service_names_linked("Nutrición infantil los martes", svs),
                '<a href="/service/nutri">Nutrición infantil</a> los martes')

    GINE = [{"id": "gineco", "nombre": "Ginecología y obstetricia"},
            {"id": "trauma-kine", "nombre": "Traumatología y kinesiología"}]

    def _gine(self, text, services):
        with mock.patch.object(site_catalog, "_clusters", return_value=self.GINE), \
                mock.patch.object(site_catalog, "_specialty_names",
                                  return_value=["Ginecología", "Obstetricia", "Ginecología y obstetricia",
                                                "Traumatología", "Kinesiología", "Odontología",
                                                "Psicología"]):
            return site_catalog._service_names_linked(text, services)

    def test_a_compound_specialty_page_name_never_links_to_a_single_service(self):
        svs = [{"id": "kine", "nombre": "Kinesiología motora", "cluster": "trauma-kine"}]
        self.assertEqual(self._gine("Traumatología y kinesiología con orden", svs),
                         '<a href="/d/trauma-kine">Traumatología y kinesiología</a> con orden')
        svs = [{"id": "gine", "nombre": "Ginecología", "cluster": "gineco"}]
        self.assertEqual(self._gine("Ginecología y obstetricia", svs),
                         '<a href="/d/gineco">Ginecología y obstetricia</a>')

    def test_a_compound_name_does_not_swallow_the_two_exact_services(self):
        svs = [{"id": "gine", "nombre": "Ginecología", "cluster": "gineco"},
               {"id": "obs", "nombre": "Obstetricia", "cluster": "gineco"}]
        self.assertEqual(
            self._gine("Turnos de ginecología y obstetricia", svs),
            'Turnos de <a href="/service/gine">ginecología</a> y <a href="/service/obs">obstetricia</a>')

    def test_a_services_unique_short_name_wins_for_a_whole_text_bullet(self):
        svs = [{"id": "sm-psi", "nombre": "Salud mental - Psicología", "grupo": "Salud mental",
                "variante": "Psicología", "cluster": "salud-mental"},
               {"id": "sm-adm", "nombre": "Salud mental - Admisión", "grupo": "Salud mental",
                "variante": "Admisión", "cluster": "salud-mental"}]
        self.assertEqual(format.service_short_names(svs)["sm-psi"], "Psicología")
        self.assertEqual(self._linked("Psicología", svs), '<a href="/service/sm-psi">Psicología</a>')
        # inside a sentence it is the specialty, not that one service
        self.assertEqual(self._linked("Turnos de psicología", svs),
                         'Turnos de <a href="/d/salud-mental">psicología</a>')

    def test_a_specialty_is_found_at_the_same_word_boundaries_as_prose(self):
        for nombre, word, cid in (("Odontología, urgencias", "odontología", "odontologia"),
                                  ("Ginecología/Obstetricia", "obstetricia", "gineco"),
                                  ("Psicología (adultos)", "psicología", "salud-mental")):
            with self.subTest(nombre=nombre):
                svs = [{"id": "x", "nombre": nombre, "cluster": cid}]
                clusters = self.CLUSTERS + self.GINE
                with mock.patch.object(site_catalog, "_clusters", return_value=clusters), \
                        mock.patch.object(site_catalog, "_specialty_names",
                                          return_value=["Odontología", "Obstetricia", "Psicología"]):
                    self.assertEqual(site_catalog._service_names_linked(f"Turnos de {word}", svs),
                                     f'Turnos de <a href="/d/{cid}">{word}</a>')

    def test_a_cluster_catalog_that_cannot_be_read_leaves_plain_text(self):
        with mock.patch.object(site_catalog, "_clusters", side_effect=RuntimeError("no catalog")), \
                mock.patch.object(site_catalog, "_specialty_names", return_value=self.SPECIALTIES):
            self.assertEqual(site_catalog._service_names_linked("Turnos de odontología", self.CENTER),
                             "Turnos de odontología")
            # a service's own name needs no catalog
            self.assertEqual(site_catalog._service_names_linked("Medicina general", self.CENTER),
                             '<a href="/service/mg">Medicina general</a>')

    def test_one_table_serves_every_text_of_a_page(self):
        with mock.patch.object(site_catalog, "_clusters", return_value=self.CLUSTERS), \
                mock.patch.object(site_catalog, "_specialty_names", return_value=self.SPECIALTIES), \
                mock.patch.object(site_catalog, "_center_name_targets",
                                  wraps=site_catalog._center_name_targets) as built:
            links = site_catalog._center_links(self.CENTER)
            for text in ("Turnos de odontología", "Medicina general", "Salud mental"):
                site_catalog._service_names_linked(text, self.CENTER, links)
            self.assertEqual(built.call_count, 1)
            self.assertEqual(site_catalog._service_names_linked("Turnos de odontología", self.CENTER, links),
                             'Turnos de <a href="/d/odontologia">odontología</a>')

    # Usability round 6, #39: a specialty opened from a center page lists that
    # center's offers first, so the center's table carries who sent the visitor.
    def test_a_center_pages_specialty_link_carries_the_center(self):
        with mock.patch.object(site_catalog, "_clusters", return_value=self.CLUSTERS), \
                mock.patch.object(site_catalog, "_specialty_names", return_value=self.SPECIALTIES):
            links = site_catalog._center_links(self.CENTER, center="caps-valeria")
            self.assertEqual(site_catalog._service_names_linked("Turnos de odontología", self.CENTER, links),
                             'Turnos de <a href="/d/odontologia?center=caps-valeria">odontología</a>')
            # a service's own page has no list to reorder
            self.assertEqual(site_catalog._service_names_linked("Medicina general", self.CENTER, links),
                             '<a href="/service/mg">Medicina general</a>')

    def test_a_specialty_page_name_links_to_that_page(self):
        self.assertEqual(self._linked("Acompañamiento en salud mental"),
                         'Acompañamiento en <a href="/d/salud-mental">salud mental</a>')

    def test_the_full_name_wins_over_a_group_of_the_same_name(self):
        self.assertEqual(self._linked("Medicina general sin turno"),
                         '<a href="/service/mg">Medicina general</a> sin turno')

    def test_what_names_no_service_of_this_center_stays_text(self):
        for prose in ("Enfermería de lunes a domingo", "Consultorios", "Vacunas para adultos mayores",
                      "Otras especialidades"):
            with self.subTest(prose=prose):
                self.assertEqual(self._linked(prose), prose)

    def test_the_url_comes_from_the_one_helper(self):
        self.assertEqual(site_catalog._service_href({"id": "a b"}), "/service/a%20b")

    def test_the_specialty_names_come_from_the_real_catalog(self):
        names = site_catalog._specialty_names()
        self.assertIn("Odontología", names)
        self.assertIn("Psicología", names)


class TestJobBulletsLinkByTheirServiceReference(unittest.TestCase):
    """Usability round 6 (2026-11-27), #44: a «what you can do here» bullet that
    names its service in other words («Atenderte en la guardia») links through
    the service id the pack keeps beside it (`jobs_servicios`, one entry per
    job, an id or null), so the link works in every language; free-text
    matching is not widened."""

    SVS = [
        {"id": "guardia-h", "nombre": "Guardia", "centro": "h"},
        {"id": "gine", "nombre": "Ginecología", "centro": "h"},
        {"id": "odo", "nombre": "Odontología", "centro": "h"},
    ]

    def _facts(self, c):
        return site_page_centers._center_facts_html(c, self.SVS, {}, "")

    def test_a_referenced_bullet_links_whole_to_its_service(self):
        out = self._facts({"jobs": ["Atenderte cuando no da para esperar"],
                           "jobs_servicios": ["guardia-h"]})
        self.assertIn('<li><a href="/service/guardia-h">Atenderte cuando no da para esperar</a></li>', out)

    def test_without_a_reference_the_bullet_keeps_the_name_matching(self):
        out = self._facts({"jobs": ["Sacar turno de ginecología o de odontología", "Ver a un especialista"],
                           "jobs_servicios": [None, None]})
        self.assertIn('<a href="/service/gine">ginecología</a>', out)
        self.assertIn("<li>Ver a un especialista</li>", out)

    def test_a_foreign_or_missing_reference_falls_back(self):
        for refs in (["otro-centro"], [], "guardia-h", None, [7], ["guardia-h", "gine"]):
            with self.subTest(refs=refs):
                out = self._facts({"jobs": ["Atenderte cuando no da para esperar"], "jobs_servicios": refs})
                self.assertIn("<li>Atenderte cuando no da para esperar</li>", out)

    def test_the_reference_survives_a_translated_bullet(self):
        out = self._facts({"jobs": ["Get seen at the emergency room <now>"], "jobs_servicios": ["guardia-h"]})
        self.assertIn('<a href="/service/guardia-h">Get seen at the emergency room &lt;now&gt;</a>', out)


class TestJobReferencesNeverShift(unittest.TestCase):
    """`jobs_servicios` runs parallel to `jobs`. The panel rewrites the bullets
    from a textarea: on save a reference follows its bullet's TEXT, and a page
    whose two lists differ in length draws no reference at all."""

    PRIOR = {"jobs": ["Guardia ya", "Sacar turno", "Vacunarte"], "jobs_servicios": ["guardia-h", None, "vac-h"]}

    def _realigned(self, jobs, prior=None):
        from app.patient_web import catalog
        doc = catalog.realign_job_refs({"jobs": jobs, "jobs_servicios": ["guardia-h", None, "vac-h"]},
                                       self.PRIOR if prior is None else prior)
        return doc.get("jobs_servicios")

    def test_a_new_first_line_shifts_no_reference(self):
        self.assertEqual(self._realigned(["Nuevo", "Guardia ya", "Sacar turno", "Vacunarte"]),
                         [None, "guardia-h", None, "vac-h"])

    def test_a_removed_bullet_takes_its_reference(self):
        self.assertEqual(self._realigned(["Sacar turno", "Vacunarte"]), [None, "vac-h"])
        self.assertIsNone(self._realigned(["Sacar turno"]))

    def test_a_reorder_keeps_each_reference_with_its_text(self):
        self.assertEqual(self._realigned(["Vacunarte", "Sacar turno", "Guardia ya"]), ["vac-h", None, "guardia-h"])

    def test_an_edited_bullet_has_no_reference(self):
        self.assertEqual(self._realigned(["Guardia hoy", "Sacar turno", "Vacunarte"]), [None, None, "vac-h"])

    def test_a_prior_out_of_step_gives_no_reference(self):
        self.assertIsNone(self._realigned(["Guardia ya"], {"jobs": ["Guardia ya", "x"], "jobs_servicios": ["guardia-h"]}))
        self.assertIsNone(self._realigned(["Guardia ya"], {}))

    def test_the_validator_drops_a_blank_line_with_its_reference(self):
        from app.patient_web import catalog
        doc, err = catalog._validate_center({"name": "X", "jobs": ["Guardia ya", " ", "Vacunarte"],
                                             "jobs_servicios": ["guardia-h", "otro", "vac-h"]}, True)
        self.assertIsNone(err)
        self.assertEqual((doc["jobs"], doc["jobs_servicios"]), (["Guardia ya", "Vacunarte"], ["guardia-h", "vac-h"]))

    def test_the_validator_drops_a_list_of_another_length(self):
        from app.patient_web import catalog
        for refs in (["guardia-h"], ["a", "b", "c"], "guardia-h", [None, None]):
            with self.subTest(refs=refs):
                doc, err = catalog._validate_center({"name": "X", "jobs": ["Guardia ya", "Vacunarte"],
                                                     "jobs_servicios": refs}, True)
                self.assertIsNone(err)
                self.assertNotIn("jobs_servicios", doc)
        doc, _ = catalog._validate_center({"name": "X", "jobs_servicios": ["guardia-h"]}, True)
        self.assertNotIn("jobs_servicios", doc)

    def test_a_page_with_lists_out_of_step_draws_no_reference(self):
        svs = TestJobBulletsLinkByTheirServiceReference.SVS
        for refs in (["guardia-h"], ["guardia-h", "gine", "odo"]):
            with self.subTest(refs=refs):
                out = site_page_centers._center_facts_html(
                    {"jobs": ["Una cosa nueva", "Atenderte cuando no da para esperar"], "jobs_servicios": refs},
                    svs, {}, "")
                self.assertNotIn("<a ", out)


class TestExamplePackJobReferences(unittest.TestCase):
    """Every reference in the default (example) pack names a service of its
    own center, and the list is as long as the jobs it annotates."""

    def test_every_reference_is_a_service_of_that_center(self):
        by_center = {}
        for s in site_catalog._services():
            by_center.setdefault(s.get("centro"), set()).add(s.get("id"))
        seen = 0
        for c in site_centers._centers_by_slug().values():
            refs = c.get("jobs_servicios")
            if refs is None:
                continue
            with self.subTest(center=c.get("slug")):
                self.assertEqual(len(refs), len(c.get("jobs") or []))
                for ref in refs:
                    if ref is not None:
                        seen += 1
                        self.assertIn(ref, by_center.get(c.get("slug"), set()))
        self.assertGreater(seen, 10)

    def test_the_hospital_page_links_its_guardia_bullet(self):
        page = site_page_centers._page_center("sampleton-hospital").decode()
        self.assertIn('<a href="/service/guardia-sampleton-hospital">Atenderte en la guardia</a>', page)


if __name__ == "__main__":
    unittest.main()
