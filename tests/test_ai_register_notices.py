"""Server HTML and WhatsApp first-reply notice rendering; no sends."""
import unittest
from unittest.mock import patch

from app.admin_panel import admin_cola_initial
from app.core import ai_register, config, jinja_env
from app.modules.chat import whatsapp_chat
from app.modules.turnos import preparation


class TestPriorNotices(unittest.TestCase):
    def test_order_reader_discloses_ai_before_upload_host(self):
        with patch.object(config, '_db_overrides', return_value={}), \
             patch('app.ai.ai_health.available', return_value=True):
            html = preparation._upload_order_page({}).decode("utf-8")
        self.assertIn(ai_register.notice('ai.notice.order'), html)
        self.assertLess(html.index(ai_register.notice('ai.notice.order')), html.index('id="prep-host"'))
        # un solo aviso en el HTML del servidor, marcado para que la zona de subida no lo repita
        self.assertEqual(html.count(ai_register.notice('ai.notice.order')), 1)
        self.assertIn('data-ai-notice="order"', html)

    def test_order_reader_opens_on_the_upload_zone(self):
        # The upload step is in the server's HTML, not a blank the module
        # fills after the first paint (no-flash, 2026-11-19): the zone, its
        # input marked for the module to adopt, and no second AI notice.
        with patch.object(config, '_db_overrides', return_value={}), \
             patch('app.ai.ai_health.available', return_value=True):
            html = preparation._upload_order_page({}).decode("utf-8")
        host = html[html.index('<div id="prep-host">'):html.index('id="prep-data"')]
        self.assertIn('id="wz-upzone"', host)
        self.assertIn('<input id="wz-file" type="file" accept="image/*,.pdf" style="display:none" data-first-paint="1">', host)
        self.assertIn('id="prep-ts"', host)
        self.assertIn('id="prep-result"', host)
        self.assertNotIn('data-ai-notice', host)
        self.assertNotIn('#prep-host:empty', html)

    def test_each_staff_editor_renders_its_notice_before_controls(self):
        cases = [('knowledge', 'ai.notice.knowledge', 'sec-knowledge'),
                 ('settings', 'ai.notice.probe', 'sec-settings')]
        for screen, key, control in cases:
            with self.subTest(screen=screen), patch.object(config, '_db_overrides', return_value={}):
                html = jinja_env.render('admin/' + screen + '.html', nav_items=[], active_section=screen,
                                       tipo='servicios', tipo_url='services', initial_queue_html='',
                                       queue_data={'grupos':[], 'total':0},
                                       editor={'id':'services','title_key':'admin.shell.nav.servicios','title_es':'Servicios','doctors':False})
                text = ai_register.notice(key)
                self.assertIn(text, html)
                self.assertLess(html.index(text), html.index('id="' + control, html.index(text)))

    def test_day_queue_notice_rides_with_the_ai_content_not_over_the_screen(self):
        # The product owner, 2026-10-26: the notice sat as a banner over an empty day. The server
        # table of an empty day has no AI content. Since 2026-11-28 no line over the list
        # either: each AI summary carries a mark whose name is the whole notice, drawn
        # the same by the server's first paint and by admin-queue.mjs (marcaIAFilaHtml).
        # The route always hands the template its first-paint view (admin_cola_screen.cola_screen).
        queue_data = {'grupos': [], 'total': 0}
        with patch.object(config, '_db_overrides', return_value={}):
            html = jinja_env.render('admin/cola.html', nav_items=[], active_section='cola',
                                   queue_data=queue_data,
                                   queue_view=admin_cola_initial.build(queue_data, 'admin'))
        self.assertNotIn(ai_register.notice('ai.notice.clinical'), html)
        with open('static/platform/admin-queue.mjs', encoding='utf-8') as fh:
            js = fh.read()
        self.assertIn('T("ai.notice.clinical", null,', js)
        self.assertNotIn('avisoIAHtml', js)
        # 2026-11-29: in the table the notice rides on the summary's own text (its
        # title); the spark stays only on the interviews with no turno.
        self.assertIn('class="queue-td-resumen"><span class="queue-summary" data-ai-notice="clinical" title="\' + aviso + \'">', js)
        self.assertNotIn('class="queue-td-resumen">\' + marcaIAFilaHtml()', js)
        self.assertIn('<span class="queue-unmatched-resumen">\' + marcaIAFilaHtml() + esc(resumen)', js)
        self.assertEqual(js.count('marcaIAFilaHtml()'), 2)   # its definition and that one use
        self.assertIn('<span class="queue-ai-mark" data-ai-notice="clinical" role="img" aria-label="\' + aviso + \'" title="\' + aviso + \'">', js)
        with open('templates/admin/partials/day_queue_initial.html', encoding='utf-8') as fh:
            partial = fh.read()
        self.assertIn('<span class="queue-ai-mark" data-ai-notice="clinical" role="img"', partial)
        # The server builds the hover (summary, then the notice) in `resumen_title`.
        self.assertIn('class="queue-td-resumen"><span class="queue-summary" data-ai-notice="clinical" title="{{ iv.resumen_title }}">', partial)
        with open('app/admin_panel/admin_cola_initial.py', encoding='utf-8') as fh:
            initial = fh.read()
        self.assertIn('out["resumen_title"] = out["resumen"] + "\\n\\n" + _t(\n        "ai.notice.clinical",', initial)
        self.assertNotIn('{{ ai_mark() }}{{ iv.resumen }}', partial)
        self.assertIn('<span class="queue-unmatched-resumen">{{ ai_mark() }}{{ iv.resumen|trim }}</span>', partial)
        self.assertEqual(partial.count('ai_mark()'), 2)   # the macro and that one use

    def test_prompt_notice_rides_with_the_translated_edit_not_under_the_title(self):
        # The product owner, 2026-11-08: the notice sat as a subtitle under «Instrucciones
        # de la IA». admin-prompts.mjs now puts it inside the editor, before
        # the translated text (or the English one when the panel is English).
        with patch.object(config, '_db_overrides', return_value={}):
            html = jinja_env.render('admin/prompts.html', nav_items=[], active_section='prompts')
        self.assertNotIn(ai_register.notice('ai.notice.prompt'), html)
        with open('static/platform/admin-prompts.mjs', encoding='utf-8') as fh:
            js = fh.read()
        self.assertIn('data-ai-notice="prompt">\' + esc(T("ai.notice.prompt", null,', js)
        self.assertIn('\'<div data-panel="trad">\' + aviso + ', js)
        self.assertLess(js.index('+ aviso +'), js.index('id="pr-es-host"'))
        self.assertIn('(soloIngles ? aviso : "")', js)

    def test_requests_notice_rides_with_the_reading_not_over_the_list(self):
        # 2026-11-08 review A3 moved it off the search; 2026-11-09 off the list
        # too (Decreto 742/2026: the mark goes with the AI text itself). Only
        # admin-solicitudes.mjs puts it, under the reading of an open request.
        with patch.object(config, '_db_overrides', return_value={}):
            html = jinja_env.render('admin/solicitudes.html', nav_items=[], active_section='solicitudes',
                                   initial_queue_html='', queue_data={'grupos': [], 'total': 0})
        self.assertNotIn(ai_register.notice('ai.notice.clinical'), html)
        self.assertNotIn('data-ai-notice', html)
        with open('static/root/admin-app.js', encoding='utf-8') as fh:
            self.assertNotIn("querySelector('[data-ai-notice]')", fh.read())
        with open('static/platform/admin-solicitudes.mjs', encoding='utf-8') as fh:
            js = fh.read()
        self.assertIn('+ avisoIAHtml(d)', js)
        self.assertIn('if (!(d.veredicto || d.casoHtml || d.camposHtml)) return "";', js)
        self.assertIn('".sol-det .sol-det-ai{margin:8px 0 0;}"', js)

    def test_translation_notice_captions_save_not_the_screen(self):
        # 2026-11-08 review B5: no server band over the catalog editors. The
        # notice is the caption right above «Guardar» of an editable form
        # (saving translates the text, Decreto 742/2026); in Médicos only on
        # «Información básica»; never in a doctor's own session.
        for doctors in (False, True):
            with self.subTest(doctors=doctors), patch.object(config, '_db_overrides', return_value={}):
                html = jinja_env.render('admin/content.html', nav_items=[], active_section='medicos', rol='admin',
                                       editor={'id': 'medicos', 'title_key': 'admin.shell.nav.medicos',
                                               'title_es': 'Médicos', 'doctors': doctors})
                self.assertNotIn(ai_register.notice('ai.notice.translation'), html)
        with open('static/platform/admin-content.mjs', encoding='utf-8') as fh:
            js = fh.read()
        self.assertIn('html += translationNoticeHtml();\n        html += \'<div class="cnt-actions">\';', js)
        self.assertIn('if (window.CURRENT_ROLE === "medico") return "";', js)
        self.assertIn('if (aviso) aviso.hidden = name !== "info";', js)
        with open('static/root/admin-direct.css', encoding='utf-8') as fh:
            css = fh.read()
        self.assertIn('.cnt-ai-notice{margin:32px 0 0;}', css)
        self.assertIn('.cnt-ai-notice:not([hidden])+.cnt-actions{margin-top:12px;}', css)

    def test_whatsapp_first_reply_notice_even_when_account_is_unknown(self):
        with patch('app.core.db_chat.user_by_phone', return_value=None), \
             patch('app.core.db_chat.user_by_handoff_phone', return_value=None), \
             patch('app.core.db_chat.chat_history', return_value=[]), \
             patch('app.core.db_chat.chat_disclosure_sent', return_value=False), \
             patch('app.core.db_chat.chat_metadata_get', return_value=None), \
             patch('app.core.db_chat.chat_save_message') as store, \
             patch.object(whatsapp_chat, '_procesar_handoff', return_value=(None, None)), \
             patch('app.notifications.otp_send.enviar_texto') as send:
            whatsapp_chat._procesar_mensaje({'from': 'synthetic-sender', 'body': 'Synthetic input'})
        send.assert_called_once()
        self.assertTrue(send.call_args.args[1].startswith(ai_register.notice('ai.notice.chat')))
        self.assertEqual(store.call_args.args[2], {'role':'ai_disclosure','content':'AI disclosure delivered v1'})

    def test_whatsapp_delivers_notice_before_first_chat_or_document_reading(self):
        for media in (None, {'filename': 'synthetic-order.png', 'mime_type': 'image/png'}):
            events = []
            def sent(number, text):
                events.append(('notice', text))
                return True
            def read(*args):
                events.append(('read', None))
                return {}
            def chat(*args, **kwargs):
                events.append(('chat', None))
                return 'Synthetic reply'
            with self.subTest(media=bool(media)), \
                 patch('app.core.db_chat.user_by_phone', return_value={'dni': '99000001'}), \
                 patch('app.ai.ai_health.referral_reading_configured', return_value=True), \
                 patch('app.core.db_chat.chat_history', return_value=[]), \
             patch('app.core.db_chat.chat_disclosure_sent', return_value=False), \
             patch('app.core.db_chat.chat_metadata_get', return_value=None), \
                 patch('app.core.db_chat.chat_save_message'), \
                 patch.object(whatsapp_chat, '_procesar_handoff', return_value=(None, None)), \
                 patch.object(whatsapp_chat, '_descargar_media', return_value=(b'synthetic', 'image/png')), \
                 patch('app.modules.chat.chat_tools.analizar_orden_para', side_effect=read), \
                 patch('app.modules.chat.chat_tools.narrar_adjunto', return_value='Synthetic order'), \
                 patch('app.notifications.confirmations.respond', return_value=None), \
                 patch('app.modules.chat.chat_agent.chat', side_effect=chat), \
                 patch('app.notifications.otp_send.enviar_texto', side_effect=sent):
                whatsapp_chat._procesar_mensaje({'from': 'synthetic-sender', 'body': 'Synthetic input', 'media': media})
            self.assertEqual(events[0][0], 'notice')
            self.assertIn(ai_register.notice('ai.notice.chat'), events[0][1])
            if media:
                self.assertIn(ai_register.notice('ai.notice.order'), events[0][1])
                self.assertLess(events.index(events[0]), events.index(('read', None)))
            self.assertLess(events.index(events[0]), events.index(('chat', None)))

    def test_failed_whatsapp_disclosure_does_not_process_ai_or_claim_delivery(self):
        with patch('app.core.db_chat.user_by_phone', return_value={'dni': '99000001'}), \
             patch('app.core.db_chat.chat_history', return_value=[]), \
             patch('app.core.db_chat.chat_disclosure_sent', return_value=False), \
             patch('app.core.db_chat.chat_metadata_get', return_value=None), \
             patch('app.core.db_chat.chat_save_message') as store, \
             patch.object(whatsapp_chat, '_procesar_handoff', return_value=(None, None)), \
             patch('app.notifications.confirmations.respond', return_value=None), \
             patch('app.modules.chat.chat_agent.chat') as chat, \
             patch('app.notifications.otp_send.enviar_texto', return_value=False):
            whatsapp_chat._procesar_mensaje({'from': 'synthetic-sender', 'body': 'Synthetic input'})
        chat.assert_not_called()
        store.assert_not_called()
