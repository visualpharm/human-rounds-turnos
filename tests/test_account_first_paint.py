"""The account page's first paint is the screen the person lands on.

A signed-in person lands on the dashboard, which has no page heading: the
server hides «Crear cuenta» before any script runs, so it never flashes above
the dashboard (Ivan, 2026-11-19: no intermediate screens on the main flows).
A visitor keeps the heading, with the sign-in wording ready for the inline
switch that runs when the form will open on «Ingresar».

Run: python3 -m unittest discover -s tests -p "test_account_first_paint.py"
"""

import os
import re
import sys
import unittest
from unittest import mock

from starlette.requests import Request

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="", TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.cuentas import accounts  # noqa: E402


def _request(path="/account"):
    return Request({
        "type": "http", "method": "GET", "scheme": "http", "path": path,
        "raw_path": path.encode("ascii"), "query_string": b"", "headers": [],
        "client": ("127.0.0.1", 0), "server": ("testserver", 80),
    })


def _text(body):
    return body.decode() if isinstance(body, bytes) else str(body)


def _head_tag(html):
    m = re.search(r'<div id="cuenta-head"[^>]*>', html)
    return m.group(0) if m else ""


class AccountFirstPaintTestCase(unittest.TestCase):
    def test_signed_in_hides_the_heading_before_any_script(self):
        signed_in = {"usuario": {"dni": "30111222", "nombre": "Paciente Prueba"}, "solicitudes": []}
        with mock.patch.object(accounts, "account_bootstrap", return_value=signed_in):
            html = _text(accounts.render_account_body(_request()))
        self.assertEqual(_head_tag(html), '<div id="cuenta-head" style="display:none">')

    def test_signed_in_first_html_already_carries_the_title_and_the_menu(self):
        # «Mis turnos» (Ivan, 2026-11-24): the section title and the section
        # names are in the server's first answer, before any module loads.
        signed_in = {"usuario": {"dni": "30111222", "nombre": "Ana", "apellido": "Gomez"},
                     "solicitudes": []}
        with mock.patch.object(accounts, "account_bootstrap", return_value=signed_in):
            html = _text(accounts.render_account_body(_request()))
        host = html[html.index('<div id="cuenta-host">'):html.index("<footer")]
        self.assertIn('<h1 class="mt-h1"', host)
        self.assertIn("Mis turnos", host)
        for label in ("Datos personales", "Cobertura", "Contacto y avisos",
                      "Resultados de laboratorio", "Personas a cargo"):
            self.assertIn(label, host)
        self.assertIn("Ana Gomez", host)
        # The only waiting words are the list's own line under the title
        # (usability round 13, J6: two grey skeleton cards read as an empty
        # list); never a bare screen-wide «Cargando…».
        self.assertIn('<p class="req-loading"', host)
        self.assertEqual(host.count("Cargando"), 1)
        self.assertIn("Cargando tus turnos", host)

    def test_visitor_first_html_has_no_dashboard_shell(self):
        with mock.patch.object(accounts, "account_bootstrap", return_value=None), \
                mock.patch.object(accounts.portal_identity, "patient_login_enabled", return_value=False):
            html = _text(accounts.render_account_body(_request()))
        self.assertNotIn('class="dash dash-pre"', html)

    def test_the_bootstrap_carries_only_the_names_the_requests_need(self):
        from app.patient_web import site_catalog, site_centers
        rows = [{"servicio_id": "svc-a", "centro_slug": "ctr-a"}]
        with mock.patch.object(site_catalog, "_services", return_value=[
                {"id": "svc-a", "nombre": "Cardiología"}, {"id": "svc-b", "nombre": "Otra"}]), \
                mock.patch.object(site_centers, "_centers", return_value=[
                    {"slug": "ctr-a", "name": "Hospital", "address": "Calle 1"},
                    {"slug": "ctr-b", "name": "Otro", "address": "x"}]):
            cat = accounts._requests_catalog(rows)
        self.assertEqual(cat, {"servicios": {"svc-a": "Cardiología"},
                               "centros": {"ctr-a": {"name": "Hospital", "address": "Calle 1"}}})

    def test_account_mjs_hands_the_catalog_on_and_requests_skip_the_fetch(self):
        with open(os.path.join(ROOT, "static", "platform", "account.mjs"), encoding="utf-8") as fh:
            account = fh.read()
        self.assertIn("catalogo:", account)
        with open(os.path.join(ROOT, "static", "platform", "account-requests.mjs"), encoding="utf-8") as fh:
            requests = fh.read()
        self.assertIn("options.catalogo", requests)
        # No screen-wide «Cargando…» while the list waits.
        self.assertNotRegex(requests, r"host\.innerHTML = '<p[^>]*>' \+\s*T\(\"account\.mine\.requests\.loading\"")
        self.assertIn('class="req-loading"', requests)

    def test_pre_shell_menu_follows_the_same_gates_as_the_dashboard(self):
        base = {"usuario": {"dni": "30111222", "nombre": "Ana"}, "solicitudes": []}
        shell = accounts._account_pre_shell(base)
        self.assertIn("Cobertura", shell["tabs"])
        self.assertIn("Tu asistente de IA", shell["tabs"])
        synth = {"usuario": {"dni": "x", "nombre": "Ana", "identity_kind": "synthetic"},
                 "solicitudes": [], "mcp_cerrado": True}
        shell = accounts._account_pre_shell(synth)
        self.assertNotIn("Cobertura", shell["tabs"])
        self.assertNotIn("Tu asistente de IA", shell["tabs"])
        with mock.patch.object(accounts.i18n, "active", return_value="en"):
            self.assertNotIn("Cobertura", accounts._account_pre_shell(base)["tabs"])
            self.assertEqual(len(accounts._account_pre_shell(base)["tabs"]), 6)

    def test_visitor_keeps_the_heading_with_the_sign_in_wording_ready(self):
        with mock.patch.object(accounts, "account_bootstrap", return_value=None), \
                mock.patch.object(accounts.portal_identity, "patient_login_enabled", return_value=False):
            html = _text(accounts.render_account_body(_request()))
        self.assertEqual(_head_tag(html), '<div id="cuenta-head">')
        self.assertIn('data-login="Ingresar"', html)
        # The switch runs inline, right after the heading, not after the modules load.
        head = html[html.index('<div id="cuenta-head"'):html.index('<div id="cuenta-host"')]
        self.assertIn('localStorage.getItem("st_identity")', head)

    def test_the_inline_switch_is_the_rule_account_mjs_opens_the_form_with(self):
        # Two copies of one decision: the heading may only say «Ingresar» when
        # account.mjs will open the form on it, so both lines are pinned here.
        with open(os.path.join(ROOT, "static", "platform", "account.mjs"), encoding="utf-8") as fh:
            module = fh.read()
        self.assertIn('var qModo=qsParams.get("mode")||qsParams.get("modo");', module)
        self.assertIn('var modo=qModo==="login"||qModo==="registro"?qModo:(loadIdent().dni?"login":"registro");', module)
        with open(os.path.join(ROOT, "templates", "account.html"), encoding="utf-8") as fh:
            template = fh.read()
        self.assertIn('m = p.get("mode") || p.get("modo");', template)
        self.assertIn('if (!(m === "login" || (m !== "registro" && known))) return;', template)


if __name__ == "__main__":
    unittest.main()
