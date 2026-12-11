"""The first paint of /admin/cola is the same screen the page settles on.

The product owner, 2026-10-26 (salud /admin/cola under an admin): «the page loads w the list of all
doctors on the screen briefly». The first paint shows what the controller keeps: only
doctors with appointments, no doctor column on the doctor's screen, and the «no
appointments» line only when there is not even a free slot.

2026-11-16: the list jumped when admin-queue.mjs answered (64 px at 1440, 76 pt at 390):
the server drew its own plain table. It now prints the controller's own screen — the
controls row, «Cargar turnos en HSI», the table with the same columns, header and cells
(app/admin_panel/admin_cola_initial.py + templates/admin/partials/day_queue_initial.html).
The browser half (positions before/after the controller) is
tests/e2e/admin-cola-boot-parity.spec.mjs.
"""
import datetime
import re
import unittest

import markupsafe

from app.core import ai_register, i18n, jinja_env
from app.admin_panel import admin_cola_initial


NOW = datetime.datetime(2026, 11, 16, 10, 30)


def _render(grupos, rol="admin", prefs=None, **extra):
    _lang, token = i18n.bind_lang("es")
    try:
        data = dict({"dia": "2026-11-16", "hoy": True, "grupos": grupos,
                     "total": sum(len(g.get("turnos") or []) for g in grupos)}, **extra)
        return jinja_env.render(
            "admin/partials/day_queue_initial.html",
            queue_view=admin_cola_initial.build(data, rol, prefs, now=NOW))
    finally:
        i18n.unbind(token)


def _tbody(html):
    m = re.search(r"<tbody>(.*)</tbody>", html, re.S)
    return m.group(1) if m else ""


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


TURNO = {"id": 7, "hora": "10:00", "paciente": "Ana Delhoy", "servicio": "Cardiología", "asistencia": None}


