"""Real ASGI routing/auth/exports with a synthetic, non-network dossier."""
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import _env
from fastapi.testclient import TestClient
from app.core import ai_register, config, db, i18n
from app.core import db_ai
from app.auth import admin_auth
from app import main as application


def payload():
    return {'características': ai_register.inventory(),
            'estado_actual': {'pending_notifications': 1},
            'modificaciones': [{'id': 7, 'function_id': 'referral', 'kind': 'model',
                               'actor': 'synthetic-admin', 'changed_at': datetime.now(timezone.utc),
                               'substantial': True, 'status': 'pending', 'details': {}}]}


class TestAIRegisterScreen(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, {'TURNOS_ADMIN_PASS': 'test-register-pass',
                            'TURNOS_FAKE_AI': '1', 'TURNOS_SKIP_HSI': '1',
                            'TURNOS_ENV_FILE': '/dev/null', 'DATABASE_URL': ''})
        self.overrides = patch.object(config, '_db_overrides', return_value={})
        self.overrides.start()
        self.addCleanup(self.overrides.stop)
        self.store = patch.object(ai_register, 'dossier', side_effect=payload)
        self.store.start()
        self.addCleanup(self.store.stop)
        self.client = TestClient(application.app)
        self.cookies = {'st_admin': admin_auth._mint_token('synthetic-admin', 'admin')}

    def test_register_renders_table_engine_and_notification_form(self):
        response = self.client.get('/admin/ai-register', cookies=self.cookies)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn('id="air-table"', response.text)
        self.assertIn('platform/admin-table.mjs', response.text)
        self.assertIn('data-change-id="7"', response.text)
        self.assertIn('href="/admin/ai-register" data-nav="ai-register"', response.text)
        self.assertNotIn('cumplimiento legal', response.text)

    def test_pending_change_is_marked_on_its_row_never_counted(self):
        # No counter above the table (the product owner, 2026-10-14; one screen header
        # 2026-11-08): the pending change says so on its own row.
        text = self.client.get('/admin/ai-register', cookies=self.cookies).text
        self.assertNotIn('data-air-pending', text)
        self.assertIn('data-change-id="7"', text)
        self.assertIn('Pendiente de notificación', text)

    def test_what_every_row_shares_is_said_once_and_changes_read_as_words(self):
        # The product owner, 02.11: what repeats on every row goes outside the brackets.
        # The shared model, risk and state sit once above the table; a cell
        # names only a difference. The printable dossier stays row by row.
        text = self.client.get('/admin/ai-register', cookies=self.cookies).text
        self.assertEqual(text.count('class="air-shared"'), 1)
        self.assertNotIn('<td data-label="Riesgo autoevaluado">', text)
        self.assertIn('<p class="air-own">Riesgo autoevaluado: limitado</p>', text)
        self.assertNotIn('<p class="air-own">Riesgo autoevaluado: alto</p>', text)
        self.assertNotIn('cloud_shared', text)
        # The change line: the function's name, what changed, the day — no keys.
        self.assertIn('Lectura de órdenes y prácticas solicitadas: cambio de modelo, synthetic-admin', text)
        self.assertNotIn('referral / model', text)
        printable = self.client.get('/admin/ai-register/print', cookies=self.cookies).text
        self.assertNotIn('class="air-shared"', printable)
        self.assertIn('<td data-label="Riesgo autoevaluado">alto</td>', printable)
        self.assertNotIn('cloud_shared', printable)

    def test_a_column_every_row_shares_is_not_drawn_and_notice_reads_as_text(self):
        # The demo: one model and one state for every function, so those
        # headers over blank cells repeat the line above the table. A fallback
        # model then reads under the function's name; «Aviso previo» is the
        # sentence the person reads, never the catalog key.
        from app.admin_panel import ai_register_screen
        rows = [{'model': 'm-1', 'provider': {'host': 'h'}, 'risk_level': 'alto',
                 'runtime_state': 'simulada', 'fallback_model': 'm-2' if i == 0 else None}
                for i in range(3)]
        self.assertEqual(ai_register_screen.shared_values(rows)['hide'],
                         ('model', 'risk_level', 'runtime_state'))
        # Admin review 2026-11-22: one row differing used to bring the whole
        # column back, blank on every other row (three near-empty columns at
        # 1440). A shared column stays hidden; the row says its own value.
        rows[1]['risk_level'] = 'limitado'
        self.assertEqual(ai_register_screen.shared_values(rows)['hide'],
                         ('model', 'risk_level', 'runtime_state'))
        rows[2]['provider'] = {'host': 'otro'}
        self.assertEqual(ai_register_screen.shared_values(rows)['hide'],
                         ('model', 'risk_level', 'runtime_state'))
        rows[0]['runtime_state'] = 'apagada'
        rows[1]['runtime_state'] = 'apagada'
        rows[2]['runtime_state'] = 'activa'
        self.assertEqual(ai_register_screen.shared_values(rows)['hide'], ('model', 'risk_level', 'runtime_state'))
        rows[0]['risk_level'], rows[2]['risk_level'] = 'bajo', 'medio'
        self.assertEqual(ai_register_screen.shared_values(rows)['hide'], ('model', 'runtime_state'))
        # One model over three different hosts: said above, every row would
        # repeat it to name its host; the column says both, row by row.
        rows[0]['provider'], rows[1]['provider'] = {'host': 'a'}, {'host': 'b'}
        shared = ai_register_screen.shared_values(rows)
        self.assertNotIn('model', shared)
        self.assertEqual(shared['hide'], ('runtime_state',))
        text = self.client.get('/admin/ai-register', cookies=self.cookies).text
        self.assertNotIn('ai.notice.', text)
        self.assertNotIn('order upload', text)
        self.assertIn(ai_register.notice('ai.notice.order'), text)

    def test_change_line_says_the_day_and_who_in_words(self):
        from app.admin_panel import ai_register_screen
        lines = ai_register_screen.change_lines([{
            'function_id': 'case_chat', 'kind': 'functionality', 'actor': 'system:observed',
            'changed_at': datetime(2020, 11, 7, 10, 0, tzinfo=timezone.utc)}])
        self.assertEqual(lines[0]['function_name'], 'Preguntas sobre un caso sin turnos y síntesis para la mesa')
        self.assertEqual(lines[0]['kind_text'], 'función nueva o cambiada')
        self.assertEqual(lines[0]['actor_text'], 'detectado por el sistema')
        self.assertEqual(lines[0]['day'], '7 de noviembre de 2020')

    def test_printable_dossier_keeps_the_year_of_a_date_in_this_year(self):
        # The screen drops the current year; the printed dossier is a record
        # read in later years, so every date there carries its year.
        from app.admin_panel import ai_register_screen
        from app.patient_web import site_base
        year = site_base._today_art().year
        change = [{'function_id': 'case_chat', 'kind': 'functionality', 'actor': 'system:observed',
                   'changed_at': datetime(year, 3, 3, 15, 0, tzinfo=timezone.utc)}]
        self.assertEqual(ai_register_screen.change_lines(change)[0]['day'], '3 de marzo')
        self.assertEqual(ai_register_screen.change_lines(change, printable=True)[0]['day'],
                         f'3 de marzo de {year}')

    def test_screen_says_no_file_names_dates_in_words_and_a_minor_change_once(self):
        # Admin review 2026-11-08, C6/C7 (the product owner, 04.09: «ID is
        # unnecessary»): «Protección de identidad» names the filter, not its
        # file or a tool; a minor change is one line, not «Cambio registrado:
        # Cambio registrado»; a date reads as words; an unknown date is left
        # out on screen and kept in the printable dossier.
        import re
        changed = datetime(2020, 11, 7, 10, 0, tzinfo=timezone.utc)

        def with_minor():
            data = payload()
            data['características'][0]['last_substantial_change_date'] = changed.isoformat()
            data['modificaciones'].append({'id': 8, 'function_id': 'case_chat', 'kind': 'functionality',
                                           'actor': 'system:observed', 'changed_at': changed,
                                           'substantial': False, 'status': 'recorded', 'details': {}})
            return data
        self.store.stop()
        with patch.object(ai_register, 'dossier', side_effect=with_minor):
            text = self.client.get('/admin/ai-register', cookies=self.cookies).text
            printable = self.client.get('/admin/ai-register/print', cookies=self.cookies).text
        self.store.start()
        screen = text.split('id="ai-register"', 1)[1].split('<script', 1)[0]
        for name in ('pii.py', 'whoami', 'chat_agent', '_agent.py'):
            self.assertNotIn(name, screen)
        self.assertIsNone(re.search(r'\(\w+\.\w+\)', screen))
        self.assertIn('filtro de identidad', text)
        self.assertNotIn('Cambio registrado', text)
        self.assertIn('función nueva o cambiada, detectado por el sistema, 7 de noviembre de 2020', text)
        self.assertIn('Modificación sustancial:', text)
        self.assertIn('<dd>7 de noviembre de 2020</dd>', text)
        self.assertNotIn('2020-11-07', text)
        self.assertNotIn('>No verificado</dd>', text)
        self.assertIn('>No verificado</dd>', printable)

    def test_an_editable_instruction_is_named_by_its_title_not_its_key(self):
        # Admin review 2026-11-22 (R14, «ID is unnecessary»): «Instrucciones
        # editables» links each instruction by the title the instructions
        # screen gives it; the key stays only in the link's address.
        from app.ai import prompts
        title = prompts.definition('orden_estudios')['titulo']
        for path in ('/admin/ai-register', '/admin/ai-register/print'):
            text = self.client.get(path, cookies=self.cookies).text
            self.assertIn('<a href="/admin/prompts?prompt=orden_estudios">' + title + '</a>', text)
            self.assertNotIn('>orden_estudios</a>', text)
            self.assertNotIn('>orden_analisis</a>', text)

    def test_a_key_that_names_no_instruction_is_left_out(self):
        # A renamed or removed instruction never comes back as its raw key
        # with a link to a screen that does not exist.
        from app.admin_panel import ai_register_screen
        from app.ai import prompts
        links = ai_register_screen.prompt_links(['orden_estudios', 'no_such_instruction'], 'es')
        self.assertEqual(links, [{'id': 'orden_estudios', 'title': prompts.title('orden_estudios', 'es')}])

    def test_every_register_route_is_admin_only(self):
        for url in ('/admin/ai-register', '/admin/ai-register/print',
                    '/api/admin/ai-register', '/api/admin/ai-register/export'):
            for role in ('medico', 'admisionista', 'reportes'):
                with self.subTest(url=url, role=role):
                    cookies = {'st_admin': admin_auth._mint_token('synthetic-staff', role)}
                    self.assertEqual(self.client.get(url, cookies=cookies).status_code, 403)
        self.assertEqual(self.client.post('/api/admin/ai-register/notify', json={}).status_code, 401)

    def test_export_has_decree_fields_and_print_opens_details(self):
        response = self.client.get('/api/admin/ai-register/export', cookies=self.cookies)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {'características', 'estado_actual', 'modificaciones'})
        self.assertIn('attachment', response.headers['content-disposition'])
        printable = self.client.get('/admin/ai-register/print', cookies=self.cookies)
        self.assertEqual(printable.status_code, 200)
        self.assertIn('<details open>', printable.text)
        self.assertNotIn('id="air-download"', printable.text)

    def test_notification_records_the_authenticated_actor(self):
        with patch.object(db_ai, 'ai_register_notify', return_value=True) as notify:
            response = self.client.post('/api/admin/ai-register/notify', cookies=self.cookies,
                                        json={'id': 7, 'reference': 'EX-2026-1234', 'date': '2026-10-14'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(notify.call_args.args, (7, 'EX-2026-1234', '2026-10-14', 'synthetic-admin'))

    def test_unavailable_history_does_not_claim_zero_pending(self):
        self.store.stop()
        with patch.object(ai_register, 'dossier', side_effect=db.DbUnavailable):
            response = self.client.get('/admin/ai-register', cookies=self.cookies)
        self.assertEqual(response.status_code, 503)

