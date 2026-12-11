"""server_timing.py — where a request's time went, in a `Server-Timing` header.

A browser's network panel shows the whole round trip of a request; on an
installation behind a portal gateway and an ocean of network (salud, 2026-11-19:
/api/doctors 1.1-3.9 s in the tab against 0.2-0.3 s of server on the test
installation) it cannot tell the network, the gateway and the application apart.
Every GET/HEAD response therefore carries

    Server-Timing: app;dur=812.4, db;dur=402.1;desc="37 queries", pool;dur=0.3, ext;dur=0.0;desc="0 calls"

  app   from the moment this middleware sees the request to the moment the
        response headers leave it: everything this process did, the queries
        and the outbound calls included (a streaming body, or a background
        task, that queries after the headers left is not in any of the four);
  db    time inside the cursor's execute (the round trip and the rows) of every
        statement run through `core/sqlcore.py` — the only place the
        application executes SQL — and how many there were (an executemany
        counts one per parameter row);
  pool  time waiting for a pooled connection in `db._connect()`;
  ext   time waiting for outbound HTTP calls through urllib (Gravatar, AI,
        HSI, mail, identity…), up to their response headers, and how many.

`app - db - pool - ext` is the application's own work (Python, rendering,
waiting for a worker thread). The DevTools "Timing" tab shows the header next to
the request, and `performance.getEntriesByType("resource")[i].serverTiming`
reads it from the console.

Only numbers, never a path, a query, a DNI or a name. GET/HEAD only: on a POST
(a login, a sign-up, a password reset) the exact number of queries could tell
one branch from another — say "this DNI exists" — so writes carry no header.

Pure ASGI, like the other boundaries: it rewrites only `http.response.start`,
the body is untouched. Mounted just inside the security headers
(`core/middleware_stack.py`). The tally lives in a context variable: a sync
route that Starlette runs in a worker thread gets a copy of the context, and
the copy points at the same tally object, so its queries are counted.
"""
import contextvars
import functools
import threading
import time
import urllib.request

_TALLY = contextvars.ContextVar("server_timing_tally", default=None)
_TIMED_METHODS = ("GET", "HEAD")


class _Tally:
    __slots__ = ("lock", "db", "db_n", "pool", "ext", "ext_n")

    def __init__(self):
        self.lock = threading.Lock()
        self.db = self.pool = self.ext = 0.0
        self.db_n = self.ext_n = 0


def db_query(seconds, count=1):
    """`count` statements (an executemany: one per parameter row) took `seconds`
    inside the cursor's execute."""
    tally = _TALLY.get()
    if tally is not None:
        with tally.lock:
            tally.db += seconds
            tally.db_n += count


def pool_wait(seconds):
    """`db._connect()` waited `seconds` for a pooled connection."""
    tally = _TALLY.get()
    if tally is not None:
        with tally.lock:
            tally.pool += seconds


def external(seconds):
    """One outbound HTTP call waited `seconds` for its response headers."""
    tally = _TALLY.get()
    if tally is not None:
        with tally.lock:
            tally.ext += seconds
            tally.ext_n += 1


def header_value(app_seconds, tally):
    """The header's value for a request that took `app_seconds` with `tally`."""
    return ('app;dur=%.1f, db;dur=%.1f;desc="%d queries", pool;dur=%.1f, ext;dur=%.1f;desc="%d calls"'
            % (app_seconds * 1000, tally.db * 1000, tally.db_n, tally.pool * 1000,
               tally.ext * 1000, tally.ext_n))


class ServerTimingMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in _TIMED_METHODS:
            await self.app(scope, receive, send)
            return
        tally = _Tally()
        token = _TALLY.set(tally)
        started = time.perf_counter()

        async def send_with_timing(message):
            if message["type"] == "http.response.start":
                value = header_value(time.perf_counter() - started, tally)
                headers = list(message.get("headers") or [])
                headers.append((b"server-timing", value.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            _TALLY.reset(token)


# ---------------------------------------------------------------- outbound calls

_nesting = threading.local()
_installed = False


def install_outbound_timer():
    """Times every `urllib.request` opener call (`urlopen` and every
    `build_opener()` opener go through `OpenerDirector.open`). A redirect
    re-enters `open` from inside the first call; only the outermost call is
    counted. Idempotent; outside a timed request the wrapper only forwards."""
    global _installed
    if _installed:
        return
    original = urllib.request.OpenerDirector.open

    @functools.wraps(original)
    def timed_open(self, *args, **kwargs):
        if _TALLY.get() is None or getattr(_nesting, "depth", 0):
            return original(self, *args, **kwargs)
        _nesting.depth = 1
        started = time.perf_counter()
        try:
            return original(self, *args, **kwargs)
        finally:
            _nesting.depth = 0
            external(time.perf_counter() - started)

    urllib.request.OpenerDirector.open = timed_open
    _installed = True
