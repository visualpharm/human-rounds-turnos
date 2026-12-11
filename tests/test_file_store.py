"""core/file_store.py: the one place patient files are kept (owner, 2026-11-30: files never in Postgres, one
store the web and a separate worker service both reach). Both backends answer the same contract; the S3 one is
checked on a loopback fixture only, never a provider account."""
import hashlib
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import _env  # noqa: E402
from app.core import backup_s3
from app.core import file_store


class _Store(BaseHTTPRequestHandler):
    """A minimal path-style S3: PUT/GET/HEAD/DELETE and ListObjectsV2 over `objects`; records the headers."""
    objects = {}
    seen = []

    def log_message(self, *_):
        pass

    def _key(self):
        return self.path.split("?", 1)[0]

    def _reply(self, code=200, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_PUT(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.seen.append(("PUT", self._key(), dict(self.headers)))
        self.objects[self._key()] = body
        self._reply(headers={"ETag": '"' + hashlib.md5(body).hexdigest() + '"'})

    def do_GET(self):
        self.seen.append(("GET", self.path, dict(self.headers)))
        if "list-type=2" in self.path:
            from urllib.parse import parse_qs, urlsplit
            prefix = parse_qs(urlsplit(self.path).query).get("prefix", [""])[0]
            bucket = "/" + self._key().strip("/") + "/"
            rows = "".join(f"<Contents><Key>{k[len(bucket):]}</Key><Size>{len(v)}</Size>"
                           f"<LastModified>2026-11-30T21:00:00.000Z</LastModified></Contents>"
                           for k, v in sorted(self.objects.items()) if k[len(bucket):].startswith(prefix))
            return self._reply(body=f"<ListBucketResult><IsTruncated>false</IsTruncated>{rows}</ListBucketResult>".encode())
        if self._key() not in self.objects:
            return self._reply(404)
        self._reply(body=self.objects[self._key()])

    def do_HEAD(self):
        if self._key() not in self.objects:
            return self._reply(404)
        body = self.objects[self._key()]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

    def do_DELETE(self):
        self.seen.append(("DELETE", self._key(), dict(self.headers)))
        self.objects.pop(self._key(), None)
        self._reply(204)


class Contract:
    """The same behaviour from every backend (`self.store` is set by the subclass)."""

    def test_put_get_exists_delete(self):
        self.store.put("ordenes/12.jpg", b"synthetic order", "image/jpeg")
        self.assertTrue(self.store.exists("ordenes/12.jpg"))
        self.assertEqual(self.store.get("ordenes/12.jpg"), b"synthetic order")
        self.store.delete("ordenes/12.jpg")
        self.assertFalse(self.store.exists("ordenes/12.jpg"))
        with self.assertRaises(file_store.Missing):
            self.store.get("ordenes/12.jpg")

    def test_delete_of_a_missing_key_is_quiet(self):
        self.store.delete("ordenes/never.jpg")

    def test_put_replaces(self):
        self.store.put("lab/3.pdf", b"one")
        self.store.put("lab/3.pdf", b"two")
        self.assertEqual(self.store.get("lab/3.pdf"), b"two")

    def test_local_copy_is_a_real_file_and_goes_away(self):
        self.store.put("ordenes/7.pdf", b"%PDF-1.4 synthetic", "application/pdf")
        with self.store.local_copy("ordenes/7.pdf") as path:
            self.assertEqual(Path(path).read_bytes(), b"%PDF-1.4 synthetic")
            self.assertTrue(str(path).endswith(".pdf"))
        self.assertFalse(Path(path).exists())

    def test_keys_lists_under_a_prefix(self):
        for key in ("ordenes/1.jpg", "ordenes/2.jpg", "lab/1.pdf"):
            self.store.put(key, b"x")
        self.assertEqual(sorted(self.store.keys("ordenes/")), ["ordenes/1.jpg", "ordenes/2.jpg"])

    def test_entries_say_when_each_file_was_last_written(self):
        self.store.put("avatar-sprite/a.webp", b"x")
        [(key, when)] = list(self.store.entries("avatar-sprite/"))
        self.assertEqual(key, "avatar-sprite/a.webp")
        self.assertGreater(when, 1_700_000_000)

    def test_a_url_safe_token_may_start_with_a_dash_or_an_underscore(self):
        for key in ("ordenes/pending/-Ab3.jpg", "ordenes/pending/_x9.json"):
            self.store.put(key, b"t")
            self.assertEqual(self.store.get(key), b"t")

    def test_unsafe_keys_are_refused_before_any_io(self):
        for key in ("/etc/passwd", "../x", "ordenes/../../x", "a\\b", "a\x00b", "", "ordenes/", "a//b", ".hidden", "ordenes/.x"):
            with self.assertRaises(ValueError, msg=repr(key)):
                self.store.put(key, b"x")


    def test_an_area_names_files_relative_to_its_kind(self):
        # file_store.Area: with this store (patched in as the configured one), the names under a prefix.
        local = tempfile.mkdtemp(prefix="hr-area-")
        self.addCleanup(lambda: __import__("shutil").rmtree(local, ignore_errors=True))
        area = file_store.Area("marca/", lambda: local)
        with mock.patch.object(file_store, "store", lambda: self.store):
            area.put("logo.png", b"png", "image/png")
            area.put("sub/a.jpg", b"a")
            self.assertEqual(area.get("logo.png"), b"png")
            self.assertTrue(area.exists("sub/a.jpg"))
            self.assertEqual(area.names(), ["logo.png", "sub/a.jpg"])
            self.assertEqual(area.names("sub/"), ["sub/a.jpg"])
            area.delete("logo.png")
            self.assertEqual(area.names(), ["sub/a.jpg"])
        self.assertEqual(area.key("logo.png"), "marca/logo.png")
        with self.assertRaises(ValueError):
            area.key("../x")


class LocalStoreTest(Contract, unittest.TestCase):
    def setUp(self):
        root = tempfile.mkdtemp(prefix="hr-files-")
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.root = Path(root)
        self.store = file_store.LocalStore(self.root)

    def test_files_land_under_the_root_by_key(self):
        self.store.put("ordenes/pending/tok.jpg", b"pending")
        self.assertEqual((self.root / "ordenes" / "pending" / "tok.jpg").read_bytes(), b"pending")


class S3StoreTest(Contract, unittest.TestCase):
    def setUp(self):
        _Store.objects, _Store.seen = {}, []
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Store)
        except PermissionError:
            self.skipTest("Sandbox forbids loopback bind")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.store = file_store.S3Store(f"http://127.0.0.1:{self.server.server_port}", "files",
                                        "fixture-id", "fixture-secret", sse=True)

    def test_every_put_asks_for_server_side_encryption(self):
        self.store.put("ordenes/5.jpg", b"x", "image/jpeg")
        puts = [{k.lower(): v for k, v in h.items()} for m, _, h in _Store.seen if m == "PUT"]
        self.assertEqual(puts[0].get("x-amz-server-side-encryption"), "AES256")
        self.assertEqual(puts[0].get("content-type"), "image/jpeg")

    def test_the_outbound_kill_switch_does_not_cut_the_store(self):
        # The worker arms TURNOS_OUTBOUND_KILL itself; the store is inside the installation, not outbound.
        with _env.patched_env(TURNOS_OUTBOUND_KILL="1"):
            self.store.put("ordenes/6.jpg", b"y")
            self.assertEqual(self.store.get("ordenes/6.jpg"), b"y")

    def test_the_municipal_backup_lock_does_not_apply_to_patient_files(self):
        # Retention and erasure must delete; the lock is about backups (core/backup_lock.py).
        with _env.patched_env(TURNOS_PUBLIC_ORIGIN="https://salud.example.gob.ar"):
            self.store.put("ordenes/8.jpg", b"z")
            self.store.delete("ordenes/8.jpg")
        self.assertFalse(self.store.exists("ordenes/8.jpg"))


class UnavailableTest(unittest.TestCase):
    def test_a_store_that_does_not_answer_is_an_os_error(self):
        # A closed port: the callers that survive a disk error survive this the same way.
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        st = file_store.S3Store(f"http://127.0.0.1:{port}", "files", "k", "s")
        st.client.sleep = lambda _: None
        for call in (lambda: st.put("ordenes/1.jpg", b"x"), lambda: st.get("ordenes/1.jpg"),
                     lambda: st.exists("ordenes/1.jpg"), lambda: st.delete("ordenes/1.jpg"),
                     lambda: list(st.keys("ordenes/"))):
            with self.assertRaises(OSError):
                call()


class EndpointPolicyTest(unittest.TestCase):
    def test_plain_http_only_on_internal_names(self):
        for ok in ("http://seaweedfs:8333", "http://files.railway.internal:8333", "http://127.0.0.1:8333",
                   "https://files.example.org"):
            self.assertEqual(file_store.validate_endpoint(ok), ok)
        for bad in ("http://files.example.org", "http://203.0.113.7:8333", "https://u:p@x.example",
                    "http://seaweedfs:8333/base", "ftp://seaweedfs"):
            with self.assertRaises(ValueError, msg=bad):
                file_store.validate_endpoint(bad)

    def test_the_backup_client_keeps_its_strict_policy(self):
        with self.assertRaises(ValueError):
            backup_s3.validate_endpoint("http://seaweedfs:8333")


class SelectionTest(unittest.TestCase):
    def test_local_is_the_default(self):
        with _env.patched_env(TURNOS_FILES_BACKEND=None):
            self.assertIsInstance(file_store.store(), file_store.LocalStore)

    def test_s3_needs_its_whole_configuration(self):
        with _env.patched_env(TURNOS_FILES_BACKEND="s3", TURNOS_FILES_S3_ENDPOINT="http://seaweedfs:8333",
                              TURNOS_FILES_S3_BUCKET="files", TURNOS_FILES_S3_KEY_ID=None,
                              TURNOS_FILES_S3_SECRET=None):
            with self.assertRaises(file_store.Misconfigured):
                file_store.store()

    def test_an_unknown_backend_is_refused(self):
        with _env.patched_env(TURNOS_FILES_BACKEND="nfs"):
            with self.assertRaises(file_store.Misconfigured):
                file_store.store()


if __name__ == "__main__":
    unittest.main()
