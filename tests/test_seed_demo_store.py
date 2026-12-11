"""test_seed_demo_store.py — the database statements of scripts/seed_demo_all.py: the marker-scoped delete, `reset()`, `dia_cubierto`, `referrals_rotas`, `_adjuntar_orden`, `_insert_request`, `_seed_searches` and a whole `seed(force=True)` at a frozen clock.

One of four files (shared helpers in `_seed_demo_base.py`); the demo seeder runs on
EVERY deploy of demo.humanrounds.org, so what it deletes and writes is pinned row by row.
"""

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

import _env  # noqa: E402,F401
import _seed_demo_base as base  # noqa: E402
from _seed_demo_base import (  # noqa: E402,F401
    FROZEN, MARCA, OTHER, STATE, _Base, _content, _interview, _n, _q, _request, _user, _waitlist, _wipe,
)
from app.core import db, tz  # noqa: E402,F401
from app.core import db_catalog  # noqa: E402,F401
import scripts.seed_demo_all as sd  # noqa: E402

_db, setUpModule, tearDownModule = base.per_module("sana_turnos_test_seed_demo_store")


class TestDeleteMarked(_Base):
    """`_delete_marked` removes what a previous seed created — and only that."""

    def _populate(self):
        demo = sd.DEMO_PATIENT["dni"]
        _user("70000001", "a" + MARCA)
        _user("70000002", "b" + OTHER)
        _user("70000004", "+5492254410004", "d" + MARCA)  # a seeded account: phone in contact, marker in email
        b1 = _request("p1" + MARCA)
        b2 = _request("p2" + OTHER)
        w1 = _waitlist(b1, "someone" + OTHER)      # reached through the marked request
        w2 = _waitlist(b2, "someone" + OTHER)      # foreign request, foreign email: stays
        w3 = _waitlist(None, "w3" + MARCA)         # marked email, no request
        i1 = _interview("k-i1", "70000003", b1)    # foreign dni, marked request
        i2 = _interview("k-i2", "70000005", b2)    # foreign everything: stays
        i3 = _interview("k-i3", demo, None)        # the featured patient's own
        # a message with the SAME key but another channel is not an interview's
        _q("INSERT INTO chat_messages (channel, key, role, content) VALUES ('web','k-i1','user','\"x\"')")
        _q("INSERT INTO patient_summaries (dni, doctor_id, resumen) VALUES (%s,'dr','{}')", (demo,))
        _q("INSERT INTO patient_summaries (dni, doctor_id, resumen) VALUES ('70000009','dr','{}')")
        _q("INSERT INTO patient_health_profile (dni, source_interview_id) VALUES (%s,NULL)", (demo,))
        _q("INSERT INTO patient_health_profile (dni, source_interview_id) VALUES ('70000006',%s)", (i1,))
        _q("INSERT INTO patient_health_profile (dni, source_interview_id) VALUES ('70000007',%s)", (i2,))
        _q("INSERT INTO searches (q, results, source) VALUES ('a',1,%s)", (sd.SEARCH_SOURCE,))
        _q("INSERT INTO searches (q, results, source) VALUES ('b',1,%s)", (sd.SEARCH_SOURCE,))
        _q("INSERT INTO searches (q, results, source) VALUES ('c',1,'web')")
        _q("INSERT INTO searches (q, results, source) VALUES ('d',1,NULL)")
        return dict(b1=b1, b2=b2, w1=w1, w2=w2, w3=w3, i1=i1, i2=i2, i3=i3)

    def _delete(self):
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sd._delete_marked(cur)
            conn.commit()

    def test_deletes_the_marked_graph_and_keeps_the_rest(self):
        ids = self._populate()
        self._delete()
        ids_of = lambda t, col="id": sorted(r["id"] for r in _q("SELECT " + col + " AS id FROM " + t))
        self.assertEqual(ids_of("booking_requests"), [ids["b2"]])
        self.assertEqual(ids_of("waitlist"), [ids["w2"]])
        self.assertEqual(ids_of("appointment_offers", "waitlist_id"), [ids["w2"]])
        self.assertEqual(ids_of("interviews"), [ids["i2"]])
        self.assertEqual(ids_of("consultations", "interview_id"), [ids["i2"]])
        self.assertEqual(ids_of("attendance_events", "request_id"), [ids["b2"]])
        self.assertEqual(ids_of("appointment_events", "request_id"), [ids["b2"]])
        self.assertEqual(ids_of("slot_holds", "request_id"), [ids["b2"]])
        self.assertEqual(ids_of("users", "dni"), ["70000002"])
        self.assertEqual(ids_of("sessions", "dni"), ["70000002"])
        self.assertEqual(ids_of("reset_tokens", "dni"), ["70000002"])
        self.assertEqual(ids_of("dependents", "adult_dni"), ["70000002"])
        self.assertEqual(ids_of("patient_lab_uploads", "uploaded_by_dni"), ["70000002"])
        self.assertEqual(ids_of("patient_summaries", "dni"), ["70000009"])
        self.assertEqual(ids_of("patient_health_profile", "dni"), ["70000007"])
        self.assertEqual(sorted(r["q"] for r in _q("SELECT q FROM searches")), ["c", "d"])
        # interview messages: i2's survives, the other-channel message with i1's key survives
        msgs = sorted((r["channel"], r["key"]) for r in _q("SELECT channel, key FROM chat_messages"))
        self.assertEqual(msgs, [("interview", "k-i2"), ("web", "k-i1")])

    def test_a_visitors_requests_as_the_featured_patient_go_too(self):
        # Every visitor of /account/demo-access is the same fictional patient:
        # what they booked or cancelled carries THEIR contact, not the marker,
        # and used to pile up in her «Mis turnos» for weeks (review 2026-11-15:
        # two identical «Medicina general · Cancelada por vos»).
        demo = sd.DEMO_PATIENT["dni"]
        own = _q("INSERT INTO booking_requests (dni, contact, service_id, status) "
                 "VALUES (%s,'visitor@example.com','svc','cancelada') RETURNING id", (demo,))[0]["id"]
        _q("INSERT INTO appointment_events (request_id, kind) VALUES (%s,'created')", (own,))
        for_dep = _q("INSERT INTO booking_requests (dni, requester_dni, contact, service_id, status) "
                     "VALUES ('70020000',%s,'visitor@example.com','svc','pendiente') RETURNING id",
                     (demo,))[0]["id"]
        foreign = _request("p" + OTHER)
        self._delete()
        left = sorted(r["id"] for r in _q("SELECT id FROM booking_requests"))
        self.assertEqual(left, [foreign])
        self.assertNotIn(own, left)
        self.assertNotIn(for_dep, left)

    def test_second_run_is_a_noop(self):
        self._populate()
        self._delete()
        antes = {t: _n(t) for t in sd._RESET_TABLES}
        self._delete()
        self.assertEqual({t: _n(t) for t in sd._RESET_TABLES}, antes)

    def test_empty_database(self):
        self._delete()
        self.assertEqual(sum(_n(t) for t in sd._RESET_TABLES), 0)

    def test_the_marker_is_a_suffix_match_not_a_substring_of_the_whole_value(self):
        _user("70000010", "x" + MARCA + ".evil.example")   # marker in the middle: NOT the demo's
        _request("y" + MARCA + "x")
        self._delete()
        self.assertEqual(_n("users"), 1)
        self.assertEqual(_n("booking_requests"), 1)


