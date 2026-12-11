"""test_estudios_tabla.py — clasificación y armado de los listados (patient_web/site_*.py:
_study_group / _study_sex / _study_audience / _studies_table_data) y del
componente único listing.js (celda próximo honesta, alias MSD, próximo por médico).

Correr:  python3 -m unittest test.test_estudios_tabla -v   (desde la raíz)

Sin base ni red: opera sobre webdata/servicios.json + data/msd_turnos.json.
Verifica las reglas de table-design (un dato por fila) y patient-flow-design
(mostrar el turno real, nunca inventar; 'Con turno' está prohibido).
"""
import json
import os
import unittest

from app.core import i18n
from app.patient_web import site_availability, site_catalog, site_listing, site_page_doctors, site_studies
from app.connectors.msd import msd_data
from app.core import sitedata
from _packtest import reference_pack_case, reference_pack_test
import datetime
import _clock
from app.patient_web import site_base


def _snapshot_time(dump):
    """The instant an MSD snapshot was taken (its ``generado``, the hospital's wall clock)."""
    at = datetime.datetime.fromisoformat(str(dump.get("generado")))
    return at if at.tzinfo else at.replace(tzinfo=site_base._ART)

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


class TestClasificacion(unittest.TestCase):
    def test_grupo_por_nombre(self):
        self.assertEqual(site_studies._study_group("Electrocardiograma"), "Cardiología")
        self.assertEqual(site_studies._study_group("Ecocardiograma"), "Cardiología")
        self.assertEqual(site_studies._study_group("Radiografía"), "Imagen")
        self.assertEqual(site_studies._study_group("Extracciones de laboratorio"), "Laboratorio")
        self.assertEqual(site_studies._study_group("Audiometría"), "Audiología")
        self.assertEqual(site_studies._study_group("Consulta rara"), "Otros estudios")

    def test_sexo_restringido(self):
        self.assertEqual(site_catalog._study_sex("Ecografía obstétrica"), "F")
        self.assertEqual(site_catalog._study_sex("Mamografía"), "F")
        self.assertEqual(site_catalog._study_sex("Ecografía de próstata"), "M")
        self.assertIsNone(site_catalog._study_sex("Ecografía"))
        # abbreviations are whole words
        self.assertEqual(site_catalog._study_sex("PAP"), "F")
        self.assertEqual(site_catalog._study_sex("Consejería (IVE/ILE)"), "F")
        self.assertIsNone(site_catalog._study_sex("Nivel de glucosa"))
        self.assertIsNone(site_catalog._study_sex("Apto físico universitario"))

    def test_publico(self):
        self.assertEqual(site_catalog._study_audience([{"nombre": "Ecografía infantil"}]), "ninos")
        # reproductivo/sexo-restringido -> adultos, nunca pediátrico
        self.assertEqual(site_catalog._study_audience([{"nombre": "Mamografía"}]), "adultos")
        self.assertEqual(site_catalog._study_audience([{"nombre": "Ecografía obstétrica"}]), "adultos")
        self.assertEqual(site_catalog._study_audience([{"nombre": "Radiografía"}]), "todos")


class TestTabla(unittest.TestCase):
    def setUp(self):
        self.rows = site_studies._studies_table_data("diagnostico")

    @reference_pack_test
    def test_una_fila_por_estudio(self):
        # agrupado por nombre: 'Extracciones de laboratorio' (2 centros) = 1 fila
        nombres = [r["nombre"] for r in self.rows]
        self.assertEqual(len(nombres), len(set(nombres)), "hay estudios duplicados")
        extr = [r for r in self.rows if r["nombre"] == "Extracciones de laboratorio"]
        self.assertEqual(len(extr), 1)

    def test_columnas_un_dato(self):
        for r in self.rows:
            px = r["proximo"]
            self.assertIn(px["kind"], ("turno", "walkin", "solicitud"))
            self.assertIn(r["publico"], ("ninos", "adultos", "todos"))
            self.assertIn(r["area"], ("Cardiología", "Laboratorio", "Audiología",
                                      "Imagen", "Otros estudios"))
            self.assertNotIn("centro", r)  # el centro se ve al hacer click, no en la tabla
            self.assertIsInstance(r["orden"], bool)
            self.assertTrue(r["href"].startswith("/service/") or r["href"].startswith("/study/"))

    def test_proximo_nunca_dice_con_turno(self):
        # 'Con turno' no significa nada: es el próximo turno real o una etiqueta honesta
        for r in self.rows:
            self.assertNotEqual(r["proximo"]["v"], "Con turno")
        vals = {r["proximo"]["v"] for r in self.rows if r["proximo"]["kind"] == "solicitud"}
        # las solicitudes sin agenda online dicen 'te confirma el centro'
        self.assertTrue(all(v == "Te confirma el centro" for v in vals), vals)

    @reference_pack_test
    def test_split_por_perfil_existe(self):
        self.assertTrue(any(r["sexo"] for r in self.rows))
        self.assertTrue(any(r["publico"] == "ninos" for r in self.rows))
        self.assertTrue(any(r["publico"] == "adultos" for r in self.rows))


