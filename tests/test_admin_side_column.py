"""The panel's side column is one component for every role (the product owner,
2026-11-29). Rendered for the admin, the front desk, a doctor and a Zoonosis
account: each sees its own sections, all of them inside the same column (brand,
one scrolling list, a foot with «Novedades» and the account by name, the phone's
drawer with its close button), and sign-out lives in the Account page header,
never in the column. Static pins of the markup and the one text size:
tests/admin-side-column.test.mjs."""
import os
import re
import sys
import unittest
from unittest.mock import patch

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="")  # boot without Postgres
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
from app.core import theme  # noqa: E402
config.ENV_PATH = ""

from app.auth import admin_auth  # noqa: E402
from app import main as app_module  # noqa: E402
from app.core import db_operators  # noqa: E402
from app.core import permissions  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_SECURITY = {"tiene_2fa": False, "2fa_deadline": None, "2fa_vencido": False}
_ZOO_USER = "vet-desk"


def _column(html):
    start = html.index('<aside class="adm5-side"')
    return html[start:html.index("</aside>", start)]


def _sections(column):
    """The ids of the scrolling list, in order (the foot is not a section)."""
    lista = column[column.index('<div class="adm5-list">'):column.index('<div class="adm5-foot">')]
    return re.findall(r'data-nav="([^"]+)"', lista)


class TestOneSideColumnForEveryRole(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, DATABASE_URL="", TURNOS_ENV_FILE="/dev/null",
                     TURNOS_ADMIN_SECRET="side-column" + "-test-key")
        config._reset_cache_para_tests()
        store = {"ENABLED_MODULES": "turnos,intake"}
        patcher = patch.object(config, "_db_overrides", side_effect=lambda: dict(store))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(config._reset_cache_para_tests)
        saved = dict(theme._cache)
        theme._cache.update({"v": "pinamar", "t": float("inf")})
        self.addCleanup(theme._cache.update, saved)
        for p in (patch.object(admin_auth, "account_security", return_value=_SECURITY),
                  # the doctor's account shows the doctor's own catalog name
                  patch.object(db_operators, "operator_doctor_id",
                               lambda u: "doc-1" if u == "side-medico" else None),
                  patch.object(catalog, "doctor_by_id",
                               lambda mid: {"id": "doc-1", "nombre": "ANA GOMEZ"} if mid == "doc-1" else None)):
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(app_module.app)

    def _get(self, path, usuario, rol):
        return self.client.get(path, cookies={admin_auth.COOKIE_NAME: admin_auth._mint_token(usuario, rol)})

    def _zoonosis(self):
        """A Zoonosis desk account: scoped to the animal center, the role's own preset."""
        held = {"slug": "zoonosis_mesa", "state": "ok",
                "permissions": list(permissions.BUILTIN_ROLES["zoonosis_mesa"]["permissions"])}
        for p in (patch.object(admin_auth, "zoonosis_center_ids", lambda: {"zoonosis"}),
                  patch.object(admin_auth, "centros_permitidos",
                               lambda ident: {"zoonosis"} if (ident or {}).get("usuario") == _ZOO_USER else None),
                  patch.object(permissions, "access_for",
                               lambda u, r, _real=permissions.access_for: held if u == _ZOO_USER else _real(u, r))):
            p.start()
            self.addCleanup(p.stop)

    def _assert_same_column(self, html, who):
        column = _column(html)
        self.assertEqual(html.count('<aside class="adm5-side"'), 1)
        self.assertEqual(column.count('<a class="adm5-brand" href="/admin/solicitudes">'), 1)
        self.assertEqual(column.count('<a class="adm5-brand adm5-brand--bar"'), 1)
        self.assertIn('<summary aria-controls="adm5-drawer">', column)
        self.assertIn('<button class="adm5-close hr-x" type="button" data-modal-close', column)
        self.assertEqual(column.count('<div class="adm5-list">'), 1)
        foot = column[column.index('<div class="adm5-foot">'):]
        self.assertEqual(re.findall(r'data-nav="([^"]+)"', foot), ["novedades", "cuenta"])
        self.assertIn('<span class="adm5-nav-label">%s</span>' % who, foot)
        self.assertIn('aria-label="Cuenta: %s"' % who, foot)
        self.assertNotIn('data-nav="opinion"', column)
        self.assertNotIn("adm-logout", column)
        self.assertNotIn("adm5-tab", column)
        return column

    def test_each_role_gets_its_own_sections_in_the_same_column(self):
        self._zoonosis()
        cases = (
            ("/admin/solicitudes", "side-admin", "admin", "side-admin"),
            ("/admin/solicitudes", "side-desk", "admisionista", "side-desk"),
            ("/admin/cola", "side-medico", "medico", "Ana Gomez"),
            ("/admin/cola", _ZOO_USER, "admisionista", _ZOO_USER),
        )
        seen = {}
        for path, usuario, rol, who in cases:
            with self.subTest(usuario=usuario):
                response = self._get(path, usuario, rol)
                self.assertEqual(response.status_code, 200, response.text[:300])
                column = self._assert_same_column(response.text, who)
                seen[usuario] = _sections(column)
                groups = column.count('class="adm5-nav-group"')
                titles = column.count('class="adm5-nav-group-title"')
                if rol == "medico":
                    # the doctor: one untitled group, one word per screen
                    self.assertEqual((groups, titles), (1, 0))
                    self.assertIn('aria-label="Pacientes de hoy">Hoy</a>', column)
                else:
                    self.assertGreaterEqual(groups, 1)
                    self.assertEqual(groups, titles)
        admin, desk, medico, zoo = (seen[u] for u in ("side-admin", "side-desk", "side-medico", _ZOO_USER))
        self.assertTrue({"sistema", "settings", "usuarios"} <= set(admin), admin)
        self.assertLess(set(desk), set(admin))
        self.assertNotIn("usuarios", desk)
        self.assertIn("cola", medico)
        self.assertNotIn("solicitudes", medico)
        self.assertTrue({"cola", "animales"} <= set(zoo), zoo)
        self.assertFalse({"hsi", "pacientes", "settings"} & set(zoo), zoo)
        self.assertEqual(len({tuple(s) for s in seen.values()}), 4, "four different section lists")

    def test_sign_out_is_on_the_account_page_only(self):
        for usuario, rol, other in (("side-admin", "admin", "/admin/solicitudes"),
                                    ("side-medico", "medico", "/admin/cola")):
            with self.subTest(rol=rol):
                account = self._get("/admin/account", usuario, rol)
                self.assertEqual(account.status_code, 200, account.text[:300])
                header = account.text[account.text.index('<div class="adm-h1row">'):]
                header = header[:header.index("</div>")]
                self.assertIn('<button class="btn adm-title-action adm-logout" id="adm-logout" type="button">',
                              header)
                self.assertEqual(account.text.count('id="adm-logout"'), 1)
                self.assertIn('<p class="adm-2fa-note" id="adm-2fa-note" hidden></p>', account.text)
                self.assertIn('data-nav="cuenta" class="on" aria-current="page"', _column(account.text))
                screen = self._get(other, usuario, rol)
                self.assertEqual(screen.status_code, 200, screen.text[:300])
                self.assertNotIn('id="adm-logout"', screen.text)
                self.assertNotIn('id="adm-2fa-note"', screen.text)


if __name__ == "__main__":
    unittest.main()
