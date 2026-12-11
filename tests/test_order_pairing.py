"""test_order_pairing.py — «Sacale una foto con el celular» (modules/turnos/order_pairing.py).

The computer on «Subí tu orden» asks for a pairing; the phone attaches the order it had analysed; the
computer reads it until the code expires. Pinned here: create, attach once, expiry, a wrong code or secret,
the rate limits, the cleanup sweep, and that the code alone never reads an order.

Run:  python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_order_pairing.py
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.modules.turnos import booking_requests as bkr  # noqa: E402
from app.modules.turnos import booking_referrals  # noqa: E402
from app.modules.turnos import order_pairing as op  # noqa: E402
from app.core import db  # noqa: E402

import _dbtest  # noqa: E402
import time  # noqa: E402

# The injected clock starts at the real one (the pending orders' own sweep goes by file age).
T0 = time.time()

_db = _dbtest.PerModuleDb("sana_turnos_test_order_pairing")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _row(code):
    with db._connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM order_pairings WHERE code = %s", (code,))
        return cur.fetchone()


class _Dirs(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM order_pairings")
        self.dir = tempfile.mkdtemp(prefix="order-pairing-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        patcher = mock.patch.object(bkr, "REFERRALS_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        op._CREATE_HITS.clear()
        op._ATTACH_HITS.clear()
        op._STATUS_HITS.clear()

    def _pending(self, token="tok-phone-1", ai=None, filename="orden.jpg"):
        """A pending order as /api/analyze-order leaves it."""
        pdir = os.path.join(self.dir, "pending")
        os.makedirs(pdir, exist_ok=True)
        meta = {"ai": ai if ai is not None else {"verdict": "ok", "documento": {"es_orden": True}},
                "orden_path": os.path.join(pdir, token + ".jpg"), "orden_mime": "image/jpeg",
                "orden_filename": filename, "servicio_id": "svc", "especialidad": "", "created": T0}
        with open(os.path.join(pdir, token + ".json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
        return token


class TestPairing(_Dirs):

    def test_create_attach_read_once(self):
        code, desk, ttl = op.create("ecografia", now=T0)
        self.assertRegex(code, r"^[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{8}$")
        self.assertGreaterEqual(len(desk), 40)
        self.assertLess(ttl, 3600)
        self.assertEqual(op.status(code, desk, now=T0 + 1), {"state": "waiting"})
        self.assertEqual(op.landing(code.lower(), now=T0 + 1), "ecografia")

        token = self._pending()
        self.assertEqual(op.attach(code, token, now=T0 + 2), (200, {"ok": True}))
        ready = op.status(code, desk, now=T0 + 3)
        self.assertEqual(ready["state"], "ready")
        self.assertEqual((ready["token"], ready["filename"], ready["confirmed"]), (token, "orden.jpg", False))
        self.assertEqual(ready["ai"]["documento"], {"es_orden": True})
        # The same order on every poll until the pairing expires: an answer lost on the way costs nothing.
        self.assertEqual(op.status(code, desk, now=T0 + 4), ready)
        self.assertEqual(op.status(code, desk, now=T0 + ttl - 1), ready)
        self.assertEqual(op.status(code, desk, now=T0 + ttl + 1), {"state": "expired"})
        # Used: the link no longer opens the step, and a second phone attaches nothing.
        self.assertIsNone(op.landing(code, now=T0 + 4))

    def test_ready_ends_when_the_order_leaves_the_pending_store(self):
        code, desk, _ttl = op.create("svc", now=T0)
        token = self._pending()
        self.assertEqual(op.attach(code, token, now=T0 + 1)[0], 200)
        self.assertEqual(op.status(code, desk, now=T0 + 2)["state"], "ready")
        os.remove(os.path.join(self.dir, "pending", token + ".json"))
        self.assertEqual(op.status(code, desk, now=T0 + 3), {"state": "expired"})

    def test_the_secret_is_kept_hashed(self):
        code, desk, _ttl = op.create("svc", now=T0)
        self.assertNotIn(desk, json.dumps(dict(_row(code)), default=str))

    def test_attach_once(self):
        code, desk, _ttl = op.create("svc", now=T0)
        first, second = self._pending("tok-a"), self._pending("tok-b")
        self.assertEqual(op.attach(code, first, confirmed=True, now=T0 + 1)[0], 200)
        status, payload = op.attach(code, second, now=T0 + 2)
        self.assertEqual((status, payload["error"]), (409, "pair_used"))
        self.assertTrue(payload["mensaje"])
        ready = op.status(code, desk, now=T0 + 3)
        self.assertEqual((ready["token"], ready["confirmed"]), (first, True))
        # Used: the link no longer opens the step.
        self.assertIsNone(op.landing(code, now=T0 + 3))

    def test_expiry(self):
        code, desk, ttl = op.create("svc", now=T0)
        later = T0 + ttl + 1
        self.assertIsNone(op.landing(code, now=later))
        status, payload = op.attach(code, self._pending(), now=later)
        self.assertEqual((status, payload["error"]), (404, "pair_expired"))
        self.assertIn("Volvé a la computadora", payload["mensaje"])
        self.assertEqual(op.status(code, desk, now=later), {"state": "expired"})

    def test_wrong_code_or_secret_learns_nothing(self):
        code, desk, _ttl = op.create("svc", now=T0)
        self.assertEqual(op.attach(code, self._pending(), now=T0 + 1)[0], 200)
        for wrong_code, wrong_desk in ((code, "x" * 43), ("ZZZZZZZZ", desk), ("../../etc", desk),
                                       (code, None), (code, "short"), (None, desk)):
            with self.subTest(code=wrong_code, desk=wrong_desk):
                self.assertEqual(op.status(wrong_code, wrong_desk, now=T0 + 2), {"state": "expired"})
        # The strangers' attempts did not consume the delivery.
        self.assertEqual(op.status(code, desk, now=T0 + 3)["state"], "ready")
        status, payload = op.attach("ZZZZ-ZZZZ", self._pending("tok-x"), now=T0 + 4)
        self.assertEqual((status, payload["error"]), (404, "pair_expired"))
        self.assertIsNone(op.landing("not a code", now=T0))

    def test_unknown_order_token_is_not_attached(self):
        code, desk, _ttl = op.create("svc", now=T0)
        for token in ("no-such-token", "../x", None):
            with self.subTest(token=token):
                status, payload = op.attach(code, token, now=T0 + 1)
                self.assertEqual((status, payload["error"]), (404, "order_missing"))
        self.assertEqual(op.status(code, desk, now=T0 + 2), {"state": "waiting"})

    def test_pairings_are_out_of_reach_of_the_order_readers(self):
        code, _desk, _ttl = op.create("svc", now=T0)
        self.assertIsNone(booking_referrals._load_pending(code))
        self.assertIsNone(booking_referrals._load_pending("pairs/" + code))
        # The pending sweep does not touch a pairing (a row, 2026-11-30); the pairing's own sweep does.
        booking_referrals._cleanup_pending(max_age_h=0)
        self.assertIsNotNone(_row(code))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "pending", "pairs")), "no file on the disk")

    def test_cleanup(self):
        old, _d1, _t = op.create("svc", now=T0 - op.TTL_S - 10)
        fresh, _d2, _t = op.create("svc", now=T0)   # create sweeps
        self.assertIsNone(_row(old))
        self.assertIsNotNone(_row(fresh))
        self.assertEqual(op.cleanup(now=T0), 0)

    def test_two_phones_racing_get_one_attach(self):
        # The compare-and-set on the row: whichever machine each phone reached, one 200, one 409.
        import threading
        code, desk, _ttl = op.create("svc", now=T0)
        tokens = [self._pending("tok-r1"), self._pending("tok-r2")]
        results = []
        threads = [threading.Thread(target=lambda t=t: results.append(op.attach(code, t, now=T0 + 1)[0]))
                   for t in tokens]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.assertEqual(sorted(results), [200, 409])
        self.assertIn(op.status(code, desk, now=T0 + 2)["token"], tokens)

    def test_rate_limits(self):
        for _ in range(op.CREATE_PER_HOUR):
            self.assertTrue(op.create_allowed("ip:203.0.113.9"))
        self.assertFalse(op.create_allowed("ip:203.0.113.9"))
        self.assertTrue(op.create_allowed("ip:203.0.113.10"))
        for _ in range(op.ATTACH_PER_HOUR):
            self.assertTrue(op.attach_allowed("ip:203.0.113.9"))
        self.assertFalse(op.attach_allowed("ip:203.0.113.9"))

    def test_polling_for_the_whole_life_of_a_code_never_trips(self):
        # Every 3 s for the pairing's 15 minutes, in three tabs at once, for a whole hour.
        polls = 3 * (3600 // 3)
        self.assertLess(polls, op.STATUS_PER_HOUR)
        self.assertTrue(all(op.status_allowed("ip:203.0.113.9") for _ in range(polls)))
        for _ in range(op.STATUS_PER_HOUR - polls):
            op.status_allowed("ip:203.0.113.9")
        self.assertFalse(op.status_allowed("ip:203.0.113.9"))
        self.assertTrue(op.status_allowed("ip:203.0.113.10"))

    def test_qr(self):
        svg = op.qr_svg("https://example.org/photo/ABCD2345")
        self.assertTrue(svg is None or svg.lstrip().startswith("<svg"))


class TestTheBlockIsPaintedTwiceTheSame(unittest.TestCase):
    """The computer's block is in the first paint (site_page_service, site_shell) and in service.mjs,
    as every server-painted wizard step is. Two copies: one drifting moves «No tengo la orden» under
    the patient's finger when the script takes over."""

    def _source(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
            return fh.read()

    def test_the_css(self):
        import re
        client = re.findall(r'^\s*"((?:@media[^"]*)?\.wz-pair[^"]*)" \+$',
                            self._source("app", "modules", "turnos", "service.mjs"), re.M)
        server = [line.strip() for line in self._source("app", "patient_web", "site_shell.py").splitlines()
                  if line.strip().startswith((".wz-pair", "@media")) and ".wz-pair" in line]
        # `.wz-pair-end` is the phone's last screen: drawn by the script only.
        self.assertEqual([rule for rule in client if not rule.startswith(".wz-pair-end")], server)
        self.assertGreater(len(server), 5)

    def test_the_markup(self):
        import re
        from app.patient_web import site_page_service
        server = site_page_service._phone_pair_shell("es")
        body = self._source("app", "modules", "turnos", "service.mjs").split("function pairShellHtml() {")[1]
        body = body.split("function pairPaint")[0]
        client = "".join(a or b for a, b in re.findall(r"""'(<[^']*)'|"(<[^"]*)\"""", body))
        self.assertEqual(client, re.sub(r">[^<>]+<", "><", server))
        for text in re.findall(r">([^<>]+)<", server):
            self.assertIn('"%s"' % text, body)


from _routes_fixture import RouteTestCase  # noqa: E402


class TestPairingRoutes(RouteTestCase):
    """The four routes on the live app: the computer's create and status, the phone's attach and its link."""

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp(prefix="order-pairing-routes-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        patcher = mock.patch.object(bkr, "REFERRALS_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        for hits in (op._CREATE_HITS, op._ATTACH_HITS, op._STATUS_HITS):
            hits.clear()
            self.addCleanup(hits.clear)

    def _raw_get(self, path):
        """GET without following a redirect: (status, Location, body)."""
        import http.client
        import urllib.parse
        parts = urllib.parse.urlsplit(self._base_url)
        conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            return resp.status, resp.getheader("Location"), resp.read()
        finally:
            conn.close()

    def test_the_whole_handoff(self):
        status, pair = self._post_json("/api/order-pairing", {"servicio_id": "ecografia"})
        self.assertEqual(status, 200, pair)
        code = pair["code"]
        self.assertTrue(pair["link"].endswith("/photo/" + code))
        self.assertNotIn("://", pair["link_text"])
        self.assertLess(pair["expires_in"], 3600)

        status, location, _body = self._raw_get("/photo/" + code.lower())
        self.assertEqual(status, 302)
        self.assertEqual(location, "/service/ecografia/book?pair=" + code)

        self.assertEqual(self._post_json(f"/api/order-pairing/{code}/status", {"desk": pair["desk"]}),
                         (200, {"state": "waiting"}))
        token = _Dirs._pending(self, "tok-route-1")
        self.assertEqual(self._post_json(f"/api/order-pairing/{code}/order", {"token": token}),
                         (200, {"ok": True}))
        status, again = self._post_json(f"/api/order-pairing/{code}/order", {"token": token})
        self.assertEqual((status, again["error"]), (409, "pair_used"))
        # The code alone reads nothing.
        self.assertEqual(self._post_json(f"/api/order-pairing/{code}/status", {"desk": "x" * 43}),
                         (200, {"state": "expired"}))
        status, ready = self._post_json(f"/api/order-pairing/{code}/status", {"desk": pair["desk"]})
        self.assertEqual((status, ready["state"], ready["token"]), (200, "ready", token))
        # Asked again (the first answer never arrived): the same order.
        self.assertEqual(self._post_json(f"/api/order-pairing/{code}/status", {"desk": pair["desk"]}),
                         (200, ready))

    def test_each_browser_behind_one_address_has_its_own_limit(self):
        # salud: every anonymous patient arrives from the gateway's one address.
        first, second = {"X-Turnos-Client": "a" * 24}, {"X-Turnos-Client": "b" * 24}
        with mock.patch.object(op, "CREATE_PER_HOUR", 2), mock.patch.object(op, "STATUS_PER_HOUR", 2):
            for _ in range(2):
                status, pair = self._post_json("/api/order-pairing", {"servicio_id": "x"}, headers=first)
                self.assertEqual(status, 200)
            self.assertEqual(self._post_json("/api/order-pairing", {"servicio_id": "x"}, headers=first)[0], 429)
            self.assertEqual(self._post_json("/api/order-pairing", {"servicio_id": "x"}, headers=second)[0], 200)
            path, body = f"/api/order-pairing/{pair['code']}/status", {"desk": pair["desk"]}
            for _ in range(2):
                self.assertEqual(self._post_json(path, body, headers=first), (200, {"state": "waiting"}))
            self.assertEqual(self._post_json(path, body, headers=first)[0], 429)
            self.assertEqual(self._post_json(path, body, headers=second), (200, {"state": "waiting"}))

    def test_a_wrong_code_gets_the_remedy(self):
        status, _location, body = self._raw_get("/photo/ZZZZ2222")
        self.assertEqual(status, 404)
        self.assertIn("Volvé a la computadora y escaneá el nuevo.", body.decode("utf-8"))
        status, payload = self._post_json("/api/order-pairing/ZZZZ2222/order", {"token": "tok"})
        self.assertEqual((status, payload["error"]), (404, "pair_expired"))

    def test_create_is_rate_limited(self):
        for _ in range(op.CREATE_PER_HOUR):
            self.assertEqual(self._post_json("/api/order-pairing", {"servicio_id": "x"})[0], 200)
        self.assertEqual(self._post_json("/api/order-pairing", {"servicio_id": "x"})[0], 429)


if __name__ == "__main__":
    unittest.main()
