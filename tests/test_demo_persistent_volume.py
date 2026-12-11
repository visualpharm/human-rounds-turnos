"""The demo's /app/data is a persistent volume (2026-12-02): what survives there must never outrank the deploy.

The image points TURNOS_ENV_FILE at /app/data/turnos.env. With a volume that file now outlives a deploy, so
a value written into it once (an old origin, an integration switched on) must lose to the Coolify
environment of the new deploy and to the demo's own safety locks.
"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
from app.core import config  # noqa: E402
from app.core import settings  # noqa: E402


class TestStaleEnvFileOnTheVolume(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env_file = os.path.join(tmp.name, "turnos.env")
        with open(self.env_file, "w", encoding="utf-8") as fh:
            fh.write("TURNOS_PUBLIC_ORIGIN=https://old.example.org\n"
                     "TURNOS_HSI_SYNC_OFF=0\n"
                     "TURNOS_REMINDERS_OFF=0\n"
                     "ONLY_IN_THE_FILE=kept\n")
        self.enterContext(_env.patched_env({
            "TURNOS_ENV_FILE": self.env_file,
            "TURNOS_DEMO_MODE": "1",
            "TURNOS_DEMO_REFRESH_OFF": "1",
            "TURNOS_CONFIG_LOCK": "1",
            "TURNOS_PUBLIC_ORIGIN": "https://demo.example.org",
            "TURNOS_HSI_SYNC_OFF": None,
            "TURNOS_REMINDERS_OFF": None,
            "ONLY_IN_THE_FILE": None,
        }))
        config._dotenv_cache.update({"path": None, "vals": None, "mtime": None})
        self.addCleanup(config._dotenv_cache.update, {"path": None, "vals": None, "mtime": None})
        clear = getattr(settings.ProcessSettings, "cache_clear", None)
        if clear:
            clear()

    def test_the_file_is_read_but_the_deploy_environment_wins(self):
        self.assertEqual(config.get("ONLY_IN_THE_FILE"), "kept")
        self.assertEqual(config.get("TURNOS_PUBLIC_ORIGIN"), "https://demo.example.org")

    def test_the_demo_safety_locks_win_over_the_file(self):
        self.assertEqual(config.get("TURNOS_HSI_SYNC_OFF"), "1")
        self.assertEqual(config.get("TURNOS_REMINDERS_OFF"), "1")


if __name__ == "__main__":
    unittest.main()