class TestReset(_Base):
    def test_reset_empties_every_transactional_table_then_reseeds(self):
        _user("70000002", "b" + OTHER)
        b2 = _request("p2" + OTHER)
        _waitlist(b2, "someone" + OTHER)
        _interview("k-i2", "70000005", b2)
        _q("INSERT INTO searches (q, results, source) VALUES ('c',1,'web')")
        _q("INSERT INTO chat_handoffs (code, web_key, expires) VALUES ('c1','k',now() + interval '1 hour')")
        _q("INSERT INTO clinical_history_records (dni, source_system, record_hash, record) "
           "VALUES ('70000011','alepo','h','{}')")
        seen = {}

        def fake_seed(force=False):
            seen.update({t: _n(t) for t in sd._RESET_TABLES})

        with mock.patch.object(sd, "seed", fake_seed):
            sd.reset()
        self.assertEqual(set(seen), set(sd._RESET_TABLES))
        self.assertEqual({t: n for t, n in seen.items() if n}, {})

    def test_reset_outside_demo_mode_touches_nothing(self):
        _user("70000002", "b" + OTHER)
        with _env.patched_env({"TURNOS_DEMO_MODE": "0"}, clear=False):
            sd.reset()
        self.assertEqual(_n("users"), 1)


class TestDiaCubierto(_Base):
    def _turno(self, contact, at):
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, appointment_at) "
           "VALUES ('70010000',%s,'svc','aprobada',%s)", (contact, at))

    def test_false_on_an_empty_database(self):
        self.assertFalse(sd.dia_cubierto())

    def test_true_when_a_marked_appointment_falls_on_the_day(self):
        self._turno("p" + MARCA, FROZEN)
        self.assertTrue(sd.dia_cubierto())
        self.assertTrue(sd.dia_cubierto(FROZEN.date()))

    def test_false_for_another_day(self):
        self._turno("p" + MARCA, FROZEN)
        self.assertFalse(sd.dia_cubierto(FROZEN.date() + timedelta(days=1)))
        self.assertFalse(sd.dia_cubierto(FROZEN.date() - timedelta(days=1)))

    def test_a_foreign_appointment_does_not_cover_the_day(self):
        self._turno("p" + OTHER, FROZEN)
        self.assertFalse(sd.dia_cubierto())

    def test_the_featured_patients_appointment_does_not_cover_the_day(self):
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, appointment_at) "
           "VALUES (%s,%s,'svc','aprobada',%s)", (sd.DEMO_PATIENT["dni"], sd.DEMO_PATIENT["contacto"], FROZEN))
        self.assertFalse(sd.dia_cubierto())

    def test_a_cancelled_appointment_does_not_cover_the_day(self):
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, appointment_at) "
           "VALUES ('70010000',%s,'svc','cancelada',%s)", ("p" + MARCA, FROZEN))
        self.assertFalse(sd.dia_cubierto())

    def test_a_request_without_appointment_does_not_cover_the_day(self):
        _request("p" + MARCA)   # approved, but appointment_at NULL
        self.assertFalse(sd.dia_cubierto())

    def test_the_day_is_the_local_date_of_the_installation(self):
        # 22:30 in Buenos Aires is already the next day in UTC: the cast to date runs in the
        # session's zone, so what counts is what the database does with it — pinned as it is.
        late = datetime(2026, 10, 14, 22, 30, tzinfo=tz.tzinfo())
        self._turno("p" + MARCA, late)
        covered = {d: sd.dia_cubierto(d) for d in (date(2026, 10, 14), date(2026, 10, 15))}
        self.assertEqual(sum(covered.values()), 1)


