"""test_listado_consistencia.py — canonical column-registry consistency
(site_listing._COL_PRESETS/_COL_ORDER/_cols) across every patient-site
listing surface, clean-title linting for webdata/servicios.json, and the exact
invariant that first-party JS/CSS never uses a manual `?v=` URL.

Run: python3 -m unittest discover -s tests -p "test_listado_consistencia.py"

No database or network: operates on webdata/*.json and renders patient_web/site_*.py
pages (the same pattern as test_estudios_tabla.py: extract the JSON from
<script class="lst-data">).
"""
import json
import os
import re
import unittest

from app.core import format
from app.core import i18n
from app.patient_web import (
    site_availability,
    site_base,
    site_catalog,
    site_centers,
    site_listing,
    site_page_centers,
    site_page_doctors,
    site_studies,
)
from app.core import sitedata
from _packtest import reference_pack_case, reference_pack_test

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


def _payloads(html):
    """Todos los <script type="application/json" class="lst-data">…</script> de
    una página (puede haber más de uno: médicos + servicios en /center/<slug>)."""
    out = []
    for raw in re.findall(
        r'<script type="application/json" class="lst-data">(.*?)</script>', html, re.S
    ):
        out.append(json.loads(raw.replace("\\u003c", "<")))
    return out


def _col_name(col):
    """Encuentra a qué clave del registro (_COL_PRESETS) corresponde una columna
    ya expandida, matcheando tipo+dato+label (una columna de una sola clave del
    registro nunca cambia esos tres campos, sólo hideSm/right puntuales)."""
    for name, spec in site_listing._COL_PRESETS.items():
        if col.get("t") == spec["t"] and col.get("key") == spec["key"] and col.get("label") == spec["label"]:
            return name
    return None


class TestOrdenCanonico(unittest.TestCase):
    """Cada página que usa el registro (_cols) debe emitir sus columnas en el
    orden canónico entidad-primero (responsable del producto, 2026-07-12 — revoca la columna
    "Turno" separada): entidad · contexto · centro · Orden · Próxima
    disponibilidad — sin importar en qué orden se pidieron las claves."""

    _ENTIDADES = ("servicio", "estudio", "medico")

    def _check(self, html, contexto):
        payloads = _payloads(html)
        self.assertTrue(payloads, f"{contexto}: no se encontró ningún listado")
        for p in payloads:
            cols = p["cols"]
            names = [_col_name(c) for c in cols]
            self.assertNotIn(None, names, f"{contexto}: columna no trazable al registro: {cols}")
            ranks = [site_listing._COL_ORDER.index(n) for n in names]
            self.assertEqual(ranks, sorted(ranks),
                             f"{contexto}: columnas fuera de orden canónico: {names}")
            # entidad-primero: si hay entidad, va en la PRIMERA columna
            ent = [n for n in names if n in self._ENTIDADES]
            if ent:
                self.assertEqual(names[0], ent[0],
                                 f"{contexto}: la entidad no es la primera columna: {names}")
            # orden + próxima disponibilidad siempre juntas y en ese orden
            if "orden" in names and "proximo" in names:
                self.assertEqual(names.index("orden") + 1, names.index("proximo"),
                                 f"{contexto}: orden y próxima no están juntas: {names}")
            # la fusión: no existe columna "go" ni "turno" en ninguna tabla
            self.assertNotIn("go", [c.get("t") for c in cols],
                             f"{contexto}: sobrevive una columna 'go': {cols}")
            self.assertNotIn("turno", names, f"{contexto}: sobrevive la columna 'turno': {names}")

    def test_medicos(self):
        html = site_page_doctors._page_doctors().decode("utf-8")
        self._check(html, "/doctors")

    @reference_pack_test
    def test_centro_con_medicos_y_servicios(self):
        html = site_page_centers._page_center("caps-ostende").decode("utf-8")
        self._check(html, "/center/caps-ostende")

    def test_cluster_nombres_distintos(self):
        # "clinica": Medicina general + Trabajo Social -> variante con columna Servicio
        html = site_page_doctors._page_cluster("clinica").decode("utf-8")
        self._check(html, "/d/clinica")

    def test_cluster_un_solo_nombre(self):
        # "cardiologia": un solo nombre de servicio en varios centros
        html = site_page_doctors._page_cluster("cardiologia").decode("utf-8")
        self._check(html, "/d/cardiologia")

    def test_cluster_diagnostico_estudios(self):
        html = site_page_doctors._page_cluster("diagnostico").decode("utf-8")
        self._check(html, "/d/diagnostico")

    @reference_pack_test
    def test_pagina_estudio(self):
        slug = site_base._slug("Extracciones de laboratorio")
        html = site_studies._page_study("diagnostico", slug).decode("utf-8")
        self._check(html, "/study/diagnostico/" + slug)


class TestListadoEnColumna(unittest.TestCase):
    """Demo check 07.11: «Quién atiende» on a service page began at x≈30 under
    a column that begins at x≈230. Since review 2026-11-15 no listing breaks
    out of the column; the `lst-in-column` marker on a single item's page
    stays as the hook that tells the two kinds of block apart."""

    def test_bloque(self):
        en_columna = site_listing._listing_block("x", [], [], None, in_column=True)
        suelto = site_listing._listing_block("x", [], [], None)
        self.assertIn('<div class="sec lst-in-column" data-listado id="x">', en_columna)
        self.assertIn('<div class="sec" data-listado id="x">', suelto)

    def test_tabla_del_servidor_medida_antes_de_pintar(self):
        """pk4-fit-flake (2026-11-18): the server's one-line guess for a place
        column wrapped «Más horarios» whenever the time cell named a later
        day, and the rows jumped once listing.mjs measured. Right after the
        slot runs listing.mjs's own fitPlaceCols, cut from the served file."""
        script = site_listing._fit_script()
        self.assertTrue(script.startswith("<script>(function(){function fitPlaceCols(tbl) {"))
        # right after a slot with a place column; none where there is nothing to measure
        block = site_listing._listing_block("x", [dict(site_listing._COL_PRESETS["area"])],
                                            [{"area": "Traumatología y kinesiología"}])
        self.assertIn("lst-col-area", block)
        self.assertIn("</div>" + script + '<script type="application/json"', block)
        self.assertNotIn(script, site_listing._listing_block("x", [], [], None))
        from unittest import mock
        with mock.patch.object(site_listing, "_FIT_MARKS", ("// <no-such-mark>", "// </no-such-mark>")):
            site_listing._fit_script_cache.clear()
            self.assertEqual(site_listing._fit_script(), "")  # degrade: the page renders, no script
        site_listing._fit_script_cache.clear()
        with open(os.path.join(os.path.dirname(__file__), "..", "static", "platform", "listing.mjs"),
                  encoding="utf-8") as fh:
            src = fh.read()
        fn = src[src.index("// <fit-place-cols>"):src.index("// </fit-place-cols>")]
        for line in fn.splitlines()[1:]:
            if line.strip() and not line.lstrip().startswith("//"):
                self.assertIn(line, script)
        # the stylesheet not in: the module measures later, nothing is guessed here
        self.assertIn("if(!cssReady(l[i]))return;if(t)fitPlaceCols(t);", script)

    def test_catalogo_sale_de_la_columna(self):
        html = site_page_doctors._page_doctors().decode("utf-8")
        self.assertIn('class="sec" data-listado', html)
        # Look at class attributes only: CSS or comments may name the class.
        self.assertIsNone(re.search(r"""class=["'][^"']*(?<![\w-])lst-in-column(?![\w-])""", html))

    @reference_pack_test
    def test_pagina_estudio_queda_en_la_columna(self):
        slug = site_base._slug("Extracciones de laboratorio")
        html = site_studies._page_study("diagnostico", slug).decode("utf-8")
        self.assertIn('class="sec lst-in-column" data-listado', html)