class TestFirstPaintMatchesTheSettledScreen(unittest.TestCase):
    def test_doctors_without_appointments_are_not_listed(self):
        html = _render([
            {"medico": "Camila Levin", "turnos": [TURNO], "libres": ["11:00"]},
            {"medico": "Sergio Ruiz", "turnos": [], "libres": ["09:00", "09:20"]},
            {"medico": "Mario Gómez", "turnos": [], "libres": ["08:00"]},
        ])
        rows = _tbody(html)
        self.assertIn('data-cola-elegido="Camila Levin"', html)
        self.assertIn("Ana Delhoy", rows)
        self.assertNotIn("Sergio Ruiz", rows)
        self.assertNotIn("Mario Gómez", rows)
        # nor in the doctor filter, closed behind the funnel on the first paint
        self.assertIn('data-cola-medfiltro', html)
        self.assertNotIn("Sergio Ruiz", html)
        self.assertNotIn("Mario Gómez", html)

    def test_a_day_of_free_agendas_only_says_so_and_offers_them(self):
        # The product owner 27.10 (q1044534): free hours are hidden until «Mostrar horarios libres».
        # Review 16.11: the empty day carries the action itself, never a pointer to the box
        # (folded behind the funnel on a phone) — the same markup as admin-queue.mjs.
        html = _render([{"medico": "Sergio Ruiz", "turnos": [], "libres": ["09:00"]}])
        self.assertNotIn("<table", html)
        self.assertNotIn("09:00", html)
        self.assertIn('<p class="adm-empty">No hay turnos aprobados para hoy.</p>'
                      '<button type="button" class="queue-show-empty" data-cola-ver-libres="1">Ver horarios libres</button>', html)
        self.assertNotIn("marcá", html)
        self.assertRegex(html, r'<input type="checkbox" data-cola-libres="1">')

    def test_free_hours_are_not_painted_next_to_appointments(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO], "libres": ["08:00", "11:00"]}])
        self.assertIn("Ana Delhoy", html)
        self.assertNotIn("08:00", html)
        self.assertNotIn("hay_libres", html)

    def test_a_day_with_nothing_says_so(self):
        html = _render([])
        # the sentence names the day — it used to print a raw «{fecha}»
        self.assertIn("No hay turnos aprobados para hoy.", html)
        self.assertNotIn("<table", html)

    def test_a_database_outage_says_nothing_yet(self):
        html = _render([], server_unavailable=True)
        self.assertNotIn("No hay turnos", html)
        self.assertIn('class="queue-controls"', html)

    def test_the_doctor_does_not_see_a_column_with_his_own_name(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]}], rol="medico")
        self.assertIn("Ana Delhoy", html)
        self.assertNotIn("Camila Levin", html)
        self.assertNotIn('data-col="medico"', html)

    def test_one_flat_list_by_hour_with_the_doctor_in_each_row(self):
        # The product owner 2026-11-08: today's patients in one list, each signed with its
        # doctor, never grouped under the doctors' names.
        html = _render([
            {"medico": "Camila Levin", "turnos": [
                {"id": 1, "hora": "11:00", "paciente": "Bruno Paz", "servicio": "Cardiología", "asistencia": None}]},
            {"medico": None, "turnos": [
                {"id": 2, "hora": "09:30", "paciente": "Ana Delhoy", "servicio": "Clínica", "asistencia": None}]},
        ])
        rows = _tbody(html)
        self.assertEqual(html.count("<tbody>"), 1)
        self.assertIn('data-col="medico"', html)
        self.assertLess(rows.index("Ana Delhoy"), rows.index("Bruno Paz"))
        self.assertLess(rows.index("Sin médico asignado"), rows.index("Camila Levin"))

    def test_the_row_is_name_and_age_and_the_doctor_with_the_service_beside_it(self):
        # The product owner 2026-11-09: «Name, N años» in one link, no DNI and no
        # attendance in the row (the card holds them); 2026-11-18: the doctor and
        # the service on one line — the first paint already draws that row.
        html = _render([
            {"medico": "Camila Levin", "turnos": [
                {"id": 3, "hora": "10:00", "paciente": "ANA DELHOY", "servicio": "Cardiología",
                 "nacimiento": "1950-03-04", "dni": "30111222", "asistencia": "presente"}]},
            {"medico": "Sergio Ruiz", "turnos": [
                {"id": 4, "hora": "11:00", "paciente": "Bruno Paz", "servicio": "Pediatría", "asistencia": None}]},
        ])
        # 2026-11-28: the bare number — «Ana Delhoy, 76» already reads as an age.
        # 2026-11-29: the name bold, «, 76» in the row's weight.
        self.assertRegex(html, r'class="queue-pat-link" data-cola-abrir="3"[^>]*>Ana Delhoy<span class="queue-pat-age">, \d+</span><')
        # 2026-11-30: the doctor cell is the name alone; the service is a column of the gear.
        self.assertIn('>Camila Levin</button></td>', html)
        self.assertNotIn("queue-doc-svc", html)
        self.assertNotIn('data-col="servicio"', html)
        self.assertNotIn("queue-sub", _tbody(html))
        visible = _text(_tbody(html))
        self.assertNotIn("30111222", visible)
        self.assertNotIn("Atendió", visible)
        # The column picker (gear) lists «Servicio»; the table itself has no such head or cell.
        self.assertNotIn(">Servicio<", html[html.index("<table"):])
        # 2026-11-28: the history bars have a column of their own (the engine
        # hides it on a day where no row has a history); the mark stays in the card.
        self.assertNotIn("queue-pat-hist", _tbody(html))
        self.assertIn('<td data-col="asistencia" class="queue-td-forecast queue-td-empty"></td>', html)

    def test_no_birth_date_leaves_the_bare_name(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]}])
        self.assertRegex(html, r'class="queue-pat-link"[^>]*>Ana Delhoy<')

    def test_the_doctor_sees_the_service_under_the_patient_only_when_the_day_mixes_them(self):
        one = _render([{"medico": "Camila Levin", "turnos": [TURNO]}], rol="medico")
        self.assertNotIn("queue-sub", _tbody(one))
        mixed = _render([{"medico": "Camila Levin", "turnos": [
            TURNO, {"id": 8, "hora": "11:00", "paciente": "Bruno Paz", "servicio": "Ecografía", "asistencia": None}]}],
            rol="medico")
        self.assertIn('<span class="queue-sub" data-export-omit>Ecografía</span>', mixed)
        self.assertNotIn('data-col="medico"', mixed)

    def test_service_and_specialty_show_the_name_in_the_panel_language(self):
        # `*_vista` is what the controller shows (admin-queue.mjs servicioVista):
        # the first paint shows the same, so nothing flips when it answers; the
        # filter's value stays the pack's word the controller compares.
        html = _render([
            {"medico": "Camila Levin", "especialidad": "Cardiología", "especialidad_vista": "Cardiology", "turnos": [
                dict(TURNO, servicio_vista="Cardiology clinic")]},
            {"medico": "Sergio Ruiz", "especialidad": "Pediatría", "especialidad_vista": "Pediatrics", "turnos": [
                {"id": 9, "hora": "11:00", "paciente": "Bruno Paz", "servicio": "", "asistencia": None}]},
        ], prefs={"day_queue.columns": ["servicio"]})
        rows = _tbody(html)
        self.assertIn('<td data-col="servicio" data-label="Servicio" class="queue-td-clip" title="Cardiology clinic">Cardiology clinic</td>', rows)
        self.assertIn('<td data-col="servicio" data-label="Servicio" class="queue-td-clip" title="Pediatrics">Pediatrics</td>', rows)
        self.assertIn('>Camila Levin</button></td>', rows)
        self.assertNotIn("Cardiología", rows)
        self.assertRegex(html, r'<option value="Cardiología"[^>]*>Cardiology</option>')
        self.assertRegex(html, r'<option value="Pediatría"[^>]*>Pediatrics</option>')


