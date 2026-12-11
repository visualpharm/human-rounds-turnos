"""core/shared_state.py: state the web and the queue worker share lives in Postgres (revision 0069).

The owner, 2026-11-30: the worker becomes a service of its own with no disk shared with the web, so the
`flock` beside a file on the data volume no longer serializes anything. The row lock must: two writers
at once never lose each other's change.

Run:  TURNOS_FAKE_AI=1 python3 -W error::ResourceWarning -m unittest discover -s tests -p test_shared_state.py
"""
import os
import sys
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db, shared_state  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_shared_state")


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


class SharedStateTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM shared_state")

    def test_nothing_written_is_an_empty_state(self):
        self.assertEqual(shared_state.read("meta_wa"), {})

    def test_an_update_keeps_what_it_did_not_change(self):
        shared_state.update("meta_wa", lambda s: {"a": 1})
        after = shared_state.update("meta_wa", lambda s: {"b": s["a"] + 1})
        self.assertEqual(after, {"a": 1, "b": 2})
        self.assertEqual(shared_state.read("meta_wa"), {"a": 1, "b": 2})

    def test_no_change_writes_nothing(self):
        shared_state.update("meta_wa", lambda s: {"a": 1})
        self.assertEqual(shared_state.update("meta_wa", lambda s: None), {"a": 1})

    def test_two_writers_at_once_lose_nothing(self):
        def bump(state):
            return {"n": state.get("n", 0) + 1}

        def writer():
            for _ in range(15):
                shared_state.update("meta_wa", bump)
        threads = [threading.Thread(target=writer) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(shared_state.read("meta_wa")["n"], 45)

    def test_an_unknown_key_is_refused(self):
        with self.assertRaises(ValueError):
            shared_state.read("anything")
        with self.assertRaises(ValueError):
            shared_state.update("anything", lambda s: {"a": 1})


if __name__ == "__main__":
    unittest.main()
