"""Shared helpers of the seed store tests (`test_seed_demo_store*.py`): the
database statements of scripts/seed_demo_all.py, split in four files so each
runs on a database of its own inside the per-file time limit."""

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _clock  # noqa: E402,F401
import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1", TURNOS_DEMO_SEED_REAL_AI="0")

from app.core import db, tz  # noqa: E402
from app.core import db_catalog  # noqa: E402
import scripts.seed_demo_all as sd  # noqa: E402

import _dbtest  # noqa: E402
import _password_hash  # noqa: E402

FROZEN = datetime(2026, 10, 14, 15, 7, 0, tzinfo=tz.tzinfo())
MARCA = sd.MARCA
OTHER = "@visitor.example.test"


class _State:
    have_db = False
    skip_reason = None


STATE = _State()


def per_module(name):
    """(`_db`, setUpModule, tearDownModule) of one test file, on its own database."""
    _db = _dbtest.PerModuleDb(name, seed=lambda: db_catalog.catalog_list("centros"))

    def set_up():
        _password_hash.reuse_hashes()
        _db.set_up()
        STATE.have_db, STATE.skip_reason = _db.have_db, _db.skip_reason

    return _db, set_up, _db.tear_down


def _q(sql, params=()):
    """One statement on a fresh connection; the rows (if any) as dicts."""
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        cur.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        conn.commit()
    return rows


def _n(table, where="true", params=()):
    return _q("SELECT count(*) AS n FROM " + table + " WHERE " + where, params)[0]["n"]


def _wipe():
    """Empties every table the seeder touches (children before parents)."""
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for t in sd._RESET_TABLES:
            cur.execute("DELETE FROM " + t)
        conn.commit()


class _Base(unittest.TestCase):
    def setUp(self):
        if not STATE.have_db:
            self.skipTest(STATE.skip_reason or "Postgres no disponible")
        _wipe()
        self.enterContext(_env.patched_env(TURNOS_DEMO_MODE="1"))
        c = mock.patch.object(sd, "_now", lambda: FROZEN)
        c.start()
        self.addCleanup(c.stop)
        # ~21 000 agenda rows a seed: only the tests about the agendas book them
        self.enterContext(mock.patch.object(sd, "LLENAR_AGENDAS", self.agendas))

    agendas = False


def _user(dni, contact, email=None):
    _q("INSERT INTO users (dni, first_name, last_name, contact, email) VALUES (%s,'N','A',%s,%s)",
       (dni, contact, email))
    _q("INSERT INTO sessions (token, dni) VALUES (%s,%s)", ("s-" + dni, dni))
    _q("INSERT INTO reset_tokens (token, dni, expires) VALUES (%s,%s,now() + interval '1 hour')",
       ("r-" + dni, dni))
    _q("INSERT INTO dependents (adult_dni, dni, first_name, last_name, birth_date, sex, relationship) "
       "VALUES (%s,%s,'H','J','2015-01-01','F','hija')", (dni, "9" + dni))
    _q("INSERT INTO patient_lab_uploads (dni, uploaded_by_dni, filename) VALUES (%s,%s,'x.pdf')", (dni, dni))


def _request(contact):
    rid = _q("INSERT INTO booking_requests (dni, contact, service_id, status) "
             "VALUES ('70010000',%s,'svc','aprobada') RETURNING id", (contact,))[0]["id"]
    _q("INSERT INTO attendance_events (request_id, dni, attendance_to, operator) "
       "VALUES (%s,'70010000','presente','op')", (rid,))
    _q("INSERT INTO appointment_events (request_id, kind) VALUES (%s,'created')", (rid,))
    _q("INSERT INTO slot_holds (service_id, day, time, token, request_id, expires) "
       "VALUES ('svc','2026-10-20', make_time(8 + %s, 0, 0),%s,%s,now() + interval '1 hour')",
       (rid % 10, "h-%d" % rid, rid))
    return rid


def _interview(key, dni, request_id):
    iid = _q("INSERT INTO interviews (session_key, dni, request_id) VALUES (%s,%s,%s) RETURNING id",
             (key, dni, request_id))[0]["id"]
    _q("INSERT INTO chat_messages (channel, key, role, content) VALUES ('interview',%s,'user','\"hola\"')",
       (key,))
    _q("INSERT INTO consultations (interview_id, doctor_id) VALUES (%s,'dr')", (iid,))
    return iid


def _waitlist(request_id, email):
    wid = _q("INSERT INTO waitlist (request_id, dni, email, service_id) VALUES (%s,'70010000',%s,'svc') "
             "RETURNING id", (request_id, email))[0]["id"]
    _q("INSERT INTO appointment_offers (waitlist_id, token, status) VALUES (%s,%s,'ofrecida')",
       (wid, "o-%d" % wid))
    return wid


def _content(table, cols, where="true", params=()):
    return sorted(tuple(str(v) for v in (r[c] for c in cols))
                  for r in _q("SELECT " + ", ".join(cols) + " FROM " + table + " WHERE " + where, params))
