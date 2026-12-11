"""/d/<area>: the services cut into groups (the product owner, 2026-11-19: «Medicina general» once, its
centers under it, its kinds as sub-headings, then the next specialty the same way, the rest below).

A group comes from the pack (`grupo`, else the service's own name), a sub-heading from `variante`; each
group is one section of the listing engine (`section`), every section filtered by the page's one search."""

import json
import re
import unittest
from unittest import mock

import _env  # noqa: F401
from app.patient_web import site_catalog, site_listing, site_listing_render, site_page_doctors


def _sv(sid, nombre, grupo=None, variante=None):
    s = {"id": sid, "nombre": nombre, "cluster": "clinica"}
    if grupo:
        s["grupo"] = grupo
    if variante:
        s["variante"] = variante
    return s


def _row(sid, nombre, centro, sort):
    return {"nombre": nombre, "centro": centro, "centro_href": "/center/" + centro.lower(),
            "href": "/service/" + sid, "proximo": {"kind": "turno", "sort": sort, "v": sort}}


SERVICIOS = [
    _sv("mg-a", "Medicina general"),
    _sv("mg-b", "Medicina general"),
    _sv("ac-a", "Medicina general - anticoncepción", "Medicina general", "Anticoncepción"),
    _sv("ac-b", "Anticoncepción", "Medicina general", "Anticoncepción"),
    _sv("de-a", "Demanda espontánea", "Medicina general", "Demanda espontánea"),
    _sv("guardia", "Guardia"),
    _sv("curso", "Curso de RCP"),
]
FILAS = [
    _row("mg-a", "Medicina general", "Ostende", "02026-11-21 08:00"),
    _row("mg-b", "Medicina general", "Valeria", "02026-11-20 08:00"),
    _row("ac-a", "Medicina general - anticoncepción", "Ostende", "02026-11-25 08:00"),
    _row("ac-b", "Anticoncepción", "Valeria", "02026-11-22 08:00"),
    _row("de-a", "Demanda espontánea", "Ostende", "1walkin"),
    _row("guardia", "Guardia", "Hospital", "1walkin"),
    _row("curso", "Curso de RCP", "Hospital", "02026-11-19 10:00"),
]


def _payloads(html):
    return [json.loads(m.group(1)) for m in
            re.finditer(r'<script type="application/json" class="lst-data">(.*?)</script>', html, re.S)]


def _keys(p):
    return [c["key"] for c in p["cols"]]


class TestGrupos(unittest.TestCase):
    def _groups(self, svs=SERVICIOS, filas=FILAS, canon=None):
        with mock.patch.object(site_catalog, "_services", return_value=canon or svs):
            return site_page_doctors._service_groups(svs, filas)

    def test_un_grupo_con_sus_subtitulos_y_el_resto_abajo(self):
        secciones, otras = self._groups()
        self.assertEqual([t for t, _ in secciones], ["Medicina general"])
        filas = secciones[0][1]
        # the group's own rows first (soonest first), then its sub-headings by size
        self.assertEqual([r["href"].rsplit("/", 1)[-1] for r in filas], ["mg-b", "mg-a", "ac-b", "ac-a", "de-a"])
        self.assertNotIn("grupo", filas[0])
        self.assertEqual([r["grupo"]["primary"] for r in filas[2:]], ["Anticoncepción"] * 2 + ["Demanda espontánea"])
        # a one-row group is not a group: it goes below, soonest first (a real time before walk-in)
        self.assertEqual([r["nombre"] for r in otras], ["Curso de RCP", "Guardia"])

    def test_todo_en_un_grupo_queda_una_sola_tabla(self):
        svs, filas = SERVICIOS[:4], FILAS[:4]
        secciones, otras = self._groups(svs, filas)
        self.assertEqual(secciones, [])
        self.assertIs(otras, filas)

    def test_sin_grupos_queda_una_sola_tabla(self):
        svs, filas = SERVICIOS[5:], FILAS[5:]
        self.assertEqual(self._groups(svs, filas), ([], site_listing._soonest_first(filas)))

    def test_la_clave_sale_del_catalogo_sin_traducir_y_el_titulo_traducido(self):
        visibles = [dict(s, grupo="General medicine") if s.get("grupo") else s for s in SERVICIOS]
        visibles = [dict(s, nombre="General medicine") if s["nombre"] == "Medicina general" else s for s in visibles]
        secciones, _ = self._groups(visibles, FILAS, canon=SERVICIOS)
        self.assertEqual([t for t, _ in secciones], ["General medicine"])
        self.assertEqual(len(secciones[0][1]), 5)