class TestReferralsRotas(_Base):
    def _con_orden(self, contact, path):
        _q("INSERT INTO booking_requests (dni, contact, service_id, referral_path) "
           "VALUES ('70010000',%s,'svc',%s)", (contact, path))

    def test_false_when_empty(self):
        self.assertFalse(sd.referrals_rotas())

    def test_true_when_a_marked_row_points_at_a_missing_file(self):
        self._con_orden("p" + MARCA, "/nonexistent/orden.jpg")
        self.assertTrue(sd.referrals_rotas())

    def test_false_when_the_file_exists(self):
        with tempfile.NamedTemporaryFile() as f:
            self._con_orden("p" + MARCA, f.name)
            self.assertFalse(sd.referrals_rotas())

    def test_true_when_only_one_of_two_is_missing(self):
        with tempfile.NamedTemporaryFile() as f:
            self._con_orden("p" + MARCA, f.name)
            self._con_orden("q" + MARCA, "/nonexistent/otra.jpg")
            self.assertTrue(sd.referrals_rotas())

    def test_ignores_foreign_rows_and_rows_without_a_path(self):
        self._con_orden("p" + OTHER, "/nonexistent/orden.jpg")
        _request("p" + MARCA)   # referral_path NULL
        self.assertFalse(sd.referrals_rotas())


