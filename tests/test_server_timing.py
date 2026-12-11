"""test_server_timing.py — the `Server-Timing` header (core/server_timing.py).

What it pins:
  - every GET/HEAD response of the real app carries `app`, `db`, `pool` and `ext`
    entries, and nothing but metric names and numbers (no path, no query, no person);
  - a POST carries no header: a write's query count could tell one branch from another;
  - the statements run through `core/sqlcore.py` are counted, a sync route run in a
    worker thread included, and the outbound urllib calls are counted once even when
    a redirect re-enters the opener;
  - outside a timed request nothing is tallied and nothing breaks.

Run:  python3 -m unittest discover -s tests -p "test_server_timing.py"
"""
import io
import os
import re
import sys
import unittest
import urllib.request
from email.message import Message

import _env  # noqa: E402
_env.process_defaults(DATABASE_URL="")  # boot without Postgres
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
config.ENV_PATH = ""  # do not depend on the checkout's real .env

import sqlalchemy as sa  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main as app_module  # noqa: E402
from app.core import server_timing, sqlcore  # noqa: E402

_HOST = "turnos.example.org"
# The whole value: four metrics, only digits in them.
_SHAPE = re.compile(r'^app;dur=\d+\.\d, db;dur=\d+\.\d;desc="(\d+) queries", '
                    r'pool;dur=\d+\.\d, ext;dur=\d+\.\d;desc="(\d+) calls"$')


class _FakeCursor:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def executemany(self, sql, params_list):
        self.calls.append((sql, params_list))


_T = sa.table("t", sa.column("id"))


class _FakeScheme(urllib.request.BaseHandler):
    """`fake://` URLs: `fake://redirect` re-enters the opener once, like a redirect."""

    def fake_open(self, req):
        if req.full_url == "fake://redirect":
            return self.parent.open("fake://final")
        return urllib.request.addinfourl(io.BytesIO(b"ok"), Message(), req.full_url, 200)


def _fake_opener():
    return urllib.request.build_opener(_FakeScheme())


def _probe_app():
    server_timing.install_outbound_timer()
    probe = FastAPI()

    @probe.get("/sync")
    def sync_route():  # Starlette runs it in a worker thread
        cur = _FakeCursor()
        sqlcore.run(cur, sa.select(_T).where(_T.c.id == 1))
        sqlcore.run_many(cur, [sa.insert(_T).values(id=2), sa.insert(_T).values(id=3)])
        with _fake_opener().open("fake://redirect") as resp:
            resp.read()
        return {"ok": True}

    @probe.post("/sync")
    def sync_write():
        sqlcore.run(_FakeCursor(), sa.select(_T))
        return {"ok": True}

    probe.add_middleware(server_timing.ServerTimingMiddleware)
    return probe


class RealAppTest(unittest.TestCase):
    def _client(self):
        return TestClient(app_module.app, base_url="https://%s" % _HOST, follow_redirects=False)

    def test_get_and_head_carry_only_numbers(self):
        for method, path in (("GET", "/"), ("GET", "/health"), ("GET", "/api/no-existe"),
                             ("HEAD", "/")):
            with self.subTest(method=method, path=path):
                value = self._client().request(method, path).headers.get("Server-Timing")
                self.assertIsNotNone(value)
                self.assertRegex(value, _SHAPE)

    def test_a_write_carries_no_header(self):
        resp = self._client().post("/api/no-existe", json={})
        self.assertNotIn("Server-Timing", resp.headers)


class CountingTest(unittest.TestCase):
    def test_sync_route_queries_and_one_outbound_call(self):
        resp = TestClient(_probe_app()).get("/sync")
        self.assertEqual(resp.status_code, 200)
        match = _SHAPE.match(resp.headers["Server-Timing"])
        self.assertIsNotNone(match, resp.headers["Server-Timing"])
        # one run + an executemany of two rows: each row is a statement
        self.assertEqual(match.group(1), "3")
        self.assertEqual(match.group(2), "1")  # the redirect is the same call

    def test_post_runs_untimed(self):
        resp = TestClient(_probe_app()).post("/sync")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("server-timing", resp.headers)

    def test_outside_a_request_nothing_is_tallied(self):
        server_timing.install_outbound_timer()
        cur = _FakeCursor()
        sqlcore.run(cur, sa.select(_T))
        with _fake_opener().open("fake://final") as resp:
            self.assertEqual(resp.read(), b"ok")
        server_timing.db_query(1.0)
        server_timing.pool_wait(1.0)
        server_timing.external(1.0)
        self.assertEqual(len(cur.calls), 1)
        self.assertIsNone(server_timing._TALLY.get())

    def test_a_failing_statement_still_counts_and_raises(self):
        class Boom(_FakeCursor):
            def execute(self, sql, params=None):
                raise RuntimeError("boom")

        tally = server_timing._Tally()
        token = server_timing._TALLY.set(tally)
        try:
            with self.assertRaises(RuntimeError):
                sqlcore.run(Boom(), sa.select(_T))
        finally:
            server_timing._TALLY.reset(token)
        self.assertEqual(tally.db_n, 1)

    def test_install_is_idempotent(self):
        server_timing.install_outbound_timer()
        first = urllib.request.OpenerDirector.open
        server_timing.install_outbound_timer()
        self.assertIs(urllib.request.OpenerDirector.open, first)


if __name__ == "__main__":
    unittest.main()
