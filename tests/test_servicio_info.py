"""Página informativa del servicio + wizard directo (responsable del producto, 2026-07-12).

Los listados llevan DERECHO al wizard (/service/<id>/book) en los modos con
solicitud; /service/<id> pasa a ser la página informativa estilo médico
(banda de próximo turno + CTA, dónde, horario, preparación)."""

import datetime
import pathlib
import re
import unittest
from unittest import mock

from app.core import i18n
from app.patient_web import (
    site_availability,
    site_base,
    site_catalog,
    site_centers,
    site_doctors,
    site_listing,
    site_page_service,
    site_schedule,
    site_studies,
)
from _packtest import reference_pack_test
import _dbtest

# The pages read the catalog overlay and the free slots from Postgres: the file
# owns a throwaway database at head instead of whatever DATABASE_URL names
# (TestBaseDelModulo below says why).
_db = _dbtest.PerModuleDb("sana_turnos_test_servicio_info")


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


class TestServicioInfo(unittest.TestCase):
    def _svc(self, modo):
        return next((s for s in site_catalog._services() if s.get("modo") == modo), None)

    def test_info_page_tiene_banda_y_cta_al_wizard(self):
        s = self._svc("solicitud_con_orden")
        self.assertIsNotNone(s)
        html = site_page_service._page_service(s["id"]).decode()
        self.assertIn("mp-band", html)
        self.assertIn(f'/service/{s["id"]}/book', html)
        # referencia demote: dónde se atiende, nunca un formulario acá
        # (el CSS compartido menciona el selector; lo que no puede haber es el div)
        self.assertNotIn('id="svc-form-host"', html)

    @reference_pack_test
    def test_dos_botones_primer_turno_vs_otros_horarios(self):
        """El estudio de usabilidad: la gente leía el turno de la banda como el
        ÚNICO. Con turno real hay DOS salidas — el primer turno libre ES el botón
        (con ?slot=, preseleccionado en el wizard, y el VERBO de los listados:
        "Sacar el viernes 17 de julio, 13:00") y al lado "Más horarios" (mismo
        nombre que en las celdas). La hora se dice UNA sola vez: en el botón."""
        # A service without an order: with one, the button is «Subí tu orden»
        # and the first slot moves into the band's label (19/10).
        s = next((x for x in site_catalog._services()
                  if x.get("modo") == "solicitud"
                  and site_availability._service_next(x).get("kind") == "turno"), None)
        self.assertIsNotNone(s)
        px = site_availability._service_next(s)
        html = site_page_service._page_service(s["id"]).decode()
        self.assertIn(f'/service/{s["id"]}/book?slot={px["dia"]}T{px["hora"]}', html)
        self.assertIn("Más horarios", html)
        # "Más horarios" lleva a ELEGIR el turno: ?slots=1 invierte el
        # wizard (Cuándo primero, la orden después). Sin el flag caía en
        # "Subí tu orden" (responsable del producto, 2026-07-15).
        self.assertIn(f'/service/{s["id"]}/book?slots=1"', html)
        self.assertIn("Primer turno libre", html)
        # Since 2026-11-15 the two buttons say it on their own: the band has
        # no small-print line under it (8666de473).
        self.assertNotIn('<div class="mp-band-sub">', html)
        # la hora, una sola vez — en el botón con verbo; el cuerpo de la banda
        # no repite ni la versión capitalizada original de la fecha
        # (on the page, not in the JSON the doctors' table reads)
        pagina = re.sub(r"<script\b.*?</script>", "", html, flags=re.S)
        self.assertEqual(pagina.count(site_studies._book_label(px)), 1)
        self.assertNotIn(px["v"], pagina)

    def test_el_turno_que_ofrece_la_banda_se_puede_elegir_en_el_wizard(self):
        """Invariante: lo que la banda promete, el wizard lo sabe ofrecer. Antes
        la banda salía de la agenda y el wizard sólo miraba Mi Salud Digital, así
        que ofrecía 'Hoy, 07:30' y después sólo pedía una franja."""
        vistos = 0
        for s in site_catalog._services():
            if not str(s.get("modo", "")).startswith("solicitud"):
                continue
            px = site_availability._service_next(s)
            if px.get("kind") != "turno":
                continue
            vistos += 1
            slots = {(t["dia"], t["hora"])
                     for m in site_availability._appointments_for_service(s).get("medicos", [])
                     for t in m.get("turnos", [])}
            self.assertIn((px["dia"], px["hora"]), slots, s["id"])
        self.assertTrue(vistos)

    def test_breadcrumb_no_repite_el_titulo_del_servicio(self):
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service(s["id"]).decode()
        c = site_centers._centers_by_slug().get(s.get("centro")) or {}
        cl = site_catalog._cluster_by_id(s.get("cluster")) or {}
        self.assertIn("svc-crumb", html)
        self.assertIn(f'/center/{c["slug"]}', html)
        self.assertIn(f'/d/{s["cluster"]}', html)
        self.assertIn(cl["nombre"], html)
        visible = html.split('<main class="wrap">', 1)[1].split(
            '<script id="svc-data"', 1)[0]
        self.assertNotIn("svc-crumb-cur", visible)
        self.assertNotIn(f'>{s["nombre"]}</nav>', visible)

    def test_an_area_named_like_its_center_is_said_once(self):
        # usability round 25, J8: «Zoonosis › Zoonosis › Castración de perro»
        s = {"id": "castracion-de-perro", "nombre": "Castración de perro", "centro": "zoonosis",
             "cluster": "zoonosis", "modo": "solicitud"}
        c = {"slug": "zoonosis", "name": "Zoonosis"}
        with mock.patch.object(site_catalog, "_cluster_by_id",
                               return_value={"id": "zoonosis", "nombre": "zoonosis "}):
            wizard = site_page_service._service_breadcrumb(s, c, include_service=True)
            info = site_page_service._service_breadcrumb(s, c)
        self.assertEqual(wizard.count("Zoonosis</a>") + wizard.count("zoonosis </a>"), 1, wizard)
        self.assertIn('<a href="/center/zoonosis">Zoonosis</a>', wizard)
        self.assertIn('<a href="/service/castracion-de-perro">Castración de perro</a>', wizard)
        self.assertNotIn("/d/zoonosis", wizard)
        self.assertNotIn("/d/zoonosis", info)
        # the wizard redraws the trail after a center change with the same rule
        src = (pathlib.Path(__file__).resolve().parents[1] / "app/modules/turnos/service.mjs").read_text(encoding="utf-8")
        self.assertIn("areaIsCenter", src)

    def test_el_wizard_nombra_el_subtipo_como_lo_lista_su_centro(self):
        # Usability study 2026-11-26: «Clínica y medicina general › Medicina
        # general - Salud de la mujer» said the group twice in one line.
        base = {"centro": "caps-x", "cluster": "clinica", "grupo": "Medicina general", "modo": "solicitud"}
        mujer = dict(base, id="mg-mujer", nombre="Medicina general - Salud de la mujer", variante="Salud de la mujer")
        nino = dict(base, id="mg-nino", nombre="Medicina general - Control del niño", variante="Control del niño")
        suelto = dict(base, id="vac", nombre="Vacunación", grupo="", variante="")
        with mock.patch.object(site_catalog, "_services", return_value=[mujer, nino, suelto]), \
                mock.patch.object(site_catalog, "_cluster_by_id",
                                  return_value={"id": "clinica", "nombre": "Clínica y medicina general"}):
            self.assertEqual(site_page_service._service_short_name(mujer), "Salud de la mujer")
            self.assertEqual(site_page_service._service_short_name(suelto), "Vacunación")
            crumb = site_page_service._service_breadcrumb(
                mujer, {"slug": "caps-x", "name": "CAPS X"}, include_service=True,
                short_name=site_page_service._service_short_name(mujer))
            # a short name equal to the area is not said twice
            mismo = site_page_service._service_breadcrumb(
                mujer, {"slug": "caps-x", "name": "CAPS X"}, include_service=True,
                short_name="Clínica y medicina general")
        self.assertIn('<a href="/service/mg-mujer">Salud de la mujer</a>', crumb)
        self.assertNotIn("Medicina general - Salud", crumb)
        self.assertNotIn("/service/mg-mujer", mismo)
        # two sub-types of one center that would read the same keep their full names
        otro = dict(mujer, id="mg-mujer-2", nombre="Ginecología - Salud de la mujer", grupo="Ginecología")
        with mock.patch.object(site_catalog, "_services", return_value=[mujer, otro]):
            self.assertEqual(site_page_service._service_short_name(mujer), mujer["nombre"])
        # the steps (summary, confirmation, breadcrumb after a center change) read the same name
        src = (pathlib.Path(__file__).resolve().parents[1] / "app/modules/turnos/service.mjs").read_text(encoding="utf-8")
        self.assertIn("data.servicio_corto", src)
        self.assertIn("servicio.id === (data.servicio || {}).id", src)
        # «Te escribimos si algo cambia» only where the server confirms by
        # itself: a concrete time (booking_create._step_auto_confirmation)
        self.assertIn("(servicio.auto_confirmar || servicio.apertura_mismo_dia) && wiz.slotDia && wiz.slotHora", src)
        self.assertNotIn("seConfirmaSolo", src)
        self.assertNotIn('wz-booking-summary-service">\' + esc(servicio.nombre)', src)

    def test_primer_paso_no_promete_confirmar_un_turno_que_se_confirma_solo(self):
        # usability study 2026-11-26 (c2, c8): "te lo confirmamos" above a
        # turno that is then confirmed at once. Server first paint + client.
        _, sub, _, _ = site_page_service._first_wizard_step("solicitud", ["horario"], "", auto=True)
        self.assertIn("queda confirmado", sub)
        self.assertNotIn("te lo confirmamos", sub)
        _, sub, _, _ = site_page_service._first_wizard_step("solicitud", ["horario"], "")
        self.assertIn("te lo confirmamos", sub)
        # With an order too: booking_create confirms those by the same rule.
        _, sub, _, _ = site_page_service._first_wizard_step("solicitud_con_orden", ["horario"], "", auto=True)
        self.assertIn("queda confirmado", sub)
        src = (pathlib.Path(__file__).resolve().parents[1] / "app/modules/turnos/service.mjs").read_text(encoding="utf-8")
        self.assertIn('if (servicio.auto_confirmar || servicio.apertura_mismo_dia) {\n'
                      '        return T("service.slots.pick_note_auto"', src)
        # The page reads the catalog's service, not the walk-in rewrite of it,
        # through the one rule the booking confirms by (code review of
        # usability round 36, finding 5: `site_availability.confirms_itself`).
        page = (pathlib.Path(__file__).resolve().parents[1] / "app/patient_web/site_page_service.py").read_text(encoding="utf-8")
        self.assertIn("site_availability.confirms_itself(s_catalogo)", page)

    @reference_pack_test
    def test_wizard_conserva_centro_area_y_servicio_en_ese_orden(self):
        s = next(x for x in sorted(site_catalog._services(), key=lambda x: str(x.get("id")))
                 if str(x.get("modo", "")).startswith("solicitud")
                 and site_catalog._cluster_by_id(x.get("cluster"))
                 and site_centers._centers_by_slug().get(x.get("centro"))
                 # three distinct words, so each one's position is its own
                 and len({site_catalog._cluster_by_id(x["cluster"])["nombre"], x.get("nombre"),
                          site_centers._centers_by_slug()[x["centro"]]["name"]}) == 3
                 and site_catalog._cluster_by_id(x["cluster"])["nombre"] not in x.get("nombre", ""))
        html = site_page_service._page_service_appointment(s["id"]).decode()
        c = site_centers._centers_by_slug()[s["centro"]]
        cl = site_catalog._cluster_by_id(s["cluster"])
        crumb = html.split('<nav class="svc-crumb"', 1)[1].split("</nav>", 1)[0]
        self.assertLess(crumb.index(c["name"]), crumb.index(cl["nombre"]))
        self.assertLess(crumb.index(cl["nombre"]), crumb.index(s["nombre"]))
        self.assertIn(f'href="/service/{s["id"]}"', crumb)

    @reference_pack_test
    def test_entrada_al_asistente_de_preparacion_es_un_boton(self):
        """No es una guía: es el asistente que lee la orden. Era un link gris
        ('Ver guía') que nadie clickeaba (responsable del producto, 2026-07-12), después una
        tarjeta con un párrafo de tres renglones; desde 2026-07-25 es un botón
        con una sola frase al lado — la acción se ve, no se lee."""
        s = next((x for x in site_catalog._services()
                  if x.get("categoria") == "estudios"
                  and str(x.get("modo", "")).startswith("solicitud")), None)
        self.assertIsNotNone(s)
        html = site_page_service._page_service(s["id"]).decode()
        self.assertIn('<a class="ai-btn"', html)
        self.assertIn(f'/upload-order?service={s["id"]}', html)
        self.assertIn("Subí tu orden</a>", html)
        self.assertNotIn("Ver guía", html)
        # El párrafo largo no vuelve: una frase, no un bloque de texto.
        self.assertNotIn("en menos de un minuto", html)
        self.assertIn('id="svc-prep-title">Cómo prepararte</h2>', html)
        # Since 2026-11-15 the button stands alone: no subtitle beside it.
        self.assertNotIn("ai-line-s", html)
        self.assertNotIn("la preparación exacta de cada estudio", html)
        self.assertNotIn("tipo no especificado", html.lower())
        # Desde 2026-07-29 la página TAMBIÉN muestra la preparación del
        # catálogo. La regla vieja ("en una página genérica como Ecografía, una
        # instrucción aproximada es peor que ninguna") dejaba mudas a las
        # atenciones que no dependen de ninguna orden — vacunación, consulta,
        # odontología. La entrada genérica no promete una preparación exacta:
        # su propio resumen dice que depende de qué parte del cuerpo es.
        self.assertIn("depende de qué parte del cuerpo", html)

    @reference_pack_test
    def test_el_reloj_publico_usa_art_aunque_el_servidor_este_en_utc(self):
        """22:41 ART todavía es 28/7 aunque UTC ya sea 29/7.

        El primer turno debe ser mañana y jamás rotularse como "hoy 07:50".
        """
        # The agendas change with the hospital's edits: the subject is any
        # bookable service whose first slot, seen from 22:41 ART, is the next
        # day — the case a UTC clock would label «hoy».
        ahora_art = datetime.datetime(2026, 7, 28, 22, 41)
        px = None
        with mock.patch.object(site_base, "_now_art", return_value=ahora_art), \
                mock.patch.object(site_availability, "_busy_default", return_value=set()):
            for s in sorted(site_catalog._services(), key=lambda x: str(x.get("id"))):
                if not str(s.get("modo", "")).startswith("solicitud"):
                    continue
                cand = site_availability._service_next(s)
                if cand.get("kind") != "turno":
                    continue
                self.assertGreater(cand["dia"], "2026-07-28", s["id"])
                if cand["dia"] == "2026-07-29" and px is None:
                    px = cand
            # the button's label is read under the same frozen evening
            label = site_studies._book_label(px) if px else ""
        self.assertIsNotNone(px, "some service has a slot the next morning")
        self.assertEqual(px["dia"], "2026-07-29")
        self.assertTrue(px["v"].startswith("Mañana, "), px)
        self.assertTrue(label.startswith("Sacar mañana, "), label)
        self.assertNotIn("hoy", label.lower())

    def test_wizard_vive_en_turno_y_linkea_la_info(self):
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service_appointment(s["id"]).decode()
        self.assertIn("svc-form-host", html)
        c = site_centers._centers_by_slug().get(s.get("centro")) or {}
        # El contexto persiste en todos los pasos y conserva la jerarquía.
        self.assertIn('aria-label="Ubicación"', html)
        self.assertIn(f'href="/service/{s["id"]}"', html)
        self.assertIn(f'href="/center/{c["slug"]}"', html)
        self.assertIn(s["nombre"], html)
        self.assertIn(c["name"], html)
        from app.core import static_fingerprint
        # Both canonical ES modules are published through the client manifest
        # for service.js to import. The deleted classic scripts are absent.
        self.assertIn(static_fingerprint.url("platform/calendar-grid.mjs"), html)
        self.assertIn(static_fingerprint.url("platform/format.mjs"), html)
        self.assertIn(static_fingerprint.module_url("modules/turnos/service.mjs"), html)
        # wz-upload arrives by its fingerprinted URL (cfg.uploadUrl), no import map.
        self.assertNotIn('<script type="importmap">', html)
        self.assertIn(static_fingerprint.module_url("modules/turnos/wz-upload.mjs"), html)
        self.assertIn("takePendingFile: takePendingFile", html)
        self.assertNotIn("calendar-grid" + ".js", html)
        self.assertNotIn("/format.js?v=", html)

    def test_wizard_con_orden_entrega_el_primer_paso_en_el_html_inicial(self):
        """No se deja al footer subir mientras JS arma la zona de carga."""
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service_appointment(s["id"]).decode()
        self.assertIn('aria-label="Paso 1 de 4"', html)
        self.assertIn('id="wz-upzone"', html)
        self.assertIn('id="wz-noorden"', html)
        self.assertIn('La revisamos y te confirmamos el turno.', html)
        # La estructura inicial aparece antes de los scripts diferidos.
        from app.core import static_fingerprint
        self.assertLess(html.index('id="wz-upzone"'),
                        html.index(static_fingerprint.module_url("modules/turnos/service.mjs")))

    def test_la_zona_del_servidor_dice_las_teclas_de_pegar_como_el_modulo(self):
        """no-flash 2026-11-19: the line does not change when wz-upload.mjs
        takes the zone over — the same «⌘V» / «Ctrl+V» rule, not «Ctrl/⌘V»."""
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service_appointment(s["id"]).decode()
        self.assertNotIn("Ctrl/⌘V", html)
        self.assertIn('data-mac="También podés pegarla con ⌘V">También podés pegarla con Ctrl+V</div>', html)
        modulo = (pathlib.Path(__file__).resolve().parents[1]
                  / "app/modules/turnos/wz-upload.mjs").read_text(encoding="utf-8")
        self.assertIn('/Mac|iP(hone|ad|od)/.test(navigator.platform || "") ? "⌘V" : "Ctrl+V"', modulo)
        self.assertIn('/Mac|iP(hone|ad|od)/.test(navigator.platform||"")', html)

    def test_wizard_con_slot_y_sesion_muestra_dos_pasos_desde_el_inicio(self):
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service_appointment(
            s["id"],
            query_string="slot=2026-08-04T08:40",
            current_user={"dni": "20456781"},
        ).decode()
        self.assertIn('aria-label="Paso 1 de 2"', html)
        self.assertIn('"pasos_estimados": ["orden", "confirm"]', html)
        self.assertIn('id="wz-upzone"', html)
        self.assertNotIn("{_WZ_CAMERA_ICON}", html)

    @reference_pack_test
    def test_geriatria_con_titular_joven_no_muestra_subida_antes_de_elegir_persona(self):
        s = site_catalog._service_by_id("geriatria-hospital")
        joven = {"dni": "20456781", "nacimiento": "1990-03-12"}
        html = site_page_service._page_service_appointment(
            s["id"], query_string="slot=2026-08-04T08:40",
            current_user=joven).decode()
        self.assertIn("¿Para quién es la atención?", html)
        self.assertIn("Comprobando para quién es la atención", html)
        self.assertNotIn('id="wz-upzone"', html)

    def test_wizard_sin_orden_no_renderiza_la_subida_del_otro_flujo(self):
        s = self._svc("solicitud")
        html = site_page_service._page_service_appointment(s["id"]).decode()
        # The known first task is server-rendered before deferred canonical
        # modules load. It is a real loading state, not fabricated slots.
        self.assertIn('id="svc-form-host" class="svc-form-host--schedule-boot"', html)
        self.assertIn('class="sec svc-first-schedule" aria-live="polite"', html)
        self.assertIn("Buscando turnos disponibles", html)
        self.assertIn('aria-label="Paso 1 de 3"', html)
        from app.core import static_fingerprint
        self.assertLess(html.index("svc-first-schedule"),
                        html.index(static_fingerprint.module_url("modules/turnos/service.mjs")))
        self.assertNotIn('id="wz-upzone"', html)

    # While the hours load, the host holds a skeleton of the grid the wizard
    # will draw (same blocks, first two days, same number of hours per day),
    # so the page does not move when the real grid lands.
    _SKELETON_SLOTS = {"medicos": [
        {"medico": "Ines Quevedo", "medico_id": "quevedo-ines", "especialidad": "Clinica medica",
         "turnos": [{"dia": "2026-07-29", "hora": "09:00"},
                    {"dia": "2026-07-27", "hora": "08:00"}, {"dia": "2026-07-27", "hora": "08:20"},
                    {"dia": "2026-07-27", "hora": "08:40"},
                    {"dia": "2026-07-28", "hora": "10:00"}, {"dia": "2026-07-28", "hora": "10:20"}]},
        {"medico": "Hugo Montes", "medico_id": "montes-hugo",
         "turnos": [{"dia": "2026-07-30", "hora": "17:00"}]},
    ]}

    def _skeleton_page(self, slots, query_string="", doctor_slots=None, current_user=None,
                       service=None, calls=None):
        s = service or self._svc("solicitud")

        def por_servicio(sv, exclude_token=None):
            if calls is not None:
                calls.append((sv, exclude_token))
            return slots

        with mock.patch.object(site_availability, "_appointments_for_service", side_effect=por_servicio), \
                mock.patch.object(site_availability, "_appointments_for_doctor",
                                  return_value=doctor_slots or {}), \
                mock.patch.object(site_catalog, "_service_by_id", return_value=s):
            return site_page_service._page_service_appointment(
                s["id"], query_string=query_string, current_user=current_user).decode()

    @staticmethod
    def _skeleton_blocks(html):
        card = html[html.index('<div class="wzk-card"'):]
        return [[blk_day.count('class="wzk-chip"') for blk_day in blk.split('class="wzk-day"')[1:]]
                for blk in card.split('class="wzk-blk"')[1:]]

    def test_la_grilla_que_carga_tiene_los_dias_y_horas_de_la_primera_pantalla(self):
        html = self._skeleton_page(self._SKELETON_SLOTS)
        self.assertIn('id="svc-form-host" class="svc-form-host--schedule-boot" data-skel="1"', html)
        self.assertIn('class="sec svc-first-schedule" aria-live="polite" data-skel="1"', html)
        self.assertIn("Buscando turnos disponibles", html)
        # Ines: 27 (3 hours) and 28 (2 hours), the 29 stays behind «Otras fechas»; Hugo: one day.
        self.assertEqual(self._skeleton_blocks(html), [[3, 2], [1]])
        # From 600px the columns are the fullest shown day, from 3 hours (service.mjs does the same).
        self.assertEqual(html.count('class="wzk-blk" style="--wz-cols:3"'), 1)
        self.assertEqual(html.count('class="wzk-blk">'), 1)
        # Only the shown first days count: a long day behind «Otras fechas»
        # would leave the first screen's rows half empty.
        tarde = {"medicos": [{"medico": "Hugo Montes", "medico_id": "montes-hugo",
                              "turnos": [{"dia": "2026-07-27", "hora": "08:00"},
                                         {"dia": "2026-07-28", "hora": "08:00"}]
                                        + [{"dia": "2026-07-29", "hora": f"09:{m:02d}"} for m in (0, 20, 40, 50)]}]}
        html_tarde = self._skeleton_page(tarde)
        self.assertEqual(self._skeleton_blocks(html_tarde), [[1, 1]])
        self.assertIn('class="wzk-blk">', html_tarde)
        self.assertNotIn('style="--wz-cols', html_tarde)
        self.assertIn(site_schedule._friendly_date("2026-07-27", week=True), html)
        self.assertNotIn(site_schedule._friendly_date("2026-07-29", week=True), html)
        self.assertEqual(html.count('class="wzk-otras"'), 2)
        self.assertIn("Clinica medica", html)

    def test_con_medico_elegido_la_grilla_que_carga_es_solo_la_suya(self):
        # The doctor's own agenda goes through the real merge of the API's
        # prefer_medico path; the wizard then keeps only that doctor's block.
        suya = {"medicos": [{"medico": "Hugo Montes", "medico_id": "montes-hugo",
                             "turnos": [{"dia": "2026-07-31", "hora": "16:00"},
                                        {"dia": "2026-07-31", "hora": "16:20"}]}],
                "fuente": "agenda-medico"}
        html = self._skeleton_page(self._SKELETON_SLOTS, query_string="medico=montes-hugo",
                                   doctor_slots=suya)
        # His agenda (31st, two hours) merged with his hour of the service pool (30th).
        self.assertEqual(self._skeleton_blocks(html), [[1, 2]])
        self.assertIn("Hugo Montes", html)
        self.assertNotIn("Ines Quevedo", html)

    def test_la_grilla_que_carga_lee_el_servicio_del_catalogo_y_los_turnos_propios(self):
        # A same-day walk-in is a «solicitud» for the wizard, but its hours are
        # read from the catalog service (today only), as /api/service-slots does;
        # the account's own holds stay in the grid, as in the API.
        walkin = dict(self._svc("solicitud"), modo="walkin", apertura_mismo_dia=True)
        from app.modules.turnos import slot_holds
        user = {"dni": "30111222", "nombre": "Paciente Prueba"}
        calls = []
        html = self._skeleton_page(self._SKELETON_SLOTS, current_user=user, service=walkin, calls=calls)
        self.assertIn('class="wzk-card"', html)
        self.assertEqual([sv.get("modo") for sv, _ in calls], ["walkin"])
        self.assertEqual(calls[0][1], slot_holds.own_tokens(None, user) or None)

    def test_mas_horarios_con_orden_pinta_la_grilla_y_no_la_subida(self):
        # «Más horarios» (?slots=1) on a service that needs a referral: the
        # time comes first, so the first paint is its title and its grid,
        # never «Subí tu orden» over an empty host (no-flash, 2026-11-19).
        s = self._svc("solicitud_con_orden")
        html = self._skeleton_page(self._SKELETON_SLOTS, query_string="slots=1", service=s)
        self.assertIn('id="svc-title">Elegí un horario</h1>', html)
        self.assertIn("Te lo confirmamos con tu orden.", html)
        self.assertIn('id="svc-form-host" class="svc-form-host--schedule-boot" data-skel="1"', html)
        self.assertEqual(self._skeleton_blocks(html), [[3, 2], [1]])
        self.assertNotIn('id="wz-upzone"', html)
        # Without the flag the same service still opens on the upload.
        html_orden = self._skeleton_page(self._SKELETON_SLOTS, service=s)
        self.assertIn('id="svc-title">Subí tu orden</h1>', html_orden)
        self.assertIn('id="wz-upzone"', html_orden)
        self.assertNotIn('class="wzk-card"', html_orden)

    def test_sin_horarios_libres_queda_la_espera_con_su_lugar_reservado(self):
        html = self._skeleton_page({"medicos": []})
        self.assertIn('id="svc-form-host" class="svc-form-host--schedule-boot">', html)
        self.assertNotIn('data-skel="1"', html)
        self.assertIn("Buscando turnos disponibles", html)

    def test_wizard_sin_orden_con_turno_preseleccionado_conserva_su_espera_unica(self):
        s = self._svc("solicitud")
        html = site_page_service._page_service_appointment(
            s["id"], query_string="slot=2026-08-04T08:40").decode()
        # The shared stylesheet necessarily names the schedule shell; this
        # selected-slot route must not instantiate it in the actual host.
        self.assertNotIn('id="svc-form-host" class="svc-form-host--schedule-boot"', html)
        self.assertNotIn('class="sec svc-first-schedule"', html)
        # ...and the host is not blank until the module loads (usability round
        # 25, J7): the wait service.mjs pantallaEspera() keeps, already painted
        self.assertIn('<div id="svc-form-host"><div class="sec"><div class="wz-card wz-boot">'
                      '<div class="wz-spin"><i></i> Preparando tu solicitud…</div></div></div></div>', html)

    def test_every_entry_paints_its_own_step_from_the_first_frame(self):
        # usability round 25, J7
        paso = site_page_service._first_wizard_step
        # a chosen time, with or without a session: the wait, no other step's line
        for pasos in (["confirm"], ["cuenta", "confirm"]):
            for modo in ("solicitud", "solicitud_con_orden"):
                with self.subTest(pasos=pasos, modo=modo):
                    stepper, sub, form, clase = paso(modo, pasos, "")
                    # the wait has no step counter: service.mjs paints none
                    # until a step needs the person (stepHeader)
                    self.assertEqual(stepper, "")
                    self.assertEqual(sub, "")
                    self.assertIn("wz-boot", form)
                    self.assertEqual(clase, "")
        # «Cambiar día»: the grid, without the line of a new request
        _, sub, form, _ = paso("solicitud", ["horario", "confirm"], "", auto=True, change=True)
        self.assertEqual(sub, "")
        self.assertIn("svc-first-schedule", form)
        # a move with its time chosen: the wait alone. Whether it lands on the
        # confirmation or — the time gone — back on the grid is the client's
        # to find out, so no step is marked before it knows.
        stepper, sub, form, clase = paso("solicitud", ["horario", "confirm"], "<skel>", auto=True,
                                         change=True, slot=True)
        self.assertEqual((stepper, sub, clase), ("", "", ""))
        self.assertIn("wz-boot", form)
        self.assertNotIn("<skel>", form)
        # the client keeps that wait instead of repainting it, and its wait
        # writes no counter either: only stepHeader() does
        src = (pathlib.Path(__file__).resolve().parents[1] / "app/modules/turnos/service.mjs").read_text(encoding="utf-8")
        self.assertIn('if (!host.querySelector(".wz-boot")) {', src)
        espera = src[src.index("function pantallaEspera()"):]
        self.assertNotIn("setSteps(", espera[:espera.index("\n    }\n")])

    # The public cut keeps real names out of the tree, so the doctor is chosen
    # from the reference pack by shape and its MSD name («APELLIDO, NOMBRE»,
    # surname first, no middle name) is built from the catalog's natural order.
    @staticmethod
    def _msd_name(m):
        partes = str(m.get("nombre") or "").split()
        return f"{partes[-1].upper()}, {partes[0].upper()}" if len(partes) >= 2 else ""

    def _msd_match(self, secundario):
        for m in sorted(site_catalog._doctors(), key=lambda x: str(x.get("id"))):
            nombre = self._msd_name(m)
            if not nombre:
                continue
            centros = ({x.get("centro") for x in (m.get("centros") or []) if x.get("centro")}
                       - {m.get("centro")}) if secundario else {m.get("centro")}
            clusters = site_catalog._doctor_clusters(m)
            for s in site_catalog._services():
                if s.get("centro") in centros and s.get("cluster") and s["cluster"] in clusters:
                    encontrado = site_doctors._doctor_catalog_by_name(nombre, s)
                    if encontrado and encontrado["id"] == m["id"]:
                        return m, nombre, s, encontrado
        raise AssertionError("no catalog doctor matched its own MSD name")

    @reference_pack_test
    def test_nombre_msd_linkea_al_medico_del_catalogo(self):
        m, nombre, s, encontrado = self._msd_match(secundario=False)
        self.assertEqual(encontrado["id"], m["id"])
        # A service at a center the doctor never works in does not match.
        ajeno = next((x for x in site_catalog._services()
                      if x.get("centro") and x["centro"] != m.get("centro")
                      and x["centro"] not in {c.get("centro") for c in (m.get("centros") or [])}),
                     None)
        if ajeno:
            self.assertIsNone(site_doctors._doctor_catalog_by_name(nombre, ajeno))

    @reference_pack_test
    def test_nombre_msd_matchea_un_centro_secundario_del_medico(self):
        m, _nombre, s, encontrado = self._msd_match(secundario=True)
        self.assertNotEqual(s["centro"], m.get("centro"))
        self.assertEqual(encontrado["nombre"], m["nombre"])
        self.assertEqual(encontrado["especialidad"], m["especialidad"])

    def test_medico_elegido_queda_primero_sin_ocultar_los_demas(self):
        generic = {
            "medicos": [
                {"medico": "Hugo Montes", "medico_id": "montes-hugo",
                 "turnos": [{"dia": "2026-08-06", "hora": "17:00"}]}
            ],
            "fuente": "msd",
        }
        preferred = {
            "medicos": [
                {"medico": "Ines Quevedo", "medico_id": "quevedo-ines",
                 "turnos": [{"dia": "2026-07-27", "hora": "08:00"}]}
            ],
            "fuente": "agenda-medico",
        }
        with mock.patch.object(site_availability, "_appointments_for_service", return_value=generic), \
                mock.patch.object(site_availability, "_appointments_for_doctor", return_value=preferred):
            out = site_availability._appointments_for_service_preferred(
                {"id": "medicina-general-ostende"}, "quevedo-ines"
            )
        self.assertEqual(
            [m["medico_id"] for m in out["medicos"]],
            ["quevedo-ines", "montes-hugo"],
        )

    @reference_pack_test
    def test_link_de_turno_del_medico_conserva_el_medico(self):
        s = site_catalog._service_by_id("medicina-general-ostende")
        px = {"kind": "turno", "dia": "2026-07-27", "hora": "08:00"}
        fields = site_listing._slot_fields(s, px, "quevedo-ines")
        self.assertIn("medico=quevedo-ines", fields["slot_href"])
        self.assertIn("slots=1", fields["info_href"])
        self.assertIn("medico=quevedo-ines", fields["info_href"])

    @reference_pack_test
    def test_walkin_no_tiene_wizard(self):
        s = self._svc("walkin_con_orden") or self._svc("walkin")
        self.assertIsNotNone(s)
        self.assertIsNone(site_page_service._page_service_appointment(s["id"]))

    @reference_pack_test
    def test_walkin_linkea_centro_y_telefono_sin_etiquetas_redundantes(self):
        s = site_catalog._service_by_id("testeo-rapido-ostende")
        c = site_centers._centers_by_slug()["caps-ostende"]
        html = site_page_service._page_service(s["id"]).decode()
        visible = html.split('<main class="wrap">', 1)[1].split('<script id="svc-data"', 1)[0]
        self.assertIn('class="svc-contact"', visible)
        self.assertIn('class="svc-req"', visible)
        self.assertIn('data-semana data-titulo="Horarios"', visible)
        self.assertIn(f'href="/center/{c["slug"]}"', html)
        # the address is plain text: the center's page has the route (the product owner, 2026-11-19)
        self.assertIn('<span class="ci-ico">', visible)
        self.assertNotIn("google.com/maps", visible)
        # The center's call links (phone, WhatsApp — whichever the pack has).
        llamadas = site_centers._center_call_links(c, "stz-link")
        self.assertTrue(llamadas, "the walk-in center publishes a way to call it")
        for link in llamadas:
            self.assertIn(link, visible)
        self.assertNotIn("<b>Dónde:</b>", html)
        self.assertNotIn("<b>Dirección:</b>", html)
        self.assertNotIn("<b>Teléfono:</b>", html)
        self.assertEqual(visible.count("No necesitás turno."), 1)
        self.assertEqual(visible.count("No necesitás orden médica."), 1)
        self.assertIn("no informa una hora de cierre", visible)
        self.assertNotIn("cartel--walkin", visible)

    @reference_pack_test
    def test_walkin_usa_tres_secciones_iguales_y_no_promociona_subir_orden(self):
        s = site_catalog._service_by_id("laboratorio-hospital")
        html = site_page_service._page_service(s["id"]).decode()
        visible = html.split('<main class="wrap">', 1)[1].split(
            '<script id="svc-data"', 1)[0]
        self.assertEqual(visible.count('<section class="svc-major'), 3)
        self.assertIn(">Requisitos</h2>", visible)
        self.assertIn(">Cómo prepararte</h2>", visible)
        self.assertIn(">Dónde se atiende</h2>", visible)
        # La preparación ocupa la fila entera de abajo (responsable del producto, 2026-07-29): en
        # tres columnas iguales quedaba angosta y larguísima al lado de dos
        # tarjetas casi vacías.
        self.assertIn('class="svc-major svc-major--prep"', visible)
        self.assertNotIn("Subí tu orden", visible)
        self.assertEqual(visible.count("Podés tomar agua"), 1)
        self.assertIn("hora de presentación", visible)
        from app.core import static_fingerprint
        self.assertIn(static_fingerprint.url("platform/week.mjs"), html)

    def test_cambio_de_centro_solo_se_ofrece_si_hay_un_equivalente(self):
        unico = {
            "id": "solo", "nombre": "Ecografía", "centro": "hospital",
            "modo": "solicitud_con_orden", "edad": {}, "cluster": "imagenes",
        }
        otro_centro = {
            "id": "otro", "nombre": "Ecografía", "centro": "caps",
            "modo": "solicitud_con_orden", "edad": {}, "cluster": "imagenes",
        }
        distinto = {
            "id": "distinto", "nombre": "Radiografía", "centro": "caps",
            "modo": "solicitud_con_orden", "edad": {}, "cluster": "imagenes",
        }
        with mock.patch.object(site_catalog, "_services", return_value=[unico, distinto]):
            self.assertFalse(site_catalog._can_change_center(unico))
        with mock.patch.object(site_catalog, "_services",
                               return_value=[unico, otro_centro]):
            self.assertTrue(site_catalog._can_change_center(unico))

    @reference_pack_test
    def test_cada_rango_de_horario_publicado_va_hacia_adelante(self):
        # Since 2026-10-27 the hours are the hospital team's own edits (a
        # start-only «Miércoles de 16Hs» is theirs to write), so the test pins
        # their shape, not our earlier values: every «de H a H» range closes
        # after it opens — a reversed one empties that day in the week grid.
        # Hours, not ages («de 2 a 5 años»); an overnight shift («de 20 a 8 h»)
        # is a range that runs forward too.
        rango = re.compile(r"\bde\s+(\d{1,2})(?:[:.](\d{2}))?\s*a\s+(\d{1,2})(?:[:.](\d{2}))?"
                           r"(?!\s*(?:años|meses|semanas|días))")
        vistos = 0
        for s in site_catalog._services():
            for m in rango.finditer(str(s.get("horario") or "")):
                vistos += 1
                desde = int(m.group(1)) * 60 + int(m.group(2) or 0)
                hasta = int(m.group(3)) * 60 + int(m.group(4) or 0)
                nocturno = desde >= 18 * 60 and hasta <= 12 * 60
                self.assertTrue(hasta > desde or nocturno, (s["id"], s["horario"]))
        self.assertTrue(vistos)

    @reference_pack_test
    def test_odontologia_tiene_descripcion_editable_y_sin_repeticiones(self):
        s = site_catalog._service_by_id("odontologia-ostende")
        html = site_page_service._page_service(s["id"]).decode()
        visible = html.split('<main class="wrap">', 1)[1].split('<script id="svc-data"', 1)[0]
        self.assertIn(s["descripcion"], visible)
        self.assertLess(visible.index("<h1"), visible.index("svc-lede"))
        # Dónde se atiende primero y Requisitos al lado (responsable del producto, 2026-07-29);
        # la preparación, entera, debajo de las dos.
        self.assertLess(visible.index("svc-lede"), visible.index("Dónde se atiende"))
        self.assertLess(visible.index("Dónde se atiende"), visible.index("Requisitos"))
        self.assertLess(visible.index("Requisitos"), visible.index("Cómo prepararte"))
        self.assertEqual(visible.count("No necesitás turno."), 1)
        # El horario se cuenta como texto visible: el atributo data-horario
        # del host de la semana es el dato para week.mjs, no una repetición.
        texto = re.sub(r"<[^>]+>", " ", visible)
        self.assertEqual(texto.count(s["horario"]), 1)

    def test_nombre_lleva_a_info_y_turno_lleva_al_wizard(self):
        con = self._svc("solicitud_con_orden")
        self.assertEqual(site_listing._service_center_row(con)["href"],
                         f'/service/{con["id"]}')
        self.assertEqual(site_listing._service_center_row(con)["turno_href"],
                         f'/service/{con["id"]}/book')
        self.assertEqual(site_listing._service_area_row(con)["href"],
                         f'/service/{con["id"]}')
        self.assertEqual(site_listing._service_area_row(con)["turno_href"],
                         f'/service/{con["id"]}/book')
        walk = self._svc("walkin_con_orden") or self._svc("walkin")
        self.assertEqual(site_listing._service_center_row(walk)["href"],
                         f'/service/{walk["id"]}')

    @reference_pack_test
    def test_como_prepararte_va_al_final(self):
        """el responsable del producto, 2026-07-29: la preparación importa recién cuando ya tenés el
        turno — va última, después de dónde, cuándo y quién. Arriba de todo
        hacía que la página repitiera la orden cuatro veces antes de decir
        dónde te atienden."""
        html = site_page_service._page_service("ecografia-hospital").decode()
        prep = html.index('id="svc-prep-title"')
        self.assertGreater(prep, html.index("Se atiende en"))
        self.assertGreater(prep, html.index("data-semana"))

    @reference_pack_test
    def test_servicio_muestra_profesionales_con_foto_y_proximo_turno(self):
        html = site_page_service._page_service("cirugia-pinamar").decode()
        self.assertIn('id="service-doctors"', html)
        self.assertIn('"title": "Quién atiende"', html)
        self.assertIn('"avatar": true', html)
        self.assertIn('"key": "proximo"', html)
        # platform/listing.mjs is fingerprinted: the page loads the table
        # engine as type=module at its content-hashed URL, never `?v=`.
        from app.core import static_fingerprint
        self.assertIn('type="module"', html)
        self.assertIn(static_fingerprint.url("platform/listing.mjs"), html)
        self.assertNotIn("/listing.js?v=", html)

    def test_la_banda_no_repite_que_hace_falta_la_orden(self):
        """La etiqueta "Con orden" de la banda murió (responsable del producto, 2026-07-29): la
        tarjeta "Cómo funciona", justo abajo, ya explica la orden completa —
        en la banda era la misma palabra por cuarta vez. La orden se sigue
        diciendo, una vez, en el cartel."""
        s = self._svc("solicitud_con_orden")
        html = site_page_service._page_service(s["id"]).decode()
        # el <span> concreto, no el token: la regla CSS compartida sigue en el
        # <style> del shell (la banda del médico la usa)
        self.assertNotIn('<span class="mp-band-badge">', html)
        cartel = html.split('class="cartel"')[1].split("</div>")[0]
        self.assertIn("orden", cartel.lower())