class TestInsertAndAttach(_Base):
    PAC = dict(dni="70020000", nombre="Ana", apellido="Prueba", nacimiento=date(1980, 5, 6),
               sexo="F", contacto="ana.prueba" + MARCA)

    def _insert(self, **kw):
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sid = sd._insert_request(cur, self.PAC, "svc-x", "centro-x", FROZEN, "aprobada", **kw)
            conn.commit()
        return sid

    def test_insert_request_minimal(self):
        sid = self._insert()
        row = _q("SELECT * FROM booking_requests WHERE id=%s", (sid,))[0]
        self.assertEqual((row["dni"], row["first_name"], row["last_name"], row["birth_date"], row["sex"],
                          row["contact"], row["service_id"], row["center_slug"], row["status"]),
                         ("70020000", "Ana", "Prueba", date(1980, 5, 6), "F", "ana.prueba" + MARCA,
                          "svc-x", "centro-x", "aprobada"))
        self.assertEqual(row["requester_dni"], "70020000")
        self.assertEqual(row["created"], FROZEN)
        for col in ("appointment_at", "assigned_doctor", "assigned_doctor_id", "attendance",
                    "attendance_updated_at", "attendance_updated_by", "rejection_reason",
                    "resolved_by", "resolved_at", "cancelled_at", "time_preference"):
            self.assertIsNone(row[col], col)

    def test_insert_request_full(self):
        t = FROZEN + timedelta(days=2)
        sid = self._insert(turno=t, medico="Dr X", medico_id="x-dr", asistencia="presente",
                           asistencia_en=t, motivo_rechazo="motivo", resuelto_en=FROZEN,
                           cancelado_en=t, preferencia="mañana")
        row = _q("SELECT * FROM booking_requests WHERE id=%s", (sid,))[0]
        self.assertEqual((row["appointment_at"], row["assigned_doctor"], row["assigned_doctor_id"],
                          row["attendance"], row["attendance_updated_at"], row["attendance_updated_by"],
                          row["rejection_reason"], row["resolved_by"], row["resolved_at"],
                          row["cancelled_at"], row["time_preference"]),
                         (t, "Dr X", "x-dr", "presente", t, "demo-seed", "motivo", "demo-seed",
                          FROZEN, t, "mañana"))

    def test_resolved_by_only_when_resolved_and_attendance_by_only_when_marked(self):
        sid = self._insert(medico="Dr X", medico_id="x-dr")
        row = _q("SELECT resolved_by, attendance_updated_by FROM booking_requests WHERE id=%s", (sid,))[0]
        self.assertEqual((row["resolved_by"], row["attendance_updated_by"]), (None, None))

    def test_ids_are_sequential_and_returned(self):
        a, b = self._insert(), self._insert()
        self.assertEqual(b, a + 1)

    def test_adjuntar_orden_writes_path_mime_and_the_reading_on_that_row_only(self):
        perfil = sd._ORDENES[0]
        sid = self._insert()
        other = self._insert()
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            self.assertTrue(sd._adjuntar_orden(cur, sid, perfil, self.PAC, 3))
            conn.commit()
        row = _q("SELECT referral_path, referral_mime, ai_json FROM booking_requests WHERE id=%s", (sid,))[0]
        self.assertEqual(row["referral_path"], os.path.join(sd._ORDENES_DEMO_DIR, perfil["fname"]))
        self.assertEqual(row["referral_mime"], "image/jpeg")
        self.assertIsInstance(row["ai_json"], dict)
        self.assertEqual(row["ai_json"], sd._ai_json_orden(perfil, self.PAC, 3))
        untouched = _q("SELECT referral_path, referral_mime, ai_json FROM booking_requests WHERE id=%s",
                       (other,))[0]
        self.assertEqual(untouched, {"referral_path": None, "referral_mime": None, "ai_json": None})

    def test_adjuntar_orden_with_a_missing_sample_file_writes_nothing(self):
        sid = self._insert()
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            self.assertFalse(sd._adjuntar_orden(cur, sid, dict(sd._ORDENES[0], fname="no-existe.jpg"),
                                                self.PAC, 0))
            conn.commit()
        self.assertIsNone(_q("SELECT referral_path FROM booking_requests WHERE id=%s", (sid,))[0]["referral_path"])


