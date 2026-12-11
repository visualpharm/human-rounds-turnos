"""The queue worker as its own service (TURNOS_QUEUE_WORKER=service; owner, 2026-11-30: «all separate»).

What must hold:
- with `service` the web spawns no worker but queues as with `1`, and publishes its own packs to the store;
- `python3 -m app.worker_service` refuses a wrong mode or a local file store (exit 2), waits for the packs
  (exit 1, the platform restarts it), and checks the pulled packs as the web checks its own;
- the packs travel whole: one tar per pack, written again only when its inventory changed, no links;
- the worker service's `/health` is 200 only while every group's process runs;
- the backup keys of the web's env file are never saved from the panel in this mode;
- the full backup carries the published packs.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_worker_service.py
"""
import contextlib
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app import worker_service  # noqa: E402
from app.core import data_packs, jobs, managed_secrets, pack_mirror, queue_infra  # noqa: E402
from app.ops import files_backup  # noqa: E402

from test_file_store import _Store  # noqa: E402  the loopback S3 of the store's own tests


class _Env(unittest.TestCase):
    def setUp(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER=None, TURNOS_WORKER_GROUPS=None, TURNOS_FILES_BACKEND=None,
                     TURNOS_PRIVATE_PACKS_DIR=None, TURNOS_REQUIRED_PACKS=None, PACK_CHAIN=None,
                     TURNOS_ENV_FILE=os.devnull)


class ModeTest(_Env):
    def test_service_is_a_worker_mode_that_queues(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER=" service ")
        self.assertEqual(queue_infra.worker_mode(), "service")
        self.assertTrue(jobs.queued_mode())
        _env.set_env(self, TURNOS_QUEUE_WORKER="external")
        self.assertEqual(queue_infra.worker_mode(), "")

    def test_the_web_spawns_nothing_and_publishes_the_packs(self):
        from app import asgi_main
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        published = threading.Event()
        with patch("subprocess.Popen") as popen, \
                patch.object(pack_mirror, "publish_install_packs", side_effect=lambda: published.set() or 0), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(asgi_main._start_queue_worker_supervisor())
            self.assertTrue(published.wait(5))
        popen.assert_not_called()
        self.assertIn("propio servicio", err.getvalue())

    def test_the_worker_process_runs_under_service(self):
        from app import worker
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        with patch.object(worker, "_log"):
            self.assertIsNone(worker._step_validate_config(queue_infra, worker._SignalState()))

    def test_the_panel_never_saves_the_backup_keys_in_this_mode(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        with self.assertRaises(managed_secrets.SecretSourceError):
            managed_secrets.save_installation_backup_values({"TURNOS_BACKUP_RECOVERY_KEY": "x"})

    def test_the_full_backup_carries_the_published_packs(self):
        self.assertIn("packs/", files_backup.PREFIXES)


class _S3(_Env):
    def setUp(self):
        super().setUp()
        _Store.objects, _Store.seen = {}, []
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), _Store)
        except PermissionError:
            self.skipTest("Sandbox forbids loopback bind")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        _env.set_env(self, TURNOS_FILES_BACKEND="s3", TURNOS_FILES_S3_ENDPOINT=f"http://127.0.0.1:{server.server_port}",
                     TURNOS_FILES_S3_BUCKET="files", TURNOS_FILES_S3_KEY_ID="fixture-id",
                     TURNOS_FILES_S3_SECRET="fixture-secret")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "volume-packs"
        self._pack("town-x", {"doctors.json": b'{"doctors": []}', "centers/c1/pack.json": b'{"id": "town-x/centers/c1"}'})
        _env.set_env(self, TURNOS_PRIVATE_PACKS_DIR=str(self.root), TURNOS_REQUIRED_PACKS="town-x",
                     PACK_CHAIN="global,town-x")

    def _pack(self, pack_id, files):
        d = self.root / pack_id
        (d / "pack.json").parent.mkdir(parents=True, exist_ok=True)
        (d / "pack.json").write_bytes(json.dumps({"id": pack_id}).encode())
        for rel, data in files.items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_bytes(data)
        data_packs.write_inventory(str(d))

    def _keys(self):
        return sorted(k.split("/files/", 1)[1] for k in _Store.objects)