class TituloDelWizardTestCase(unittest.TestCase):
    """El h1 sale escrito para el paso donde el wizard va a aterrizar.

    Con el turno ya elegido en la URL (?slot=), "Cuándo" está resuelto: con
    sesión abierta se aterriza en Confirmá y sin sesión en Autorizá. Escribirlo
    ya en el servidor es lo que evita que se vea el título de otro paso durante
    una fracción de segundo (responsable del producto, 2026-07-27)."""

    def test_sin_slot_el_titulo_es_el_del_primer_paso(self):
        self.assertEqual(site_page_service._h1_wizard("solicitud"), "Elegí un turno")
        self.assertEqual(site_page_service._h1_wizard("solicitud_con_orden"), "Subí tu orden")

    def test_cambiar_dia_son_dos_pasos_y_su_titulo(self):
        """?change=<id>: no order to upload and no account to create, with or without a session."""
        for modo in ("solicitud", "solicitud_con_orden"):
            self.assertEqual(
                site_page_service._estimated_steps(modo, "slots=1&change=77"), ["horario", "confirm"])
            self.assertEqual(
                site_page_service._h1_wizard(modo, "slots=1&change=77"), "Elegí el nuevo día y horario")
        self.assertEqual(
            site_page_service._estimated_steps("solicitud_con_orden", "change=x"), ["orden", "horario", "cuenta", "confirm"])

    def test_cambio_con_horario_abre_en_confirmar(self):
        """The limit's «Mover tu turno al …» carries the time: the first paint
        is the confirmation, not the grid (usability round 12, J34)."""
        for modo in ("solicitud", "solicitud_con_orden"):
            self.assertEqual(
                site_page_service._h1_wizard(modo, "change=77&slot=2026-12-04T10%3A15"), "Confirmá el cambio")

    def test_mas_horarios_con_orden_el_titulo_es_elegir_horario(self):
        """«Más horarios» (?slots=1) pone «Cuándo» primero: el título no
        promete la subida que todavía no toca (no-flash, 2026-11-19)."""
        self.assertEqual(
            site_page_service._h1_wizard("solicitud_con_orden", "slots=1"),
            "Elegí un horario")
        self.assertEqual(
            site_page_service._h1_wizard("solicitud_con_orden", "slots=1&slot=2026-07-28T09:30"),
            "Subí tu orden")

    def test_con_slot_y_sesion_el_titulo_es_confirma(self):
        self.assertEqual(
            site_page_service._h1_wizard(
                "solicitud", "slot=2026-07-28T09:30",
                {"dni": "99000001"}),
            "Confirmá tu solicitud")

    def test_con_slot_sin_sesion_el_titulo_es_autoriza(self):
        self.assertEqual(
            site_page_service._h1_wizard("solicitud", "slot=2026-07-28T09:30"),
            "Creá tu cuenta o ingresá")

    def test_con_orden_pendiente_el_primer_paso_sigue_siendo_subirla(self):
        """Elegir el turno no saltea la orden: sin ?order= el wizard arranca
        igual en la subida, así que el título no puede prometer otra cosa."""
        user = {"dni": "99000001"}
        self.assertEqual(
            site_page_service._h1_wizard(
                "solicitud_con_orden", "slot=2026-07-28T09:30", user),
            "Subí tu orden")
        self.assertEqual(
            site_page_service._h1_wizard(
                "solicitud_con_orden",
                "slot=2026-07-28T09:30&order=tok", user),
            "Confirmá tu solicitud")

    def test_sin_contexto_o_sin_usuario_no_rompe(self):
        self.assertEqual(site_page_service._h1_wizard("solicitud"), "Elegí un turno")
        self.assertEqual(
            site_page_service._h1_wizard("solicitud", "slot=2026-07-28T09:30"),
            "Creá tu cuenta o ingresá")

    def test_con_medico_elegido_el_titulo_es_turno_con(self):
        """«Hay turno con <médico> …» del listado lleva a la reserva con esa
        persona: el título lo dice, con o sin sesión (responsable del
        producto, 2026-11-19)."""
        medico = {"id": "wu-carlos", "nombre": "Carlos Wu"}
        for user in ({"dni": "99000001"}, None):
            self.assertEqual(
                site_page_service._h1_wizard(
                    "solicitud", "slot=2026-07-28T09:30&medico=wu-carlos", user, medico=medico),
                "Turno con Carlos Wu")
        # la orden pendiente sigue mandando: primero se sube
        self.assertEqual(
            site_page_service._h1_wizard(
                "solicitud_con_orden", "slot=2026-07-28T09:30&medico=wu-carlos",
                {"dni": "99000001"}, medico=medico),
            "Subí tu orden")

    def test_el_medico_del_enlace_solo_con_horario_elegido(self):
        svc = {"id": "clinica", "cluster": "clinica"}
        doc = {"id": "wu-carlos", "nombre": "Carlos Wu", "cluster": "clinica"}
        qs = "slot=2026-07-28T09:30&medico=wu-carlos"
        con_foto = {"avatar": "background-image:url('/avatar-sprite/x.webp')"}
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=doc), \
                mock.patch.object(site_doctors, "_doctor_avatar_fields", return_value=con_foto):
            self.assertIsNone(site_page_service._wizard_doctor(svc, "medico=wu-carlos"))
            self.assertIsNone(site_page_service._wizard_doctor(svc, "slot=2026-07-28T09:30"))
            self.assertEqual(
                site_page_service._wizard_doctor(svc, qs),
                {"id": "wu-carlos", "nombre": "Carlos Wu", "avatar": con_foto["avatar"]})
        # sin foto no hay cara: ni avatar ni círculo de iniciales
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=doc), \
                mock.patch.object(site_doctors, "_doctor_avatar_fields", return_value={}):
            self.assertNotIn("avatar", site_page_service._wizard_doctor(svc, qs))
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=None):
            self.assertIsNone(site_page_service._wizard_doctor(svc, "slot=2026-07-28T09:30&medico=nadie"))

    def test_el_medico_del_enlace_atiende_en_este_servicio(self):
        """Un enlace viejo o editado (`?medico=` de otro servicio, una fila de
        rol como Enfermería) no titula la página con otra persona."""
        svc = {"id": "clinica", "cluster": "clinica"}
        qs = "slot=2026-07-28T09:30&medico=x"
        otro = {"id": "x", "nombre": "Carlos Wu", "cluster": "cardiologia"}
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=otro), \
                mock.patch.object(site_availability, "_doctor_service_agendas", return_value=[]):
            self.assertIsNone(site_page_service._wizard_doctor(svc, qs))
        # sus ventanas en este servicio bastan aunque la especialidad sea otra
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=otro), \
                mock.patch.object(site_availability, "_doctor_service_agendas", return_value=[{"id": "a"}]), \
                mock.patch.object(site_doctors, "_doctor_avatar_fields", return_value={}):
            self.assertEqual(site_page_service._wizard_doctor(svc, qs)["nombre"], "Carlos Wu")
        rol = {"id": "x", "nombre": "Enfermería", "cluster": "clinica", "rol": True}
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=rol):
            self.assertIsNone(site_page_service._wizard_doctor(svc, qs))
        # un nombre gritado no llega así al título
        gritado = {"id": "x", "nombre": "PEREZ JUAN CARLOS", "cluster": "clinica"}
        with mock.patch.object(site_doctors, "_doctor_by_id", return_value=gritado), \
                mock.patch.object(site_doctors, "_doctor_avatar_fields", return_value={}):
            self.assertEqual(site_page_service._wizard_doctor(svc, qs)["nombre"], "Perez Juan Carlos")