class TestProximoHonesto(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(site_availability._next_from("walkin", None)["v"], "Vení en el día")
        self.assertEqual(site_availability._next_from("walkin_con_orden", None)["v"], "Sin turno, por llegada")
        self.assertEqual(site_availability._next_from("solicitud_con_orden", None)["v"], "Te confirma el centro")
        real = site_availability._next_from(None, ("2026-07-27", "14:00"))
        self.assertEqual(real["kind"], "turno")
        self.assertTrue(real["sort"].startswith("0"))
        # real ordena antes que walk-in, walk-in antes que a-confirmar
        self.assertLess(real["sort"], site_availability._next_from("walkin", None)["sort"])
        self.assertLess(site_availability._next_from("walkin", None)["sort"],
                        site_availability._next_from("solicitud_con_orden", None)["sort"])


class TestStudiesByCenter(unittest.TestCase):
    """The studies table cut by center (the product owner, 2026-11-29)."""

    @staticmethod
    def _row(nombre, lugar, orden=True, n=1, horas=1):
        return {"nombre": nombre, "lugar": lugar, "lugar_href": "/center/" + lugar.lower(),
                "orden": orden, "n_centros": n, "horas": horas}

    def test_groups_by_center_larger_first_and_order_in_heading(self):
        rows = [self._row("A", "Uno", horas=1), self._row("B", "Dos", horas=5),
                self._row("C", "Dos", horas=9), self._row("D", "Dos", horas=2)]
        out, cols = site_studies._by_center(rows)
        self.assertEqual([r["nombre"] for r in out], ["C", "B", "D", "A"])
        self.assertEqual([c["t"] for c in cols], ["link", "proximo"])
        g = out[0]["grupo"]
        self.assertEqual((g["primary"], g["href"], g["secondary"]), ("Dos", "/center/dos", "Con orden"))

    def test_mixed_center_keeps_the_order_column(self):
        rows = [self._row("A", "Uno", orden=True), self._row("B", "Uno", orden=False)]
        out, cols = site_studies._by_center(rows)
        self.assertEqual([c["t"] for c in cols], ["link", "orden", "proximo"])
        self.assertNotIn("secondary", out[0]["grupo"])

    def test_center_without_order_has_a_bare_heading(self):
        # only the presence of an order is said, never «Sin orden» (2026-12-01)
        out, cols = site_studies._by_center([self._row("A", "Uno", orden=False)])
        self.assertNotIn("secondary", out[0]["grupo"])
        self.assertEqual([c["t"] for c in cols], ["link", "proximo"])

    def test_center_without_a_page_is_still_a_heading(self):
        row = dict(self._row("A", "Uno"), lugar_href="")
        g = site_studies._by_center([row])[0][0]["grupo"]
        self.assertIs(g["head"], True)
        self.assertNotIn("href", g)

    def test_results_pickup_leaves_whatever_the_language(self):
        # `nombre` arrives translated; the rule reads the pack-language name
        from unittest import mock
        sv = {"id": "entrega-x", "nombre": "Lab results pickup", "cluster": "dx"}
        with mock.patch.object(site_studies.site_catalog, "_services", return_value=[sv]), \
             mock.patch.object(site_studies.site_preparation, "_service_canonical_name",
                               return_value="Entrega de resultados de laboratorio"):
            self.assertEqual(site_studies._studies_table_data("dx"), [])

    def test_area_sex_and_audience_read_the_pack_language_name(self):
        # `nombre` arrives translated: «Obstetric ultrasound» still is for
        # women, adults and an imaging study; «Children's ultrasound» for children
        from unittest import mock
        svs = [{"id": "eco-obs", "nombre": "Pregnancy scan", "cluster": "dx", "centro": "h"},
               {"id": "eco-inf", "nombre": "Scan for kids", "cluster": "dx", "centro": "h"},
               {"id": "ecg", "nombre": "Heart tracing", "cluster": "dx", "centro": "h"}]
        canon = {"eco-obs": "Ecografía obstétrica", "eco-inf": "Ecografía infantil",
                 "ecg": "Electrocardiograma"}
        with mock.patch.object(site_studies.site_catalog, "_services", return_value=svs), \
             mock.patch.object(site_studies.site_preparation, "_service_canonical_name",
                               side_effect=canon.get):
            rows = {r["nombre"]: r for r in site_studies._studies_table_data("dx")}
        obs, inf, ecg = rows["Pregnancy scan"], rows["Scan for kids"], rows["Heart tracing"]
        self.assertEqual((obs["sexo"], obs["publico"], obs["area"]), ("F", "adultos", "Imagen"))
        self.assertEqual((inf["sexo"], inf["publico"], inf["area"]), (None, "ninos", "Imagen"))
        self.assertEqual((ecg["sexo"], ecg["publico"], ecg["area"]), (None, "todos", "Cardiología"))

    def test_the_area_filter_names_its_areas_in_the_visitors_language(self):
        _lang, token = i18n.bind_lang("en")
        try:
            self.assertEqual(site_studies._study_area_label("Imagen"), "Imaging")
            self.assertEqual(site_studies._study_area_label("Otros estudios"), "Other tests")
        finally:
            i18n.unbind(token)
        self.assertEqual(site_studies._study_area_label("Imagen"), "Imagen")

    def test_a_service_row_of_a_center_reads_the_pack_language_name_too(self):
        from unittest import mock
        s = {"id": "eco-obs", "nombre": "Pregnancy scan", "cluster": "dx", "centro": "h"}
        with mock.patch.object(site_listing.site_catalog, "canonical_rows",
                               return_value=[{"id": "eco-obs", "nombre": "Ecografía obstétrica"}]):
            row = site_listing._service_area_row(s)
        self.assertEqual((row["nombre"], row["sexo"], row["publico"]), ("Pregnancy scan", "F", "adultos"))

    def test_abbreviated_studies_get_their_glyph(self):
        from unittest import mock
        def icon(canon):
            with mock.patch.object(site_studies.site_preparation, "_service_canonical_name",
                                   return_value=canon):
                return site_studies._study_icon([{"id": "x", "nombre": "Translated"}])
        self.assertEqual(icon("Rx de tórax"), "/static/icons/studies/xray.png")
        self.assertEqual(icon("RX"), "/static/icons/studies/xray.png")
        self.assertEqual(icon("ECG"), "/static/icons/studies/heart-with-pulse.png")
        self.assertEqual(icon("ECG de 12 derivaciones"), "/static/icons/studies/heart-with-pulse.png")
        self.assertEqual(icon("Eco abdominal"), "/static/icons/studies/stomach.png")
        self.assertEqual(icon("Eco de partes blandas"), "/static/icons/studies/ultrasound.png")
        self.assertEqual(icon("TAC de cráneo"), "/static/icons/studies/body-scan.png")
        self.assertEqual(icon("RMN de rodilla"), "/static/icons/studies/body-scan.png")
        # punctuation around the abbreviation does not hide it
        self.assertEqual(icon("Placa (Rx)"), "/static/icons/studies/xray.png")
        self.assertEqual(icon("Control (TAC/RMN)"), "/static/icons/studies/body-scan.png")
        self.assertEqual(site_studies._study_group("Control (ECG)"), "Cardiolog\u00eda")
        self.assertEqual(site_studies._study_group("Placa. Rx."), "Imagen")
        # an abbreviation is a whole word: «marxismo» is no X-ray, «ecografía» keeps its own
        self.assertEqual(icon("Curso de marxismo"), "/static/icons/studies/lab-items.png")
        self.assertEqual(icon("Ecografía renal"), "/static/icons/studies/kidney.png")

    def test_each_study_gets_its_own_glyph_by_its_pack_language_name(self):
        # Icons8 glyph in a chip before the name (the product owner, 2026-11-29);
        # the name arrives translated, the keyword reads the pack-language one
        from unittest import mock
        def icon(canon, **sv):
            with mock.patch.object(site_studies.site_preparation, "_service_canonical_name",
                                   return_value=canon):
                return site_studies._study_icon([dict({"id": "x", "nombre": "Translated"}, **sv)])
        self.assertEqual(icon("Ecografía obstétrica"), "/static/icons/studies/embryo.png")
        self.assertEqual(icon("Ecografía general"), "/static/icons/studies/ultrasound.png")
        self.assertEqual(icon("Mamografía"), "/static/icons/studies/cancer-ribbon.png")
        self.assertEqual(icon("Monitoreo fetal"), "/static/icons/studies/heart-monitor.png")
        self.assertEqual(icon("Something new"), "/static/icons/studies/lab-items.png")
        self.assertEqual(icon("Radiografía", icon="xray"), "/static/icons/studies/xray.png")
        self.assertEqual(icon("Radiografía", icon="xray.png"), "/static/icons/studies/xray.png")
        self.assertEqual(icon("Radiografía", icon="/static/icons/clinica.png"), "/static/icons/clinica.png")
        self.assertEqual(icon("Testeo rápido de VIH, sífilis y hepatitis"), "/static/icons/studies/lab-items.png")
        for _kw, name in site_studies._STUDY_ICONS + (("", site_studies._STUDY_ICON_DEFAULT),):
            self.assertTrue(os.path.isfile(os.path.join(_ROOT, "static", "icons", "studies", name + ".png")), name)

    def test_the_glyph_rides_the_name_cell_in_the_server_twin(self):
        from app.patient_web import site_listing_render
        col = site_listing._cols("estudio")[0]
        self.assertEqual(col.get("ico"), "icono")
        row = {"nombre": "Mamografía", "href": "/service/m", "icono": "/static/icons/studies/cancer-ribbon.png"}
        html = site_listing_render.Listing.__new__(site_listing_render.Listing)._link_html(col, row, "", True)
        self.assertIn('<a class="lst-glyph" href="/service/m" tabindex="-1" aria-hidden="true"><img src="/static/icons/studies/cancer-ribbon.png"', html)
        self.assertIn(">Mamografía</a>", html)

    def test_a_study_with_a_choice_of_centers_keeps_the_flat_table(self):
        self.assertIsNone(site_studies._by_center([self._row("A", "Uno"), self._row("B", "3 centros", n=3)]))
        self.assertIsNone(site_studies._by_center([]))
        self.assertEqual([c["t"] for c in site_studies._studies_cols()],
                         ["link", "lugar", "orden", "proximo"])


class TestListadoBuilder(unittest.TestCase):
    def _payload(self, block_html):
        # extrae el JSON incrustado del <script class="lst-data"> y lo revierte
        raw = block_html.split('class="lst-data">', 1)[1].split("</script>", 1)[0]
        return json.loads(raw.replace("\\u003c", "<"))

    def test_estudios_listado_shape(self):
        html = site_studies._studies_listing("diagnostico")
        self.assertIn("data-listado", html)
        p = self._payload(html)
        self.assertTrue(p["cols"] and p["rows"])
        # The pack's studies are each done in ONE center, so the center is a
        # heading over its studies, never a column on every row, and «Con
        # orden» rides that heading when each center is uniform (the product
        # owner, 2026-11-29). The ungrouped shape (Estudio | Centro | Orden |
        # Proxima) is pinned by TestStudiesByCenter below.
        self.assertEqual([c["t"] for c in p["cols"]], ["link", "proximo"])
        self.assertEqual(p["cols"][0]["label"], "Estudio")
        self.assertIs(p["options"]["groupHeads"], True)
        self.assertNotIn("rank", p["options"])
        self.assertNotIn("title", p["options"])
        self.assertTrue(all(r["grupo"]["primary"] == r["lugar"] for r in p["rows"]))
        # the headings come in one run each: larger center first
        orden = [r["grupo"]["id"] for r in p["rows"]]
        self.assertEqual(len([1 for a, b in zip(orden, orden[1:]) if a != b]) + 1, len(set(orden)))
        # collecting results is an errand, not a study
        self.assertFalse([r["nombre"] for r in p["rows"] if "resultados" in r["nombre"].lower()])
        # filtros perfilados presentes (área/público/sexo)
        tipos = {f["t"] for f in p["options"]["filters"]}
        self.assertTrue({"publico", "sexo", "facet"} <= tipos)

    def test_estudios_titulo_y_facet_area_se_traducen(self):
        """(The table has had no title since 2026-11-29: the page's h1 says it.)
        El título ("Estudios") y el label del facet ("Área") eran
        literales en castellano — en /d/diagnostico con el sitio en inglés
        quedaban sin traducir arriba del buscador (bug real, demo,
        2026-08-05). Ahora reusan nav.studies / listing.col.area, las mismas
        claves que ya traducen esas palabras en otros lados del sitio."""
        i18n.bind_lang("en")
        try:
            p = self._payload(site_studies._studies_listing("diagnostico"))
            area = next(f for f in p["options"]["filters"] if f["t"] == "facet")
            self.assertEqual(area["label"], "Area")
        finally:
            i18n.bind_lang("es")
        # castellano (instalación de un solo idioma, el default): byte a
        # byte igual que siempre.
        p = self._payload(site_studies._studies_listing("diagnostico"))
        area = next(f for f in p["options"]["filters"] if f["t"] == "facet")
        self.assertEqual(area["label"], "Área")

    def test_estudios_buscador_siempre_visible(self):
        """El buscador de estudios NO puede depender de cuántas filas haya.

        listing.js sólo dibuja la búsqueda sola a partir de >15 filas y los
        estudios son 15 justos: el buscador quedaba configurado pero NUNCA se
        renderizaba. El responsable del producto lo pidió explícito ("people can search for the study
        they want", 2026-07-12) → `search: True`."""
        p = self._payload(site_studies._studies_listing("diagnostico"))
        self.assertIs(p["options"]["search"], True)
        self.assertTrue(p["options"]["searchPlaceholder"])

    @reference_pack_test
    def test_estudios_lugar_dice_donde(self):
        """La celda Centro dice DÓNDE: linkea al centro con más horas semanales
        (el que más probablemente atiende antes) y trae `lugar_mas` — los demás
        centros, también linkeados, para el "+N" que abre "También se hace en"
        (2026-07-18: revoca el "3 centros" en texto plano, sin link)."""
        rows = {r["nombre"]: r for r in site_studies._studies_table_data("diagnostico")}
        # "Extracciones de laboratorio" se hace en 3 centros (hospital + 2 CAPS)
        multi = rows["Extracciones de laboratorio"]
        self.assertTrue(multi["lugar"])              # nombre del centro principal
        self.assertTrue(multi["lugar_href"].startswith("/center/"))
        self.assertEqual(len(multi["lugar_mas"]), 2)  # los otros 2 centros
        for c in multi["lugar_mas"]:
            self.assertTrue(c["nombre"])
            self.assertTrue(c["href"].startswith("/center/"))
        self.assertEqual(multi["n_centros"], 3)
        # el link de un estudio multi-centro va a la comparación, no a un wizard
        self.assertTrue(multi["href"].startswith("/study/"))
        # un estudio de un solo centro nombra el centro, linkeado, sin "+N"
        self.assertEqual(rows["Tomografía"]["lugar"], "Hospital de Pinamar")
        self.assertEqual(rows["Tomografía"]["lugar_href"], "/center/hospital-pinamar")
        self.assertEqual(rows["Tomografía"]["lugar_mas"], [])

    def test_cluster_diagnostico_muestra_especialidad_de_medicos(self):
        html = site_page_doctors._page_cluster("diagnostico").decode()
        bloque = html.split('id="cluster-medicos"', 1)[1]
        p = self._payload('class="lst-data">' + bloque.split('class="lst-data">', 1)[1])
        self.assertIn("Especialidad", [c.get("label") for c in p["cols"]])

    @reference_pack_test
    def test_estudio_multicentro_ordena_por_espera_y_lo_explica(self):
        """Página de un estudio: sección "estudios" en la nav (no "centros"), y
        el consejo espera-vs-viaje SÓLO cuando hay más de un centro donde elegir
        (the product owner: "better to drive a bit than to wait a couple of weeks")."""
        # _shell devuelve bytes (es lo que se escribe al socket)
        html = site_studies._page_study("diagnostico", "extracciones-de-laboratorio").decode()
        self.assertIn('<p class="elegir-espera">', html)
        self.assertIn("10 minutos", html)
        # la nav marca Estudios, no Centros de salud
        self.assertIn('data-section="estudios"', html)
        # con UN solo centro no hay nada que comparar → sin consejo
        solo = site_studies._page_study("diagnostico", "tomografia").decode()
        self.assertNotIn('<p class="elegir-espera">', solo)

    def test_medicos_enriched_rows(self):
        rows = site_listing._doctors_enriched()
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["proximo"]["kind"], ("turno", "walkin", "solicitud"))
            # el link de la fila lleva a la página propia del médico
            self.assertTrue(r["href"].startswith("/doctor/"))
            self.assertIn("nombre", r)