class TestBloques(unittest.TestCase):
    def _html(self, titulo="Clínica", svs=SERVICIOS, filas=FILAS):
        with mock.patch.object(site_catalog, "_services", return_value=svs):
            return site_page_doctors._cluster_service_blocks(titulo, svs, filas, {"searchPlaceholder": "Buscar"})

    def test_una_seccion_por_grupo_y_otros_servicios(self):
        html = self._html()
        self.assertEqual(re.findall(r'data-listado id="([^"]+)"', html), ["cluster-centros", "cluster-servicios-1"])
        grupo, otros = _payloads(html)
        self.assertTrue(grupo["options"]["section"] and otros["options"]["section"])
        self.assertEqual(grupo["options"]["title"], "Medicina general")
        self.assertEqual(otros["options"]["title"], "Otros servicios")
        # one search box, on the first section; every section listens to it
        self.assertTrue(grupo["options"]["search"])
        self.assertEqual(grupo["options"]["searchPlaceholder"], "Buscar")
        # a long later section never grows a second box (SEARCH_ABOVE): it only listens
        self.assertIs(otros["options"]["search"], False)
        self.assertEqual({p["options"]["searchGroup"] for p in (grupo, otros)}, {"cluster"})
        # under a heading the center is the row; «Otros» mixes services and names them
        self.assertEqual(_keys(grupo)[0], "centro")
        self.assertEqual(_keys(otros)[0], "nombre")

    def test_otros_con_una_sola_fila_tambien_dice_el_servicio(self):
        html = self._html(svs=SERVICIOS[:5] + SERVICIOS[6:], filas=FILAS[:5] + FILAS[6:])
        self.assertEqual(_keys(_payloads(html)[-1])[0], "nombre")

    def test_el_titulo_igual_al_de_la_pagina_no_se_repite(self):
        grupo, _ = _payloads(self._html(titulo="Medicina  General"))
        self.assertNotIn("title", grupo["options"])

    def test_un_centro_dos_veces_bajo_un_titulo_nombra_el_servicio(self):
        svs = SERVICIOS + [_sv("mg-c", "Medicina general familiar", "Medicina general")]
        filas = FILAS + [_row("mg-c", "Medicina general familiar", "Ostende", "02026-11-23 08:00")]
        grupo = _payloads(self._html(svs=svs, filas=filas))[0]
        self.assertEqual(_keys(grupo)[0], "nombre")

    def test_sin_turno_manda_a_otro_lugar_de_su_propia_seccion(self):
        # mg-a has no turno; «Curso de RCP» (Otros) is the soonest of the page, mg-b the soonest of its group
        filas = [dict(FILAS[0], proximo={"kind": "solicitud", "habilita": {"estado": "sin_fechas"}, "sort": "2"},
                      turno_href="/service/mg-a/turno")] + FILAS[1:]
        grupo = _payloads(self._html(filas=filas))[0]
        (sin,) = [r for r in grupo["rows"] if r["href"] == "/service/mg-a"]
        self.assertEqual(sin["proximo"]["remedio"]["href"], "/service/mg-b")

    def test_sin_turno_bajo_un_subtitulo_no_manda_a_otro_servicio(self):
        # ac-b has no turno; mg-b (the group's own rows) is sooner than ac-a, but it is not anticoncepción
        sin = {"kind": "solicitud", "habilita": {"estado": "sin_fechas"}, "sort": "2"}
        filas = [dict(f, proximo=sin, turno_href="/service/ac-b/turno") if f["href"] == "/service/ac-b" else f
                 for f in FILAS]
        grupo = _payloads(self._html(filas=filas))[0]
        (r,) = [r for r in grupo["rows"] if r["href"] == "/service/ac-b"]
        self.assertEqual(r["proximo"]["remedio"]["href"], "/service/ac-a")

    def test_sin_turno_en_otros_no_manda_a_otro_servicio(self):
        # «Curso de RCP» (Otros) has no turno; «Vacunación», also in Otros, has one: a different service
        sin = {"kind": "solicitud", "habilita": {"estado": "sin_fechas"}, "sort": "2"}
        svs = SERVICIOS + [_sv("vac", "Vacunación")]
        filas = FILAS[:6] + [dict(FILAS[6], proximo=sin, turno_href="/service/curso/turno"),
                             _row("vac", "Vacunación", "Hospital", "02026-11-20 09:00")]
        otros = _payloads(self._html(svs=svs, filas=filas))[-1]
        self.assertIn("/service/vac", [r["href"] for r in otros["rows"]])
        (r,) = [r for r in otros["rows"] if r["href"] == "/service/curso"]
        self.assertEqual(r["proximo"]["remedio"]["href"], "/service/curso/turno?slots=1")

    def test_sin_turno_en_otros_sin_nombre_no_manda_a_otro_servicio_sin_nombre(self):
        # two services of «Otros» nobody can name (empty, or unknown to the catalog under one name):
        # one has a turno, the other not — the one without never sends to the other
        sin = {"kind": "solicitud", "habilita": {"estado": "sin_fechas"}, "sort": "2"}
        for nombre in ("", "Consultorio"):
            with self.subTest(nombre=nombre):
                filas = FILAS + [_row("zzz", nombre, "Ostende", "02026-11-20 07:00"),
                                 dict(_row("yyy", nombre, "Valeria", "2"), proximo=sin,
                                      turno_href="/service/yyy/turno")]
                otros = _payloads(self._html(filas=filas))[-1]
                (r,) = [r for r in otros["rows"] if r["href"] == "/service/yyy"]
                self.assertEqual(r["proximo"]["remedio"]["href"], "/service/yyy/turno?slots=1")

    def test_una_sola_tabla_tampoco_manda_a_otro_servicio(self):
        sin = {"kind": "solicitud", "habilita": {"estado": "sin_fechas"}, "sort": "2"}
        # all in one group: mg-a without a turno, ac-b (Anticoncepción, sooner than mg-b) is not its service
        filas = [dict(FILAS[0], proximo=sin, turno_href="/service/mg-a/turno"), FILAS[1],
                 dict(FILAS[3], proximo={"kind": "turno", "sort": "02026-11-19 07:00", "v": "x"})]
        (p,) = _payloads(self._html(svs=SERVICIOS[:4], filas=filas))
        self.assertNotIn("section", p["options"])
        (r,) = [r for r in p["rows"] if r["href"] == "/service/mg-a"]
        self.assertEqual(r["proximo"]["remedio"]["href"], "/service/mg-b")
        # no group at all: «Curso de RCP» without a turno never sends to «Vacunación»
        svs = [SERVICIOS[6], _sv("vac", "Vacunación")]
        filas = [dict(FILAS[6], proximo=sin, turno_href="/service/curso/turno"),
                 _row("vac", "Vacunación", "Hospital", "02026-11-20 09:00")]
        (p,) = _payloads(self._html(svs=svs, filas=filas))
        (r,) = [r for r in p["rows"] if r["href"] == "/service/curso"]
        self.assertEqual(r["proximo"]["remedio"]["href"], "/service/curso/turno?slots=1")

    def test_una_fila_sin_servicio_conocido_va_a_otros(self):
        filas = FILAS + [_row("zzz", "", "Ostende", "02026-11-24 08:00"),
                         _row("yyy", "", "Valeria", "02026-11-24 09:00")]
        secciones, otras = TestGrupos()._groups(SERVICIOS, filas)
        self.assertEqual([t for t, _ in secciones], ["Medicina general"])
        self.assertIn("/service/zzz", [r["href"] for r in otras])

    def test_sin_grupos_la_tabla_de_siempre(self):
        html = self._html(svs=SERVICIOS[5:], filas=FILAS[5:])
        (p,) = _payloads(html)
        self.assertNotIn("section", p["options"])
        self.assertTrue(p["options"]["search"])