class TestServicioInfoI18n(unittest.TestCase):
    """i18n del 2026-08-04: en inglés la banda, el cartel y las etiquetas de
    la página de servicio se traducen; en castellano el render sigue siendo
    byte a byte el de siempre (i18n_audit.py lo verifica contra origin/main
    en el gate compartido; acá se fija el contrato en un test unitario)."""

    def _svc_con_orden(self):
        return next((s for s in site_catalog._services()
                     if str(s.get("modo", "")).startswith("solicitud")), None)

    def _en(self, fn):
        token = i18n._ACTIVE.set("en")
        try:
            return fn()
        finally:
            i18n._ACTIVE.reset(token)

    def test_banda_y_mas_horarios_en_ingles(self):
        s = next((x for x in site_catalog._services()
                  if str(x.get("modo", "")).startswith("solicitud")
                  and site_availability._service_next(x).get("kind") == "turno"), None)
        self.assertIsNotNone(s)
        html_en = self._en(lambda: site_page_service._page_service(s["id"]).decode())
        self.assertIn("First available appointment", html_en)
        self.assertIn("More times", html_en)
        self.assertNotIn("class=\"mp-band-sub\"", html_en)  # sub-line dropped (review 2026-11-15)
        self.assertNotIn("Primer turno libre", html_en)
        self.assertNotIn("Más horarios", html_en)

    def test_cartel_como_funciona_en_ingles(self):
        s = next((x for x in site_catalog._services()
                  if str(x.get("modo", "")).startswith("solicitud") and x.get("cartel")), None)
        self.assertIsNotNone(s)
        html_en = self._en(lambda: site_page_service._page_service(s["id"]).decode())
        self.assertIn("How it works", html_en)
        self.assertNotIn("Cómo funciona", html_en)

    def test_castellano_sigue_siendo_el_de_siempre(self):
        """Sin idioma activo (instalación de un solo idioma, o request sin
        bind), _page_service/_service_info_request tienen que devolver
        exactamente lo mismo que antes de esta ronda de i18n."""
        s = next((x for x in site_catalog._services()
                  if str(x.get("modo", "")).startswith("solicitud")
                  and site_availability._service_next(x).get("kind") == "turno"), None)
        self.assertIsNotNone(s)
        html_es = site_page_service._page_service(s["id"]).decode()
        self.assertIn("Primer turno libre", html_es)
        self.assertIn("Más horarios", html_es)
        self.assertNotIn("class=\"mp-band-sub\"", html_es)  # sub-line dropped (review 2026-11-15)


