"""test_wa_notice.py - the one «WhatsApp notices do not work» line of the panel (2026-11-26).

Where the panel promises a patient a message (closing wizard, «Pendientes», move and cancel
dialogs, archiving with cancellation), an installation whose WhatsApp notices do not reach
patients says so in one line: the admin gets the link to the WhatsApp fields of Settings,
every other role only the request to the administrator. Nothing when WhatsApp works. The
state is the one system_status already reads (provider + «Avisos a pacientes»).
"""

import unittest
from unittest.mock import patch

from app.admin_panel import system_status
from app.core import jinja_env
from app.notifications import otp_send


def _render(on, rol):
    tpl = jinja_env.ENV.get_template("admin/partials/wa_notice.html")
    return tpl.render(whatsapp_notices_on=lambda: on, screen_rol=lambda: rol)


class TestTheLine(unittest.TestCase):
    def test_nothing_when_whatsapp_works(self):
        self.assertEqual(_render(True, "admin").strip(), "")

    def test_the_admin_gets_the_link_to_connect_it(self):
        html = _render(False, "admin")
        self.assertIn("Los avisos por WhatsApp no funcionan", html)
        self.assertIn('href="/admin/settings?field=META_WA_TOKEN"', html)

    def test_other_roles_only_the_request(self):
        for rol in ("operador", "medico", "recepcion"):
            html = _render(False, rol)
            self.assertIn("el administrador tiene que conectar", html)
            self.assertNotIn("href=", html)


class TestTheState(unittest.TestCase):
    def _on(self, provider, notify, demo=False, phones=()):
        env = {"TURNOS_WA_NOTIFY": notify}
        with patch.object(otp_send, "wa_provider", return_value=provider), \
             patch.object(system_status, "_env", side_effect=lambda name, default="": env.get(name, default)), \
             patch.object(otp_send.demo_installation, "enabled", return_value=demo), \
             patch.object(otp_send, "_destinatarios_prueba", return_value=list(phones)):
            return system_status.whatsapp_notices_on()

    def test_a_provider_and_the_notices_on(self):
        self.assertTrue(self._on("meta", "1"))

    def test_no_provider_or_notices_off(self):
        self.assertFalse(self._on("", "1"))
        self.assertFalse(self._on("meta", ""))

    def test_a_demo_sends_only_to_its_test_phones(self):
        self.assertFalse(self._on("meta", "1", demo=True))
        self.assertTrue(self._on("meta", "1", demo=True, phones=["5491100000000"]))


if __name__ == "__main__":
    unittest.main()
