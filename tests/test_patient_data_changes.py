"""test_patient_data_changes.py — the log of the desk's edits of a patient's data (2026-11-25).

At the hospital meeting a turno stayed in the agenda as «paciente sin nombre»: somebody had erased the
name and nothing said who, when or what it was. Every edit of name, surname, birth date, sex, phone or
email by staff now leaves a row (`patient_data_changes`, alembic 0050) in the same transaction:

- an edit writes a row naming the operator, the field, the value before and after;
- an edit that changes nothing writes nothing;
- `GET /api/admin/requests/<id>/changes` lists them, newest first, for the staff that sees the patient;
- «Restaurar» puts the old value back, is logged itself and never leaves a name empty;
- a doctor who does not see this patient does not see the log (404, like the turno);
- erasing a person clears their rows (the registry entry; `test_subject_erase` seeds one per person).
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1")
_env.process_defaults(TURNOS_SKIP_HSI="1")
_env.process_defaults(TURNOS_ADMIN_PASS="patient-changes-test-pass")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import config  # noqa: E402
config.ENV_PATH = ""

import _dbtest  # noqa: E402
from app.core import db_booking, db_accounts, db_patient_changes, tz  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app import main as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_patient_changes",
                          seed=lambda: db_booking.get_booking_request(-1))

_SERVICIO = "medicina-general-riverside-clinic"
_CENTRO = "riverside-clinic"

HAVE_DB = False
DB_SKIP_REASON = ""


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


def _cookies(rol="admin", usuario="ana.lopez"):
    return {"st_admin": admin_auth._mint_token(usuario, rol)}


def _turno(dni, nombre="María", apellido="Pérez"):
    sid = db_booking.create_booking_request(
        dni, nombre, apellido, "1958-01-01", None, _SERVICIO, _CENTRO)
    base = (datetime.now(timezone.utc) + timedelta(days=5)).astimezone(tz.tzinfo())
    db_booking.approve(sid, base.replace(hour=9, minute=0, second=0, microsecond=0))
    return sid


class _Case(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin DB de test")
        self.client = TestClient(app_module.app)

    def _edit(self, sid, body, **kw):
        return self.client.post(f"/api/admin/requests/{sid}/patient-data", json=body,
                                cookies=_cookies(**kw))

    def _log(self, sid, **kw):
        return self.client.get(f"/api/admin/requests/{sid}/changes", cookies=_cookies(**kw))


class TestEditsAreLogged(_Case):

    def test_an_edit_writes_a_row_with_who_field_before_and_after(self):
        sid = _turno("31777001")
        self.assertEqual(self._edit(sid, {"nombre": "Mariana"}).status_code, 200)
        items = self._log(sid).json()["items"]
        self.assertEqual(len(items), 1, items)
        c = items[0]
        self.assertEqual((c["field"], c["old"], c["new"], c["operator"], c["target"]),
                         ("nombre", "María", "Mariana", "ana.lopez", "turno"))
        self.assertEqual(c["request_id"], sid)

    def test_an_edit_that_changes_nothing_writes_nothing(self):
        sid = _turno("31777002")
        self.assertEqual(self._edit(sid, {"nombre": "María"}).status_code, 200)
        self.assertEqual(self._log(sid).json()["items"], [])

    def test_only_the_fields_that_changed_are_logged(self):
        sid = _turno("31777003")
        self._edit(sid, {"nombre": "María", "apellido": "Gómez", "sexo": "F"})
        campos = sorted(c["field"] for c in self._log(sid).json()["items"])
        self.assertEqual(campos, ["apellido", "sexo"])

    def test_an_empty_name_is_refused_and_leaves_no_row(self):
        sid = _turno("31777004")
        r = self._edit(sid, {"nombre": "  "})
        self.assertEqual(r.status_code, 400, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "María")
        self.assertEqual(self._log(sid).json()["items"], [])

    def test_an_account_edit_is_logged_on_the_account(self):
        db_accounts.create_user("31777005", "Nora", "Lugo", "1960-02-02", "F", "+542254000005",
                                "throwaway-12345")
        db_accounts.user_admin_update("31777005", {"contacto": "+542254999999"}, actor="mesa.uno")
        (c,) = db_patient_changes.history("31777005")
        self.assertEqual((c["target"], c["field"], c["old_value"], c["new_value"], c["operator"]),
                         ("cuenta", "contacto", "+542254000005", "+542254999999", "mesa.uno"))
        self.assertIsNone(c["request_id"])

    def test_the_log_reaches_the_turno_through_the_dni(self):
        sid = _turno("31777006")
        db_accounts.create_user("31777006", "María", "Pérez", "1958-01-01", "F", "+542254000006",
                                "throwaway-12345")
        db_accounts.user_admin_update("31777006", {"nombre": "Marita"}, actor="mesa.dos")
        items = self._log(sid).json()["items"]
        self.assertEqual([(c["target"], c["new"]) for c in items], [("cuenta", "Marita")])


class TestRestore(_Case):

    def test_restore_puts_the_old_value_back_and_is_logged_itself(self):
        sid = _turno("31777011")
        self._edit(sid, {"nombre": "Mariana"})
        original = self._log(sid).json()["items"][0]
        r = self.client.post(f"/api/admin/requests/{sid}/changes/{original['id']}/restore",
                             cookies=_cookies(usuario="bea.diaz"))
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "María")
        items = self._log(sid).json()["items"]
        self.assertEqual(len(items), 2)
        nuevo = items[0]
        self.assertEqual((nuevo["old"], nuevo["new"], nuevo["operator"], nuevo["restores_id"]),
                         ("Mariana", "María", "bea.diaz", original["id"]))

    def test_a_restore_never_leaves_a_name_empty(self):
        sid = _turno("31777012")
        # The change that blanked the name (written as the old code could have): restoring the
        # change that went FROM an empty value would put «nothing» back.
        with_db = db_patient_changes
        with _db_cursor() as cur:
            ids = with_db.record(cur, "31777012", "turno", sid, [("nombre", "", "María")], "viejo")
        r = self.client.post(f"/api/admin/requests/{sid}/changes/{ids[0]}/restore", cookies=_cookies())
        self.assertEqual(r.status_code, 409, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "María")

    def test_only_the_latest_word_on_a_field_can_be_undone(self):
        sid = _turno("31777015")
        self._edit(sid, {"nombre": "Ana"})
        self._edit(sid, {"nombre": "Anne"})
        primero = self._log(sid).json()["items"][-1]
        r = self.client.post(f"/api/admin/requests/{sid}/changes/{primero['id']}/restore", cookies=_cookies())
        self.assertEqual(r.status_code, 409, r.json())
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "Anne")

    def test_a_change_already_restored_cannot_be_restored_twice(self):
        sid = _turno("31777016")
        self._edit(sid, {"nombre": "Ana"})
        c = self._log(sid).json()["items"][0]
        url = f"/api/admin/requests/{sid}/changes/{c['id']}/restore"
        self.assertEqual(self.client.post(url, cookies=_cookies()).status_code, 200)
        self._edit(sid, {"nombre": "Ana"})
        self.assertEqual(self.client.post(url, cookies=_cookies()).status_code, 409)

    def test_the_log_of_a_turno_does_not_list_another_turnos_edits(self):
        a = _turno("31777017")
        b = _turno("31777017", nombre="Rosa")
        self._edit(a, {"nombre": "Rosita"})
        self.assertEqual(len(self._log(a).json()["items"]), 1)
        self.assertEqual(self._log(b).json()["items"], [])

    def test_a_restore_already_made_counts_however_old_it_is(self):
        # The guard reads the restores of THAT change, not a window of the person's newest rows: with
        # 210 later rows the restore row is far outside the old 200-row window.
        sid = _turno("31777018")
        self._edit(sid, {"nombre": "Ana"})
        c = self._log(sid).json()["items"][0]
        url = f"/api/admin/requests/{sid}/changes/{c['id']}/restore"
        self.assertEqual(self.client.post(url, cookies=_cookies()).status_code, 200)
        with _db_cursor() as cur:
            db_patient_changes.record(cur, "31777018", "cuenta", None,
                                      [("contacto", "1", "2")] * 210, "relleno")
        self._edit(sid, {"nombre": "Ana"})
        self.assertEqual(self.client.post(url, cookies=_cookies()).status_code, 409)
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "Ana")

    def test_the_guard_runs_inside_the_edit_so_a_second_restore_cannot_slip_in(self):
        sid = _turno("31777019")
        self._edit(sid, {"nombre": "Ana"})
        c = self._log(sid).json()["items"][0]
        db_booking.update_booking_patient_data(sid, {"nombre": "María"}, actor="uno", restores_id=c["id"])
        self._edit(sid, {"nombre": "Ana"})
        with self.assertRaises(db_patient_changes.StaleRestore):
            db_booking.update_booking_patient_data(sid, {"nombre": "María"}, actor="dos", restores_id=c["id"])
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "Ana")

    def test_a_field_now_empty_is_still_checked_against_the_change(self):
        # B was cleared after the edit A -> B: undoing A -> B would silently bring A back over the clearing.
        db_accounts.create_user("31777081", "Nora", "Lugo", "1960-02-02", "F", "+542254000031",
                                "throwaway-12345")
        db_accounts.user_admin_update("31777081", {"contacto": "+542254111111"}, actor="mesa.uno")
        db_accounts.user_admin_update("31777081", {"contacto": None}, actor="mesa.dos")
        primero = [c for c in db_patient_changes.history("31777081") if c["new_value"] == "+542254111111"][0]
        with self.assertRaises(db_patient_changes.StaleRestore):
            db_accounts.user_admin_update("31777081", {"contacto": primero["old_value"]},
                                          actor="mesa.tres", restores_id=primero["id"])
        self.assertFalse(db_accounts.get_user("31777081").get("contacto"))

    def test_the_time_is_iso_in_the_installation_zone(self):
        sid = _turno("31777091")
        self._edit(sid, {"nombre": "Ana"})
        at = self._log(sid).json()["items"][0]["at"]
        self.assertRegex(at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?-03:00$")
        with _db_cursor() as cur:
            cur.execute("select changed_at from patient_data_changes where dni = %s", ("31777091",))
            instante = cur.fetchone()["changed_at"]
        self.assertEqual(datetime.fromisoformat(at), instante)

    def test_the_turnos_rows_are_filtered_before_the_limit(self):
        # Another turno of the same person has more rows than the window: this turno's must still show.
        a = _turno("31777092")
        b = _turno("31777092", nombre="Rosa")
        self._edit(a, {"nombre": "Ana"})
        with _db_cursor() as cur:
            db_patient_changes.record(cur, "31777092", "turno", b,
                                      [("nombre", str(i), str(i + 1)) for i in range(250)], "relleno")
        items = self._log(a).json()["items"]
        self.assertEqual([(c["request_id"], c["new"]) for c in items], [(a, "Ana")])

    def test_a_change_of_another_person_cannot_be_restored_here(self):
        sid = _turno("31777013")
        otro = _turno("31777014", nombre="Luis")
        self._edit(otro, {"nombre": "Luisa"})
        ajeno = db_patient_changes.history("31777014")[0]
        r = self.client.post(f"/api/admin/requests/{sid}/changes/{ajeno['id']}/restore",
                             cookies=_cookies())
        self.assertEqual(r.status_code, 404, r.json())
        self.assertEqual(db_booking.get_booking_request(otro).get("nombre"), "Luisa")


class TestWhoSeesTheLog(_Case):

    def test_a_doctor_who_does_not_see_the_patient_does_not_see_the_log(self):
        sid = _turno("31777021")
        self._edit(sid, {"nombre": "Mariana"})
        r = self._log(sid, rol="medico", usuario="dr.ajeno")
        self.assertEqual(r.status_code, 404, r.json())
        self.assertNotIn("Mariana", r.text)
        r = self.client.post(f"/api/admin/requests/{sid}/changes/1/restore",
                             cookies=_cookies(rol="medico", usuario="dr.ajeno"))
        self.assertEqual(r.status_code, 404)

    def test_reading_the_log_leaves_an_access_row(self):
        from app.core import db
        sid = _turno("31777022")
        self._edit(sid, {"nombre": "Mariana"})
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM clinical_access_log")
            antes = cur.fetchone()["n"]
        self.assertEqual(self._log(sid).status_code, 200)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM clinical_access_log")
            despues = cur.fetchone()["n"]
        self.assertGreater(despues, antes)


class TestFromThePatientFile(_Case):
    """The same log and «Restaurar» on `/admin/pacientes` (2026-11-25): every row of the person."""

    def _ficha(self, dni, **kw):
        return self.client.get(f"/api/admin/patients/{dni}/changes", cookies=_cookies(**kw))

    def _restore(self, dni, cid, **kw):
        return self.client.post(f"/api/admin/patients/{dni}/changes/{cid}/restore", cookies=_cookies(**kw))

    def _person(self, dni):
        db_accounts.create_user(dni, "María", "Pérez", "1958-01-01", "F", "+542254000099", "throwaway-12345")
        return _turno(dni)

    def test_it_lists_the_account_rows_and_every_turnos_rows(self):
        sid = self._person("31777031")
        self._edit(sid, {"nombre": "Mariana"})
        db_accounts.user_admin_update("31777031", {"contacto": "+542254111111"}, actor="mesa.uno")
        items = self._ficha("31777031").json()["items"]
        self.assertEqual(sorted((c["target"], c["field"]) for c in items),
                         [("cuenta", "contacto"), ("turno", "nombre")])

    def test_it_restores_an_account_row_and_a_turno_row(self):
        sid = self._person("31777032")
        self._edit(sid, {"nombre": "Mariana"})
        db_accounts.user_admin_update("31777032", {"contacto": "+542254111111"}, actor="mesa.uno")
        por_campo = {c["field"]: c for c in self._ficha("31777032").json()["items"]}
        self.assertEqual(self._restore("31777032", por_campo["nombre"]["id"], usuario="bea.diaz").status_code, 200)
        self.assertEqual(self._restore("31777032", por_campo["contacto"]["id"], usuario="bea.diaz").status_code, 200)
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "María")
        self.assertEqual(db_accounts.get_user("31777032").get("contacto"), "+542254000099")
        self.assertEqual(len(self._ficha("31777032").json()["items"]), 4)

    def test_another_persons_change_is_not_restorable_here(self):
        self._person("31777033")
        otro = self._person("31777034")
        self._edit(otro, {"nombre": "Marta"})
        ajeno = db_patient_changes.history("31777034")[0]
        self.assertEqual(self._restore("31777033", ajeno["id"]).status_code, 404)
        self.assertEqual(db_booking.get_booking_request(otro).get("nombre"), "Marta")

    def test_a_doctor_who_does_not_see_the_turno_cannot_restore_it(self):
        sid = self._person("31777035")
        self._edit(sid, {"nombre": "Mariana"})
        cid = self._ficha("31777035").json()["items"][0]["id"]
        r = self._restore("31777035", cid, rol="medico", usuario="dr.ajeno")
        self.assertIn(r.status_code, (403, 404), r.text)
        self.assertEqual(db_booking.get_booking_request(sid).get("nombre"), "Mariana")

    def test_an_unknown_patient_is_a_404_and_reading_leaves_an_access_row(self):
        from app.core import db
        self.assertEqual(self._ficha("31777099").status_code, 404)
        self._person("31777036")
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM clinical_access_log")
            antes = cur.fetchone()["n"]
        self.assertEqual(self._ficha("31777036").status_code, 200)
        with db._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM clinical_access_log")
            self.assertGreater(cur.fetchone()["n"], antes)


def _db_cursor():
    from contextlib import contextmanager
    from app.core import db

    @contextmanager
    def cm():
        with db._connect() as conn, conn.cursor() as cur:
            yield cur
    return cm()


if __name__ == "__main__":
    unittest.main()