class MirrorTest(_S3):
    def test_publish_then_pull_gives_the_same_pack_and_its_boot_keys(self):
        self.assertEqual(pack_mirror.publish_install_packs(), 2)
        [boot, tar] = self._keys()
        self.assertEqual(boot, "packs/boot.json")
        self.assertRegex(tar, r"^packs/town-x-[0-9a-f]{16}\.tar$", "one tar per pack and generation")
        self.assertEqual(pack_mirror.publish_install_packs(), 0, "nothing changed, nothing written")
        # the worker service: no volume, no env file — only the store
        _env.set_env(self, TURNOS_PRIVATE_PACKS_DIR=None, TURNOS_REQUIRED_PACKS=None, PACK_CHAIN=None)
        dest = self.tmp / "worker-packs"
        self.assertEqual(sorted(pack_mirror.pull_install_packs(str(dest))["packs"]), ["town-x"])
        self.assertEqual((dest / "town-x" / "doctors.json").read_bytes(), b'{"doctors": []}')
        self.assertEqual((os.environ["TURNOS_PRIVATE_PACKS_DIR"], os.environ["TURNOS_REQUIRED_PACKS"],
                          os.environ["PACK_CHAIN"]), (str(dest), "town-x", "global,town-x"))
        data_packs.verify_required_packs()

    def test_a_changed_pack_is_written_again_and_its_own_env_wins_on_the_worker(self):
        pack_mirror.publish_install_packs()
        self._pack("town-x", {"doctors.json": b'{"doctors": [1]}'})
        self.assertEqual(pack_mirror.publish_install_packs(), 2, "the pack's tar and boot.json")
        _env.set_env(self, PACK_CHAIN="global,other")
        pack_mirror.pull_install_packs(str(self.tmp / "w"))
        self.assertEqual(os.environ["PACK_CHAIN"], "global,other")
        self.assertEqual((self.tmp / "w" / "town-x" / "doctors.json").read_bytes(), b'{"doctors": [1]}')

    def test_nothing_published_yet_and_a_local_store_are_not_published(self):
        with self.assertRaises(pack_mirror.NotPublished):
            pack_mirror.pull_install_packs(str(self.tmp / "w"))
        _env.set_env(self, TURNOS_FILES_BACKEND="local")
        self.assertEqual(pack_mirror.publish_install_packs(), 0)
        with self.assertRaises(pack_mirror.NotPublished):
            pack_mirror.pull_install_packs(str(self.tmp / "w"))

    def test_an_archive_with_a_link_is_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            link = tarfile.TarInfo("pack.json")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(link)
        pack_mirror._AREA.put(pack_mirror._tar_name("evil", "0" * 64), buf.getvalue())
        pack_mirror._AREA.put("boot.json", json.dumps({"packs": {"evil": "0" * 64}}).encode())
        with self.assertRaises(ValueError):
            pack_mirror.pull_install_packs(str(self.tmp / "w"))
        self.assertFalse((self.tmp / "w").exists())


    def test_a_pack_of_another_generation_is_not_published_yet(self):
        pack_mirror.publish_install_packs()
        boot = json.loads(pack_mirror._AREA.get("boot.json"))
        old = boot["packs"]["town-x"]
        self._pack("town-x", {"doctors.json": b'{"doctors": [2]}'})
        pack_mirror.publish_install_packs()
        # boot.json still naming the old digest, its tar replaced by the new bytes: a torn publication
        newest = json.loads(pack_mirror._AREA.get("boot.json"))["packs"]["town-x"]
        pack_mirror._AREA.put(pack_mirror._tar_name("town-x", old),
                              pack_mirror._AREA.get(pack_mirror._tar_name("town-x", newest)))
        pack_mirror._AREA.put("boot.json", json.dumps(boot).encode())
        with self.assertRaises(pack_mirror.NotPublished):
            pack_mirror.pull_install_packs(str(self.tmp / "w"))


