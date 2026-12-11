"""One-use password reset page for internal panel users."""

import html
import hashlib
import json
import re
import threading
import time

from app.core import db, i18n
from app.core import db_operators
from app.core import db_auth


_REQUESTS = {}
_REQUEST_LOCK = threading.Lock()
_REQUEST_WINDOW = 900
_MAX_REQUEST_KEYS = 4096


def _allow_request(ip, identifier):
    """Bounded, process-local best-effort throttle, independent of login.

    Limit both source IP and identifier; never retain plaintext identifiers.
    The lock makes check-and-record atomic across native request threads.
    """
    keys = (("ip:" + str(ip), 5), ("id:" + hashlib.sha256(
        identifier.strip().lower().encode()).hexdigest(), 3))
    now = time.monotonic()
    with _REQUEST_LOCK:
        for key in list(_REQUESTS):
            _REQUESTS[key] = [t for t in _REQUESTS[key] if now - t < _REQUEST_WINDOW]
            if not _REQUESTS[key]:
                del _REQUESTS[key]
        if any(len(_REQUESTS.get(key, [])) >= limit for key, limit in keys):
            return False
        if len(_REQUESTS) + sum(key not in _REQUESTS for key, _ in keys) > _MAX_REQUEST_KEYS:
            return False
        for key, _ in keys:
            _REQUESTS.setdefault(key, []).append(now)
    return True


def request_response():
    return {"ok": True, "message": i18n.t_or("admin.reset.request_received",
        "Si la cuenta tiene un email registrado, recibirás un enlace para elegir una nueva contraseña.",
        i18n.active())}


def request_reset(identifier, ip):
    """Run after the neutral HTTP response, so mail latency cannot enumerate.

    Only active, unambiguous operator accounts are eligible. Recovery never
    revives disabled access and never changes the env-owner's credentials.
    """
    identifier = str(identifier or "").strip()
    if not identifier or len(identifier) > 254 or not _allow_request(ip, identifier):
        return
    try:
        item = (db_operators.operator_by_email(identifier) if "@" in identifier
                else db_operators.operator_get_public(identifier))
        if not item or not item.get("activo") or not item.get("email"):
            return
        from app.core.staff_access_email import send_access_link as _send_reset
        _send_reset(item, {})
    except Exception:  # DB/config/mail outage: keep the same public response
        return


def token_usuario(token):
    """El usuario del token vigente (sólo lectura); False cuando el token
    venció, ya se usó o no existe; None cuando la base no se puede leer — en
    ese caso la página muestra el formulario sin usuario y el POST aplica la
    validación de siempre (fail-open al comportamiento previo: una base caída
    nunca rompe la página de un enlace ya clickeado)."""
    try:
        return db_auth.admin_reset_token_username(token) or False
    except db.DbUnavailable:
        return None


_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def registration_account(usuario):
    """The account behind an invitation link that has never been used to
    enter: a doctor's first visit is a registration (own email + password, one
    form), every later link is the plain password reset. None otherwise."""
    if not usuario:
        return None
    try:
        item = db_operators.operator_get_public(usuario)
    except db.DbUnavailable:
        return None
    if not item or item.get("rol") != "medico" or item.get("cuenta_estado") != "invitado":
        return None
    return item


