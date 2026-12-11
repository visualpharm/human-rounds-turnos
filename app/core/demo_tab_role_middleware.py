"""demo_tab_role_middleware.py — on the demo, every browser tab keeps its own role.

The demo's one-click entries (patient, doctor, admin, Zoonosis, veterinarian)
all set the same two session cookies (`st_ses`, `st_admin`), so the last role
opened replaced the session of every other tab of the browser: whoever shows
the demo could not keep a patient and a doctor side by side (Ivan, 2026-11-29).

How a request knows its tab's role, with no right leaking between roles:

  * Every session cookie the demo sets is stored under a per-role name
    (`st_admin__doctor`, `st_ses__patient`…), so the roles live side by side
    in the browser instead of overwriting each other.
  * The tab's role travels with each request: the `X-Demo-Role` header on
    fetch/XHR, else the `demo_role` cookie the page script rewrites with the
    tab's own role right before it navigates (script: `demo_installation`'s
    strip). A role the tab does not hold is simply an absent session.
  * Before the application sees the request, this middleware drops every
    session cookie the browser sent and puts back ONLY the selected role's
    one under the standard name. The application is untouched: it still reads
    `st_admin` / `st_ses`, and a doctor tab can never be handed the admin's.
  * An entry URL names its own role (`/admin/demo-doctor-access`…), so a link
    opened in a new tab (middle click, cmd+click) becomes that role at once;
    the entry's response also sets a 30-second `demo_entry` cookie the first
    page of the tab reads to adopt the role in its sessionStorage.

The entry responses keep setting the standard cookie too, for scripted clients
(smoke, seeds) that carry no role. A request with no role selector is left
exactly as it came. Off the demo (pinamar, salud…) the middleware is a no-op.
"""
from app.ops import demo_installation

ROLES = ("patient", "doctor", "admin", "zoonosis", "vet")
ENTRY_PATHS = {
    "/account/demo-access": "patient",
    "/admin/demo-doctor-access": "doctor",
    "/admin/demo-access": "admin",
    "/admin/demo-zoonosis-access": "zoonosis",
    "/admin/demo-vet-access": "vet",
}
SESSION_COOKIES = ("st_admin", "st_ses")
ROLE_HEADER = b"x-demo-role"
ROLE_COOKIE = "demo_role"
ENTRY_COOKIE = "demo_entry"
_SEP = "__"


def _cookie_pairs(raw):
    out = []
    for part in (raw or "").split(";"):
        part = part.strip()
        if part:
            name, _, value = part.partition("=")
            out.append((name.strip(), value))
    return out


def selected_role(entry_role, header_role, cookies):
    """The role of this request: the entry's own, else the tab header, else
    the tab cookie. Anything outside ROLES is no role."""
    for candidate in (entry_role, header_role, dict(cookies).get(ROLE_COOKIE)):
        if candidate in ROLES:
            return candidate
    return None


def scoped_cookie_header(cookies, role):
    """The Cookie header the application sees for `role`: no session cookie of
    any role, then the role's own under the standard names."""
    held = dict(cookies)
    keep = [(n, v) for n, v in cookies
            if n not in SESSION_COOKIES and not n.startswith(tuple(c + _SEP for c in SESSION_COOKIES))]
    for name in SESSION_COOKIES:
        value = held.get(name + _SEP + role)
        if value:
            keep.append((name, value))
    return "; ".join("%s=%s" % pair for pair in keep)


def _rename_set_cookie(line, role):
    """`st_admin=…` → `st_admin__<role>=…` (None when it is not a session cookie)."""
    name = line.split("=", 1)[0].strip()
    if name in SESSION_COOKIES:
        return name + _SEP + role + line[len(name):]
    return None


class DemoTabRoleMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not demo_installation.enabled():
            await self.app(scope, receive, send)
            return
        headers = list(scope.get("headers") or [])
        raw_cookie = "; ".join(v.decode("latin-1") for k, v in headers if k == b"cookie")
        header_role = next((v.decode("latin-1").strip() for k, v in headers if k == ROLE_HEADER), None)
        cookies = _cookie_pairs(raw_cookie)
        entry_role = ENTRY_PATHS.get(scope.get("path", ""))
        role = selected_role(entry_role, header_role, cookies)
        if role is None:
            await self.app(scope, receive, send)
            return
        scoped = scoped_cookie_header(cookies, role).encode("latin-1")
        new_headers = [(k, v) for k, v in headers if k != b"cookie"]
        if scoped:
            new_headers.append((b"cookie", scoped))
        scope = {**scope, "headers": new_headers}

        async def send_scoped(message):
            if message["type"] == "http.response.start":
                out = []
                for k, v in message.get("headers") or []:
                    if k.lower() == b"set-cookie":
                        renamed = _rename_set_cookie(v.decode("latin-1"), role)
                        if renamed is not None:
                            # scripted clients with no role keep the standard cookie; a sign-out
                            # also clears it, or it would outlive the logout of its role
                            if entry_role or "max-age=0" in v.decode("latin-1").lower():
                                out.append((k, v))
                            out.append((k, renamed.encode("latin-1")))
                            continue
                    out.append((k, v))
                if entry_role and message.get("status", 200) < 400:  # a 503 while seeding opens no session
                    out.append((b"set-cookie", ("%s=%s; Path=/; SameSite=Lax" % (ROLE_COOKIE, role)).encode()))
                    out.append((b"set-cookie", ("%s=%s; Max-Age=30; Path=/; SameSite=Lax" % (ENTRY_COOKIE, role)).encode()))
                message = {**message, "headers": out}
            await send(message)

        await self.app(scope, receive, send_scoped)