@reference_pack_case
class TestMsdAliasExpansion(unittest.TestCase):
    """Toda especialidad MSD con turnos aflora en >=1 servicio Sana con turno real.

    Se fija al snapshot de referencia de webdata/: el dump vivo de data/ (que
    _load() prefiere) cambia con cada scrape — un turno que se reserva
    desaparece y los conteos flotan (visto 2026-07-11: Diabetología@924 pasó
    de 2 turnos a 0 y el test quedó rojo sin cambio de código)."""

    def setUp(self):
        from app.connectors.msd import msd_data
        self._dumps_orig, self._cache_orig = msd_data._DUMPS, msd_data._CACHE
        # msd_turnos.json moved to packs/ar-b-pinamar/ (2026-07-30).
        ref = sitedata.path("msd_turnos.json")
        msd_data._DUMPS, msd_data._CACHE = [ref], None
        with open(ref, encoding="utf-8") as f:
            self.dump = json.load(f)
        self.svs = site_catalog._services()
        # The public boundary drops connector slots already in the past, and
        # every slot of the reference snapshot is: the public clock reads the
        # snapshot's own capture time.
        _clock.freeze(self, _snapshot_time(self.dump))

    def tearDown(self):
        from app.connectors.msd import msd_data
        msd_data._DUMPS, msd_data._CACHE = self._dumps_orig, self._cache_orig

    def test_cada_especialidad_con_turnos_tiene_servicio(self):
        checked = 0
        for c in self.dump.get("centros", []):
            slugs = [k for k, v in msd_data.SLUG_TO_MSD.items() if v == c.get("id")]
            for e in c.get("especialidades", []):
                tot = sum(len(m.get("turnos", [])) for m in e.get("medicos", []))
                if tot <= 0:
                    continue
                self.assertTrue(slugs, f"centro MSD {c.get('id')} sin slug Sana")
                matched = [s for s in self.svs
                           if s.get("centro") in slugs
                           and msd_data.turnos_for_servicio(s).get("especialidad") == e.get("nombre")]
                self.assertTrue(matched, f"MSD '{e.get('nombre')}' @ {c.get('id')} no aflora en ningún servicio")
                # walk-in muestra apertura del cartel, NUNCA el turno de agenda
                # (responsable del producto, 2026-07-10); el resto sí muestra el turno MSD.
                px = site_availability._service_next(matched[0])
                if matched[0].get("modo") in ("walkin", "walkin_con_orden"):
                    self.assertEqual(px["kind"], "walkin")
                    self.assertNotIn("dia", px)
                else:
                    self.assertEqual(px["kind"], "turno")
                checked += 1
        self.assertGreaterEqual(checked, 6)  # medicina general, trauma, diabeto, endo, pedia, neo

    def test_al_menos_10_servicios_con_turno_real(self):
        n = sum(1 for s in self.svs if msd_data.turnos_for_servicio(s).get("medicos"))
        self.assertGreaterEqual(n, 10)  # antes: 3