class TestSeedSearches(_Base):
    def test_one_row_per_query_with_the_marker_and_a_spread_of_dates(self):
        sd._seed_searches()
        rows = _q("SELECT q, results, source, ts FROM searches ORDER BY q")
        self.assertEqual(len(rows), len(sd._QUERIES))
        self.assertEqual({r["source"] for r in rows}, {sd.SEARCH_SOURCE})
        self.assertEqual(sorted((r["q"], r["results"]) for r in rows), sorted(sd._QUERIES))
        n = len(sd._QUERIES)
        expected = {q: FROZEN - timedelta(days=2 + (i * 85 // n), hours=i % 20)
                    for i, (q, _r) in enumerate(sd._QUERIES)}
        self.assertEqual({r["q"]: r["ts"] for r in rows}, expected)

    def test_it_appends_and_the_marker_delete_takes_them_all_back(self):
        _q("INSERT INTO searches (q, results, source) VALUES ('visitor',1,'web')")
        sd._seed_searches()
        sd._seed_searches()
        self.assertEqual(_n("searches", "source=%s", (sd.SEARCH_SOURCE,)), 2 * len(sd._QUERIES))
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sd._delete_marked(cur)
            conn.commit()
        self.assertEqual(_q("SELECT q FROM searches"), [{"q": "visitor"}])


class TestSeedWhole(_Base):
    """seed(force=True) at a frozen clock."""

    def _seed(self):
        sd.seed(force=True)

    def _snapshot(self):
        return {
            "requests": _content(
                "booking_requests",
                ("dni", "first_name", "last_name", "birth_date", "sex", "contact", "service_id",
                 "center_slug", "status", "referral_path", "referral_mime", "ai_json", "rejection_reason",
                 "appointment_at", "attendance", "attendance_updated_at", "attendance_updated_by",
                 "created", "time_preference", "requester_dni", "assigned_doctor", "assigned_doctor_id",
                 "resolved_by", "resolved_at", "cancelled_at"),
                "contact LIKE %s", ("%" + MARCA,)),
            # `waitlist.created` is the database's now(): the one column the frozen clock cannot reach
            "waitlist": _content("waitlist", ("dni", "email", "service_id", "center_slug", "appointment_at",
                                              "active"), "email LIKE %s", ("%" + MARCA,)),
            "searches": _content("searches", ("ts", "q", "results", "source"), "source=%s",
                                 (sd.SEARCH_SOURCE,)),
            "users": _content("users", ("dni", "first_name", "last_name", "birth_date", "sex", "contact",
                                        "email"), "email LIKE %s", ("%" + MARCA,)),
        }

    def test_sizes_that_do_not_depend_on_the_catalog(self):
        self._seed()
        self.assertEqual(_n("searches", "source=%s", (sd.SEARCH_SOURCE,)), len(sd._QUERIES))
        # every fictional patient has an account, not only the regulars (TASK-54);
        # the order images' own holders are accounts too, so their history rows
        # read as real people (2026-11-10) — the ones that are not already one
        # of the seed's patients
        self.assertEqual(_n("users", "email LIKE %s", ("%" + MARCA,)),
                         len(sd.PACIENTES) + 1 + len(sd.PACIENTES_TRIAJE)
                         + len(sd._ORDEN_HOLDERS_NUEVOS))
        self.assertEqual(_n("users", "contact LIKE %s", ("%" + MARCA,)), 0)
        # «Cuentas nuevas por día» drew every account at «Hoy»: sign-ups are
        # spread over past days, most of them before the 30-day window.
        dias = _q("SELECT count(DISTINCT created::date) AS n FROM users WHERE email LIKE %s", ("%" + MARCA,))[0]["n"]
        self.assertGreater(dias, 30)
        self.assertLess(_n("users", "email LIKE %s AND created > now() - interval '30 days'", ("%" + MARCA,)),
                        _n("users", "email LIKE %s", ("%" + MARCA,)) / 2)
        # the order profile now follows the service (TASK-58) and can move a request's state,
        # so how many past approvals feed the waitlist follows the catalog: a floor, not a count
        self.assertGreater(_n("waitlist", "email LIKE %s", ("%" + MARCA,)), 9)
        self.assertGreater(_n("booking_requests", "contact LIKE %s OR dni = ANY(%s)",
                              ("%" + MARCA, list(sd._DNIS_SEMBRADOS))), 180)
        self.assertEqual(_n("operators", "username=%s", ("gonzalez",)), 1)
        self.assertEqual(_n("interviews", "dni=%s", (sd.DEMO_PATIENT["dni"],)), 1)

    def test_the_demo_doctor_is_a_doctor_at_work_never_an_invited_one(self):
        # audit 2026-11-05: the admin's Médicos list read «Invitado» for Juan González
        from app.core import db_operators
        self._seed()
        self.assertEqual(db_operators.operator_get_public("gonzalez")["cuenta_estado"], "perfil_completo")
        completed = _q("SELECT onboarding_completed_at FROM operators WHERE username=%s",
                       ("gonzalez",))[0]["onboarding_completed_at"]
        self._seed()
        self.assertEqual(_q("SELECT onboarding_completed_at FROM operators WHERE username=%s",
                            ("gonzalez",))[0]["onboarding_completed_at"], completed)

    def test_every_historical_request_sits_in_a_state_with_its_fields(self):
        self._seed()
        rows = _q("SELECT status, appointment_at, rejection_reason, cancelled_at, resolved_at, "
                  "referral_path, ai_json FROM booking_requests WHERE contact LIKE %s",
                  ("%" + MARCA,))
        self.assertEqual({r["status"] for r in rows} - {"aprobada", "pendiente", "rechazada", "cancelada"},
                         set())
        for r in rows:
            if r["status"] == "rechazada":
                self.assertTrue(r["rejection_reason"])
                self.assertIsNotNone(r["resolved_at"])
            if r["status"] == "cancelada":
                self.assertIsNotNone(r["cancelled_at"])
            if r["status"] == "aprobada":
                self.assertIsNotNone(r["appointment_at"])
            if r["referral_path"]:
                self.assertIsInstance(r["ai_json"], dict)

    def test_the_same_content_twice_and_no_duplicates(self):
        self._seed()
        first = self._snapshot()
        self._seed()
        self.assertEqual(self._snapshot(), first)

    def test_visitor_rows_survive_a_seed_but_not_a_reset(self):
        _user("70000002", "b" + OTHER)
        b2 = _request("p2" + OTHER)
        _q("INSERT INTO searches (q, results, source) VALUES ('c',1,'web')")
        self._seed()
        self.assertEqual(_n("users", "contact LIKE %s", ("%" + OTHER,)), 1)
        self.assertEqual(_n("booking_requests", "id=%s", (b2,)), 1)
        self.assertEqual(_n("searches", "source='web'"), 1)
        sd.reset()
        self.assertEqual(_n("users", "contact LIKE %s", ("%" + OTHER,)), 0)
        self.assertEqual(_n("booking_requests", "id=%s", (b2,)), 0)
        self.assertEqual(_n("searches", "source='web'"), 0)
        self.assertEqual(_n("searches", "source=%s", (sd.SEARCH_SOURCE,)), len(sd._QUERIES))

    def test_reset_leaves_the_seeded_state_of_a_seed(self):
        self._seed()
        first = self._snapshot()
        sd.reset()
        self.assertEqual(self._snapshot(), first)

    def test_dia_cubierto_after_a_seed_and_seed_without_force_skips(self):
        self._seed()
        self.assertTrue(sd.dia_cubierto())
        antes = _q("SELECT max(id) AS m FROM booking_requests")[0]["m"]
        sd.seed()   # same day: photos + language only
        self.assertEqual(_q("SELECT max(id) AS m FROM booking_requests")[0]["m"], antes)

    def test_referrals_of_a_seed_point_at_the_pack_and_exist(self):
        self._seed()
        self.assertFalse(sd.referrals_rotas())
        # an order goes only to its own specialty's service (TASK-58), so fewer requests carry one
        self.assertGreater(_n("booking_requests", "referral_path LIKE %s", (sd._ORDENES_DEMO_DIR + "%",)), 60)


if __name__ == "__main__":
    unittest.main(verbosity=2)
