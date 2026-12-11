"""Standalone 403 page for direct admin screens (core/deps.py's screen gate).

Same shape as auth/password_reset.py: a pure `page_html(path)` that returns
bytes, no handler. The screen gate renders it when an AUTHENTICATED session
asks for a screen its role cannot see (admisionista on /admin/users, a
medico on /admin/reportes…). Raw JSON is for API clients; a person with a
stale bookmark deserves Spanish and a way back, not `{"error":
"solo_admin"}`.
"""

from markupsafe import Markup

from app.core import i18n
from app.core import jinja_env
from app.core import theme
from app.core import static_fingerprint


def page_html(path):
    """Bytes puros del HTML 403 para `path` — sin tocar ningún handler."""
    safe = "/".join(seg for seg in str(path or "").split("/") if seg)[:120]
    shown = "/" + safe if safe else ""
    tid = theme.current()
    brand = theme.brand_name(tid)
    # Same primary button as the admin login (admin-gate.css .btn-ok.btn-lg): templates/forbidden-screen.html.
    lang = i18n.active()
    return jinja_env.render(
        "forbidden-screen.html", tid=tid, brand=brand, shown=shown, fonts=Markup(theme.fonts(tid)),
        title=i18n.t_or("admin.shell.forbidden.title", "No tenés permiso para esta pantalla", lang),
        body=i18n.t_or("admin.shell.forbidden.body", "Tu cuenta puede entrar al panel, pero no a", lang),
        help=i18n.t_or("admin.shell.forbidden.help", "Si necesitás este acceso, pedile a administración que lo habilite.", lang),
        go=i18n.t_or("admin.shell.forbidden.go", "Ir al panel", lang),
        human_rounds_css=static_fingerprint.url("human-rounds.css"),
        admin_gate_css=static_fingerprint.url("admin-gate.css")).encode()