class TestRankingPopularidad(unittest.TestCase):
    """Ranking por popularidad (horas semanales) en las páginas de listado
    (responsable del producto, 2026-07-14). Los CATÁLOGOS de entidades rankean por popularidad
    (`opts.rank == "popularidad"` + `horas` en cada fila); las superficies de
    "elegí el centro que te atiende antes" (estudio-centros, cluster-centros)
    NO rankean — ahí manda la próxima disponibilidad (patient-flow regla 7)."""

    def _mounts(self, html):
        return {p.get("id") or i: p for i, p in enumerate(_payloads(html))}

    def _mount_por_columnas(self, html, entidad):
        """El primer payload cuya primera columna es la entidad dada."""
        for p in _payloads(html):
            names = [_col_name(c) for c in p["cols"]]
            if names and names[0] == entidad:
                return p
        return None

    def _asserta_rankeado(self, p, contexto):
        self.assertIsNotNone(p, f"{contexto}: no se encontró el listado")
        self.assertEqual(p["options"].get("rank"), "popularidad",
                         f"{contexto}: debería rankear por popularidad")
        for r in p["rows"]:
            self.assertIn("horas", r, f"{contexto}: fila sin 'horas' para rankear: {r}")
            self.assertIsInstance(r["horas"], (int, float),
                                  f"{contexto}: 'horas' no es numérico: {r['horas']}")

    def _asserta_primero_el_mas_pronto(self, p, contexto):
        """Demo review 2026-11-15, P20: the doctors' lists read soonest first,
        then by name — no popularity rank (it read as no order at all)."""
        self.assertIsNotNone(p, f"{contexto}: no se encontró el listado")
        self.assertNotEqual(p["options"].get("rank"), "popularidad", contexto)
        claves = [(str((r.get("proximo") or {}).get("sort") or "9")) for r in p["rows"]]
        self.assertEqual(claves, sorted(claves), f"{contexto}: no va el más pronto primero")
        for a_, b_ in zip(p["rows"], p["rows"][1:]):
            if (a_.get("proximo") or {}).get("sort") == (b_.get("proximo") or {}).get("sort"):
                self.assertLessEqual(a_["nombre"], b_["nombre"], contexto)

    def test_medicos_catalogo_va_por_disponibilidad(self):
        self._asserta_primero_el_mas_pronto(
            self._mount_por_columnas(site_page_doctors._page_doctors().decode(), "medico"),
            "/doctors")

    def test_estudios_catalogo_rankea(self):
        p = self._mount_por_columnas(site_page_doctors._page_cluster("diagnostico").decode(), "estudio")
        if p and p["options"].get("groupHeads"):
            # Cut by center (2026-11-29): the server already ranked each
            # center's studies by popularity, and the client keeps that order.
            self.assertNotIn("rank", p["options"])
            por_centro = {}
            for r in p["rows"]:
                por_centro.setdefault(r["grupo"]["id"], []).append(r["horas"])
            for centro, horas in por_centro.items():
                self.assertEqual(horas, sorted(horas, reverse=True), centro)
            return
        self._asserta_rankeado(p, "/d/diagnostico (estudios)")

    @reference_pack_test
    def test_centro_servicios_y_medicos_rankean(self):
        html = site_page_centers._page_center("caps-ostende").decode()
        self._asserta_rankeado(self._mount_por_columnas(html, "servicio"),
                               "/center/caps-ostende (servicios)")
        self._asserta_primero_el_mas_pronto(self._mount_por_columnas(html, "medico"),
                                            "/center/caps-ostende (médicos)")

    def test_centro_medicos_va_por_disponibilidad(self):
        for slug in list(site_centers._centers_by_slug())[:3]:
            p = self._mount_por_columnas(site_page_centers._page_center(slug).decode(), "medico")
            if p:
                self._asserta_primero_el_mas_pronto(p, f"/center/{slug} (médicos)")

    def test_cluster_medicos_va_por_disponibilidad(self):
        self._asserta_primero_el_mas_pronto(
            self._mount_por_columnas(site_page_doctors._page_cluster("cardiologia").decode(), "medico"),
            "/d/cardiologia (médicos)")

    @reference_pack_test
    def test_estudio_centros_NO_rankea(self):
        # un solo estudio en varios centros → se ordena por quién atiende antes,
        # nunca por popularidad.
        slug = site_base._slug("Extracciones de laboratorio")
        for p in _payloads(site_studies._page_study("diagnostico", slug).decode()):
            self.assertNotEqual(p["options"].get("rank"), "popularidad",
                                "estudio-centros no debe rankear por popularidad")

    def test_cluster_centros_NO_rankea(self):
        # misma especialidad en varios centros (elegí dónde) → por espera, no popularidad.
        for p in _payloads(site_page_doctors._page_cluster("clinica").decode()):
            names = [_col_name(c) for c in p["cols"]]
            if names and names[0] != "medico":   # el bloque de centros, no el de médicos
                self.assertNotEqual(p["options"].get("rank"), "popularidad",
                                    "cluster-centros no debe rankear por popularidad")