class TestWhatEveryRowSharesIsSaidOnce(unittest.TestCase):
    """The product owner, 2026-11-18: «if every row is one doctor's, why repeat it each
    time? … factor out what you can, never repeat the same content»."""

    def test_a_day_of_one_doctor_names_the_doctor_once_above_the_list(self):
        html = _render([{"medico": "Camila Levin", "centro": "Hospital", "turnos": [
            TURNO, dict(TURNO, id=8, hora="11:00", paciente="Bruno Paz")]}])
        self.assertIn('<div class="queue-doctor-head" data-cola-elegido="Camila Levin">'
                      '<h2 data-export-title-part>Camila Levin</h2>'
                      '<span class="queue-doctor-sub">Cardiología, Hospital</span></div>', html)
        self.assertNotIn('data-col="medico"', html)
        self.assertNotIn("Camila Levin", _tbody(html))
        self.assertNotIn("Cardiología", _tbody(html))
        # nothing was narrowed: no way back to everyone
        self.assertNotIn("Ver todos los médicos", html)

    def test_a_list_narrowed_to_one_doctor_keeps_the_way_back(self):
        html = _render([
            {"medico": "Camila Levin", "turnos": [TURNO]},
            {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, paciente="Bruno Paz")]},
        ], prefs={"day_queue.filters": {"filtro": "Camila Levin"}})
        self.assertIn('data-cola-elegido="Camila Levin"', html)
        self.assertIn('class="queue-doctor-all" data-cola-doctor="">Ver todos los médicos</button></div>', html)

    def test_several_doctors_of_one_service_name_the_service_once(self):
        html = _render([
            {"medico": "Camila Levin", "turnos": [TURNO]},
            {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, hora="11:00", paciente="Bruno Paz")]},
        ])
        self.assertIn('<div class="queue-doctor-head queue-service-head"><h2 data-export-title-part>Cardiología</h2></div>', html)
        rows = _tbody(html)
        self.assertIn("Camila Levin", rows)
        self.assertIn("Sergio Ruiz", rows)
        self.assertNotIn("Cardiología", rows)
        self.assertNotIn("Médico y servicio", html)

    def test_a_row_with_no_service_shares_nothing(self):
        html = _render([
            {"medico": "Camila Levin", "turnos": [TURNO]},
            {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, hora="11:00", paciente="Bruno Paz", servicio="")]},
        ])
        self.assertNotIn("queue-service-head", html)
        # the service waits in the gear: head, card label and export say the doctor
        self.assertNotIn("Cardiología", _tbody(html))
        self.assertNotIn("Médico y servicio", html)
        self.assertIn('data-label="Médico" class="queue-td-doc" data-export="Camila Levin"', html)

    def test_a_day_with_no_service_heads_the_column_with_the_doctor_only(self):
        html = _render([
            {"medico": "Camila Levin", "turnos": [dict(TURNO, servicio="")]},
            {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, hora="11:00", paciente="Bruno Paz", servicio="")]},
        ])
        self.assertIn('data-col="medico"', html)
        self.assertNotIn("Médico y servicio", html)

    def test_the_doctor_gets_no_line_with_his_own_name(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]}], rol="medico")
        self.assertNotIn("queue-doctor-head", html)