class TestHorarioDisplayI18n(unittest.TestCase):
    """_horario_display() (bug real, demo, 2026-08-05): el `horario` de un
    médico/servicio ("Lunes a viernes de 08:00 a 12:00") se lee tal cual en
    castellano (el parser de hours.mjs necesita el dato crudo,
    pack_l10n.py regla 4) pero tiene que decir "Monday to Friday from 08:00
    to 12:00" en inglés — nunca un mix castellano/inglés."""

    def _en(self, fn):
        token = i18n._ACTIVE.set("en")
        try:
            return fn()
        finally:
            i18n._ACTIVE.reset(token)

    def test_rango_de_dias_y_horas(self):
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Lunes a viernes de 08:00 a 12:00")),
            "Monday to Friday from 08:00 to 12:00")

    def test_conector_y_entre_dos_dias_sueltos(self):
        # "y" es MÁS común que "a" en el pack real ("Martes y jueves de…") —
        # antes de esto sólo el rango con "a" se traducía.
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Martes y jueves de 10 a 13 h")),
            "Tuesday and Thursday from 10 to 13 h")

    def test_lista_de_tres_dias(self):
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Lunes, martes y miércoles de 12 a 14 h")),
            "Monday, Tuesday and Wednesday from 12 to 14 h")

    def test_fin_de_semana_en_plural(self):
        # the pack writes weekends in the plural, as hours.mjs reads them (2026-11-16)
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Sábados y domingos de 9 a 12 h")),
            "Saturday and Sunday from 9 to 12 h")
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Lunes a viernes de 8 a 12 h y domingos de 9 a 12 h")),
            "Monday to Friday from 8 to 12 h and Sunday from 9 to 12 h")

    def test_rango_de_horas_sin_dia(self):
        # walk-in sin día ("14:00 a 18:00") — una guarda vieja lo dejaba
        # intacto porque "todavía no apareció ningún día" en la cadena.
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("14:00 a 18:00")),
            "14:00 to 18:00")

    def test_apertura_puntual_a_las(self):
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Jueves a las 7 h")),
            "Thursday at 7 h")

    def test_prosa_ajena_a_un_rango_no_se_toca(self):
        # revisión de código, 2026-08-05: sacar la guarda vieja del todo
        # traducía también "de 24" en una frase que no es un horario.
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("Servicio de 24 horas")),
            "Servicio de 24 horas")
        self.assertEqual(
            self._en(lambda: site_schedule._horario_display("El primer día hábil de cada mes")),
            "El primer día hábil de cada mes")

    def test_round_the_clock_reads_in_the_visitors_language(self):
        # usability round 25, J2: «Hours — Las 24 horas, todos los días» on the
        # English page of the demo's Guardia
        for h in ("Las 24 horas, todos los días", "24 hs, todos los dias", "24 horas", "24 hs.",
                  "Todos los días, las 24 horas", "Todos los días las 24 hs", " Las 24 h todos los días. "):
            self.assertTrue(site_schedule.round_the_clock(h), h)
            self.assertEqual(self._en(lambda h=h: site_schedule._horario_display(h)),
                             "24 hours a day, every day", h)
        # hours of some days only, and prose that merely mentions 24 hours, are not it
        for h in ("Lunes a viernes las 24 horas", "Servicio de 24 horas", "Lunes de 8 a 24 h", ""):
            self.assertFalse(site_schedule.round_the_clock(h), h)
        # the WHOLE horario says it: «24 h» as a closing hour next to «todos los
        # días», or a second sentence with other hours, is printed as written
        # (code review of round 25)
        for h in ("Todos los días de 8 a 24 h", "Todos los dias de 0 a 24 hs",
                  "Guardia 24 hs. Consultorios todos los días de 8 a 14 h",
                  "Las 24 horas, todos los días. Consultorios de 8 a 14 h",
                  "Las 24 horas, todos los días menos feriados"):
            self.assertFalse(site_schedule.round_the_clock(h), h)
            self.assertNotEqual(self._en(lambda h=h: site_schedule._horario_display(h)),
                                "24 hours a day, every day", h)
        self.assertEqual(site_schedule._horario_display("Las 24 horas, todos los días"),
                         "Las 24 horas, todos los días")

    def test_castellano_no_se_mueve_ni_un_byte(self):
        for h in ("Lunes a viernes de 08:00 a 12:00", "14:00 a 18:00",
                  "Martes y jueves de 10 a 13 h"):
            self.assertEqual(site_schedule._horario_display(h), h)

    def test_todos_los_horarios_reales_del_pack_traducen_sin_dejar_dias_en_castellano(self):
        """Barrido sobre servicios.json + medicos.json: ninguno debe quedar
        con un nombre de día en castellano después de traducir (mezcla
        castellano/inglés, el defecto real de esta ronda)."""
        dias_es = r"\b(Lunes|Martes|Mi[ée]rcoles|Jueves|Viernes|S[áa]bado|Domingo" \
                  r"|lunes|martes|mi[ée]rcoles|jueves|viernes|s[áa]bado|domingo)\b"
        horarios = {s.get("horario") for s in site_catalog._services() if s.get("horario")}
        horarios |= {m.get("horario") for m in site_catalog._professionals() if m.get("horario")}
        self.assertTrue(horarios)
        for h in horarios:
            out = self._en(lambda h=h: site_schedule._horario_display(h))
            self.assertNotRegex(out, dias_es, f"{h!r} -> {out!r}")