class TestHrefsDeEntidad(unittest.TestCase):
    """Toda fila con columna 'centro' (link) trae centro_href; toda fila con
    columna 'especialidad' (link) trae esp_href — nunca una celda linkeable sin
    su destino (accent-is-link: un link, un href real)."""

    def _rows_with(self, html, col_name):
        out = []
        for p in _payloads(html):
            names = [_col_name(c) for c in p["cols"]]
            if col_name in names:
                out.extend(p["rows"])
        return out

    def test_centro_href_en_medicos(self):
        html = site_page_doctors._page_doctors().decode("utf-8")
        # /doctors no lista columna centro hoy, pero /d/cardiologia y
        # /center/<slug> médicos sí — la fila SIEMPRE trae el dato aunque la
        # tabla no lo muestre (una sola fuente de filas, _doctor_listing_row).
        rows = json.loads(
            re.search(r'<script type="application/json" class="lst-data">(.*?)</script>',
                      html, re.S).group(1).replace("\\u003c", "<")
        )["rows"]
        self.assertTrue(rows)
        for r in rows:
            self.assertIn("centro_href", r)

    def test_centro_href_en_cluster_medicos(self):
        html = site_page_doctors._page_cluster("cardiologia").decode("utf-8")
        rows = self._rows_with(html, "centro")
        self.assertTrue(rows, "no se encontró la tabla de médicos con columna centro")
        for r in rows:
            if r.get("centro"):
                self.assertTrue(r.get("centro_href", "").startswith("/center/"), r)

    def test_esp_href_en_medico_listado_row(self):
        rows = site_listing._doctors_enriched()
        self.assertTrue(rows)
        for r in rows:
            if r.get("especialidad"):
                self.assertTrue(r.get("esp_href", "").startswith(("/d/", "/service/")), r)


class TestLabelsCanonicos(unittest.TestCase):
    def test_labels(self):
        esperado = {
            "estado": "Estado",
            "proximo": "Próxima disponibilidad",
            "servicio": "Servicio",
            "estudio": "Estudio",
            "medico": "Médico",
            "especialidad": "Especialidad",
            "area": "Área",
            "centro": "Centro",
            "lugar": "Centro",
            "orden": "Orden",
        }
        self.assertEqual(set(esperado), set(site_listing._COL_PRESETS))  # "go"/"turno" murieron
        for name, label in esperado.items():
            self.assertEqual(site_listing._COL_PRESETS[name]["label"], label, name)

    def test_proximo_lleva_href_y_more(self):
        # la pastilla de "Próxima disponibilidad" ES el botón (responsable del producto, 2026-07-12)
        self.assertEqual(site_listing._COL_PRESETS["proximo"]["href"], "turno_href")
        self.assertEqual(site_listing._COL_PRESETS["proximo"]["more"], "info_href")


class TestColumnasIdioma(unittest.TestCase):
    """Bug fijado 2026-08-04: en la página de un centro, la tabla de médicos
    quedaba en español SIEMPRE (_DOCTORS_COLS se congelaba en el idioma
    canónico al importar el módulo, antes de que hubiera un request
    bindeado), mientras la de servicios (armada con _cols() adentro del
    handler) sí respetaba el idioma del visitante. _cols()/_centro_medicos_cols()
    ahora resuelven contra i18n.active() en el momento del render, así que
    alcanza con bindear un idioma distinto y ver que TODAS las tablas lo
    reflejan por igual."""

    def _en(self, fn):
        token = i18n._ACTIVE.set("en")
        try:
            return fn()
        finally:
            i18n._ACTIVE.reset(token)

    def test_medicos_de_centro_en_ingles(self):
        # antes del fix: quedaba "Médico"/"Orden" pase lo que pase.
        cols = self._en(site_listing._centro_medicos_cols)
        labels = {c["t"]: c["label"] for c in cols}
        self.assertEqual(labels["orden"], "Referral")
        self.assertIn("Doctor", [c["label"] for c in cols])

    def test_medicos_de_centro_en_espanol_por_defecto(self):
        # sin idioma bindeado (el caso normal en estos tests) sigue en
        # español, byte a byte igual que siempre.
        cols = site_listing._centro_medicos_cols()
        labels = {c["t"]: c["label"] for c in cols}
        self.assertEqual(labels["orden"], "Orden")
        self.assertIn("Médico", [c["label"] for c in cols])

    def test_servicios_de_centro_en_ingles(self):
        cols = self._en(lambda: site_listing._cols("servicio", "area", "proximo", "orden"))
        labels = {c["t"]: c["label"] for c in cols}
        self.assertEqual(labels["orden"], "Referral")
        self.assertIn("Service", [c["label"] for c in cols])

    def test_estudios_de_cluster_en_ingles(self):
        # mismo defecto, distinta víctima (encontrado 2026-08-05): _STUDIES_COLS
        # era un dict a nivel de módulo, congelado en castellano al importar
        # patient_web/site_*.py — la tabla de /d/diagnostico quedaba en español para
        # TODO visitante sin importar su idioma. _studies_cols() ahora se arma
        # adentro de _studies_listing(), como _centro_medicos_cols().
        cols = self._en(site_studies._studies_cols)
        labels = {c["t"]: c["label"] for c in cols}
        self.assertEqual(labels["orden"], "Referral")
        self.assertIn("Study", [c["label"] for c in cols])

    def test_estudios_de_cluster_en_espanol_por_defecto(self):
        cols = site_studies._studies_cols()
        labels = {c["t"]: c["label"] for c in cols}
        self.assertEqual(labels["orden"], "Orden")
        self.assertIn("Estudio", [c["label"] for c in cols])

    def test_pagina_cluster_diagnostico_en_ingles(self):
        # prueba end-to-end del render real de /d/diagnostico, no sólo la
        # función de columnas — así queda cubierto el camino completo que
        # un visitante en inglés efectivamente recorre.
        html = self._en(lambda: site_page_doctors._page_cluster("diagnostico").decode("utf-8"))
        cols_rendered = [c.get("label") for p in _payloads(html) for c in (p.get("cols") or [])]
        self.assertIn("Study", cols_rendered)
        self.assertNotIn("Estudio", cols_rendered)

    def test_pagina_cluster_diagnostico_en_espanol_por_defecto(self):
        html = site_page_doctors._page_cluster("diagnostico").decode("utf-8")
        cols_rendered = [c.get("label") for p in _payloads(html) for c in (p.get("cols") or [])]
        self.assertIn("Estudio", cols_rendered)

    def _facet_labels(self, html, key):
        out = []
        for p in _payloads(html):
            for f in (p.get("options") or {}).get("filters") or []:
                if f.get("key") == key:
                    out.append(f.get("label"))
        return out

    @reference_pack_test
    def test_facet_area_en_ingles(self):
        html = self._en(lambda: site_page_centers._page_center("caps-ostende").decode("utf-8"))
        self.assertIn("Area", self._facet_labels(html, "area"))

    @reference_pack_test
    def test_facet_area_en_espanol_por_defecto(self):
        html = site_page_centers._page_center("caps-ostende").decode("utf-8")
        self.assertIn("Área", self._facet_labels(html, "area"))

    def test_facet_especialidad_doctores_en_ingles(self):
        html = self._en(lambda: site_page_doctors._page_doctors().decode("utf-8"))
        self.assertIn("Specialty", self._facet_labels(html, "especialidad"))

    def test_facet_especialidad_doctores_en_espanol_por_defecto(self):
        html = site_page_doctors._page_doctors().decode("utf-8")
        self.assertIn("Especialidad", self._facet_labels(html, "especialidad"))

    @reference_pack_test
    def test_titulo_servicios_en_ingles(self):
        # caps-ostende tiene médicos Y servicios: el título "Servicios" del
        # segundo bloque sólo aparece cuando hay ambos (titulo_svs).
        html = self._en(lambda: site_page_centers._page_center("caps-ostende").decode("utf-8"))
        titulos = [(p.get("options") or {}).get("title") for p in _payloads(html)]
        self.assertIn("Services", titulos)

    @reference_pack_test
    def test_titulo_servicios_en_espanol_por_defecto(self):
        html = site_page_centers._page_center("caps-ostende").decode("utf-8")
        titulos = [(p.get("options") or {}).get("title") for p in _payloads(html)]
        self.assertIn("Servicios", titulos)


