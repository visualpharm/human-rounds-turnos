"""A database whose upgrade to head fails is not migrated again on every connection.

The incident (2026-11-19): a local preview database stuck on 0020 held two accounts on one doctor,
so revision 0022's unique index failed. Every `db._connect()` left the URL un-ensured, took the
migrations lock and ran Alembic again: 9.45 million identical ERROR lines from Postgres, a 3 GB
container log, ~95 MB a day.

The contract pinned here: a failed upgrade is retried after a pause that doubles with every failure
up to a ceiling, never on the next connection; while it waits, every connection is refused at once
(no lock, no Alembic) with the cause and the time of the next attempt; each attempt is logged once;
and a database whose cause was fixed is served at the next attempt without a restart.
"""
import logging
import unittest
from unittest.mock import patch

import _dbtest
from app.core import db, db_locks, db_schema

_database = _dbtest.PerModuleDb("sana_turnos_test_schema_upgrade_backoff")

_CAUSE = ('could not create unique index "operators_doctor_id_uniq" '
          "DETAIL: Key (doctor_id)=(gonzalez-juan) is duplicated.")

# The failure's ERROR lines are asserted (assertLogs); elsewhere they would only print.
_quiet = logging.NullHandler()


def setUpModule():
    logging.getLogger("turnos.schema").addHandler(_quiet)
    _database.set_up()


def tearDownModule():
    _database.tear_down()
    logging.getLogger("turnos.schema").removeHandler(_quiet)


class _Monotonic:
    """Stands in for `db_schema._monotonic`: seconds that move only when the test says so."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def _forget_process_state():
    """A fresh process against the same database: nothing ensured, refused or failed."""
    db_schema._ensured.clear()
    db_schema._refused.clear()
    db_schema._failed.clear()
    db.close_pools()


class TestUpgradeBackoff(unittest.TestCase):
    def setUp(self):
        if not _database.have_db:
            self.skipTest(_database.skip_reason)
        _forget_process_state()
        self.addCleanup(_forget_process_state)
        self.clock = _Monotonic()
        clock_patch = patch.object(db_schema, "_monotonic", self.clock)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        patcher = patch.object(db_schema, "_run_alembic_upgrade", side_effect=RuntimeError(_CAUSE))
        self.upgrade = patcher.start()
        self.addCleanup(patcher.stop)

    def _connect_fails(self):
        with self.assertRaises(db.DbUnavailable) as caught:
            with db._connect():
                pass
        return caught.exception

    def test_a_failed_upgrade_is_not_run_again_on_the_next_connections(self):
        lock_keys = []
        real_key = db_locks._lock_key

        def counting_key(name):
            lock_keys.append(name)
            return real_key(name)

        with patch.object(db_locks, "_lock_key", side_effect=counting_key):
            for _ in range(5):
                failed = self._connect_fails()
        self.assertEqual(self.upgrade.call_count, 1)
        # The one attempt takes the lock and releases it; the four refusals after it touch nothing.
        self.assertEqual(lock_keys.count("turnos:migrations"), 2)
        self.assertIn("operators_doctor_id_uniq", str(failed))
        self.assertIn("30 s", str(failed))

    def test_the_pause_doubles_with_every_failure(self):
        self._connect_fails()
        self.clock.advance(seconds=29)
        self._connect_fails()
        self.assertEqual(self.upgrade.call_count, 1)
        self.clock.advance(seconds=1)
        self._connect_fails()
        self.assertEqual(self.upgrade.call_count, 2)
        # The second failure waits 60 s, not 30 again.
        self.clock.advance(seconds=30)
        self._connect_fails()
        self.assertEqual(self.upgrade.call_count, 2)
        self.clock.advance(seconds=30)
        self._connect_fails()
        self.assertEqual(self.upgrade.call_count, 3)

    def test_the_pause_has_a_ceiling(self):
        for _ in range(20):
            self._connect_fails()
            self.clock.advance(seconds=db_schema._RETRY_MAX_S)
        self.assertEqual(self.upgrade.call_count, 20)
        failure = db_schema._failed[db._db_url()]
        self.assertEqual(failure.delay_s, db_schema._RETRY_MAX_S)

    def test_every_attempt_is_logged_once(self):
        with self.assertLogs("turnos.schema", level="ERROR") as logs:
            for _ in range(4):
                self._connect_fails()
            self.clock.advance(seconds=30)
            for _ in range(4):
                self._connect_fails()
        self.assertEqual(len(logs.records), 2)
        self.assertIn("RuntimeError", logs.output[0])
        self.assertIn("30 s", logs.output[0])
        self.assertIn("60 s", logs.output[1])
        # The log line names the type only: a database error can echo a row's value.
        self.assertNotIn("gonzalez-juan", "\n".join(logs.output))

    def test_a_failure_after_the_upgrade_waits_the_same_pause(self):
        # The trigram indexes and the built-in roles run after the lock is released; a failure
        # there (the owner login unreachable, say) must not loop on every connection either.
        self.upgrade.side_effect = None
        with patch.object(db_schema, "_seed_builtin_roles", side_effect=RuntimeError("roles")) as seed:
            for _ in range(3):
                failed = self._connect_fails()
        self.assertEqual(seed.call_count, 1)
        self.assertEqual(self.upgrade.call_count, 1)
        self.assertIn("30 s", str(failed))

    def test_a_fixed_database_is_served_at_the_next_attempt_without_a_restart(self):
        self._connect_fails()
        self.upgrade.side_effect = None  # the cause is fixed: the upgrade now succeeds
        self._connect_fails()  # still inside the pause
        self.assertEqual(self.upgrade.call_count, 1)
        self.clock.advance(seconds=30)
        with db._connect():
            pass
        self.assertEqual(self.upgrade.call_count, 2)
        self.assertNotIn(db._db_url(), db_schema._failed)


if __name__ == "__main__":
    unittest.main()
