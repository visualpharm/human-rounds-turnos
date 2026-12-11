"""test_seed_demo_store_agendas.py — the database statements of scripts/seed_demo_all.py: the seed inside the agendas and the booked agendas, who each service admits, the order holders, the site traffic.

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

import _clock  # noqa: E402
import _env  # noqa: E402,F401
import _seed_demo_base as base  # noqa: E402
from _seed_demo_base import (  # noqa: E402,F401
    FROZEN, MARCA, OTHER, STATE, _Base, _content, _interview, _n, _q, _request, _user, _waitlist, _wipe,
)
from app.core import db, tz  # noqa: E402,F401
from app.core import db_catalog  # noqa: E402,F401
import scripts.seed_demo_all as sd  # noqa: E402

_db, setUpModule, tearDownModule = base.per_module("sana_turnos_test_seed_demo_store_agendas")

SUNDAY = datetime(2026, 10, 18, 10, 0, 0, tzinfo=tz.tzinfo())


class TestSeedInsideTheAgenda(_Base):
    """Every appointment the demo seeds with a doctor sits inside that
    doctor's agenda on its day, as the printed day sheet reads it
    (`agenda_print.day_windows`), and no two share a slot: the demo has no
    «Turnos fuera de la agenda» (decision 2026-11-08). The doctors' booked
    agendas included (2026-11-15). It also sits inside the hours of its
    own SERVICE: the demo patient's Cardiología came at 07:00, in the
    ECG's window of the same cardiologist, while the service said
    «8 a 12» (15.11)."""

    agendas = True

    def _outside(self, ahora=None):
        from app.modules.turnos import agenda_print
        hoy = (ahora or FROZEN).replace(hour=0, minute=0, second=0, microsecond=0)
        from app.patient_web import catalog
        medicos = {m.get("id"): m for m in catalog.doctors() or []}
        servicios = {s.get("id"): s for s in catalog.services() or []}

        def en_servicio(sid, cuando, hora):
            agenda = (servicios.get(sid) or {}).get("agenda") or {}
            bandas = agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])
            if not bandas:
                return True
            semana = cuando.isoweekday() % 7
            return any(semana in b["dias"] and b["desde"] <= hora < b["hasta"] for b in bandas)

        # the demo doctor's own today follows the clock, not the agenda
        # (test_the_day_follows_the_clock_at_any_hour); the walkthrough
        # patient's slot there is still an agenda slot
        rows = _q("SELECT id, status, service_id, assigned_doctor_id AS medico, appointment_at "
                  "FROM booking_requests "
                  "WHERE contact LIKE %s AND assigned_doctor_id IS NOT NULL AND appointment_at IS NOT NULL "
                  "AND NOT (assigned_doctor_id = %s AND dni <> %s AND status = 'aprobada' "
                  "AND appointment_at >= %s AND appointment_at < %s)",
                  ("%" + MARCA, sd._MEDICO_DESTACADO, sd.DEMO_PATIENT["dni"], hoy,
                   hoy + timedelta(days=1)))
        self.assertGreater(len(rows), 50)
        fuera, ocupados, dobles = [], set(), []
        for r in rows:
            cuando = r["appointment_at"].astimezone(tz.tzinfo())
            hora = cuando.strftime("%H:%M")
            ventanas = agenda_print.day_windows(medicos.get(r["medico"]), cuando.date())
            if not any(v["desde"] <= hora < v["hasta"] for v in ventanas) \
                    or not en_servicio(r["service_id"], cuando, hora):
                fuera.append((r["medico"], r["service_id"], cuando.isoformat(), r["status"]))
            if r["status"] == "aprobada":
                clave = (r["medico"], cuando)
                if clave in ocupados:
                    dobles.append(clave)
                ocupados.add(clave)
        return fuera, dobles

    def test_a_weekday_seed_sits_inside_every_doctors_agenda(self):
        sd.seed(force=True)
        fuera, dobles = self._outside()
        self.assertEqual(fuera, [])
        self.assertEqual(dobles, [])

    def test_a_sunday_seed_keeps_the_walkthrough_on_sunday(self):
        # 2026-11-08: on a Sunday the demo doctor had no agenda, and Sofía's
        # «tomorrow» appointment landed at 18:02 — the only row of the print
        # sheet off its agenda. 2026-11-10: the demo service works EVERY day
        # (8-20, the seed's own overlay), so Sunday keeps a same-day slot for
        # her too, plus her second future appointment elsewhere.
        with mock.patch.object(sd, "_now", lambda: SUNDAY):
            sd.seed(force=True)
            fuera, dobles = self._outside(SUNDAY)
        self.assertEqual(fuera, [])
        self.assertEqual(dobles, [])
        proximos = _q("SELECT appointment_at FROM booking_requests WHERE dni=%s AND appointment_at > %s",
                      (sd.DEMO_PATIENT["dni"], SUNDAY))
        self.assertEqual(len(proximos), 2)
        dias = sorted(r["appointment_at"].astimezone(tz.tzinfo()).date() for r in proximos)
        self.assertEqual(dias[0], SUNDAY.date(), "the same-day walkthrough exists on a Sunday too")
        self.assertGreater(dias[-1], SUNDAY.date())

    def test_a_sunday_seed_does_not_cover_monday(self):
        """09.11: a Sunday seed once left Sofía's next visit as Monday's only
        row, and both «day already seeded» checks took it for Monday's queue —
        the Monday refresh skipped the reseed and the queue stayed empty. Her
        appointments sit on Sunday itself and days out now, but the guard this
        test pins is the same one: a day is covered only by its own QUEUE."""
        from app.ops import demo_refresh_store
        lunes = SUNDAY.date() + timedelta(days=1)
        with mock.patch.object(sd, "_now", lambda: SUNDAY):
            sd.seed(force=True)
        sofia = _q("SELECT count(*) AS n FROM booking_requests WHERE dni=%s "
                   "AND (appointment_at AT TIME ZONE %s)::date = %s",
                   (sd.DEMO_PATIENT["dni"], tz.tz_name(), SUNDAY.date()))[0]["n"]
        self.assertEqual(sofia, 1, "her same-day walkthrough is ON Sunday")
        self.assertFalse(sd.dia_cubierto(lunes))
        self.assertFalse(demo_refresh_store.day_already_seeded(lunes))
        self.assertEqual(demo_refresh_store.day_queue_size(lunes), 0)
        self.assertTrue(sd.dia_cubierto(SUNDAY.date()))
        self.assertTrue(demo_refresh_store.day_already_seeded(SUNDAY.date()))
        self.assertGreater(demo_refresh_store.day_queue_size(SUNDAY.date()), 0)

    def _hoy_por_servicio(self, dia):
        rows = _q("SELECT service_id, count(*) AS n FROM booking_requests WHERE contact LIKE %s "
                  "AND (appointment_at AT TIME ZONE %s)::date = %s GROUP BY service_id",
                  ("%" + MARCA, tz.tz_name(), dia))
        return {r["service_id"]: r["n"] for r in rows}

    def test_a_service_open_monday_to_friday_has_no_appointments_on_a_sunday(self):
        """Laboratorio and Radiografía have no agenda; their horario is
        «Lunes a viernes». A Sunday's day view had both, with patients
        (08.11) — a service without hours that day gets no appointment."""
        with mock.patch.object(sd, "_now", lambda: SUNDAY):
            sd.seed(force=True)
        domingo = self._hoy_por_servicio(SUNDAY.date())
        self.assertNotIn("laboratorio-anexo", domingo)
        self.assertNotIn("radiografia-anexo", domingo)
        self.assertTrue(domingo, "a Sunday of the demo has doctors at work")

    def test_the_same_services_are_there_on_a_weekday(self):
        sd.seed(force=True)
        miercoles = self._hoy_por_servicio(FROZEN.date())
        self.assertIn("laboratorio-anexo", miercoles)
        self.assertIn("radiografia-anexo", miercoles)


class TestAgendasBooked(_Base):
    """2026-11-15: the demo read as dead — 12 appointments on 8 552 slots of
    the next two weeks, one doctor of 68 with an occupancy, every report
    point at zero. Every doctor's agenda is booked now: its own share of
    30-65 % of the next 14 days, eight weeks of past visits, never a full
    day, each slot at the center whose window it falls in."""

    agendas = True
    # The agenda's rows by DNI: their contact is a phone as often as a mail.
    _AGENDA = [p["dni"] for p in sd._pacientes_agenda()]

    def _futuros(self):
        from app.patient_web import catalog
        agendas = sd.AgendaDemo()
        hoy = FROZEN.date()
        rows = _q("SELECT assigned_doctor_id AS medico, appointment_at FROM booking_requests "
                  "WHERE status='aprobada' AND assigned_doctor_id IS NOT NULL "
                  "AND appointment_at > %s", (FROZEN,))
        ocupados = {}
        for r in rows:
            dia = r["appointment_at"].astimezone(tz.tzinfo()).date()
            ocupados[(r["medico"], dia)] = ocupados.get((r["medico"], dia), 0) + 1
        total = turnos = 0
        llenos = []
        for m in catalog.doctors() or []:
            for d in range(1, 15):
                dia = hoy + timedelta(days=d)
                n = len(agendas.horas(m["id"], dia))
                k = ocupados.get((m["id"], dia), 0)
                total += n
                turnos += k
                if n and k >= n:
                    llenos.append((m["id"], dia.isoformat()))
        return turnos, total, llenos

    def test_the_next_two_weeks_are_booked_but_never_full(self):
        sd.seed(force=True)
        turnos, total, llenos = self._futuros()
        self.assertGreater(total, 0)
        self.assertTrue(0.30 <= turnos / total <= 0.65, f"{turnos} of {total}")
        self.assertEqual(llenos, [], "a doctor's day with no free slot left")

    def test_the_last_week_asks_for_no_more_visits_than_the_ones_before(self):
        # The live demo: 3 242 requests made in the current week against
        # ~2 000 in every other — the future agenda was booked in its last days.
        sd.seed(force=True)
        semanas = []
        for k in range(4):
            hasta = FROZEN - timedelta(days=7 * k)
            semanas.append(_n("booking_requests", "dni = ANY(%s) AND created > %s AND created <= %s",
                              (self._AGENDA, hasta - timedelta(days=7), hasta)))
        # 15.11, after the first fix: the last two weeks still ~20 % above
        # (tomorrow booked at 130 %, a past day at 90 %) — level now.
        ultima, previas = semanas[0], semanas[1:]
        self.assertGreater(min(previas), 0)
        self.assertLessEqual(ultima, sum(previas) / len(previas) * 1.1, semanas)
        self.assertEqual(_n("booking_requests", "dni = ANY(%s) AND created > %s",
                            (self._AGENDA, FROZEN)), 0, "a request made in the future")

    def test_the_past_holds_attended_missed_and_cancelled_visits_of_many_doctors(self):
        sd.seed(force=True)
        rows = _q("SELECT status, attendance, assigned_doctor_id AS medico FROM booking_requests "
                  "WHERE dni = ANY(%s) AND appointment_at < %s",
                  (self._AGENDA, FROZEN - timedelta(days=1)))
        estados = {(r["status"], r["attendance"]) for r in rows}
        self.assertIn(("aprobada", "presente"), estados)
        self.assertIn(("aprobada", "ausente"), estados)
        self.assertIn(("cancelada", None), estados)
        self.assertGreater(len({r["medico"] for r in rows if r["medico"]}), 20)

    def test_every_agenda_slot_sits_in_a_window_of_its_own_center(self):
        from app.modules.turnos import doctor_windows
        from app.patient_web import catalog
        sd.seed(force=True)
        servicios = catalog.services() or []
        medicos = {m["id"]: m for m in catalog.doctors() or []}
        ventanas = {}
        fuera = []
        for r in _q("SELECT assigned_doctor_id AS medico, center_slug, appointment_at "
                    "FROM booking_requests WHERE dni = ANY(%s)", (self._AGENDA,)):
            cuando = r["appointment_at"].astimezone(tz.tzinfo())
            clave = (r["medico"], cuando.date())
            if clave not in ventanas:
                fuentes, _ = doctor_windows.sources(medicos[r["medico"]], servicios)
                ventanas[clave] = doctor_windows.windows_of_day(fuentes, cuando.date())
            hora = cuando.strftime("%H:%M")
            if not any(v["centro"] == r["center_slug"] and v["desde"] <= hora < v["hasta"]
                       for v in ventanas[clave]):
                fuera.append((r["medico"], cuando.isoformat(), r["center_slug"]))
        self.assertEqual(fuera[:5], [], f"{len(fuera)} slots outside their center's window")

    def test_a_visitors_booking_keeps_its_slot_through_a_reseed(self):
        sd.seed(force=True)
        fila = _q("SELECT id, assigned_doctor_id AS medico, service_id, appointment_at "
                  "FROM booking_requests WHERE dni = ANY(%s) AND status='aprobada' "
                  "AND appointment_at > %s ORDER BY appointment_at, assigned_doctor_id LIMIT 1",
                  (self._AGENDA, FROZEN))[0]
        # a visitor booked the very slot the seed books: the reseed must go around it
        _q("DELETE FROM booking_requests WHERE id=%s", (fila["id"],))
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, assigned_doctor_id, "
           "appointment_at) VALUES ('70020000', %s, %s, 'aprobada', %s, %s)",
           ("v" + OTHER, fila["service_id"], fila["medico"], fila["appointment_at"]))
        sd.seed(force=True)
        rows = _q("SELECT contact FROM booking_requests WHERE status='aprobada' "
                  "AND assigned_doctor_id=%s AND appointment_at=%s",
                  (fila["medico"], fila["appointment_at"]))
        self.assertEqual([r["contact"] for r in rows], ["v" + OTHER])

    def test_the_demo_doctors_past_patients_answered_their_questionnaires_long_ago_or_never(self):
        # 2026-11-29: «a week ago, some never, some last year» in «My patients»
        sd.seed(force=True)
        hoy = FROZEN.replace(hour=0, minute=0, second=0, microsecond=0)
        filas = _q("SELECT dni, created, request_id FROM interviews"
                   " WHERE doctor_id = %s AND ai_model = 'demo-seed' AND created < %s",
                   (sd._MEDICO_DESTACADO, hoy))
        dias = sorted((FROZEN - f["created"]).days for f in filas)
        self.assertGreater(len(filas), 10)
        self.assertLessEqual(len(filas), sd._ENTREVISTAS_PASADAS_TOPE)
        self.assertTrue(any(d <= 7 for d in dias), dias)
        self.assertTrue(any(8 <= d <= 60 for d in dias), dias)
        self.assertTrue(any(d >= 365 for d in dias), dias)
        self.assertTrue(any(f["request_id"] is None for f in filas))
        pasados = {r["dni"] for r in _q(
            "SELECT dni FROM booking_requests WHERE assigned_doctor_id = %s AND dni = ANY(%s)"
            " AND attendance = 'presente' AND appointment_at < %s",
            (sd._MEDICO_DESTACADO, self._AGENDA, hoy))}
        self.assertLess(len({f["dni"] for f in filas}), len(pasados))  # many never answered
        sd.seed(force=True)
        self.assertEqual(_n("interviews", "doctor_id = %s AND ai_model = 'demo-seed' AND created < %s",
                            (sd._MEDICO_DESTACADO, hoy)), len(filas))  # a reseed replaces them

    def test_the_coming_days_questionnaires_read_at_different_ages(self):
        # 2026-11-29: on a Sunday evening all of Monday's patients read «3 h ago»
        from app.core import db_clinical
        sd.seed(force=True)
        manana = FROZEN.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        filas = _q("SELECT b.id, b.dni FROM booking_requests b WHERE b.assigned_doctor_id = %s"
                   " AND (b.contact LIKE %s OR b.dni = ANY(%s)) AND b.status = 'aprobada' AND b.appointment_at >= %s"
                   " AND NOT EXISTS (SELECT 1 FROM interviews i WHERE i.request_id = b.id)"
                   " ORDER BY b.appointment_at, b.id LIMIT 5",
                   (sd._MEDICO_DESTACADO, "%" + MARCA, self._AGENDA, manana))
        self.assertEqual(len(filas), 5)
        ids = [db_clinical.interview_create(
            doctor_id=sd._MEDICO_DESTACADO, entry_mode="post_booking", request_id=f["id"],
            dni=f["dni"], matched=True)["id"] for f in filas]
        self.assertTrue(sd._repartir_entrevistas_proximas(FROZEN))
        fechas = [r["created"] for r in _q("SELECT created FROM interviews WHERE id = ANY(%s)", (ids,))]
        self.assertTrue(all(c < FROZEN for c in fechas), fechas)
        # the list reads the calendar day: «yesterday» next to «6 h ago»
        self.assertGreaterEqual(len({c.astimezone(tz.tzinfo()).date() for c in fechas}), 2, fechas)
        self.assertFalse(sd._repartir_entrevistas_proximas(FROZEN))  # the dates stay put

    def test_the_agendas_people_differ_in_contact_and_attendance(self):
        # 2026-11-29: every row of «My appointments» showed one envelope and
        # three full bars, people with no past visit included
        from app.modules.turnos import patient_ranking
        agenda = sd._pacientes_agenda()
        tipos = {}
        for p in agenda:
            c = p["contacto"]
            partes = [x.strip() for x in c.split("/")] if c else []
            clave = tuple(sorted("mail" if "@" in x else "tel" for x in partes))
            tipos[clave] = tipos.get(clave, 0) + 1
        n = len(agenda)
        self.assertGreater(tipos.get(("tel",), 0), n * 0.4)  # most a phone
        for clave in (("mail",), ("mail", "tel"), ("tel", "tel"), ()):
            self.assertGreater(tipos.get(clave, 0), 0, (clave, tipos))
        self.assertLess(tipos.get((), 0), n * 0.06)  # a handful nothing
        sd.seed(force=True)
        hoy = FROZEN.replace(hour=0, minute=0, second=0, microsecond=0)
        filas = _q("SELECT dni, status, appointment_at, attendance, confirmation, cancelled_at, created,"
                   " service_id FROM booking_requests WHERE dni = ANY(%s)", (self._AGENDA,))
        por_dni = {}
        for f in filas:
            por_dni.setdefault(f["dni"], []).append(f)
        pasado = {d for d, fs in por_dni.items() if any(f["appointment_at"] < hoy for f in fs)}
        nuevos = [p["dni"] for p in agenda if sd._nuevo_agenda(p) and p["dni"] in por_dni]
        self.assertGreater(len(nuevos), 20)
        self.assertEqual([d for d in nuevos if d in pasado], [], "someone new with a past visit")
        bandas = {}
        for d in pasado:
            rows = [dict(estado=f["status"], turno_dt=f["appointment_at"], asistencia=f["attendance"],
                         confirmacion=f["confirmation"], cancelada_en=f["cancelled_at"],
                         created=f["created"], servicio_id=f["service_id"]) for f in por_dni[d]]
            nivel = patient_ranking.from_requests(rows, FROZEN)["nivel"]
            bandas[nivel] = bandas.get(nivel, 0) + 1
        for nivel in ("good", "warn", "bad"):
            self.assertGreater(bandas.get(nivel, 0), len(pasado) * 0.03, bandas)
        self.assertLess(bandas.get("good", 0), len(pasado) * 0.85, bandas)

    def test_the_demo_doctors_own_patients_differ_in_contact(self):
        # 2026-11-30: every patient of the demo doctor showed a mail, a phone and WhatsApp
        sd.seed(force=True)
        gente = [p["dni"] for p in sd.PACIENTES_TRIAJE] + [p["dni"] for p in sd.PACIENTES]
        filas = _q("SELECT dni, contact FROM booking_requests WHERE dni = ANY(%s)", (gente,))
        cuentas = {r["dni"]: r["contact"] or "" for r in
                   _q("SELECT dni, contact FROM users WHERE dni = ANY(%s)", (gente,))}
        tipos = {}
        for f in filas:
            c = f["contact"] or ""
            clave = ("mail" if "@" in c else "tel" if c else "-", "tel" if cuentas.get(f["dni"]) else "-")
            tipos.setdefault(clave, set()).add(f["dni"])
        self.assertGreater(len(tipos.get(("tel", "tel"), ())), len(gente) * 0.3, tipos.keys())
        for clave in (("mail", "tel"), ("mail", "-")):
            self.assertTrue(tipos.get(clave), (clave, tipos.keys()))
        self.assertEqual(len(tipos.get(("-", "-"), ())), 2, tipos.keys())  # a couple nothing
        antes = _n("booking_requests", "dni = ANY(%s)", (gente,))
        sd.seed(force=True)
        self.assertEqual(_n("booking_requests", "dni = ANY(%s)", (gente,)), antes,
                         "a reseed finds its rows by DNI, not by the contact")

    def test_two_seeds_book_the_same_agendas(self):
        cols = ("dni", "service_id", "center_slug", "status", "assigned_doctor_id",
                "appointment_at", "attendance", "created")
        sd.seed(force=True)
        antes = _content("booking_requests", cols, "dni = ANY(%s)", (self._AGENDA,))
        sd.seed(force=True)
        self.assertGreater(len(antes), 1000)
        self.assertEqual(_content("booking_requests", cols, "dni = ANY(%s)", (self._AGENDA,)), antes)

    def test_tomorrows_agenda_is_not_tomorrows_queue(self):
        from app.ops import demo_refresh_store
        sd.seed(force=True)
        manana = FROZEN.date() + timedelta(days=1)
        self.assertGreater(_n("booking_requests", "dni = ANY(%s)", (self._AGENDA,)), 0)
        self.assertFalse(sd.dia_cubierto(manana))
        self.assertEqual(demo_refresh_store.day_queue_size(manana), 0)

    def test_some_doctors_have_an_account_at_every_stage_and_some_none(self):
        from app.core import db_operators
        from app.patient_web import catalog
        sd.seed(force=True)
        ids = {m["id"] for m in catalog.doctors() or []}
        con = db_operators.operator_doctor_ids() & ids
        self.assertTrue(0 < len(con) < len(ids), f"{len(con)} of {len(ids)}")
        antes = _n("operators")
        sd.seed(force=True)
        self.assertEqual(_n("operators"), antes, "a reseed adds no second account")


class TestPatientsFitTheirService(_Base):
    """2026-11-18: «Pacientes de hoy» on the demo listed men and boys at the
    gynaecologist. Every seeded row — today's queue, the history, the booked
    agendas, the featured patient — passes the product's own rule for who a
    service is for (`site_catalog.service_admits`: the service's age range,
    a children's or adults' service, a women-only or men-only study)."""

    agendas = True

    def test_no_seeded_row_puts_a_patient_in_a_service_not_for_them(self):
        from app.patient_web import catalog, site_catalog
        sd.seed(force=True)
        rows = _q("SELECT service_id, sex, birth_date, appointment_at, created FROM booking_requests "
                  "WHERE contact LIKE %s OR dni = ANY(%s) OR dni = %s",
                  ("%" + MARCA, [p["dni"] for p in sd._pacientes_agenda()], sd.DEMO_PATIENT["dni"]))
        self.assertGreater(len(rows), 1000)
        malos = set()
        for r in rows:
            svc = catalog.service_by_id(r["service_id"])
            if not svc:
                continue
            dia = (r["appointment_at"] or r["created"]).astimezone(tz.tzinfo()).date()
            nac = r["birth_date"]
            if isinstance(nac, str):
                nac = date.fromisoformat(nac[:10])
            edad = None if not nac else dia.year - nac.year - ((dia.month, dia.day) < (nac.month, nac.day))
            if not site_catalog.service_admits(svc, r["sex"], edad):
                malos.add((r["service_id"], r["sex"], edad))
        self.assertEqual(sorted(malos, key=str), [])

    def test_the_rule_itself(self):
        from app.patient_web import site_catalog
        gineco = {"id": "g", "nombre": "Mamografía"}
        pedia = {"id": "p", "nombre": "Pediatría", "edad": {"max": 15}}
        mayor = {"id": "m", "nombre": "Adulto mayor", "edad": {"min": 60}}
        self.assertFalse(site_catalog.service_admits(gineco, "M", 40))
        self.assertTrue(site_catalog.service_admits(gineco, "F", 40))
        self.assertFalse(site_catalog.service_admits(pedia, "F", 40))
        self.assertTrue(site_catalog.service_admits(pedia, "M", 7))
        self.assertFalse(site_catalog.service_admits(mayor, "M", 40))
        self.assertTrue(site_catalog.service_admits(mayor, "F", 72))
        # no age is both a child and an adult: 15 is pediatrics' last year
        self.assertTrue(site_catalog.service_admits(pedia, "F", 15))
        self.assertFalse(site_catalog.service_admits(gineco, "F", 15))
        self.assertTrue(site_catalog.service_admits(gineco, "F", 16))


class TestOrderHolders(_Base):
    """A row that carries a sample order image belongs to the person ON the
    image (2026-11-10, plan slice 1): the panel shows the image beside its
    reading, so the two must agree — the row, the AI reading and the account
    all name the same person."""

    def test_every_order_row_names_its_own_holder(self):
        sd.seed(force=True)
        rows = _q("SELECT referral_path, first_name, last_name, dni, birth_date, sex, ai_json "
                  "FROM booking_requests WHERE contact LIKE %s AND referral_path IS NOT NULL",
                  ("%" + MARCA,))
        self.assertGreater(len(rows), 40)
        con_titular = 0
        for r in rows:
            fname = os.path.basename(r["referral_path"])
            titular = sd._ORDEN_HOLDERS.get(fname)
            if titular is None:
                continue  # wrong-document rows belong to nobody on the image
            con_titular += 1
            self.assertEqual((r["first_name"], r["last_name"], r["dni"], r["birth_date"], r["sex"]),
                             (titular["nombre"], titular["apellido"], titular["dni"],
                              titular["nacimiento"], titular["sexo"]), fname)
            campos = r["ai_json"]["campos"]
            self.assertEqual(campos["paciente"]["valor"],
                             f"{titular['nombre']} {titular['apellido']}", fname)
            self.assertEqual(campos["dni"]["valor"], titular.get("dni_orden"), fname)
            user = _q("SELECT first_name, last_name FROM users WHERE dni=%s", (titular["dni"],))
            self.assertEqual(len(user), 1, fname)
        self.assertGreater(con_titular, 5, "the sample orders that name a person all match her")

    def test_a_holder_who_is_a_seed_patient_is_that_one_person(self):
        # two sample orders name the seed's own first patients: «Pacientes»
        # must not list two Camila Fernandez with one email
        self.assertEqual(len(sd._ORDEN_HOLDERS) - len(sd._ORDEN_HOLDERS_NUEVOS), 2)
        camila = sd._ORDEN_HOLDERS["bad-handwriting-cardiologia-1.jpg"]
        self.assertEqual(camila["dni"], sd.PACIENTES[0]["dni"])
        self.assertEqual(camila["contacto"], sd.PACIENTES[0]["contacto"])
        self.assertEqual(sd.PACIENTES[0]["nacimiento"], date(1990, 6, 5),
                         "the patient has the birth date the image prints")
        self.assertEqual(sd._ORDEN_HOLDERS["bad-handwriting-laboratorio-2.jpg"]["dni"],
                         sd.PACIENTES[1]["dni"])
        sd.seed(force=True)
        repetidos = _q("SELECT first_name, last_name, count(*) AS n FROM users WHERE email LIKE %s "
                       "GROUP BY first_name, last_name HAVING count(*) > 1", ("%" + MARCA,))
        self.assertEqual(repetidos, [])
        mails = _q("SELECT email, count(*) AS n FROM users WHERE email LIKE %s "
                   "GROUP BY email HAVING count(*) > 1", ("%" + MARCA,))
        self.assertEqual(mails, [])

    def test_a_missing_sample_image_gives_its_holder_one_row_per_service(self):
        # an order that cannot be attached must not hand the service's whole
        # day to the image's holder: one try per service
        intentos = []

        def sin_imagen(_cur, sid, *_resto):
            intentos.append(sid)
            return False

        with mock.patch.object(sd, "_adjuntar_orden", side_effect=sin_imagen):
            sd.seed(force=True)
        rows = _q("SELECT service_id, count(*) AS n FROM booking_requests WHERE id = ANY(%s) "
                  "AND (appointment_at AT TIME ZONE %s)::date = %s GROUP BY service_id",
                  (intentos, tz.tz_name(), FROZEN.date()))
        self.assertTrue(rows, "today's queue did try to attach an order")
        self.assertEqual([r for r in rows if r["n"] > 1], [])

    def test_a_reading_without_a_printed_dni_closes_on_the_name(self):
        # english-referral prints no DNI of its own: the reading says the NAME
        # matches — the exact phrase the real reader uses (ai_referral.py)
        perfil = next(p for p in sd._ORDENES if p["fname"] == "english-referral-1.jpg")
        blob = sd._ai_json_orden(perfil, sd.PACIENTES[0], 2)
        self.assertEqual(blob["campos"]["paciente"]["valor"], "John Miller")
        self.assertIsNone(blob["campos"]["dni"]["valor"])
        self.assertIn("el nombre del paciente coincide", blob["resumen"])
        self.assertNotIn("DNI coincide", blob["resumen"])
        # and a handwritten order with no DNI still names its holder, not the
        # patient the caller passed in
        perfil = next(p for p in sd._ORDENES if p["fname"] == "bad-handwriting-cardiologia-1.jpg")
        blob = sd._ai_json_orden(perfil, sd.PACIENTES[0], 3)
        self.assertEqual(blob["campos"]["paciente"]["valor"], "Camila Fernández")
        self.assertIsNone(blob["campos"]["dni"]["valor"])


class TestSiteTraffic(_Base):
    """«Visitas» showed 6 visits in 30 days next to a thousand patients with
    an appointment: the seed wrote no anonymous visit stream at all."""

    def test_the_report_sees_daily_visits_and_a_funnel_down_to_done(self):
        from app.modules.turnos import analytics_report
        sd.seed(force=True)
        _clock.freeze(self, FROZEN)
        rep = analytics_report.payload(30)
        self.assertGreaterEqual(rep["visitas"], 30 * sd._TRAFICO_MIN_VISITAS * 0.9)
        dias_sin = [d["day"] for d in rep["serie"][:-1] if d["visitas"] == 0]
        self.assertEqual(dias_sin, [], "a past day without visits")
        n = {p["paso"]: p["n"] for p in rep["embudo"]}
        camino = [n[k] for k in ("visit", "profile", "slots_shown", "submit", "done")]
        self.assertEqual(camino, sorted(camino, reverse=True), rep["embudo"])
        self.assertGreater(n["search"], 0)
        self.assertGreater(n["done"], 0)
        self.assertLess(n["done"], n["visit"] / 3)

    def test_a_reseed_replaces_the_stream_and_keeps_real_events(self):
        _q("INSERT INTO analytics_events (id, ts, type, route, jid) VALUES ('0190000000000abcdef0123', now(), "
           "'page_view', '/', 'demo0k2x9q1z7a')")
        self.addCleanup(_q, "DELETE FROM analytics_events WHERE id = %s", ("0190000000000abcdef0123",))
        sd.seed(force=True)
        antes = _n("analytics_events")
        # The export pages on ids that sort by time: the seed keeps that contract.
        self.assertEqual(_n("analytics_events", "id !~ '^[0-9a-f]{23}$'"), 0)
        self.assertEqual(_n("analytics_events", "ts > now() + interval '1 minute'"), 0)
        sd.seed(force=True)
        self.assertEqual(_n("analytics_events"), antes, "the second seed doubled the visits")
        self.assertEqual(_n("analytics_events", "id = %s", ("0190000000000abcdef0123",)), 1,
                         "a real visitor's event is never deleted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