@reference_pack_case
class TestSedeEnLugar(unittest.TestCase):
    """Two services of one center can carry the same title — they are told
    apart by the conditional 'lugar' column (the site, `sede`, when there is
    one, else the center). The sites come from the pack itself: the hospital
    team edits them in the panel (the Centro Cultural row lost its site in the
    2026-10-27 import), so a hand-picked one goes stale."""

    @staticmethod
    def _con_sede():
        return [s for s in site_catalog._services() if s.get("sede")]

    def test_columna_lugar_aparece_por_sede(self):
        sedes = {s["sede"] for s in self._con_sede() if s.get("centro") == "caps-ostende"}
        self.assertTrue(sedes, "CAPS Ostende ya no tiene servicios con sede en el pack")
        html = site_page_centers._page_center("caps-ostende").decode("utf-8")
        payloads = _payloads(html)
        con_lugar = [p for p in payloads if "lugar" in [_col_name(c) for c in p["cols"]]]
        self.assertTrue(con_lugar, "CAPS Ostende debería mostrar la columna 'lugar' (tiene sede)")
        lugares = {r["lugar"] for p in con_lugar for r in p["rows"]}
        self.assertTrue(sedes & lugares, (sedes, lugares))

    def test_centro_sin_sede_no_muestra_columna(self):
        con_sede = {s.get("centro") for s in self._con_sede()}
        sin_sede = sorted({s.get("centro") for s in site_catalog._services()} - con_sede - {None})
        self.assertTrue(sin_sede, "todos los centros tienen alguna sede")
        probados = 0
        for cid in sin_sede:
            html = site_page_centers._page_center(cid).decode("utf-8")
            servicios_p = [p for p in _payloads(html)
                           if "servicio" in [_col_name(c) for c in p["cols"]]]
            for p in servicios_p:
                probados += 1
                self.assertNotIn("lugar", [_col_name(c) for c in p["cols"]], cid)
        self.assertTrue(probados, sin_sede)

    def test_cluster_filas_distinguibles_por_sede(self):
        # Donde el centro YA es columna (la página de una especialidad), la sede
        # se anexa a su display («CAPS Ostende · <sede>») — sin eso dos filas
        # del mismo título y centro son idénticas (verificador adversarial,
        # 2026-07-11).
        probados = 0
        paginas = {}
        for s in self._con_sede():
            if not s.get("cluster"):
                continue
            if s["cluster"] not in paginas:
                paginas[s["cluster"]] = site_page_doctors._page_cluster(s["cluster"]).decode("utf-8")
            html = paginas[s["cluster"]]
            centros_p = [p for p in _payloads(html)
                         if "centro" in [_col_name(c) for c in p["cols"]]]
            rows = [r for p in centros_p for r in p["rows"]]
            # the venue is the line under the center («centro_sub»), no longer glued to its name (2026-11-27)
            fila = next((r for r in rows
                         if s["sede"] in (r.get("centro") or "") + " " + (r.get("centro_sub") or "")), None)
            if fila is None:
                continue
            probados += 1
            vistos = [(r["nombre"], r["centro"], r.get("centro_sub")) for p in centros_p for r in p["rows"]]
            for p in centros_p:
                una = [(r["nombre"], r["centro"], r.get("centro_sub")) for r in p["rows"]]
                self.assertEqual(len(una), len(set(una)),
                                 f"filas visibles indistinguibles: {vistos}")
            # el link del centro sigue siendo el del centro real, no cambia por la sede
            self.assertEqual(fila["centro_href"], f"/center/{s['centro']}")
        self.assertTrue(probados, "ninguna sede llegó al display del centro en su especialidad")

    def test_api_servicios_expone_sede(self):
        # The home search template appends the site to the center label:
        # necesita que /api/services (=_services_enriched) la traiga.
        svs = {s["id"]: s for s in site_listing._services_enriched()}
        con_sede = self._con_sede()
        self.assertTrue(con_sede)
        for s in con_sede:
            self.assertEqual(svs[s["id"]].get("sede"), s["sede"], s["id"])
        # y la home la usa de verdad (guardia de regresión del inline script)
        with open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8") as f:
            self.assertIn("s.sede", f.read())

    def test_api_servicios_nombre_corto_del_subtipo(self):
        # Usability study 2026-11-26, round 2: the home search row names a
        # group's sub-type as its center lists it (format.service_short_names).
        rows = site_listing._services_enriched()
        cortos = format.service_short_names(site_catalog._services())
        # Only when the full name repeats the group: a bare «Urgencias» for
        # «Urgencias odontológicas» would lose what it is.
        # And only under general practice: «Ginecología - Pre y postoperatorio»
        # stays whole (round 21, J8).
        for s in rows:
            corto = cortos.get(s["id"])
            grupo = format._fold(s.get("grupo"))
            if (corto and corto != s["nombre"] and grupo and grupo in format._fold(s["nombre"])
                    and site_base._norm_name(s.get("grupo")) in ("medicina general", "clinica medica")):
                self.assertEqual(s.get("nombre_corto"), corto, s["id"])
            else:
                self.assertNotIn("nombre_corto", s, s["id"])
        sub = {"id": "g-pre", "nombre": "Ginecología - Pre y postoperatorio", "grupo": "Ginecología",
               "variante": "Pre y postoperatorio"}
        self.assertFalse(site_listing._short_in_search(sub, "Pre y postoperatorio"))
        mujer = {"id": "mg-m", "nombre": "Medicina general - Salud de la mujer", "grupo": "Medicina general",
                 "variante": "Salud de la mujer"}
        self.assertTrue(site_listing._short_in_search(mujer, "Salud de la mujer"))