class TestSeccionDelMotor(unittest.TestCase):
    def _slot(self, rows, opts):
        cols = site_listing._cols("centro", "proximo", "orden")
        return site_listing_render.slot_html(cols, rows, dict(opts, section=True), "/d/clinica")

    def test_sin_encabezado_con_colgroup_y_titulo_dentro_del_cuerpo(self):
        filas = [dict(r, orden=None) for r in FILAS[:2]]
        html = self._slot(filas, {"title": "Medicina general"})
        self.assertNotIn("<thead>", html)
        self.assertIn('<div class="lst-body"><h2 class="lst-h lst-h--sec">Medicina general</h2>', html)
        self.assertEqual(re.findall(r'<col class="lst-c-([a-z]+)">', html), ["centro", "orden", "proximo"])
        # the blank referral column stays, so every section's time starts at the same x
        self.assertEqual(html.count("lst-col-orden"), 2)
        # one center per row is the row itself: never folded into a note
        self.assertEqual(html.count("lst-col-centro"), 2)

    def test_la_seccion_conserva_el_orden_de_la_pagina(self):
        # Ostende (21st) before Valeria (20th): sorting by time would swap them
        filas = [FILAS[0], FILAS[1], dict(FILAS[3], grupo={"id": "ac", "primary": "Anticoncepción"})]
        html = self._slot(filas, {})
        orden = [m.group(0) for m in re.finditer(r'class="lst-grp"|/center/(ostende|valeria)', html)]
        self.assertEqual(orden, ["/center/ostende", "/center/valeria", 'class="lst-grp"', "/center/valeria"])
        self.assertNotIn("<h2", html)

    def test_una_seccion_toda_por_llegada_conserva_la_columna_del_horario(self):
        filas = [dict(r, proximo={"kind": "walkin", "sort": "1", "v": "Por orden de llegada"}) for r in FILAS[:2]]
        html = self._slot(filas, {})
        self.assertEqual(re.findall(r'<col class="lst-c-([a-z]+)">', html), ["centro", "orden", "proximo"])
        self.assertNotIn("lst-nw-", html)


if __name__ == "__main__":
    unittest.main()
