"""db_slots.day_counts(): what the «Turnos por día» cap counts, read from the real table.

Pending and approved appointments count, per service, doctor (assigned, else the agenda's)
and local day; rejected, cancelled and long-past ones do not.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db_booking, db_slots  # noqa: E402
import _dbtest  # noqa: E402

_ART = timezone(timedelta(hours=-3))
_db = _dbtest.PerModuleDb("sana_turnos_test_daycap", seed=lambda: db_booking.get_booking_request(-1))


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON, _TEST_URL
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason
    _TEST_URL = _db.test_url


def tearDownModule():
    _db.tear_down()


class TestDayCounts(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON)
        import psycopg
        with psycopg.connect(_TEST_URL, autocommit=True, connect_timeout=5) as c:
            c.cursor().execute("TRUNCATE booking_requests RESTART IDENTITY CASCADE")
        self._n = 0

    def _request(self, service, when, status="pendiente", slot_doctor=None, assigned=None):
        self._n += 1
        sid = db_booking.create_booking_request(f"3000{self._n:04d}", "Ana", "Gómez", "1990-01-01", "wa:1",
                                                service, "centro-a", slot_medico_id=slot_doctor)
        import psycopg
        with psycopg.connect(_TEST_URL, autocommit=True, connect_timeout=5) as c:
            c.cursor().execute(
                "UPDATE booking_requests SET appointment_at=%s, status=%s, assigned_doctor_id=%s WHERE id=%s",
                (when, status, assigned, sid))
        return sid

    def test_counts_pending_and_approved_by_service_doctor_and_day(self):
        day = (datetime.now(_ART) + timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)
        key = day.strftime("%Y-%m-%d")
        self._request("mamografia", day, "pendiente", slot_doctor="dra-ana")
        self._request("mamografia", day + timedelta(minutes=15), "aprobada", assigned="dra-ana")
        self._request("mamografia", day + timedelta(minutes=30), "aprobada", slot_doctor="dra-ana", assigned="dr-luis")
        self._request("mamografia", day + timedelta(minutes=45), "aprobada")
        self._request("eco", day, "aprobada", assigned="dra-ana")
        counts = db_slots.day_counts()
        self.assertEqual(counts[("mamografia", "dra-ana", key)], 2)
        self.assertEqual(counts[("mamografia", "dr-luis", key)], 1)
        self.assertEqual(counts[("mamografia", None, key)], 1)
        self.assertEqual(counts[("eco", "dra-ana", key)], 1)

    def test_rejected_cancelled_and_old_do_not_count(self):
        day = (datetime.now(_ART) + timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)
        self._request("mamografia", day, "rechazada")
        self._request("mamografia", day, "cancelada")
        self._request("mamografia", datetime.now(_ART) - timedelta(days=5), "aprobada")
        self.assertEqual(db_slots.day_counts(), {})

    def test_the_day_is_the_local_one(self):
        # 23:30 ART is already the next day in UTC: it must still count on its own local day
        late = (datetime.now(_ART) + timedelta(days=4)).replace(hour=23, minute=30, second=0, microsecond=0)
        self._request("mamografia", late, "aprobada")
        self.assertEqual(list(db_slots.day_counts()), [("mamografia", None, late.strftime("%Y-%m-%d"))])


if __name__ == "__main__":
    unittest.main()