class TestTitulosLimpios(unittest.TestCase):
    """webdata/servicios.json: el nombre no lleva datos de otros campos (modo,
    edad, sede, centro) — esos ya se ven en su propia columna/estado."""

    _BANNED = re.compile(
        r"\((sin turno|demanda espontánea|con orden|por orden de llegada|3ra edad)\)", re.I
    )

    def setUp(self):
        # servicios.json/centros-salud.json moved to packs/ar-b-pinamar/
        # (2026-07-30) — sitedata.path() resolves through the active pack
        # chain instead of a hand-built webdata/ path (data-packs.md's
        # swappable-package rule).
        with open(sitedata.path("servicios.json"), encoding="utf-8") as f:
            self.servicios = json.load(f)["servicios"]
        with open(sitedata.path("centros-salud.json"), encoding="utf-8") as f:
            self.centros = {c["slug"]: c for c in json.load(f)["centros"]}

    def test_sin_sufijos_de_modo_o_edad(self):
        for s in self.servicios:
            self.assertNotRegex(s["nombre"], self._BANNED, s["id"])

    def test_sin_nombre_de_centro_o_sede_en_el_titulo(self):
        for s in self.servicios:
            c = self.centros.get(s.get("centro")) or {}
            nombre_centro = c.get("name") or ""
            self.assertNotIn(" en el ", s["nombre"], s["id"])
            self.assertNotIn(" en la ", s["nombre"], s["id"])
            if nombre_centro:
                self.assertNotIn(nombre_centro, s["nombre"], s["id"])
            if s.get("sede"):
                self.assertNotIn(s["sede"], s["nombre"], s["id"])

    @reference_pack_test
    def test_texto_borrado_sigue_siendo_buscable(self):
        # los 8 casos reescritos conservan la palabra clave en `palabras`
        casos = {
            "medicina-general-ostende": "demanda espontánea",
            "pediatria-ostende": "demanda espontánea",
            "odontologia-ostende": "sin turno",
            "odontologia-valeria": "sin turno",
            "medicina-general-pinamar": "sin turno",
            "prevencion-de-caidas-ostende": "tercera edad",
            "estimulacion-cognitiva-ostende": "tercera edad",
            "medicina-general-centro-cultural-ostende": "centro cultural",
        }
        by_id = {s["id"]: s for s in self.servicios}
        for sid, palabra in casos.items():
            self.assertIn(palabra, by_id[sid].get("palabras", []), sid)

    @reference_pack_test
    def test_sede_solo_donde_corresponde(self):
        # A site is a field of its own that says something the center does
        # not: never empty, never the center's own name repeated.
        con_sede = [s for s in self.servicios if s.get("sede")]
        self.assertTrue(con_sede)
        for s in self.servicios:
            if "sede" in s and s["sede"] is not None:
                self.assertTrue(str(s["sede"]).strip(), s["id"])
        for s in con_sede:
            c = self.centros.get(s.get("centro")) or {}
            self.assertNotEqual(s["sede"], c.get("name"), s["id"])