def page_html(token, valido=True, usuario=None, registro=None):
    """Bytes puros del HTML de GET /admin/reset-password para `token` — sin
    tocar ningún handler: el transporte nativo (password_reset_router.py)
    lo llama directo. `valido=False` (vencido, ya usado o desconocido)
    renderiza el estado vencido SIN formulario: no dejar escribir una
    contraseña que el POST iba a rechazar igual. `usuario` sale SIEMPRE de la
    fila del token (nunca de la query): un médico invitado con un enlace
    copiado no tiene email con el que entrar y necesita saber su usuario."""
    from app.core import theme
    from app.core import static_fingerprint
    def t(key, fallback):
        return html.escape(i18n.t_or("admin.reset." + key, fallback, i18n.active()))
    messages = json.dumps({
        "mismatch": i18n.t_or("admin.reset.mismatch", "Las contraseñas no coinciden.", i18n.active()),
        "failed": i18n.t_or("admin.reset.failed", "No se pudo guardar. Pedí un enlace nuevo.", i18n.active()),
        "saved": i18n.t_or("admin.reset.saved", "Contraseña guardada. Ir al panel", i18n.active()),
        "network": i18n.t_or("admin.reset.network", "Error de red. Reintentá.", i18n.active()),
    }, ensure_ascii=True).replace("<", "\\u003c")
    safe = html.escape(token, quote=True)
    tid = theme.current()
    brand = html.escape(theme.brand_name(tid))
    # The panel login's own brand line (admin-gate.css .gate-brand/.adm-brand),
    # so the registration page reads as its sibling.
    brand_block = ('<div class="gate-brand"><span class="adm-brand">'
                   + html.escape(i18n.t_or("admin.shell.gate.brand_pre", "Admin de ", i18n.active())) + "<b>"
                   + html.escape(i18n.t_or("admin.shell.gate.brand_bold", "Turnos", i18n.active())) + "</b></span></div>")
    if valido is False:
        inner = f"""<h1>{t("expired_title", "El enlace venció")}</h1>
<p>{t("expired_body", "Este enlace venció o ya fue usado. Solicitá uno nuevo desde el acceso al panel.")}</p>
<a class="btn btn-ok btn-lg" href="/admin/login">{t("login", "Acceso al panel")}</a>"""
        title = f"{t('expired_title', 'El enlace venció')} · {brand}"
    else:
        # The username, when the token row names one: the line the doctor
        # needs to log in afterwards, plus a username field so a password
        # manager saves the pair.
        user_line = user_field = ""
        if usuario:
            u = html.escape(str(usuario), quote=True)
            user_line = f'\n<p class="reset-user">{t("username", "Tu usuario")}: <strong>{u}</strong></p>'
            user_field = f'\n<input type="text" name="username" autocomplete="username" value="{u}" readonly hidden>'
        if registro:
            # A doctor's first visit: own email + one password, nothing else
            # (no repeat field, no 2FA step — that comes later, inside the panel).
            email_value = html.escape(str(registro.get("email") or ""), quote=True)
            inner = f"""{brand_block}<h1>{t("register_title", "Creá tu acceso")}</h1>
<form id="reset-form" method="post">
<input type="hidden" id="reset-token" value="{safe}">{user_field}
<label for="reset-email">{t("email", "Tu email")}</label>
<input id="reset-email" name="email" type="email" inputmode="email" autocomplete="email" value="{email_value}" required>
<label for="reset-pass">{t("password_choose", "Elegí una contraseña (mínimo 8 caracteres)")}</label>
<div class="reset-pass-wrap"><input id="reset-pass" name="password" type="password" minlength="8" autocomplete="new-password" required>
<button class="reset-show" type="button" id="reset-show" aria-controls="reset-pass" aria-pressed="false" data-show="{t("show", "Mostrar")}" data-hide="{t("hide", "Ocultar")}">{t("show", "Mostrar")}</button></div>
<button class="btn btn-ok btn-lg" type="submit">{t("register_save", "Entrar")}</button>
</form><p class="reset-msg" id="reset-msg" role="status"></p>"""
            title = f"{t('register_title', 'Creá tu acceso')} · {brand}"
        else:
            inner = f"""<h1>{t("title", "Elegí una nueva contraseña")}</h1>{user_line}
<p>{t("requirements", "Usá al menos 8 caracteres. Este enlace se puede usar una sola vez.")}</p>
<form id="reset-form" method="post">
<input type="hidden" id="reset-token" value="{safe}">{user_field}
<label for="reset-pass">{t("password", "Nueva contraseña")}</label>
<input id="reset-pass" name="password" type="password" minlength="8" autocomplete="new-password" required>
<label for="reset-confirm">{t("confirm", "Repetir contraseña")}</label>
<input id="reset-confirm" name="confirmation" type="password" minlength="8" autocomplete="new-password" required>
<button class="btn btn-ok btn-lg" type="submit">{t("save", "Guardar contraseña")}</button>
</form><p class="reset-msg" id="reset-msg" role="status"></p>"""
            title = f"{t('password', 'Nueva contraseña')} · {brand}"
    # The admin login's own primary button (admin-gate.css .btn-ok.btn-lg) in
    # the active theme's colors and typeface, so the page reads as its sibling.
    body = f"""<!doctype html>
<html lang="{html.escape(i18n.active(), quote=True)}" data-theme="{html.escape(tid, quote=True)}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
{theme.fonts(tid)}
<link rel="stylesheet" href="{static_fingerprint.url('human-rounds.css')}">
<link rel="stylesheet" href="{static_fingerprint.url('admin-gate.css')}">
<style>
body{{background:#f6f7f5;margin:0;color:#20231f;font-size:16px;text-wrap:pretty}}
.reset{{width:min(100% - 32px,460px);margin:10vh auto;background:#fff;border:1px solid #dfe3dd;border-radius:16px;padding:28px;box-sizing:border-box}}
.reset h1{{font-size:28px;margin:0 0 10px}} .reset p{{line-height:1.5;color:#5b625b}}
.reset .reset-user{{color:#20231f;font-size:20px}}
.reset label{{display:block;font-weight:650;margin:22px 0 7px}}
.reset input{{width:100%;box-sizing:border-box;font:inherit;padding:12px;border:1px solid #b9c0b8;border-radius:8px}}
.reset .btn{{margin-top:20px;width:100%;justify-content:center;box-sizing:border-box}} .reset-msg{{margin:14px 0 0}} .reset-msg:empty{{display:none}}
.reset .gate-brand{{margin-bottom:14px}}
.reset-pass-wrap{{position:relative}} .reset-pass-wrap input{{padding-right:96px}}
.reset .reset-show{{position:absolute;right:4px;top:50%;transform:translateY(-50%);min-height:40px;padding:0 12px;border:0;background:none;font:inherit;font-weight:650;color:#20231f;text-decoration:none;cursor:pointer}}
</style></head><body>
<main class="reset">{inner}</main>
<script>
(function(){{var b=document.getElementById('reset-show'),i=document.getElementById('reset-pass');if(!b||!i)return;
 b.addEventListener('click',function(){{var on=i.type==='password';i.type=on?'text':'password';
 b.textContent=on?b.dataset.hide:b.dataset.show;b.setAttribute('aria-pressed',on?'true':'false');}});}})();
document.getElementById('reset-form')&&document.getElementById('reset-form').addEventListener('submit',async function(e){{
 e.preventDefault(); const msg=document.getElementById('reset-msg');
 const messages={messages}; const btn=this.querySelector('button');
 if(btn.disabled)return;
 const password=document.getElementById('reset-pass').value;
 const confirmField=document.getElementById('reset-confirm');
 if(confirmField&&password!==confirmField.value){{msg.textContent=messages.mismatch;return;}}
 const emailField=document.getElementById('reset-email');
 btn.disabled=true;
 try{{
 const payload={{token:document.getElementById('reset-token').value,password:password}};
 if(emailField)payload.email=emailField.value.trim();
 const res=await fetch('/api/admin/reset-password',{{method:'POST',headers:{{'Content-Type':'application/json'}},
 body:JSON.stringify(payload)}});
 const data=await res.json().catch(()=>({{}}));
 if(!res.ok){{msg.textContent=data.error||messages.failed;return;}}
 document.getElementById('reset-form').hidden=true;
 const destination=['/admin','/admin/login?staff=1','/admin/login'].includes(data.redirect)?data.redirect:'/admin/login';
 const seguir=document.createElement('a');seguir.href=destination;seguir.className='btn btn-ok btn-lg';
 seguir.textContent=messages.saved;
 msg.replaceChildren(seguir);
 if(destination!=='/admin/login')window.location.replace(destination);
 }}catch(e){{msg.textContent=messages.network;}}finally{{btn.disabled=false;}}
}});
</script></body></html>""".encode()
    return body


