"""The demo's `/app/data` is a persistent volume on a shared host disk: the daily refresh removes what
visitors uploaded (orders with their request, lab results) after a few days, children first, and
leaves the seed's own people, recent uploads and the packs' sample orders alone."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _dbtest
from app.core import db, lab_storage
from app.ops import demo_refresh_store

_database = _dbtest.PerModuleDb("sana_turnos_test_demo_upload_purge")


def setUpModule():
    _database.set_up()


def tearDownModule():
    _database.tear_down()


MARCA = "@demo.humanrounds.org"


def _q(sql, params=()):
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        cur.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        conn.commit()
    return rows


def _n(table, where="true", params=()):
    return _q("SELECT count(*) AS n FROM " + table + " WHERE " + where, params)[0]["n"]


class TestPurgeVisitorUploads(unittest.TestCase):
    def setUp(self):
        if not _database.have_db:
            self.skipTest(_database.skip_reason)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "lab").mkdir()
        self.enterContext(mock.patch.object(lab_storage, "local_dir", lambda: str(self.root / "lab")))
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            _dbtest.delete_booking_requests(cur)
            cur.execute("DELETE FROM patient_lab_uploads")
            cur.execute("DELETE FROM users WHERE dni IN ('70020001', '70020002')")
        for dni in ("70020001", "70020002"):
            _q("INSERT INTO users (dni, first_name, last_name, contact) VALUES (%s,'N','A','x')", (dni,))

    def order(self, contact, age_days, dni="70020001"):
        path = self.root / f"{contact[:3]}-{age_days}.jpg"
        path.write_bytes(b"jpg")
        sid = _q("INSERT INTO booking_requests (dni, contact, status, referral_path, created) "
                 "VALUES (%s,%s,'pendiente',%s, now() - make_interval(days => %s)) RETURNING id",
                 (dni, contact, str(path), age_days))[0]["id"]
        return sid, path

    def lab(self, age_days):
        upload_id = _q("INSERT INTO patient_lab_uploads (dni, uploaded_by_dni, filename, created) "
                       "VALUES ('70020002','70020002','x.pdf', now() - make_interval(days => %s)) RETURNING id",
                       (age_days,))[0]["id"]
        key = f"lab/{upload_id}.pdf"
        (self.root / "lab" / f"{upload_id}.pdf").write_bytes(b"pdf")
        _q("UPDATE patient_lab_uploads SET archivo_key = %s WHERE id = %s", (key, upload_id))
        return upload_id, self.root / "lab" / f"{upload_id}.pdf"

    def test_an_old_visitor_order_goes_with_its_request_and_what_hangs_from_it(self):
        sid, path = self.order("someone@example.org", 5)
        _q("INSERT INTO attendance_events (request_id, dni, attendance_to, operator) VALUES (%s,'70020001','presente','x')",
           (sid,))
        orders, _ = demo_refresh_store.purge_visitor_uploads(3)
        self.assertEqual(orders, 1)
        self.assertFalse(path.exists())
        self.assertEqual(_n("booking_requests", "id = %s", (sid,)), 0)
        self.assertEqual(_n("attendance_events", "request_id = %s", (sid,)), 0)

    def test_a_recent_order_stays(self):
        sid, path = self.order("someone@example.org", 1)
        self.assertEqual(demo_refresh_store.purge_visitor_uploads(3)[0], 0)
        self.assertTrue(path.exists())
        self.assertEqual(_n("booking_requests", "id = %s", (sid,)), 1)

    def test_the_seeds_own_order_stays(self):
        sid, path = self.order("ana" + MARCA, 30)
        self.assertEqual(demo_refresh_store.purge_visitor_uploads(3)[0], 0)
        self.assertTrue(path.exists())
        self.assertEqual(_n("booking_requests", "id = %s", (sid,)), 1)

    def test_a_pack_sample_order_stays_with_its_file(self):
        from app.core import paths
        sample = Path(paths.project_path("packs")) / "demo-sample-probe.jpg"
        sid = _q("INSERT INTO booking_requests (dni, contact, status, referral_path, created) "
                 "VALUES ('70020001','someone@example.org','pendiente',%s, now() - interval '30 days') RETURNING id",
                 (str(sample),))[0]["id"]
        with mock.patch("app.core.referral_storage.delete") as deleted:
            self.assertEqual(demo_refresh_store.purge_visitor_uploads(3)[0], 0)
        deleted.assert_not_called()
        self.assertEqual(_n("booking_requests", "id = %s", (sid,)), 1)

    def test_an_order_with_no_contact_and_no_dni_goes_too(self):
        path = self.root / "nobody.jpg"
        path.write_bytes(b"jpg")
        sid = _q("INSERT INTO booking_requests (status, referral_path, created) "
                 "VALUES ('pendiente', %s, now() - interval '9 days') RETURNING id", (str(path),))[0]["id"]
        self.assertEqual(demo_refresh_store.purge_visitor_uploads(3)[0], 1)
        self.assertEqual(_n("booking_requests", "id = %s", (sid,)), 0)
        self.assertFalse(path.exists())

    def test_an_old_request_with_a_future_appointment_stays(self):
        sid, path = self.order("someone@example.org", 9)
        _q("UPDATE booking_requests SET status = 'aprobada', appointment_at = now() + interval '2 days' "
           "WHERE id = %s", (sid,))
        self.assertEqual(demo_refresh_store.purge_visitor_uploads(3)[0], 0)
        self.assertTrue(path.exists())

    def test_the_daily_refresh_runs_the_purge_and_reads_the_days_setting(self):
        from app.ops import demo_refresh
        from tests import _env
        with _env.patched_env(TURNOS_DEMO_UPLOAD_DAYS="7"):
            self.assertEqual(demo_refresh._upload_days(), 7)
        with _env.patched_env(TURNOS_DEMO_UPLOAD_DAYS="0"):
            self.assertEqual(demo_refresh._upload_days(), 1)
        with _env.patched_env(TURNOS_DEMO_UPLOAD_DAYS="junk"):
            self.assertEqual(demo_refresh._upload_days(), demo_refresh_store.UPLOAD_DAYS)
        calls = []
        with mock.patch.object(demo_refresh, "_demo_enabled", lambda: True), \
                mock.patch.object(demo_refresh, "_reparar_referrals", lambda: False), \
                mock.patch.object(demo_refresh, "_dia_ya_sembrado", lambda d: True), \
                mock.patch.object(demo_refresh, "reseed_assets", lambda: True), \
                mock.patch.object(demo_refresh_store, "purge_visitor_uploads",
                                  lambda days: calls.append(days) or (0, 0)):
            demo_refresh.refresh_once()
        self.assertEqual(calls, [demo_refresh_store.UPLOAD_DAYS])

    def test_an_old_lab_file_goes_with_its_row_and_a_recent_one_stays(self):
        old_id, old_path = self.lab(5)
        new_id, new_path = self.lab(1)
        _, lab = demo_refresh_store.purge_visitor_uploads(3)
        self.assertEqual(lab, 1)
        self.assertFalse(old_path.exists())
        self.assertEqual(_n("patient_lab_uploads", "id = %s", (old_id,)), 0)
        self.assertTrue(new_path.exists())
        self.assertEqual(_n("patient_lab_uploads", "id = %s", (new_id,)), 1)

    def test_a_lab_file_no_row_names_goes_once_it_is_an_hour_old(self):
        stray = self.root / "lab" / "9999.pdf"
        stray.write_bytes(b"pdf")
        demo_refresh_store.purge_visitor_uploads(3)
        self.assertTrue(stray.exists(), "a file just written may still wait for its row")
        old = stray.stat().st_mtime - 7200
        os.utime(stray, (old, old))
        demo_refresh_store.purge_visitor_uploads(3)
        self.assertFalse(stray.exists())


if __name__ == "__main__":
    unittest.main()