class TestNoManualFirstPartyVersionedAssets(unittest.TestCase):
    """Recursive zero-tolerance gate for first-party JS/CSS cache URLs."""

    # Numeric versions only: example documentation comments (listing.js,
    # platform/week.mjs) intentionally use the "?v=N" placeholder so they do not become
    # stale after each bump; they are not real references to invalidate.
    _REF = re.compile(r"/([\w-]+\.(?:js|css))\?v=(\d+)")

    # Production source = everything except docs, tests, stories, tooling,
    # vendored/third-party trees and the harness itself.
    _SKIP_DIRS = frozenset({
        ".git", "node_modules", "docs", "tests", "stories", ".storybook",
        "storybook-static", "scripts", "vendor", ".claude", "__pycache__",
        ".pytest_cache",
    })
    _SKIP_NESTED = ("static/vendor",)
    _EXTS = (".html", ".py", ".js", ".mjs", ".css", ".json")

    @classmethod
    def _production_files(cls):
        for dirpath, dirnames, filenames in os.walk(_ROOT):
            rel = os.path.relpath(dirpath, _ROOT)
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in cls._SKIP_DIRS
                and os.path.normpath(os.path.join(rel, d)) not in cls._SKIP_NESTED)
            for fn in sorted(filenames):
                if not fn.endswith(cls._EXTS):
                    continue
                yield os.path.join(dirpath, fn)

    def test_retired_webturno_shells_are_not_production_source(self):
        for name in ("app.html", "panel.html", "directorio.html",
                     "ui-core.js", "specialty-browser.js"):
            with self.subTest(name=name):
                self.assertFalse(os.path.exists(os.path.join(_ROOT, name)), name)

    def _refs(self):
        """{asset: {version: [file, ...]}} discovered across production code,
        without a hand-maintained list (drift-proof: a new ?v= asset is covered
        automatically; admin-charts.js/admin-system.js used to be excluded,
        and before batch 3 all of `patient_web/`, `modules/`, and `templates/`
        was outside the scan)."""
        refs = {}  # asset -> {version -> [file, ...]}
        for path in self._production_files():
            with open(path, encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            for asset, v in set(self._REF.findall(txt)):
                refs.setdefault(asset, {}).setdefault(v, []).append(
                    os.path.relpath(path, _ROOT))
        return refs

    def test_una_sola_version_por_asset_en_todo_el_repo(self):
        refs = self._refs()
        self.assertFalse(refs, "first-party JS/CSS must not use manual ?v= URLs")

    def test_no_first_party_manual_versioned_asset_is_discovered(self):
        refs = self._refs()
        self.assertFalse(
            refs,
            "first-party JS/CSS manual-version URLs are forbidden: " + repr(refs),
        )

    def test_every_client_loaded_asset_is_referenced_only_fingerprinted(self):
        # The batch-3 contract stated from the other side: none of the
        # CLIENT_LOADED names appear on `?v=` nowhere in
        # production source — neither in a renderer nor in a loader.
        from app.core import static_fingerprint
        refs = self._refs()
        for name in sorted(static_fingerprint.CLIENT_LOADED):
            with self.subTest(name=name):
                self.assertNotIn(name, refs)


class TestListadosConLinksEnHtml(unittest.TestCase):
    """Every listing and tile mosaic ships its links as real <a href> in the
    HTML, not only inside the JSON listing.mjs/tiles.mjs read (SEO audit
    2026-10-01, Pinamar item 1: /doctors and /centers had zero links to
    /doctor, /service or /center for a crawler that runs no script)."""

    @staticmethod
    def _hrefs(html):
        visible = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", html)
        return set(re.findall(r'<a\b[^>]*\bhref="([^"]+)"', visible))

    def test_doctors_hub_links_every_doctor_and_specialty(self):
        html = site_page_doctors._page_doctors().decode()
        hrefs = self._hrefs(html)
        rows = [r for p in _payloads(html) for r in p["rows"]]
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["href"], hrefs)
            if r.get("esp_href"):
                self.assertIn(r["esp_href"], hrefs)
            if r.get("centro_href"):
                self.assertIn(r["centro_href"], hrefs)

    def test_centers_hub_links_every_center(self):
        hrefs = self._hrefs(site_page_centers._page_centers().decode())
        for c in site_centers._centers_web():
            # The center that serves animals is Zoonosis, not part of the hospital's list: its tile
            # opens its own page, never /center/<slug>.
            if c.get("animales"):
                self.assertIn("/zoonosis", hrefs)
                self.assertNotIn(f'/center/{c["slug"]}', hrefs)
            else:
                self.assertIn(f'/center/{c["slug"]}', hrefs)

    def test_center_page_links_its_services(self):
        c = site_centers._centers_web()[0]
        html = site_page_centers._page_center(c["slug"]).decode()
        hrefs = self._hrefs(html)
        servicios = [r["href"] for p in _payloads(html) for r in p["rows"]
                     if r.get("href", "").startswith("/service/")]
        self.assertTrue(servicios)
        for h in servicios:
            self.assertIn(h, hrefs)

    def test_listing_links_never_point_at_robots_blocked_booking_steps(self):
        html = site_page_doctors._page_doctors().decode()
        visible = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", html)
        # The server draws the time pills now: each one points at the booking
        # step and says rel=nofollow, the others never name /book at all.
        anchors = re.findall(r'<a\b[^>]*\bhref="[^"]*/book[^"]*"[^>]*>', visible)
        self.assertFalse([a for a in anchors if 'rel="nofollow"' not in a])