class PreflightTest(_S3):
    def _run(self):
        with patch.object(worker_service, "_log") as log:
            code = worker_service._preflight()
        return code, " ".join(c.args[0] for c in log.call_args_list)

    def test_a_wrong_mode_or_a_local_store_is_exit_2(self):
        self.assertEqual(self._run()[0], worker_service.EXIT_CONFIG)
        _env.set_env(self, TURNOS_QUEUE_WORKER="1")
        self.assertEqual(self._run()[0], worker_service.EXIT_CONFIG)
        _env.set_env(self, TURNOS_QUEUE_WORKER="service", TURNOS_FILES_BACKEND="local")
        code, said = self._run()
        self.assertEqual(code, worker_service.EXIT_CONFIG)
        self.assertIn("TURNOS_FILES_BACKEND", said)

    def test_packs_not_there_yet_is_exit_1_then_it_starts(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        self.assertEqual(self._run()[0], worker_service.EXIT_TRANSIENT)
        pack_mirror.publish_install_packs()
        _env.set_env(self, TURNOS_PRIVATE_PACKS_DIR=None, TURNOS_REQUIRED_PACKS=None, PACK_CHAIN=None)
        with patch.object(tempfile, "gettempdir", return_value=str(self.tmp)):
            code, said = self._run()
        self.assertIsNone(code, said)
        self.assertIn("town-x", said)

    def test_a_backup_key_other_than_the_webs_is_exit_2(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        with patch.object(pack_mirror, "backup_key_id", return_value="web-key-id"):
            pack_mirror.publish_install_packs()
        _env.set_env(self, TURNOS_PRIVATE_PACKS_DIR=None)
        with patch.object(tempfile, "gettempdir", return_value=str(self.tmp)), \
                patch.object(pack_mirror, "backup_key_id", return_value="another-key-id"):
            code, said = self._run()
        self.assertEqual(code, worker_service.EXIT_CONFIG)
        self.assertIn("clave de recuperación", said)
        with patch.object(tempfile, "gettempdir", return_value=str(self.tmp)), \
                patch.object(pack_mirror, "backup_key_id", return_value="web-key-id"):
            self.assertIsNone(self._run()[0])

    def test_a_required_pack_the_store_does_not_hold_is_exit_1(self):
        _env.set_env(self, TURNOS_QUEUE_WORKER="service")
        pack_mirror.publish_install_packs()
        _env.set_env(self, TURNOS_REQUIRED_PACKS="another-town")
        with patch.object(tempfile, "gettempdir", return_value=str(self.tmp)):
            self.assertEqual(self._run()[0], worker_service.EXIT_TRANSIENT)


class HealthTest(_Env):
    def test_200_only_while_every_group_runs(self):
        state = {"periodic": True, "heavy": True}

        class Supervision:
            def alive(self):
                return dict(state)

        _env.set_env(self, HOST="127.0.0.1", PORT="0")
        with patch.object(worker_service, "_log"):
            httpd = worker_service._health_server(Supervision())
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        url = f"http://127.0.0.1:{httpd.server_address[1]}/health"
        with urllib.request.urlopen(url, timeout=5) as r:
            self.assertEqual((r.status, json.loads(r.read())["groups"]), (200, state))
        state["heavy"] = False
        with self.assertRaises(urllib.error.HTTPError) as down:
            urllib.request.urlopen(url, timeout=5)
        self.assertEqual(down.exception.code, 503)
        down.exception.close()


class SupervisionTest(_Env):
    def test_alive_follows_each_groups_process(self):
        from app import worker_supervisor
        gate = threading.Event()

        class _P:
            pid = 7

            def wait(self, timeout=None):
                gate.wait(timeout if timeout is not None else 30)
                return 0

            def poll(self):
                return 0 if gate.is_set() else None

            def terminate(self):
                gate.set()

            def kill(self):
                gate.set()

        import _wait
        with patch("subprocess.Popen", return_value=_P()):
            sup = worker_supervisor.start((("periodic", 1), ("heavy", 2)), lambda msg: None)
            _wait.until(lambda: all(sup.alive().values()), "both groups running", timeout=5)
            sup()
        self.assertEqual(sup.alive(), {"periodic": False, "heavy": False})


if __name__ == "__main__":
    unittest.main()
