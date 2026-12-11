"""i18n_middleware.py — Tier 4 slice 2: el `ContextVar` bind/reset de
`i18n.py` como middleware ASGI, EXACTAMENTE el mismo mecanismo que
`routing.dispatch()` ya usa para cada request legacy (`i18n.bind(handler)`
al entrar, `i18n.unbind(token)` en el `finally`) — ver
docs/roadmap/tier4-replatform-design.md, "i18n → Jinja2 + jinja2-fragments
(slice 2)", "Request-scoped language survives unchanged as a mechanism,
moves to middleware".

Un `starlette.Request` ya duck-tipa lo que `i18n.resolve_lang(handler)`
necesita (`.headers.get("Cookie")`/`.headers.get("Accept-Language")`, ambos
case-insensitive igual que el `Headers`-como-`email.message.Message` que
usa el handler legacy) — `i18n.bind(request)` recibe el `Request` de Starlette directo.

Montada UNA vez, global, en `app.py` — no sólo para las páginas de este
slice: cualquier router FastAPI futuro (slice 3 en adelante) hereda
`i18n.active()` correcto sin volver a pensar el bind. El catch-all de
reenvío a legacy no se entera de esto (no importa `i18n` en absoluto) ni
necesita enterarse: el `ContextVar` vive en el `contextvars` de ESTE
proceso/tarea async, el legacy server real corre en su propio hilo con su
propio bind vía `routing.dispatch()` — cero interferencia entre los dos.

ASGI puro (2026-10-25), no `BaseHTTPMiddleware`: el app corre en la MISMA
tarea y el MISMO contexto que el bind, y el idioma sigue ligado hasta el
último byte de la respuesta (también un `StreamingResponse`), no sólo hasta
que el handler devuelve el objeto respuesta.
"""

import contextlib

from starlette.requests import Request

from app.core import data_packs, i18n, request_path


class I18nMiddleware:
    def __init__(self, app):
        self.app = app

    @staticmethod
    def _keep_query_lang(scope, send):
        """`?lang=<code>` on ANY page, not only the ones whose router redirects.

        The routers that own a patient/public page answer `?lang=` with a clean
        redirect that sets the cookie; every other entry (`/account/demo-access`,
        `/admin/demo-access`, `/admin/login`…) used to ignore it, so a visitor
        arriving with `?lang=en` from the marketing site and a Spanish browser
        got the whole session in Spanish. Here the request renders in the asked
        language and the response carries the cookie, once, whichever route
        answers. Returns the (possibly wrapped) `send`."""
        method = scope.get("method")
        path = scope.get("path") or ""
        if method not in ("GET", "HEAD") or path.startswith(("/api/", "/static/")):
            return send
        switch = i18n.lang_switch_redirect(
            (scope.get("query_string") or b"").decode("latin-1"), path)
        if switch is None:
            return send
        cookie = switch[1]
        i18n.bind_lang(cookie.split("=", 1)[1].split(";", 1)[0])

        async def _send(message):
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                has = any(k.lower() == b"set-cookie"
                          and v.startswith((i18n.COOKIE_NAME + "=").encode())
                          for k, v in headers)
                if not has:
                    headers.append((b"set-cookie", cookie.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        return _send

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        _lang, token = i18n.bind(Request(scope, receive))
        send = self._keep_query_lang(scope, send)
        path_token = request_path.bind(scope.get("path"))
        # A read resolves the pack chain once (data_packs.resolution_scope); a write never sees a memo.
        packs = (data_packs.resolution_scope() if scope.get("method") in ("GET", "HEAD")
                 else contextlib.nullcontext())
        try:
            with packs:
                await self.app(scope, receive, send)
        finally:
            request_path.unbind(path_token)
            i18n.unbind(token)