class ResetError(Exception):
    """`status` + `payload` que el router nativo traduce a una respuesta, para
    cada rama de error."""

    def __init__(self, status, payload):
        super().__init__(payload)
        self.status = status
        self.payload = payload


def _registration_email(token, email):
    """The email a doctor types on the registration form, checked BEFORE the
    link is spent: a typo or a taken address must leave the link usable.
    Returns the email to store, or None when this link is a plain reset."""
    try:
        registro = registration_account(db_auth.admin_reset_token_username(token))
    except db.DbUnavailable:
        return None
    if not registro:
        return None
    lang = i18n.active()
    email = str(email or "").strip()
    if not email and registro.get("email"):
        # Recovery of an account that already has its address: nothing to ask.
        return None
    if not _EMAIL.fullmatch(email) or len(email) > 254:
        raise ResetError(400, {"error": i18n.t_or(
            "admin.srv.users.email_invalido", "Ingresá un email válido.", lang), "field": "email"})
    if db_operators.operator_active_email_taken(email, registro["usuario"]):
        raise ResetError(400, {"error": i18n.t_or(
            "admin.reset.email_taken", "Ese email ya tiene una cuenta. Usá otro.", lang), "field": "email"})
    return email


def reset_password(token, password, headers=None, client_host="", email=None):
    """Consume the link atomically, then hand its password proof to login.

    Invitation and recovery share one token purpose; neither bypasses TOTP.
    A lost/repeated response never reuses a consumed link to create a session.
    """
    from app.auth import admin_auth, staff_portal
    if staff_portal.enabled():
        raise ResetError(404, {"error": "no_encontrado"})
    if len(password) < 8:
        raise ResetError(
            400, {"error": i18n.t_or("admin.srv.users.password_corta", "La contraseña tiene que tener al menos 8 caracteres.", i18n.active())})
    registration_email = _registration_email(token, email)
    try:
        usuario = db_auth.admin_reset_token_consume(token, password, email=registration_email)
    except db_auth.EmailTaken:
        raise ResetError(400, {"error": i18n.t_or(
            "admin.reset.email_taken", "Ese email ya tiene una cuenta. Usá otro.", i18n.active()),
            "field": "email"})
    except db.DbUnavailable:
        from app.core import deps
        raise deps.answer_db_unavailable(lambda status: ResetError(status, {"error": i18n.t_or(
            "admin.reset.db_unavailable", "Base de datos no disponible.", i18n.active())}))
    if not usuario:
        raise ResetError(
            400, {"error": i18n.t_or("admin.reset.expired", "El enlace venció o ya fue usado. Pedí uno nuevo.", i18n.active())})
    if registration_email:
        # One email per doctor: the doctor's own record follows the account.
        from app.admin_panel import admin_users
        try:
            admin_users.follow_account_email(db_operators.operator_get_public(usuario), registration_email)
        except db.DbUnavailable:
            pass  # the account is saved; the doctor's copy catches up on the next save
    return admin_auth.password_link_login(headers, client_host, usuario, password)
