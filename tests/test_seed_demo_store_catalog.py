"""test_seed_demo_store_catalog.py — the database statements of scripts/seed_demo_all.py: the demo catalog overlay, zoonosis and the featured doctor's day.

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

_db, setUpModule, tearDownModule = base.per_module("sana_turnos_test_seed_demo_store_catalog")


class TestDemoCatalogOverlay(_Base):
    """The demo's own catalog overlay (2026-11-10, plan slice 1): the demo
    service open every day 8-20 and symptom capture on for the demo doctor —
    written by the seed, always rebuilt from the pack, idempotent."""

    def test_the_seed_writes_the_overlay_and_the_docs_validate(self):
        from app.patient_web import catalog
        sd.seed(force=True)
        svc = db_catalog.catalog_get("servicios", sd._SERVICIO_DEMO)
        med = db_catalog.catalog_get("medicos", sd._MEDICO_DESTACADO)
        self.assertIsNotNone(svc, "the demo service has its overlay row")
        self.assertIsNotNone(med, "the demo doctor has his overlay row")
        self.assertEqual(svc["doc"]["agenda"], sd._AGENDA_DEMO)
        self.assertEqual(svc["doc"]["horario"], sd._HORARIO_DEMO)
        self.assertIs(med["doc"].get("entrevista_habilitada"), True)
        for tipo, fila in (("servicios", svc), ("medicos", med)):
            _norm, err = catalog.validate(tipo, fila["doc"], is_new=False)
            self.assertIsNone(err, tipo)

    def test_the_overlay_follows_the_pack(self):
        from app.patient_web import catalog
        sd._asegurar_catalogo_demo()
        reales = [dict(it) for it in catalog.base_items("servicios")
                  if it.get(catalog.id_key("servicios")) == sd._SERVICIO_DEMO]
        self.assertEqual(len(reales), 1)
        orig = catalog.base_items
        editados = [dict(reales[0], nombre="Nuevo nombre del pack")]

        def fake_base(tipo):
            return editados if tipo == "servicios" else orig(tipo)

        with mock.patch.object(catalog, "base_items", side_effect=fake_base):
            self.assertTrue(sd._asegurar_catalogo_demo())
        fila = db_catalog.catalog_get("servicios", sd._SERVICIO_DEMO)
        self.assertEqual(fila["doc"]["nombre"], "Nuevo nombre del pack")
        self.assertEqual(fila["doc"]["agenda"], sd._AGENDA_DEMO,
                         "the demo's own edits survive a pack change")
        sd._asegurar_catalogo_demo()  # leave the row as the pack has it

    def test_a_second_pass_writes_nothing(self):
        sd._asegurar_catalogo_demo()
        with mock.patch.object(sd.db_catalog, "catalog_upsert") as up:
            self.assertFalse(sd._asegurar_catalogo_demo())
        up.assert_not_called()

    def test_a_doctor_overlay_on_an_unknown_center_goes_back_to_the_pack(self):
        # The live demo kept Carlos Wu on Pinamar's «caps-sur» from a
        # September edit: the panel showed «Centro sin nombre».
        from app.patient_web import catalog
        medico = next(m for m in catalog.base_items("medicos")
                      if m.get("id") != sd._MEDICO_DESTACADO and m.get("centro"))
        viejo = dict(medico, centro="caps-sur",
                     centros=[{"centro": "caps-sur", "franjas": [], "excepciones": []}])
        db_catalog.catalog_upsert("medicos", medico["id"], viejo)
        solo_panel = {"id": "panel-only-doc", "centro": "caps-sur"}
        db_catalog.catalog_upsert("medicos", "panel-only-doc", solo_panel)
        catalog.invalidate()
        self.addCleanup(db_catalog.catalog_delete_row, "medicos", "panel-only-doc")
        self.assertTrue(sd._asegurar_catalogo_demo())
        self.assertIsNone(db_catalog.catalog_get("medicos", medico["id"]),
                          "the stale overlay is dropped; the pack's row shows again")
        self.assertIsNotNone(db_catalog.catalog_get("medicos", "panel-only-doc"),
                             "a doctor that exists only in the panel is never deleted")
        self.assertIsNotNone(db_catalog.catalog_get("medicos", sd._MEDICO_DESTACADO))

    def test_a_failed_overlay_does_not_stop_the_seed(self):
        with mock.patch.object(sd, "_asegurar_catalogo_demo", side_effect=RuntimeError("catalog down")):
            sd.seed(force=True)
        self.assertTrue(sd.dia_cubierto(), "the day is seeded without the overlay")


class TestZoonosis(_Base):
    """The animals center of the demo: its veterinarian (a catalog overlay),
    its two accounts, the animals of a few patients and their castration
    requests — apart from the hospital's queue, agendas and doctor accounts."""

    ZOO = sd._CENTRO_ZOONOSIS

    def _animal_rows(self):
        return _q("SELECT id, dni, status, center_slug, service_id, appointment_at, attendance, "
                  "assigned_doctor_id, animal FROM booking_requests WHERE animal IS NOT NULL")

    def test_the_seed_gives_the_center_its_animals_and_requests(self):
        sd.seed(force=True)
        animales = _q("SELECT owner_dni, name, species, sex, neutered, neutered_on FROM patient_animals")
        self.assertEqual(len(animales), len(sd._ANIMALES_DEMO))
        suyos = {a["name"]: a for a in animales if a["owner_dni"] == sd.DEMO_PATIENT["dni"]}
        # one cat neutered at the center (dated: her form cannot undo it), one the owner declared
        # neutered (no date: «Corregir» is a real way out), and a dog she can still book for
        self.assertEqual({n: a["neutered"] for n, a in suyos.items()},
                         {"Mishi": True, "Toby": False, "Pelusa": True})
        self.assertIsNotNone(suyos["Mishi"]["neutered_on"])
        self.assertIsNone(suyos["Pelusa"]["neutered_on"])
        self.assertGreater(len({a["owner_dni"] for a in animales}), 4)
        rows = self._animal_rows()
        self.assertGreaterEqual(len(rows), 5)
        self.assertLessEqual(len(rows), 8)
        self.assertEqual({r["center_slug"] for r in rows}, {self.ZOO})
        self.assertLessEqual({r["service_id"] for r in rows}, set(sd._CASTRACION.values()))
        self.assertEqual({r["status"] for r in rows}, {"pendiente", "aprobada"})
        self.assertEqual([r["attendance"] for r in rows].count("presente"), 1)
        hoy = FROZEN.date()   # a Wednesday: a working day of the center
        self.assertTrue([r for r in rows if r["status"] == "aprobada"
                         and r["appointment_at"].astimezone(tz.tzinfo()).date() == hoy])
        for r in rows:
            snap = r["animal"]
            with self.subTest(animal=snap.get("nombre")):
                self.assertEqual(snap["owner_dni"], r["dni"])
                self.assertEqual(_n("patient_animals", "id=%s AND owner_dni=%s",
                                    (snap["animal_id"], r["dni"])), 1)
                ids = [x["id"] for x in snap["respuestas"]]
                # a female is asked about litters and heat, everyone about health
                self.assertEqual(ids, ["cria", "celo", "salud"] if snap["sexo"] == "hembra" else ["salud"])
                self.assertTrue(all(x["pregunta"] and x["respuesta"] for x in snap["respuestas"]))
                if r["status"] == "aprobada":
                    self.assertEqual(r["assigned_doctor_id"], sd._VETERINARIA_ID)
                    self.assertIn(r["appointment_at"].astimezone(tz.tzinfo()).isoweekday(), range(1, 6))
                else:
                    self.assertIsNone(r["assigned_doctor_id"])
        self.assertGreater(len({x["respuesta"] for r in rows for x in r["animal"]["respuestas"]}), 3)

    def test_a_reseed_leaves_the_same_animals_and_requests_once(self):
        def content():
            return (_content("patient_animals", ("owner_dni", "name", "species", "breed", "sex",
                                                 "birth_year", "neutered", "neutered_on")),
                    _content("booking_requests", ("dni", "status", "service_id", "appointment_at",
                                                  "attendance", "assigned_doctor_id"),
                             "animal IS NOT NULL"))
        sd.seed(force=True)
        first = content()
        sd.seed(force=True)
        self.assertEqual(content(), first)
        sd.reset()
        self.assertEqual(content(), first)

    def test_a_day_seeded_before_the_center_gets_its_animals_without_a_reseed(self):
        with mock.patch.object(sd, "_seed_zoonosis", return_value=0):
            sd.seed(force=True)
        self.assertEqual(_n("patient_animals"), 0)
        antes = _n("booking_requests", "animal IS NULL")
        sd.seed()   # the day is covered: only what is missing is added
        self.assertEqual(_n("patient_animals"), len(sd._ANIMALES_DEMO))
        self.assertEqual(_n("booking_requests", "animal IS NULL"), antes)
        con_animal = _n("booking_requests", "animal IS NOT NULL")
        sd.seed()
        self.assertEqual(_n("booking_requests", "animal IS NOT NULL"), con_animal)
        self.assertEqual(_n("patient_animals"), len(sd._ANIMALES_DEMO))

    def test_castrations_alone_never_cover_a_day(self):
        sd._asegurar_catalogo_demo()
        sd._seed_patient_accounts()
        sd._seed_zoonosis()
        self.assertGreater(_n("booking_requests", "animal IS NOT NULL AND status='aprobada'"), 0)
        self.assertFalse(sd.dia_cubierto())
        self.assertFalse(sd.dia_cubierto(FROZEN.date() + timedelta(days=1)))

    def test_the_marked_delete_takes_the_animals_with_their_owners(self):
        sd.seed(force=True)
        _user("70000009", "v" + OTHER)
        _q("INSERT INTO patient_animals (owner_dni, species, name) VALUES ('70000009','perro','Visitante')")
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sd._delete_marked(cur)
            conn.commit()
        self.assertEqual([r["name"] for r in _q("SELECT name FROM patient_animals")], ["Visitante"])
        self.assertEqual(_n("booking_requests", "animal IS NOT NULL"), 0)

    def test_the_veterinarian_is_an_overlay_outside_the_hospitals_seed(self):
        from app.patient_web import catalog
        sd.seed(force=True)
        fila = db_catalog.catalog_get("medicos", sd._VETERINARIA_ID)
        self.assertEqual(fila["doc"], sd._veterinaria_doc())
        self.assertEqual(fila["doc"]["centro"], self.ZOO)
        # her specialty is the pack's, in the cluster of Zoonosis and no other
        self.assertEqual([e.get("cluster") for e in catalog.specialties() if e.get("nombre") == "Veterinaria"],
                         ["zoonosis"])
        self.assertEqual(catalog.doctor_clusters(catalog.doctor_doc(sd._VETERINARIA_ID)), ["zoonosis"])
        with mock.patch.object(sd.db_catalog, "catalog_upsert") as up:
            self.assertFalse(sd._asegurar_catalogo_demo())
        up.assert_not_called()
        # she is no doctor of the hospital's agendas, and no patient of the
        # hospital's seed is booked with her
        self.assertIn(sd._VETERINARIA_ID, [m.get("id") for m in catalog.doctors()])
        self.assertNotIn(sd._VETERINARIA_ID, [m.get("id") for m in sd.AgendaDemo().medicos()])
        self.assertEqual(_n("booking_requests", "assigned_doctor_id=%s AND animal IS NULL",
                            (sd._VETERINARIA_ID,)), 0)
        # the desk of Zoonosis can assign her a castration: she is in the pool of both services,
        # and of no service of the hospital
        from app.modules.turnos import booking_queue
        pool = booking_queue._doctor_pool_by_service()
        for sid in sd._CASTRACION.values():
            self.assertEqual(pool.get(sid), [sd._VETERINARIA_ID], sid)
        suyos = sorted(sid for sid, ids in pool.items() if sd._VETERINARIA_ID in ids)
        self.assertEqual([s for s in suyos if not s.endswith("-zoonosis")], [])

    def test_the_two_accounts_are_the_centers_own_and_keep_their_password(self):
        from app.auth import admin_auth
        from app.core import db_operators
        from app.ops import demo_installation
        sd.seed(force=True)
        zoo, vet = db_operators.operator_get("zoonosis"), db_operators.operator_get("veterinaria")
        self.assertEqual((zoo["rol"], zoo["centros"], zoo["activo"]),
                         ("zoonosis_admin", [self.ZOO], True))
        self.assertEqual((vet["rol"], vet["centros"], vet["medico_id"]),
                         ("medico", [self.ZOO], sd._VETERINARIA_ID))
        # the doctor's first-day onboarding is done: her login opens her day
        self.assertEqual(db_operators.operator_get_public("veterinaria")["cuenta_estado"],
                         "perfil_completo")
        # the demo's links sign both in, with the role their rows hold
        self.assertEqual(demo_installation.zoonosis_access_identity(), ("zoonosis", "zoonosis_admin"))
        self.assertEqual(demo_installation.vet_access_identity(), ("veterinaria", "medico"))
        claves = _q("SELECT username, pass_hash FROM operators WHERE username IN ('zoonosis','veterinaria') "
                    "ORDER BY username")
        # a visitor broke the account: the next seed puts it back, password untouched
        db_operators.operator_update("zoonosis", rol="admisionista", centros=[])
        sd.seed()
        self.assertEqual(db_operators.operator_get("zoonosis")["rol"], "zoonosis_admin")
        self.assertEqual(db_operators.operator_get("zoonosis")["centros"], [self.ZOO])
        self.assertEqual(_q("SELECT username, pass_hash FROM operators WHERE username IN "
                            "('zoonosis','veterinaria') ORDER BY username"), claves)
        self.assertEqual(_n("operators", "username IN ('zoonosis','veterinaria')"), 2)
        # worlds: both accounts are Zoonosis', the hospital's demo admin is not
        admin = {"usuario": demo_installation.demo_user(), "rol": "admin"}
        for who in ({"usuario": "zoonosis", "rol": "zoonosis_admin"},
                    {"usuario": "veterinaria", "rol": "medico"}):
            self.assertTrue(admin_auth.is_zoonosis_identity(who), who)
            self.assertEqual(admin_auth.centros_permitidos(who), {self.ZOO})
        self.assertFalse(admin_auth.is_zoonosis_identity(admin))

    def test_the_hospitals_demo_admin_sees_no_animal_and_zoonosis_only_its_own(self):
        from app.admin_panel import admin_animals_router
        from app.auth import admin_auth
        from app.modules.turnos import doctor_appointments
        from app.ops import demo_installation
        sd.seed(force=True)
        admin = {"usuario": demo_installation.demo_user(), "rol": "admin"}
        zoo = {"usuario": "zoonosis", "rol": "zoonosis_admin"}
        hospital, suyo = admin_auth.centros_permitidos(admin), admin_auth.centros_permitidos(zoo)
        self.assertIsNotNone(hospital, "the demo admin is not the installation owner")
        rows = _q("SELECT center_slug, animal, dni FROM booking_requests")
        del_hospital = [r for r in rows if (r["center_slug"] or "") in hospital]
        de_zoonosis = [r for r in rows if (r["center_slug"] or "") in suyo]
        self.assertTrue(del_hospital)
        self.assertEqual([r for r in del_hospital if r["animal"]], [])
        self.assertTrue(de_zoonosis)
        self.assertEqual([r for r in de_zoonosis if not r["animal"]], [])
        self.assertEqual(len(del_hospital) + len(de_zoonosis), len(rows))
        self.assertFalse(admin_animals_router._sees_animals(admin))
        self.assertTrue(admin_animals_router._sees_animals(zoo))
        # an owner who only dealt with Zoonosis is nobody to the hospital... but
        # every owner here is a patient of the hospital too: both worlds know them
        self.assertFalse(admin_auth.zoo_blocks_patient(zoo, de_zoonosis[0]["dni"]))
        # the veterinarian's own day holds the approved castrations still to come
        doc = db_catalog.catalog_get("medicos", sd._VETERINARIA_ID)["doc"]
        propios = doctor_appointments.appointments_of(sd._VETERINARIA_ID, doc["nombre"],
                                                      desde=FROZEN)
        self.assertTrue(propios)
        self.assertTrue(all(r.get("animal") for r in propios))