class TestProximoPorMedico(unittest.TestCase):
    def test_match_por_apellido(self):
        # 'ARIAS, MATIAS' (Ortopedia/traumatología @ Ostende) ↔ 'Matias Arias'
        self.assertTrue(msd_data._name_matches("ARIAS, MATIAS", "Matias Arias"))
        self.assertTrue(msd_data._name_matches("MONTES, Hugo", "Dr. Hugo Montes"))
        self.assertFalse(msd_data._name_matches("ARIAS, MATIAS", "Martin Correa"))

    @reference_pack_test
    def test_medico_proximo_real(self):
        # A catalog doctor with an MSD slot of the reference snapshot, chosen by
        # shape: the snapshot's names move with the pack.
        ref = sitedata.path("msd_turnos.json")
        with open(ref, encoding="utf-8") as f:
            dump = json.load(f)
        con_turno = [m.get("medico") for c in dump.get("centros", [])
                     for e in c.get("especialidades", []) for m in e.get("medicos", [])
                     if m.get("turnos")]
        doctor = next((d for d in site_catalog._doctors()
                       if any(msd_data._name_matches(n, d.get("nombre") or "") for n in con_turno)),
                      None)
        self.assertIsNotNone(doctor, "no catalog doctor has a slot in the reference snapshot")
        dumps, cache = msd_data._DUMPS, msd_data._CACHE
        msd_data._DUMPS, msd_data._CACHE = [ref], None
        self.addCleanup(setattr, msd_data, "_CACHE", cache)
        self.addCleanup(setattr, msd_data, "_DUMPS", dumps)
        _clock.freeze(self, _snapshot_time(dump))
        self.assertEqual(site_availability._doctor_next(doctor)["kind"], "turno")


if __name__ == "__main__":
    unittest.main()