class TestHorarioEnHtml(unittest.TestCase):
    """The hours are text in the HTML, not only a data-horario attribute that
    week.mjs paints (SEO audit 2026-10-01, Pinamar item 9: a crawler that
    runs no script read «No pudimos cargar los horarios» instead of them)."""

    @staticmethod
    def _visible(html):
        import re
        html = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", html)
        html = re.sub(r"<(\w+)\b[^>]*\shidden\b[^>]*>[\s\S]*?</\1>", " ", html)
        return " ".join(re.sub(r"<[^>]+>", " ", html).split())

    def test_week_markup_prints_title_and_hours(self):
        html = site_listing._week_markup("Lunes a viernes de 8 a 12 h", "Horarios")
        visible = self._visible(html)
        self.assertIn("Horarios", visible)
        self.assertIn("Lunes a viernes de 8 a 12 h", visible)
        # week.mjs repaints the host, so the server text and the grid's own
        # <h2 class="sem-t"> never show together; the recovery stays hidden.
        self.assertIn('<h2 class="sem-t">Horarios</h2>', html)
        self.assertIn("data-semana-error hidden", html)

    def test_service_page_has_its_hours_without_scripts(self):
        s = next(x for x in site_catalog._services()
                 if (x.get("horario") or "").startswith("Lunes a viernes de"))
        visible = self._visible(site_page_service._page_service(s["id"]).decode())
        self.assertIn(s["horario"], visible)


class TestBaseDelModulo(unittest.TestCase):
    """The pages read the catalog overlay and the free slots from the database.
    Run alone (`backend-focused`, `unittest discover -p test_servicio_info.py`)
    this file used to fall through to the shared development database: once a
    branch stamped it with an Alembic revision this checkout does not know,
    every connection retried the schema bootstrap and failed, and the file took
    over 55 minutes instead of seconds (2026-11-06). The module owns a
    throwaway database at head instead, whatever state the shared one is in."""

    def test_el_modulo_corre_en_su_propia_base(self):
        from urllib.parse import urlsplit

        from app.core import db

        if not _db.have_db:
            self.skipTest(_db.skip_reason or "sin Postgres de test")
        name =urlsplit(db._db_url()).path.lstrip("/")
        self.assertTrue(name.startswith("sana_turnos_test_servicio_info"), name)


if __name__ == "__main__":
    unittest.main()