class TestSameLayoutAsTheController(unittest.TestCase):
    """The pieces whose absence moved the list when the controller answered."""

    def test_the_table_is_the_engines_table(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]},
                        {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, servicio="Pediatría")]}])
        self.assertIn('<div id="cola-results"><div class="cnt-table-wrap queue-wrap">'
                      '<table class="cnt-table queue-table" data-tbl-propia data-export-day="2026-11-16"', html)
        # 2026-11-29: the row's checkbox leads the columns.
        self.assertIn('<colgroup><col data-col="sel"><col data-col="hora"><col data-col="paciente"><col data-col="medico">'
                      '<col data-col="asistencia"><col data-col="relleno"></colgroup>', html)
        self.assertIn('class="cnt-th cnt-th-sortable on" data-col="hora" data-cola-sort="hora"', html)
        self.assertNotIn("queue-server-table", html)

    def test_the_controls_row_is_there_before_the_controller(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]}])
        self.assertIn('<div class="queue-controls"><input type="search" class="adm-search queue-search"', html)
        self.assertIn('data-tbl-export="#cola-results"', html)
        self.assertIn('class="queue-date-label">Lun 16 nov<', html)

    def test_the_funnel_is_drawn_next_to_the_search_when_there_is_something_to_fold(self):
        # planted by admin-control-fit.mjs a moment later it took a line of its own at 360 px
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO], "libres": ["11:00"]}])
        self.assertRegex(html, r'data-cola-buscar="1"[^>]*><button type="button" class="adm-filter-toggle" data-filter-toggle')
        bare = _render([{"medico": "Camila Levin", "turnos": [TURNO]}])
        self.assertNotIn("data-filter-toggle", bare)

    def test_the_hsi_line_is_there_before_the_controller(self):
        html = _render([{"medico": "Camila Levin", "turnos": [TURNO]}],
                       hsi_instalar={"zip": "/static/x.zip"})
        self.assertIn('<div class="hsi-instalar" id="queue-hsi-instalar">', html)
        self.assertIn('<a href="/static/x.zip" download>', html)

    def test_symptoms_column_shows_itself_when_the_day_has_interviews(self):
        turno = dict(TURNO, entrevista={"id": 5, "estado": "done", "triage": "VERDE"})
        html = _render([{"medico": "Camila Levin", "turnos": [turno]}])
        self.assertIn('queue-triage queue-triage--verde', html)
        self.assertIn('data-iniciar-consulta="5"', html)
        # 2026-11-28: each part of the interview is a column of its own.
        # 2026-11-29: the checkbox leads, and «Iniciar consulta» sits in the
        # arrival's cell — the filled button of the row — with no column of its own.
        # 2026-11-29 evening: the history bars ride in the arrival's cell, the
        # arrival is the last column.
        self.assertIn('<colgroup><col data-col="sel"><col data-col="hora"><col data-col="paciente"><col data-col="triaje">'
                      '<col data-col="resumen"><col data-col="llegada">'
                      '<col data-col="relleno"></colgroup>', html)
        self.assertNotIn('data-col="asistencia"', html)
        self.assertNotIn('data-col="entrevista"', html)
        self.assertNotIn('data-col="consulta"', html)
        self.assertNotIn("queue-td-consult", html)
        self.assertIn('<td data-col="llegada" class="queue-td-arrival" data-export=""><span class="queue-arrival-bars" data-export-omit></span><span class="queue-consult-box">'
                      '<button data-export-omit type="button" class="btn btn-ok btn-sm queue-consult" '
                      'data-iniciar-consulta="5">Iniciar consulta</button></span></td>', html)

    def test_a_visit_already_confirmed_says_only_so_and_the_row_opens_it(self):
        turno = dict(TURNO, entrevista={"id": 5, "estado": "done", "triage": "VERDE", "consulta_confirmada": True,
                                        "llegada": "10:18"})
        html = _render([{"medico": "Camila Levin", "turnos": [turno]}])
        # seen already: no «En espera», only «Atendido» and the way to read the visit
        self.assertIn('<td data-col="llegada" class="queue-td-arrival" data-export=""><span class="queue-arrival-bars" data-export-omit></span><span class="queue-consult-box">'
                      '<span class="queue-triage-atendido">Atendido</span></span></td>', html)
        # the product owner, 2026-11-29: no «View visit», no card — the row and the name open the visit
        self.assertNotIn("Ver consulta", html)
        self.assertIn('data-cola-row="7" data-cola-consulta="5"', html)
        self.assertRegex(html, r'<a class="queue-pat-link" href="/admin/consult\?interview=5" aria-label="Abrir la consulta de Ana Delhoy[^"]*">Ana Delhoy')

    def test_the_doctors_own_today_opens_on_who_is_still_to_be_seen(self):
        visto = dict(TURNO, id=1, hora="09:00", paciente="Paciente Visto", asistencia="presente")
        ausente = dict(TURNO, id=2, hora="09:20", paciente="Paciente Ausente", asistencia="ausente")
        espera = dict(TURNO, id=3, hora="10:40", paciente="Paciente Espera")
        grupos = lambda: [{"medico": "Camila Levin", "turnos": [dict(visto), dict(ausente), dict(espera)], "libres": ["12:00"]}]
        filas = lambda html: re.findall(r'data-cola-row="(\d+)"', html)
        html = _render(grupos(), rol="medico")
        self.assertEqual(filas(html), ["3"])
        self.assertRegex(html, r'<select class="[^"]*queue-status-filter[^"]*"[^>]*data-cola-estadofiltro[^>]*>\s*<option value=""[^>]*>Por atender</option>')
        for valor, texto in (("atendidos", "Atendidos"), ("ausentes", "No vinieron"), ("todos", "Todos"), ("libres", "Horarios libres")):
            self.assertRegex(html, r'<option value="%s"[^>]*>%s</option>' % (valor, texto))
        self.assertNotIn("data-cola-libres", html)
        self.assertIn('<button type="button" class="queue-show-empty queue-show-seen" data-cola-estado="atendidos">1 atendido</button>', html)
        self.assertEqual(filas(_render(grupos(), rol="medico", prefs={"day_queue.filters": {"filtroEstado": "atendidos"}})), ["1"])
        self.assertEqual(filas(_render(grupos(), rol="medico", prefs={"day_queue.filters": {"filtroEstado": "ausentes"}})), ["2"])
        todos = _render(grupos(), rol="medico", prefs={"day_queue.filters": {"filtroEstado": "todos"}})
        self.assertEqual(filas(todos), ["1", "2", "3"])
        self.assertNotIn("queue-show-seen", todos)
        # the desk and another day keep the whole list and the free-hours box
        mesa = _render(grupos())
        self.assertEqual(filas(mesa), ["1", "2", "3"])
        self.assertIn("data-cola-libres", mesa)
        self.assertNotIn("data-cola-estadofiltro", mesa)
        self.assertEqual(filas(_render(grupos(), rol="medico", hoy=False, dia="2026-11-17")), ["1", "2", "3"])
        # nobody left to see: a sentence and the way to the seen
        listo = _render([{"medico": "Camila Levin", "turnos": [dict(visto)]}], rol="medico")
        self.assertIn('<p class="adm-empty">No queda nadie por atender.</p>', listo)
        self.assertIn('data-cola-estado="atendidos">1 atendido</button>', listo)
        # open agenda and nobody booked at all: the empty-day sentence, not «nobody left»
        vacio = _render([{"medico": "Camila Levin", "turnos": [], "libres": ["11:00"]}], rol="medico")
        self.assertIn('<p class="adm-empty">No hay turnos aprobados para', vacio)
        self.assertNotIn("No queda nadie por atender", vacio)

    def _fila(self, turno, otros=()):
        html = _render([{"medico": "Camila Levin", "turnos": [turno, *otros]}], rol="medico",
                       prefs={"day_queue.filters": {"filtroEstado": "todos"}})
        return re.search(r'<tr[^>]*data-cola-row="%s".*?</tr>' % turno["id"], html, re.S).group(0)

    def test_the_summary_title_holds_the_whole_text_and_the_ai_notice(self):
        # 2026-11-29: the row is one line, the CSS cuts the summary with an
        # ellipsis; its title holds the whole text, then the AI disclosure
        # (Decreto 742/2026), with no spark before it; only the key phrases are marked.
        largo = "Fumador de 60, dolor de pecho opresivo de dos horas irradiado al brazo izquierdo, con sudor."
        fila = self._fila(dict(TURNO, entrevista={
            "id": 5, "estado": "done", "triage": "ROJO", "resumen": largo,
            "resumen_claves": ["dolor de pecho opresivo", "irradiado al brazo izquierdo"]}))
        aviso = largo + "\n\n" + ai_register.notice('ai.notice.clinical')
        self.assertIn('<td data-col="resumen" class="queue-td-resumen"><span class="queue-summary" '
                      'data-ai-notice="clinical" title="%s">Fumador de 60, '
                      '<mark class="queue-mark queue-mark--rojo">dolor de pecho opresivo</mark> de dos horas '
                      '<mark class="queue-mark queue-mark--rojo">irradiado al brazo izquierdo</mark>, con sudor.'
                      '</span></td>' % aviso, fila)
        self.assertNotIn("queue-ai-mark", fila)
        self.assertNotIn("queue-td-clip", fila)

    def _resumen(self, resumen, triage="VERDE", estado="done", claves=None):
        fila = self._fila(dict(TURNO, entrevista={"id": 5, "estado": estado, "triage": triage,
                                                   "resumen": resumen, "resumen_claves": claves}))
        return re.search(r'<td data-col="resumen"[^>]*>.*?</td>', fila, re.S).group(0)

    def test_the_key_phrases_are_marked_in_the_triage_colour_wherever_they_stand(self):
        # 2026-11-29: the clinically key symptom or suspicion is marked in the
        # triage's colour, not the opening words; the rest follows plain.
        def abre(resumen):
            titulo = " ".join(resumen.split()) + "\n\n" + ai_register.notice('ai.notice.clinical')
            return ('<td data-col="resumen" class="queue-td-resumen"><span class="queue-summary" '
                    'data-ai-notice="clinical" title="%s">' % markupsafe.escape(titulo))
        casos = (
            # from the middle of the text; the text is squeezed first
            ("NARANJA", "Fiebre de 39\n  y vomitos:  posible apendicitis.", ["posible apendicitis"],
             'Fiebre de 39 y vomitos: <mark class="queue-mark queue-mark--naranja">posible apendicitis</mark>.'),
            # no phrases (an analysis from before them): nothing marked
            ("AMARILLO", "Control de presion sin sintomas", None, "Control de presion sin sintomas"),
            # no triage, or one that is not a colour: the neutral marker; the text escaped
            (None, "Consulta por <b>lunar</b> & picazon.", ["<b>lunar</b>"],
             'Consulta por <mark class="queue-mark queue-mark--sin">&lt;b&gt;lunar&lt;/b&gt;</mark> &amp; picazon.'),
            ("AZUL", "Tos seca.", ["Tos seca"], '<mark class="queue-mark queue-mark--sin">Tos seca</mark>.'),
        )
        for triage, resumen, claves, cuerpo in casos:
            self.assertEqual(self._resumen(resumen, triage, claves=claves),
                             abre(resumen) + cuerpo + "</span></td>", resumen)
        # an interview still in course has no summary to show
        self.assertEqual(self._resumen("Todavia hablando.", "ROJO", "active"),
                         '<td data-col="resumen" class="queue-td-resumen queue-td-empty"></td>')

    def test_summary_parts_cuts_where_the_controller_cuts(self):
        # admin-queue.mjs resumenTrozos(), pinned with the same cases in admin-cola.test.mjs
        parts = admin_cola_initial.summary_parts
        linea = "Fumador, dolor de pecho irradiado al brazo izquierdo y sudor frio."
        self.assertEqual(parts(linea, ["sudor frio", "dolor de pecho irradiado"]), [
            ["Fumador, ", False], ["dolor de pecho irradiado", True],
            [" al brazo izquierdo y ", False], ["sudor frio", True], [".", False]])
        # a phrase not in the text, or overlapping an earlier one, marks nothing
        self.assertEqual(parts("Tos seca.", ["tos humeda", "Tos seca", "seca."]),
                         [["Tos seca", True], [".", False]])
        # the phrase's own spaces are squeezed like the text's
        self.assertEqual(parts("Tos seca.", ["  Tos   seca "]), [["Tos seca", True], [".", False]])
        self.assertEqual(parts("Tos seca.", None), [["Tos seca.", False]])
        self.assertEqual(parts("Tos seca.", "Tos"), [["Tos seca.", False]])
        self.assertEqual(parts("", ["x"]), [])
        self.assertEqual(parts(None, None), [])

    def test_who_already_waits_gets_no_attendance_forecast(self):
        # 2026-11-29 evening: the history bars sit in the arrival's cell, only
        # for whoever has not come yet; who waits gets none.
        ranking = {"nivel": "warn", "banda": "falta-a-veces", "hechos": 5}
        espera = dict(TURNO, id=1, hora="10:40", ranking=ranking,
                      entrevista={"id": 5, "estado": "done", "triage": "VERDE", "llegada": "10:18"})
        viene = dict(TURNO, id=3, hora="11:00", paciente="Carla Ruiz", ranking=ranking)
        fila = self._fila(espera, (viene,))
        self.assertIn('<td data-col="llegada" class="queue-td-arrival" data-export="En espera 12 min">'
                      '<span class="queue-arrival-bars" data-export-omit></span>', fila)
        self.assertNotIn("forecast-bars-btn", fila)
        self.assertNotIn('data-col="asistencia"', fila)
        viene_fila = self._fila(viene, (espera,))
        self.assertIn("forecast-bars-btn", viene_fila)
        # the download keeps the forecast line beside the arrival words
        self.assertIn('class="queue-td-arrival" data-export="En 30 min · ', viene_fila)

    def test_who_scanned_the_door_sign_waits_and_who_did_not_is_late_then_absent(self):
        # NOW is 10:30. The scan is the only trace of an arrival the product has.
        espera = dict(TURNO, id=1, hora="10:40",
                      entrevista={"id": 5, "estado": "done", "triage": "VERDE", "llegada": "10:18"})
        tarde = dict(TURNO, id=2, hora="10:20", paciente="Bruno Paz", confirmacion="si")
        viene = dict(TURNO, id=3, hora="11:10", paciente="Carla Ruiz")
        vista = dict(TURNO, id=4, hora="09:40", paciente="Dora Sosa", asistencia="presente")
        hace_rato = dict(TURNO, id=6, hora="09:00", paciente="Elsa Paz")
        def abre(texto):
            return ('<td data-col="llegada" class="queue-td-arrival" data-export="%s">'
                    '<span class="queue-arrival-bars" data-export-omit></span>' % texto)
        # the words first, the visit's button after them in the same cell
        self.assertIn(abre("En espera 12 min") + '<span class="queue-arrival queue-arrival--wait">En espera 12 min</span>'
                      '<span class="queue-consult-box"><button data-export-omit type="button" '
                      'class="btn btn-ok btn-sm queue-consult" data-iniciar-consulta="5">Iniciar consulta</button></span></td>',
                      self._fila(espera, (tarde, viene, vista, hace_rato)))
        self.assertIn(abre("Tarde 10 min") + '<span class="queue-arrival queue-arrival--late">Tarde 10 min</span></td>',
                      self._fila(tarde, (espera,)))
        self.assertIn(abre("No llegó") + '<span class="queue-arrival queue-arrival--absent">No llegó</span></td>',
                      self._fila(hace_rato, (espera,)))
        # whoever did not arrive gets no «Iniciar consulta», even with an interview done
        ausente = dict(hace_rato, entrevista={"id": 9, "estado": "done", "triage": "VERDE"})
        self.assertNotIn("data-iniciar-consulta", self._fila(ausente, (espera,)))
        vacia = '<td data-col="llegada" class="queue-td-arrival queue-td-empty"></td>'
        for t in (viene, vista):
            self.assertIn(vacia, self._fila(t, (espera,)), t["paciente"])
        # a day nobody scanned the sign on calls nobody late, nor absent
        nadie = _render([{"medico": "Camila Levin", "turnos": [tarde, viene, hace_rato]}])
        self.assertNotIn("Tarde", nadie)
        self.assertNotIn("No llegó", nadie)
        self.assertNotIn("queue-arrival--", nadie)
        # per doctor: another doctor's door sign calls nobody of this one late or absent
        html = _render([{"medico": "Camila Levin", "turnos": [espera]},
                        {"medico": "Sergio Ruiz", "turnos": [tarde, hace_rato]}])
        self.assertIn("En espera 12 min", html)
        self.assertNotIn("Tarde", html)
        self.assertNotIn("No llegó", html)

    def test_the_arrival_tones_and_their_thresholds(self):
        # 2026-11-29 evening (decision log): whoever arrived is green however
        # long they wait; due within 30 minutes «En N min», amber when confirmed,
        # grey when not; past the hour «late» (amber) up to 20 minutes for a
        # confirmed patient and 5 for one who did not confirm, then «absent» (red).
        # NOW is 10:30.
        self.assertEqual((admin_cola_initial.SOON_MIN, admin_cola_initial.LATE_CONFIRMED_MIN,
                          admin_cola_initial.LATE_UNCONFIRMED_MIN), (30, 20, 5))
        _lang, token = i18n.bind_lang("es")
        try:
            def llego(hhmm):
                return admin_cola_initial.arrival({"hora": "10:40", "entrevista": {"llegada": hhmm}}, "10:30", True)

            def sin_llegar(hora, hay=True, **mas):
                return admin_cola_initial.arrival(dict({"hora": hora}, **mas), "10:30", hay)

            self.assertEqual(llego("10:01"), {"tone": "wait", "waiting": True, "sort": -29, "text": "En espera 29 min"})
            self.assertEqual(llego("09:25"), {"tone": "wait", "waiting": True, "sort": -65, "text": "En espera 1 h 5 min"})
            # a scan read after NOW never counts backwards
            self.assertEqual(llego("10:45")["text"], "En espera 0 min")
            # not confirmed: late up to 5 minutes, then absent
            self.assertEqual(sin_llegar("10:29"), {"tone": "late", "sort": 1, "text": "Tarde 1 min"})
            self.assertEqual(sin_llegar("10:25"), {"tone": "late", "sort": 5, "text": "Tarde 5 min"})
            self.assertEqual(sin_llegar("10:24"), {"tone": "absent", "sort": 6, "text": "No llegó"})
            # confirmed: late up to 20 minutes, then absent
            self.assertEqual(sin_llegar("10:10", confirmacion="si"), {"tone": "late", "sort": 20, "text": "Tarde 20 min"})
            self.assertEqual(sin_llegar("10:09", confirmacion="si"), {"tone": "absent", "sort": 21, "text": "No llegó"})
            # only who waits carries `waiting`
            self.assertNotIn("waiting", sin_llegar("10:29"))
            self.assertNotIn("waiting", sin_llegar("10:24"))
            # due within 30 minutes: amber when confirmed, grey when not; further: nothing
            self.assertEqual(sin_llegar("11:00", confirmacion="si"), {"tone": "soon", "sort": 10030, "text": "En 30 min"})
            self.assertEqual(sin_llegar("11:00"), {"tone": "later", "sort": 10030, "text": "En 30 min"})
            self.assertEqual(sin_llegar("10:30")["text"], "En 1 min")
            self.assertIsNone(sin_llegar("11:01"))
            # coming needs no door sign; late and absent do
            self.assertEqual(sin_llegar("11:00", hay=False)["tone"], "later")
            self.assertIsNone(sin_llegar("10:29", hay=False))
            self.assertIsNone(sin_llegar("08:00", hay=False))
            # a turno already marked, or a visit confirmed: nothing
            self.assertIsNone(sin_llegar("08:00", asistencia="ausente"))
            self.assertIsNone(admin_cola_initial.arrival(
                {"hora": "10:00", "entrevista": {"llegada": "09:50", "consulta_confirmada": True}}, "10:30", True))
        finally:
            i18n.unbind(token)
        # and in the row: each tone is the class of the words
        llegado = dict(TURNO, id=1, hora="10:40", entrevista={"id": 5, "estado": "active", "llegada": "10:01"})
        justo = dict(TURNO, id=3, hora="10:10", paciente="Carla Ruiz", confirmacion="si")
        pasado = dict(TURNO, id=4, hora="10:24", paciente="Dora Sosa")
        pronto = dict(TURNO, id=5, hora="11:00", paciente="Elsa Paz", confirmacion="si")
        luego = dict(TURNO, id=6, hora="10:50", paciente="Fabio Gil")
        todos = (llegado, justo, pasado, pronto, luego)
        esperado = {1: ("wait", "En espera 29 min"), 3: ("late", "Tarde 20 min"),
                    4: ("absent", "No llegó"), 5: ("soon", "En 30 min"), 6: ("later", "En 20 min")}
        for t in todos:
            tono, texto = esperado[t["id"]]
            self.assertIn('<td data-col="llegada" class="queue-td-arrival" data-export="%s"><span class="queue-arrival-bars" data-export-omit></span>'
                          '<span class="queue-arrival queue-arrival--%s">%s</span></td>'
                          % (texto, tono, texto),self._fila(t, [o for o in todos if o is not t]), texto)

    def test_every_row_leads_with_a_checkbox_and_the_group_action_waits_hidden(self):
        # 2026-11-29: checkboxes instead of a button on every row; the actions
        # for the ticked rows live in the day's row, right after the calendar.
        html = _render([{"medico": "Camila Levin", "turnos": [
            TURNO, dict(TURNO, id=8, hora="11:00", paciente="BRUNO PAZ", hsi_off=True)]}])
        # the head: first, never ordered, out of the download
        self.assertIn('<thead><tr><th scope="col" class="cnt-th cnt-th-check queue-th-sel" data-col="sel" '
                      'data-tbl-repite data-export-skip><input type="checkbox" data-cola-sel-all '
                      'aria-label="Elegir todos los turnos"></th>', html)
        # each row: its first cell, named by the patient as the row names them
        for ident, nombre in ((7, "Ana Delhoy"), (8, "Bruno Paz")):
            self.assertRegex(html, r'<tr[^>]*data-cola-row="%s"[^>]*>\s*<td data-col="sel" class="cnt-td-check queue-td-sel" '
                                   r'data-export-skip><input type="checkbox" data-cola-sel="%s" aria-label="Elegir a %s"></td>'
                                   % (ident, ident, nombre))
        self.assertEqual(html.count("data-cola-sel="), 2)
        self.assertNotRegex(html, r'data-cola-sel(?:-all)?(?:="[^"]*")?[^>]* checked')
        # the HSI extension's hidden hook closes the patient's line; never where HSI is off
        self.assertIn('<button type="button" class="queue-hsi-hook" data-hr-hsi="7" data-hr-hsi-dia="2026-11-16" '
                      'data-export-omit></button></span>', html)
        self.assertEqual(html.count("data-hr-hsi="), 1)
        # the group action: after the calendar button, hidden and empty until a row is ticked
        self.assertRegex(html, r'<span class="queue-icon queue-icon-calendar" aria-hidden="true"></span></button>\s*'
                               r'<div class="queue-seg queue-bulk" data-cola-bulk role="group" '
                               r'aria-label="Acciones para los turnos elegidos" hidden></div></div></div>')
        self.assertEqual(html.count("data-cola-bulk"), 1)
        self.assertNotIn("data-cola-bulk-do", html)
        # the one segmented control of the first paint (the arrows are queue-seg-arrow)
        self.assertEqual(html.count('class="queue-seg '), 1)
        # the column is declared first and always, with no label and no ordering
        self.assertEqual(admin_cola_initial.COLUMNS[0], ("sel", None, "", True))
        self.assertNotIn("consulta", [c[0] for c in admin_cola_initial.COLUMNS + admin_cola_initial.INTERVIEW_COLUMNS])
        # an empty day draws no bar's actions and no checkbox, but keeps the bar in place
        vacio = _render([])
        self.assertIn('data-cola-bulk role="group"', vacio)
        self.assertNotIn("data-cola-sel", vacio)

    def test_the_row_says_the_bare_age_and_the_link_is_named_with_its_unit(self):
        fila = self._fila(dict(TURNO, nacimiento="1990-01-01"))
        edad = re.search(r'aria-label="Ver la ficha de Ana Delhoy, (\d+) años">Ana Delhoy<span class="queue-pat-age">, (\d+)</span></button>', fila)
        self.assertIsNotNone(edad, fila)
        self.assertEqual(edad.group(1), edad.group(2))

    def test_no_arrival_is_told_about_another_day(self):
        espera = dict(TURNO, entrevista={"id": 5, "estado": "done", "triage": "VERDE", "llegada": "10:18"})
        html = _render([{"medico": "Camila Levin", "turnos": [espera]}], dia="2026-11-15", hoy=False)
        self.assertNotIn("En espera", html)

    def test_a_saved_column_set_and_doctor_filter_shape_the_table(self):
        prefs = {"day_queue.columns": ["cobertura"], "day_queue.filters": {"filtro": "Camila Levin"}}
        html = _render([
            {"medico": "Camila Levin", "turnos": [dict(TURNO, cobertura="PAMI")]},
            {"medico": "Sergio Ruiz", "turnos": [dict(TURNO, id=9, paciente="Bruno Paz")]},
        ], prefs=prefs)
        self.assertIn('<col data-col="cobertura">', html)
        self.assertIn('data-cola-chosen="cobertura"', html)
        self.assertNotIn('<col data-col="medico">', html)
        self.assertIn('data-cola-elegido="Camila Levin"', html)
        self.assertNotIn("Bruno Paz", _tbody(html))

    def test_the_now_line_sits_between_past_and_coming_rows(self):
        html = _render([{"medico": "Camila Levin", "turnos": [
            TURNO, dict(TURNO, id=8, hora="11:00", paciente="Bruno Paz")]}])
        rows = _tbody(html)
        # 2026-11-28: the line says the time alone, never «Ahora».
        ahora = '<span class="queue-now-t">10:30</span>'
        self.assertLess(rows.index("Ana Delhoy"), rows.index(ahora))
        self.assertLess(rows.index(ahora), rows.index("Bruno Paz"))
        self.assertNotIn("Ahora", rows)
        self.assertIn('queue-hour queue-hour-overdue', rows)

    def test_a_turno_with_no_hour_goes_last_as_the_controller_sorts_it(self):
        html = _render([{"medico": "Camila Levin", "turnos": [
            dict(TURNO, id=8, hora=None, paciente="Bruno Paz"), TURNO]}])
        rows = _tbody(html)
        self.assertLess(rows.index("Ana Delhoy"), rows.index("Bruno Paz"))

    def test_the_print_link_encodes_the_doctor_id(self):
        view = admin_cola_initial.build(
            {"dia": "2026-11-16", "hoy": True, "total": 1,
             "grupos": [{"medico": "Camila Levin", "medico_id": "med 1&x", "turnos": [TURNO]}]},
            "admin", {"day_queue.filters": {"filtro": "med 1&x"}}, now=NOW)
        self.assertEqual(view["print_href"], "/admin/cola/print?dia=2026-11-16&medico=med+1%26x&auto=1")