class TestResumenPorCentroSaleDeLosMedicos(unittest.TestCase):
    """/d/<especialidad>: the per-center rows above come from the SAME doctors
    listed below (demo review 2026-11-15, P2/P3): no row for a center where
    no listed doctor books; the row's turno and «orden» are its doctors'."""

    def _sv(self, sid, centro, modo="solicitud"):
        return {"id": sid, "centro": centro, "modo": modo, "nombre": "Cardiología"}

    def _fila_servicio(self, s):
        return {"nombre": s["nombre"], "centro": s["centro"], "href": f'/service/{s["id"]}',
                "turno_href": f'/service/{s["id"]}/turno',
                "proximo": {"kind": "turno", "sort": "02026-11-26 08:00", "v": "26 nov"},
                "slot_href": "/propio", "orden": False}

    def _fila_medico(self, nombre, sort, orden, slot):
        return {"nombre": nombre, "orden": orden, "turno_href": "/w?medico=" + nombre,
                "proximo": {"kind": "turno", "sort": sort, "v": sort},
                "slot_href": slot, "info_href": "/grid?medico=" + nombre}

    def test_un_centro_sin_medico_no_tiene_fila_y_la_fila_es_de_sus_medicos(self):
        from unittest import mock
        svs = [self._sv("cardio-hosp", "hospital"), self._sv("cardio-valeria", "valeria"),
               self._sv("cardio-guardia", "hospital", modo="walkin")]
        filas = [self._fila_medico("Ana", "02026-11-20 09:00", True, "/a"),
                 self._fila_medico("Beto", "02026-11-19 08:00", False, "/b"),
                 self._fila_medico("Berisso", "02026-11-18 08:00", True, "/c")]
        servicios = [svs[0], svs[0], {"id": "ergometria"}]
        with mock.patch.object(site_listing, "_service_center_row", side_effect=self._fila_servicio):
            rows = site_page_doctors._center_rows_from_doctors(svs, filas, servicios)
        self.assertEqual([r["href"] for r in rows], ["/service/cardio-hosp", "/service/cardio-guardia"])
        hosp = rows[0]
        self.assertEqual(hosp["proximo"]["sort"], "02026-11-19 08:00")  # Beto, not the ergometry
        self.assertEqual(hosp["slot_href"], "/b")
        self.assertIsNone(hosp["orden"])  # one with, one without: never a single word for both

    def test_sin_medicos_las_filas_son_las_de_siempre(self):
        from unittest import mock
        svs = [self._sv("cardio-valeria", "valeria")]
        with mock.patch.object(site_listing, "_service_center_row", side_effect=self._fila_servicio):
            rows = site_page_doctors._center_rows_from_doctors(svs, [], [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["slot_href"], "/propio")

    def test_la_pagina_de_cardiologia_no_ofrece_un_centro_sin_cardiologo(self):
        html = site_page_doctors._page_cluster("cardiologia").decode()
        pays = _payloads(html)
        medicos = next((p for p in pays if p["cols"] and _col_name(p["cols"][0]) == "medico"), None)
        centros = next((p for p in pays if p.get("options", {}).get("searchGroup") == "cluster"
                        and p is not medicos), None)
        if not medicos or not centros:
            self.skipTest("this pack's cardiology page has no two tables")
        con_medico = {r.get("centro") for r in medicos["rows"]}
        for r in centros["rows"]:
            if (r.get("proximo") or {}).get("kind") == "walkin":
                continue
            self.assertTrue(any(c and c in r.get("centro", "") for c in con_medico), r.get("centro"))



class TestConteoDeLaPortadaEsLaLista(unittest.TestCase):
    """The home's «N médicos» of a specialty is the number of doctors its
    page lists (demo review 2026-11-15, D12/P18: the card counted only the
    specialty's own doctors while the page also listed those whose schedule
    books one of its services)."""

    def test_cada_tarjeta_cuenta_lo_que_lista_su_pagina(self):
        for cl in site_listing._directory_data()["clusters"]:
            if cl.get("walkin") or cl["id"] in ("grupos", "diagnostico"):
                continue
            html = site_page_doctors._page_cluster(cl["id"])
            if html is None:
                continue
            p = next((x for x in _payloads(html.decode()) if x["cols"] and _col_name(x["cols"][0]) == "medico"), None)
            self.assertEqual(cl["n_medicos"], len(p["rows"]) if p else 0, cl["id"])

    def test_cuenta_al_medico_de_otra_especialidad_que_la_pagina_lista(self):
        from unittest import mock
        from app.patient_web import site_catalog, site_doctors
        cardio = next((s for s in site_catalog._services() if s.get("cluster") == "cardiologia"), None)
        otro = next((m for m in site_catalog._professionals()
                     if "cardiologia" not in site_catalog._doctor_clusters(m) and not m.get("demo")), None)
        if not cardio or not otro:
            self.skipTest("this pack has no cardiology service or no other doctor")
        real = site_doctors._doctor_tagged_services

        def tagged(m, by_id=None):
            return [cardio] if m.get("id") == otro["id"] else real(m, by_id)

        with mock.patch.object(site_doctors, "_doctor_tagged_services", side_effect=tagged):
            card = next(c for c in site_listing._directory_data()["clusters"] if c["id"] == "cardiologia")
            html = site_page_doctors._page_cluster("cardiologia").decode()
        p = next(x for x in _payloads(html) if x["cols"] and _col_name(x["cols"][0]) == "medico")
        self.assertIn(otro["nombre"], [r["nombre"] for r in p["rows"]])
        self.assertEqual(card["n_medicos"], len(p["rows"]))


class TestEsperaDeLaPortada(unittest.TestCase):
    """A «Más buscadas» card says its specialty's typical wait: the median,
    over its doctors with a free appointment, of the days to their first one
    (the product owner, 2026-11-29), never a number of doctors."""

    TODAY = __import__("datetime").date(2026, 12, 1)

    def _wait(self, nexts):
        from unittest import mock
        meds = [{"id": str(i)} for i in range(len(nexts))]
        by_id = {str(i): px for i, px in enumerate(nexts)}
        with mock.patch.object(site_availability, "_doctor_next",
                               side_effect=lambda m, s=None: by_id[m["id"]]):
            return site_listing._cluster_wait_days(meds, {}, self.TODAY)

    @staticmethod
    def _turno(dia):
        return {"kind": "turno", "dia": dia, "hora": "08:00", "sort": "0" + dia}

    def test_mediana_por_medicos_de_la_especialidad(self):
        # 0, 2 and 9 days: the median is the middle doctor, not the mean (3.7)
        self.assertEqual(self._wait([self._turno("2026-12-01"), self._turno("2026-12-03"),
                                     self._turno("2026-12-10")]), 2)
        # even count: the middle pair's mean, rounded up (never sooner than true)
        self.assertEqual(self._wait([self._turno("2026-12-02"), self._turno("2026-12-03"),
                                     self._turno("2026-12-05"), self._turno("2026-12-30")]), 3)

    def test_medico_sin_turno_libre_no_cuenta(self):
        sin = {"kind": "solicitud", "sort": "2", "v": "Lo confirma el centro"}
        walk = {"kind": "walkin", "sort": "1a", "v": "Hoy"}
        self.assertEqual(self._wait([sin, walk, self._turno("2026-12-08")]), 7)

    def test_especialidad_sin_turnos_libres_no_dice_espera(self):
        sin = {"kind": "solicitud", "sort": "2", "v": "Lo confirma el centro"}
        self.assertIsNone(self._wait([sin, sin]))
        self.assertIsNone(self._wait([]))

    def test_frase(self):
        i18n_lang = "es"
        self.assertEqual(site_listing.wait_phrase(0, i18n_lang), "Turno hoy")
        self.assertEqual(site_listing.wait_phrase(1, i18n_lang), "Turno mañana")
        self.assertEqual(site_listing.wait_phrase(3, i18n_lang), "Turno en ~3 días")
        self.assertEqual(site_listing.wait_phrase(13, i18n_lang), "Turno en ~13 días")
        self.assertEqual(site_listing.wait_phrase(20, i18n_lang), "Turno en ~3 semanas")
        # Rounded up: 17 days never reads as two weeks.
        self.assertEqual(site_listing.wait_phrase(17, i18n_lang), "Turno en ~3 semanas")
        self.assertEqual(site_listing.wait_phrase(14, i18n_lang), "Turno en ~2 semanas")
        self.assertEqual(site_listing.wait_phrase(3, "en"), "Appointment in ~3 days")
        # Russian plural of weeks: 5 takes the "many" form.
        self.assertEqual(site_listing.wait_phrase(35, "ru"),
                         "\u0417\u0430\u043f\u0438\u0441\u044c \u0447\u0435\u0440\u0435\u0437 ~5 "
                         "\u043d\u0435\u0434\u0435\u043b\u044c")

    def test_demanda_espontanea_sin_dias(self):
        for cl in site_listing._directory_data()["clusters"]:
            if cl.get("walkin"):
                self.assertIsNone(cl.get("espera_dias"), cl["id"])
                self.assertIsNone(cl.get("espera"), cl["id"])

    def test_la_tarjeta_es_la_mediana_de_lo_que_ofrece_su_pagina(self):
        """The card's days are the doctors' rows of /d/<id>: the first slot
        each row offers, the one its time button books."""
        import datetime
        import math
        import statistics
        today = site_base._now_art().date()
        vistos = 0
        for cl in site_listing._directory_data()["clusters"]:
            if cl.get("walkin") or cl.get("top") is None:
                continue
            html = site_page_doctors._page_cluster(cl["id"])
            if html is None:
                continue
            p = next((x for x in _payloads(html.decode()) if x["cols"] and _col_name(x["cols"][0]) == "medico"), None)
            dias = [(datetime.date.fromisoformat(r["proximo"]["dia"]) - today).days
                    for r in (p["rows"] if p else [])
                    if (r.get("proximo") or {}).get("kind") == "turno" and r["proximo"].get("dia")]
            esperado = math.ceil(statistics.median(dias)) if dias else None
            self.assertEqual(cl.get("espera_dias"), esperado, cl["id"])
            vistos += bool(dias)
        if not vistos:
            self.skipTest("this pack offers no free appointment on any featured specialty")


class TestEjemploNoEsLaPropiaPagina(unittest.TestCase):
    """«Probá: Cardiología» on the cardiology page itself searched for the
    page it was on (demo review 2026-11-15, P24)."""

    def test_sin_otro_nombre_no_hay_ejemplo_de_servicio(self):
        svs = [{"id": "a", "nombre": "Cardiología"}, {"id": "b", "nombre": "Cardiologia"}]
        self.assertIsNone(site_listing._example_service(svs, "Cardiología"))
        self.assertEqual(site_listing._example_service(svs), "Cardiología")

    def test_ninguna_pagina_de_especialidad_propone_su_propio_nombre(self):
        for cl in site_listing._directory_data()["clusters"]:
            html = site_page_doctors._page_cluster(cl["id"])
            if html is None:
                continue
            for p in _payloads(html.decode()):
                ej = [site_base._norm_name(e) for e in (p["options"].get("searchExamples") or [])]
                self.assertNotIn(site_base._norm_name(cl["nombre"]), ej, cl["id"])


class TestSinTurnosDaElPasoSiguiente(unittest.TestCase):
    """«No hay turnos disponibles» never stands alone (demo review 2026-11-15,
    P8): the cell carries `proximo.remedio = {texto, href}` — the soonest
    turno with another doctor of the same specialty (or at another center),
    else «Contanos tu caso» in the row's own wizard."""

    def _fila(self, nombre, sort=None, esp=("Cardiólogo",), habilita=False, **kw):
        px = {"kind": "turno" if sort else "solicitud", "sort": sort or "2", "v": "jueves 19 de noviembre, 08:00"}
        if habilita:
            px["habilita"] = {"estado": "sin_fechas"}
        return dict({"nombre": nombre, "proximo": px, "especialidad_todas": list(esp),
                     "turno_href": "/turno/" + nombre, "slot_href": "/slot/" + nombre}, **kw)

    def test_otro_medico_de_la_misma_especialidad(self):
        a = self._fila("Ana", habilita=True)
        b = self._fila("Beto", sort="02026-11-19 08:00")
        c = self._fila("Ceci", sort="02026-11-18 08:00", esp=("Pediatra",))
        site_availability._with_remedies([a, b, c])
        rem = a["proximo"]["remedio"]
        self.assertEqual(rem["href"], "/slot/Beto")
        self.assertIn("Beto", rem["texto"])
        self.assertIn("19 de noviembre", rem["texto"])
        self.assertNotIn("remedio", b["proximo"])
        # the phone's form: the same way on without the date (two lines at most)
        self.assertEqual(rem["corto"], i18n.t_or("service.noslots.sooner_with_short", "Hay turno con {nombre}",
                                                 i18n.active(), nombre="Beto"))
        self.assertNotIn("19", rem["corto"])

    def test_sin_nombre_no_hay_forma_corta(self):
        """A doctor with no name (a Mi Salud Digital block) gives no «Hay turno
        con » cut short: the phone keeps the whole phrase."""
        a = self._fila("Ana", habilita=True)
        b = self._fila("", sort="02026-11-19 08:00")
        site_availability._with_remedies([a, b])
        self.assertNotIn("corto", a["proximo"]["remedio"])

    def test_corto_en_el_html_del_servidor(self):
        """The server twin draws both forms, like listing.mjs."""
        from app.patient_web import site_listing_render
        ap = {"estado": "sin_fechas", "remedio": {"href": "/s/1", "texto": "Hay turno con Ana el jue 19 nov, 14:00",
                                                   "corto": "Hay turno con Ana"}}
        html = site_listing_render.habilita_cell(ap, {}, "/d/x")
        self.assertIn('<a class="lst-closed-next" href="/s/1"><span class="lst-closed-full">Hay turno con Ana el jue 19 nov, '
                      '14:00</span><span class="lst-closed-short">Hay turno con Ana</span></a>', html)
        sin = site_listing_render.habilita_cell({"estado": "sin_fechas", "remedio": {"href": "/t", "texto": "Contanos tu caso"}},
                                                {}, "/d/x")
        self.assertIn('href="/t">Contanos tu caso</a>', sin)

    def test_sin_alternativa_contanos_tu_caso(self):
        a = self._fila("Ana", habilita=True)
        site_availability._with_remedies([a, self._fila("Ceci", sort="02026-11-18 08:00", esp=("Pediatra",))])
        # ?slots=1: the case opens first, the referral after it (usability round 14, J5)
        self.assertEqual(a["proximo"]["remedio"]["href"], "/turno/Ana?slots=1")
        self.assertEqual(a["proximo"]["remedio"]["texto"],
                         i18n.t_or("service.noslots.case_label", "Contanos tu caso", i18n.active()))

    def test_fila_de_centro_y_celda_compartida(self):
        compartido = {"kind": "solicitud", "sort": "2", "habilita": {"estado": "sin_fechas"}}
        medico = {"nombre": "Ana", "proximo": compartido, "turno_href": "/t"}
        centro = {"nombre": "Cardiología", "centro": "CAPS Norte", "proximo": compartido, "turno_href": "/t"}
        otro = {"nombre": "Cardiología", "centro": "Hospital", "slot_href": "/h",
                "proximo": {"kind": "turno", "sort": "02026-11-19 08:00", "v": "19 nov"}}
        site_availability._with_remedies([centro, otro], by="centro")
        self.assertIn("Hospital", centro["proximo"]["remedio"]["texto"])
        self.assertEqual(centro["proximo"]["remedio"]["corto"],
                         i18n.t_or("service.noslots.sooner_at_short", "Hay turno en {centro}", i18n.active(), centro="Hospital"))
        self.assertNotIn("remedio", medico["proximo"])  # the doctor's cell is not touched


if __name__ == "__main__":
    unittest.main()