class TestFeaturedAllDay(_Base):
    """The walkthrough never closes for the day (2026-11-10, plan slice 1):
    the featured patient always has a same-day appointment with the demo
    doctor after the current hour, plus a second approved one days out."""

    def _sofia_hoy(self):
        return _q("SELECT id, appointment_at, status, cancelled_at, assigned_doctor_id "
                  "FROM booking_requests WHERE dni=%s AND assigned_doctor_id=%s "
                  "AND (appointment_at AT TIME ZONE %s)::date = %s",
                  (sd.DEMO_PATIENT["dni"], sd._MEDICO_DESTACADO, tz.tz_name(), FROZEN.date()))

    def test_the_seed_leaves_her_day_open(self):
        sd.seed(force=True)
        hoy = self._sofia_hoy()
        self.assertEqual(len(hoy), 1)
        self.assertEqual(hoy[0]["status"], "aprobada")
        self.assertIsNone(hoy[0]["cancelled_at"])
        self.assertGreater(hoy[0]["appointment_at"], FROZEN)
        futuros = _q("SELECT count(*) AS n FROM booking_requests WHERE dni=%s "
                     "AND status='aprobada' AND appointment_at > %s AND cancelled_at IS NULL",
                     (sd.DEMO_PATIENT["dni"], FROZEN))[0]["n"]
        self.assertGreaterEqual(futuros, 2, "her account always has a future visit")

    def test_a_lapsed_slot_moves_to_the_next_free_agenda_slot(self):
        sd.seed(force=True)
        row = self._sofia_hoy()[0]
        _q("UPDATE booking_requests SET appointment_at=%s WHERE id=%s",
           (FROZEN - timedelta(hours=1), row["id"]))
        self.assertTrue(sd._asegurar_turno_destacado())
        moved = _q("SELECT appointment_at, status FROM booking_requests WHERE id=%s",
                   (row["id"],))[0]
        cuando = moved["appointment_at"].astimezone(tz.tzinfo())
        self.assertEqual(moved["status"], "aprobada")
        self.assertGreaterEqual(cuando, FROZEN + timedelta(minutes=10))
        self.assertEqual((cuando.hour * 60 + cuando.minute) % sd._AGENDA_DEMO["cada_min"], 0,
                         "an agenda slot")
        self.assertGreaterEqual(cuando.strftime("%H:%M"), "08:00")
        self.assertLess(cuando.strftime("%H:%M"), "20:00")

    def _mover(self, sid, cuando):
        """Put her appointment on that slot, parking whoever holds it (the
        UNIQUE (doctor, slot) index is exactly what the move would trip)."""
        _q("UPDATE booking_requests SET appointment_at=NULL "
           "WHERE assigned_doctor_id=%s AND appointment_at=%s AND id<>%s",
           (sd._MEDICO_DESTACADO, cuando, sid))
        _q("UPDATE booking_requests SET appointment_at=%s WHERE id=%s", (cuando, sid))

    def test_a_cancelled_appointment_is_restored_in_place(self):
        sd.seed(force=True)
        hoy = self._sofia_hoy()[0]
        # late in the day, with free slots before it: «in place» is her own
        # slot, not the first free one after the clock
        tarde = FROZEN.replace(hour=18, minute=20, second=0)
        self._mover(hoy["id"], tarde)
        hoy = dict(hoy, appointment_at=tarde)
        cardio = _q("SELECT id, appointment_at FROM booking_requests WHERE dni=%s "
                    "AND assigned_doctor_id='ruiz-sergio' AND appointment_at > %s",
                    (sd.DEMO_PATIENT["dni"], FROZEN))
        self.assertEqual(len(cardio), 1, "her second future visit, days out")
        # cancelled by an earlier visitor: a fresh cancel is left alone (round 31)
        _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id IN (%s,%s)",
           (FROZEN - timedelta(hours=1), hoy["id"], cardio[0]["id"]))
        self.assertTrue(sd._asegurar_turno_destacado())
        for antes in (hoy, cardio[0]):
            after = _q("SELECT appointment_at, status, cancelled_at FROM booking_requests "
                       "WHERE id=%s", (antes["id"],))[0]
            self.assertEqual((after["status"], after["cancelled_at"]), ("aprobada", None))
            self.assertEqual(after["appointment_at"], antes["appointment_at"])

    def test_after_the_last_slot_she_stays_on_todays_list(self):
        # once the day's agenda is over she is neither moved to tomorrow (the
        # doctor lands on «Hoy») nor given a slot outside the agenda (decision
        # 2026-11-08): the appointment stays where it was, approved
        sd.seed(force=True)
        row = self._sofia_hoy()[0]
        noche = FROZEN.replace(hour=19, minute=50)
        ultimo = FROZEN.replace(hour=19, minute=40, second=0)
        self._mover(row["id"], ultimo)
        with mock.patch.object(sd, "_now", lambda: noche):
            self.assertFalse(sd._asegurar_turno_destacado(), "nothing to write")
            _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id=%s",
               (noche - timedelta(hours=1), row["id"]))
            self.assertTrue(sd._asegurar_turno_destacado())
        after = _q("SELECT appointment_at, status, cancelled_at FROM booking_requests WHERE id=%s",
                   (row["id"],))[0]
        self.assertEqual((after["status"], after["cancelled_at"]), ("aprobada", None))
        self.assertEqual(after["appointment_at"], ultimo)

    def test_an_evening_seed_keeps_her_on_todays_list_inside_the_agenda(self):
        noche = FROZEN.replace(hour=21, minute=30)
        with mock.patch.object(sd, "_now", lambda: noche):
            sd.seed(force=True)
        hoy = self._sofia_hoy()
        self.assertEqual(len(hoy), 1)
        hora = hoy[0]["appointment_at"].astimezone(tz.tzinfo()).strftime("%H:%M")
        self.assertLess(hora, sd._AGENDA_DEMO["hasta"])
        self.assertGreaterEqual(hora, sd._AGENDA_DEMO["desde"])
        futuros = _q("SELECT count(*) AS n FROM booking_requests WHERE dni=%s "
                     "AND status='aprobada' AND appointment_at > %s",
                     (sd.DEMO_PATIENT["dni"], noche))[0]["n"]
        self.assertEqual(futuros, 1, "her account still has a future visit to cancel")

    def test_a_taken_slot_of_another_service_does_not_stop_todays_repair(self):
        # each row is its own transaction: her cardiology visit cannot come
        # back (somebody holds its slot now), today's still does
        sd.seed(force=True)
        hoy = self._sofia_hoy()[0]
        cardio = _q("SELECT id, appointment_at FROM booking_requests WHERE dni=%s "
                    "AND assigned_doctor_id='ruiz-sergio' AND appointment_at > %s",
                    (sd.DEMO_PATIENT["dni"], FROZEN))[0]
        _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id IN (%s,%s)",
           (FROZEN - timedelta(hours=1), hoy["id"], cardio["id"]))
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, assigned_doctor_id, "
           "appointment_at) VALUES ('70010000',%s,'cardiologia-sampleton-hospital','aprobada',"
           "'ruiz-sergio',%s)", ("p" + OTHER, cardio["appointment_at"]))
        self.assertTrue(sd._asegurar_turno_destacado())
        estados = {r["id"]: r["status"] for r in _q(
            "SELECT id, status FROM booking_requests WHERE id IN (%s,%s)", (hoy["id"], cardio["id"]))}
        self.assertEqual(estados, {hoy["id"]: "aprobada", cardio["id"]: "cancelada"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