class TestTheScreenAsksWhatTheApiAsks(unittest.TestCase):
    """The demo 2026-11-16: the API added «Cargar turnos en HSI» to its answer, the
    screen's own read did not, and the list dropped 52 px at 390 when it mounted."""

    INSTALL = {"tienda": None, "zip": "/static/x.zip", "guia": None}
    WHO = {"rol": "admin", "usuario": "admin"}

    def _screen(self, install=None, queue=None):
        import asyncio
        from unittest import mock
        from app.admin_panel import admin_cola_screen
        from app.core import db
        from app.modules.turnos import doctor_appointments
        seen = {}

        def page(identity, template, section, **ctx):
            seen.update(ctx)
            return ctx

        data = {"dia": "2026-11-16", "hoy": True, "total": 1,
                "grupos": [{"medico": "Camila Levin", "turnos": [TURNO]}]}
        queue_kw = {"side_effect": db.DbUnavailable("down")} if queue == "down" else {"return_value": data}
        install_kw = {"side_effect": install} if isinstance(install, Exception) else {"return_value": install}
        with mock.patch.object(doctor_appointments, "day_queue_data", **queue_kw), \
                mock.patch.object(doctor_appointments, "hsi_install", **install_kw) as asked, \
                mock.patch.object(admin_cola_screen.admin_preferences, "get_items", return_value={}), \
                mock.patch.object(admin_cola_screen.screen_page, "admin_page", side_effect=page):
            asyncio.run(admin_cola_screen.cola_screen(identity=dict(self.WHO)))
        return seen, asked

    def test_the_first_paint_carries_the_hsi_line(self):
        seen, asked = self._screen(install=self.INSTALL)
        asked.assert_called_once_with(self.WHO)
        self.assertEqual(seen["queue_data"]["hsi_instalar"], self.INSTALL)
        self.assertEqual(seen["queue_view"]["hsi"], self.INSTALL)

    def test_a_broken_extension_build_costs_the_line_not_the_page(self):
        with self.assertLogs("app.admin_panel.admin_cola_screen", level="WARNING"):
            seen, _asked = self._screen(install=AttributeError("manifest"))
        self.assertIsNone(seen["queue_view"]["hsi"])
        self.assertIn("Ana Delhoy", _tbody(_render_view(seen["queue_view"])))

    def test_a_database_found_down_is_not_asked_for_the_line(self):
        seen, asked = self._screen(install=self.INSTALL, queue="down")
        asked.assert_not_called()
        self.assertNotIn("hsi_instalar", seen["queue_data"])


def _render_view(view):
    _lang, token = i18n.bind_lang("es")
    try:
        return jinja_env.render("admin/partials/day_queue_initial.html", queue_view=view)
    finally:
        i18n.unbind(token)


if __name__ == "__main__":
    unittest.main()
