"""test_seed_demo_store_triage.py — the database statements of scripts/seed_demo_all.py: the showcase triage patients and the pending requests' freshness.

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

_db, setUpModule, tearDownModule = base.per_module("sana_turnos_test_seed_demo_store_triage")


class TestTriagePatients(_Base):
    """The demo doctor's day shows several patients who already answered the
    pre-consult questionnaire, from «go to the emergency room» to a planned
    control (2026-11-27), and the model reads each questionnaire once per
    version, not once per reseed."""

    def _de_hoy(self):
        dnis = [p["dni"] for p in sd.PACIENTES_TRIAJE]
        return _q("SELECT b.id, b.dni, b.status, b.appointment_at, i.id AS iv, i.status AS iv_status, "
                  "i.triage, i.brief, i.ai_model, i.session_key "
                  "FROM booking_requests b LEFT JOIN interviews i ON i.request_id = b.id "
                  "WHERE b.dni = ANY(%s) AND b.assigned_doctor_id=%s "
                  "AND (b.appointment_at AT TIME ZONE %s)::date = %s ORDER BY b.dni",
                  (dnis, sd._MEDICO_DESTACADO, tz.tz_name(), FROZEN.date()))

    def test_each_has_one_appointment_today_and_a_finished_questionnaire(self):
        sd.seed(force=True)
        filas = self._de_hoy()
        self.assertEqual([f["dni"] for f in filas], sorted(p["dni"] for p in sd.PACIENTES_TRIAJE))
        self.assertGreaterEqual(len(filas), 4)
        for f in filas:
            self.assertEqual((f["status"], f["iv_status"]), ("aprobada", "done"), f["dni"])
            self.assertTrue(f["triage"], f["dni"])
            self.assertTrue(f["brief"], f["dni"])
        self.assertEqual(len({f["appointment_at"] for f in filas}), len(filas), "one slot each")
        triaje = {f["dni"]: f["triage"] for f in filas}
        # the deterministic floor of the red-flag rules, whatever the model says
        self.assertEqual(triaje[sd.PACIENTES_TRIAJE[0]["dni"]], "ROJO")
        self.assertEqual(triaje[sd.PACIENTES_TRIAJE[1]["dni"]], "NARANJA")

    def _primeros_del_dia(self, dia, n):
        """Who holds the demo doctor's first `n` appointments of `dia`."""
        return [f["dni"] for f in _q(
            "SELECT dni FROM booking_requests WHERE assigned_doctor_id=%s AND status='aprobada' "
            "AND (appointment_at AT TIME ZONE %s)::date = %s ORDER BY appointment_at LIMIT %s",
            (sd._MEDICO_DESTACADO, tz.tz_name(), dia, n))]

    def test_they_open_the_doctors_day_when_the_seed_runs_before_it(self):
        # the day list is ordered by hour: a night reseed leaves the five as
        # its first rows; during the day they sit around the clock
        # (test_the_day_reads_as_a_working_day_against_the_clock)
        dnis = sorted(p["dni"] for p in sd.PACIENTES_TRIAJE)
        noche = FROZEN.replace(hour=0, minute=5)
        with mock.patch.object(sd, "_now", lambda: noche):
            sd.seed(force=True)
        # the walkthrough patient keeps its own slot ahead of the clock
        primeros = [d for d in self._primeros_del_dia(FROZEN.date(), len(dnis) + 1)
                    if d != sd.DEMO_PATIENT["dni"]][:len(dnis)]
        self.assertEqual(sorted(primeros), dnis)

    def test_a_cancelled_one_whose_hour_passed_comes_back_on_its_own_slot(self):
        sd.seed(force=True)
        uno = self._de_hoy()[0]
        self.assertLess(uno["appointment_at"], FROZEN)
        _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id=%s",
           (FROZEN - timedelta(hours=1), uno["id"]))
        self.assertTrue(sd._asegurar_turno_destacado())
        fila = {f["id"]: f for f in self._de_hoy()}[uno["id"]]
        self.assertEqual((fila["status"], fila["appointment_at"]), ("aprobada", uno["appointment_at"]))

    def test_they_are_fictional_marked_accounts_that_a_reseed_replaces(self):
        sd.seed(force=True)
        sd.seed(force=True)
        self.assertEqual(len(self._de_hoy()), len(sd.PACIENTES_TRIAJE))
        for pac in sd.PACIENTES_TRIAJE:
            self.assertTrue(pac["contacto"].endswith(MARCA))
            self.assertEqual(_n("interviews", "dni=%s", (pac["dni"],)), 1)
            self.assertEqual(_n("users", "dni=%s", (pac["dni"],)), 1)

    def _llegadas(self):
        """{dni: (entry_mode, created)} of the triage patients' questionnaires."""
        return {f["dni"]: (f["entry_mode"], f["created"]) for f in _q(
            "SELECT dni, entry_mode, created FROM interviews WHERE dni = ANY(%s)",
            ([p["dni"] for p in sd.PACIENTES_TRIAJE],))}

    def test_some_arrived_and_wait_one_did_not_and_none_waits_for_hours(self):
        # the day list reads the door-sign scan as the arrival (2026-11-28):
        # seeded at 15:07 on slots of the morning, nobody «waits» since 8
        sd.seed(force=True)
        llegadas = self._llegadas()
        for pac, espera in zip(sd.PACIENTES_TRIAJE, sd._ESPERAS_TRIAJE):
            modo, creado = llegadas[pac["dni"]]
            if espera is None:
                self.assertEqual(modo, "post_booking", pac["dni"])
            else:
                self.assertEqual((modo, creado), ("qr", FROZEN - timedelta(minutes=espera)),
                                 pac["dni"])
        self.assertIn(None, sd._ESPERAS_TRIAJE)
        self.assertGreaterEqual(len({e for e in sd._ESPERAS_TRIAJE if e is not None}), 2)

    def test_the_keep_alive_holds_each_wait_inside_its_margin(self):
        sd.seed(force=True)
        antes = self._llegadas()
        # inside the margin nothing moves
        poco = FROZEN + timedelta(minutes=sd._ESPERA_MARGEN_MIN - 1)
        with mock.patch.object(sd, "_now", lambda: poco):
            sd._asegurar_llegadas_demo()
        self.assertEqual(self._llegadas(), antes)
        mas_tarde = FROZEN + timedelta(minutes=30)
        with mock.patch.object(sd, "_now", lambda: mas_tarde):
            self.assertTrue(sd._asegurar_llegadas_demo())
        ahora = self._llegadas()
        for pac, espera in zip(sd.PACIENTES_TRIAJE, sd._ESPERAS_TRIAJE):
            dni = pac["dni"]
            if espera is None:
                self.assertEqual(ahora[dni], antes[dni], dni)
            else:
                self.assertEqual(ahora[dni], ("qr", mas_tarde - timedelta(minutes=espera)), dni)
        # the first one always reads as a long wait, the others as a short one
        self.assertGreaterEqual(sd._ESPERAS_TRIAJE[0], 30)
        self.assertTrue(all(e + sd._ESPERA_MARGEN_MIN < 30 for e in sd._ESPERAS_TRIAJE[1:] if e is not None))
        # a patient the doctor already saw is no longer in the waiting room
        _q("UPDATE booking_requests SET attendance='presente' WHERE dni = ANY(%s)",
           ([p["dni"] for p in sd.PACIENTES_TRIAJE],))
        with mock.patch.object(sd, "_now", lambda: FROZEN + timedelta(hours=3)):
            sd._asegurar_llegadas_demo()
        self.assertEqual(self._llegadas(), ahora)

    def _dia(self):
        return _q(
            "SELECT b.id, b.dni, b.appointment_at, b.attendance, i.id AS iv, i.summary, i.triage,"
            " (SELECT count(*) FROM consultations c WHERE c.interview_id = i.id) AS consultas"
            " FROM booking_requests b LEFT JOIN interviews i ON i.request_id = b.id"
            " WHERE b.assigned_doctor_id = %s AND (b.contact LIKE %s OR b.dni = ANY(%s))"
            " AND b.status = 'aprobada'"
            " AND b.dni <> %s AND b.appointment_at >= %s AND b.appointment_at < %s"
            " ORDER BY b.appointment_at",
            (sd._MEDICO_DESTACADO, "%" + MARCA, list(sd._DNIS_SEMBRADOS), sd.DEMO_PATIENT["dni"],
             FROZEN.replace(hour=0, minute=0, second=0, microsecond=0),
             FROZEN.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)))

    def test_the_day_follows_the_clock_at_any_hour(self):
        # 2026-11-29, the product owner recording at night: «at any hour the
        # demo reads as a working day — some seen, a few waiting, a few to come»
        triaje = [p["dni"] for p in sd.PACIENTES_TRIAJE]
        empezados_antes = 0
        for hora, minuto in ((0, 10), (0, 50), (3, 0), (7, 30), (10, 0), (12, 0), (15, 7),
                             (19, 30), (20, 40), (22, 10), (23, 5), (23, 55)):
            ahora = FROZEN.replace(hour=hora, minute=minuto)
            with mock.patch.object(sd, "_now", lambda: ahora):
                if not empezados_antes:
                    sd.seed(force=True)
                # the tick's own order (demo_refresh): the walkthrough patient's
                # slot goes ahead of the clock first, then the day is arranged
                sd._asegurar_turno_destacado()
                sd._asegurar_llegadas_demo()
                self.assertFalse(sd._asegurar_llegadas_demo(), "the same tick again writes nothing")
            dia = self._dia()
            horas = [f["appointment_at"] for f in dia]
            self.assertEqual({h.astimezone(tz.tzinfo()).date() for h in horas}, {FROZEN.date()}, ahora)
            self.assertEqual(len(set(horas)), len(horas))
            empezados = sum(1 for h in horas if h <= ahora)
            # an hour another row of the doctor holds is skipped: one step back at most
            self.assertGreaterEqual(empezados, max(1, empezados_antes - 1), ahora)
            empezados_antes = empezados
            por_atender = [f for f in dia if f["attendance"] is None and not f["consultas"]]
            # somebody the doctor can see now, and somebody still to come
            self.assertTrue(any(f["appointment_at"] <= ahora for f in por_atender), ahora)
            if (hora, minuto) < (23, 40):
                self.assertTrue(any(f["appointment_at"] > ahora for f in por_atender), ahora)
            # nobody seen is ahead of the clock
            self.assertFalse([f["id"] for f in dia if f["appointment_at"] > ahora
                              and (f["attendance"] or f["consultas"])], ahora)
            # the five still sit together around the clock
            pos = [n for n, f in enumerate(dia) if f["dni"] in triaje]
            self.assertEqual(pos, list(range(pos[0], pos[0] + len(triaje))))
            self.assertEqual(pos[0], max(0, min(empezados - 2, len(dia) - len(triaje))))
            # in the agenda's afternoon the hours are the agenda's own
            if (12, 0) <= (hora, minuto) < (19, 0):
                self.assertEqual(min(horas).astimezone(tz.tzinfo()).strftime("%H:%M"),
                                 sd._AGENDA_DEMO["desde"])
            # somebody waits in the room whenever two of the day started
            if empezados >= 2:
                esperan = _q("SELECT count(*) AS n FROM interviews i JOIN booking_requests b "
                             "ON b.id = i.request_id WHERE i.entry_mode='qr' AND b.attendance IS NULL "
                             "AND i.dni = ANY(%s) AND i.created <= %s AND i.created > %s",
                             (triaje, ahora, ahora - timedelta(hours=2)))[0]["n"]
                self.assertGreaterEqual(esperan, 1, ahora)

    def test_the_day_reads_as_a_working_day_against_the_clock(self):
        # 2026-11-29: by the afternoon the morning was seen — no wall of
        # «did not arrive»; the triage patients sit around the clock
        sd.seed(force=True)
        triaje = [p["dni"] for p in sd.PACIENTES_TRIAJE]
        orden = [triaje[n] for n in sd._ORDEN_VENTANA]

        def revisar(ahora):
            dia = self._dia()
            horas = [f["appointment_at"] for f in dia]
            self.assertEqual(len(set(horas)), len(horas), "one row per slot")
            pos = [n for n, f in enumerate(dia) if f["dni"] in triaje]
            self.assertEqual(pos, list(range(pos[0], pos[0] + len(triaje))), "triage patients sit together")
            self.assertEqual([dia[n]["dni"] for n in pos], orden)
            empezados = sum(1 for h in horas if h <= ahora)
            self.assertEqual(pos[0], max(0, min(empezados - 2, len(dia) - len(triaje))))
            antes, despues = dia[:pos[0]], dia[pos[-1] + 1:]
            self.assertTrue(all(f["attendance"] in ("presente", "ausente") for f in antes))
            self.assertLessEqual(sum(1 for f in antes if f["attendance"] == "ausente"), len(sd._AUSENTES_DIA))
            self.assertTrue(all(f["attendance"] is None for f in despues + [dia[n] for n in pos]))
            for f in antes:
                if f["attendance"] == "presente":
                    self.assertEqual((bool(f["iv"]), f["consultas"]), (True, 1), f["id"])
                else:
                    self.assertEqual((bool(f["iv"]), f["consultas"]), (True, 0), f["id"])
            for f in despues:
                self.assertEqual(f["consultas"], 0)
            # a click on any row opens the visit: every appointment of the day
            # has its questionnaire, the ones who did not come too
            self.assertEqual([f["id"] for f in dia if not f["iv"]], [])
            # every questionnaire has its line and its triage
            for f in dia:
                if f["iv"]:
                    self.assertTrue(f["summary"] and f["triage"], f["id"])
                    if f["dni"] in triaje:
                        self.assertEqual(f["summary"], sd._RESUMENES_TRIAJE[f["dni"]])
            return dia

        primero = revisar(FROZEN)
        self.assertGreater(len(primero), len(triaje) + 2)
        self.assertGreater(sum(1 for f in primero if f["iv"]), len(triaje))
        horas = sorted(f["appointment_at"] for f in primero)
        # the same tick again writes nothing
        with mock.patch.object(sd, "_now", lambda: FROZEN):
            self.assertFalse(sd._asegurar_llegadas_demo())
        # an hour later the window moved on, over the very same hours
        mas_tarde = FROZEN + timedelta(hours=1)
        with mock.patch.object(sd, "_now", lambda: mas_tarde):
            self.assertTrue(sd._asegurar_llegadas_demo())
        despues = revisar(mas_tarde)
        self.assertEqual(sorted(f["appointment_at"] for f in despues), horas)
        # in the evening the day ends after the clock: still somebody to come
        noche = FROZEN.replace(hour=21, minute=30)
        with mock.patch.object(sd, "_now", lambda: noche):
            sd._asegurar_llegadas_demo()
        de_noche = revisar(noche)
        por_venir = [f for f in de_noche if f["appointment_at"] > noche]
        self.assertEqual(len(por_venir), sd._DIA_TURNOS_POR_VENIR)
        self.assertTrue(all(f["attendance"] is None for f in por_venir))
        self.assertEqual(len({f["appointment_at"].astimezone(tz.tzinfo()).date() for f in de_noche}), 1)
        # and back in the afternoon nobody seen is ahead of the clock: the
        # hours only ever move so that as many rows started as before
        casi = FROZEN.replace(hour=23, minute=50)
        with mock.patch.object(sd, "_now", lambda: casi):
            sd._asegurar_llegadas_demo()
        fin_del_dia = revisar(casi)
        self.assertEqual(len({f["appointment_at"].astimezone(tz.tzinfo()).date() for f in fin_del_dia}), 1)
        # a mark the doctor leaves on one of the five holds the day still
        _q("UPDATE booking_requests SET attendance='presente', attendance_updated_by='medico1' "
           "WHERE dni=%s AND appointment_at >= %s", (triaje[0], FROZEN.replace(hour=0, minute=0)))
        quieto = {f["id"]: f["appointment_at"] for f in self._dia()}
        with mock.patch.object(sd, "_now", lambda: FROZEN):
            sd._asegurar_llegadas_demo()
        self.assertEqual({f["id"]: f["appointment_at"] for f in self._dia()}, quieto)
        # every line marks one or two key phrases of at most six words, found in it
        from app.admin_panel import admin_cola_initial
        pares = [(sd._RESUMENES_TRIAJE[d], sd._CLAVES_TRIAJE[d]) for d in sd._RESUMENES_TRIAJE]
        for linea, claves in pares + [(c[1], c[2]) for c in sd._CASOS_DIA]:
            self.assertNotIn("[[", linea)
            marcados = [p for p, m in admin_cola_initial.summary_parts(linea, claves) if m]
            self.assertEqual(marcados, claves, linea)
            self.assertTrue(1 <= len(claves) <= 2 and all(len(c.split()) <= 6 for c in claves), linea)
        # and the day on screen carries them, the rows seeded earlier too
        sin = _q("SELECT count(*) AS n FROM interviews WHERE status='done' AND summary_keys IS NULL "
                 "AND request_id = ANY(%s)", ([f["id"] for f in self._dia()],))
        self.assertEqual(sin[0]["n"], 0)

    def test_every_patient_of_the_day_has_a_whole_visit_to_show(self):
        # 2026-11-29: the visit screen was empty — an eight-word questionnaire,
        # and a seen patient's consultation with nothing in it
        sd.seed(force=True)
        dia = [f["id"] for f in self._dia()]
        filas = _q("SELECT i.id, i.dni, i.summary, i.brief, i.differential, i.status,"
                   " (SELECT count(*) FROM chat_messages m WHERE m.channel = 'interview'"
                   "  AND m.key = i.session_key) AS mensajes"
                   " FROM interviews i WHERE i.request_id = ANY(%s)", (dia,))
        self.assertEqual(len(filas), len(dia))
        triaje = {p["dni"] for p in sd.PACIENTES_TRIAJE}
        for f in filas:
            self.assertEqual(f["status"], "done", f["id"])
            self.assertTrue(f["differential"], f["summary"])
            if f["dni"] not in triaje:
                self.assertGreaterEqual(f["mensajes"], 6, f["summary"])
                self.assertGreaterEqual(len(f["brief"] or []), 3, f["summary"])
        self.assertEqual(len({f["summary"] for f in filas}), len(filas), "each patient their own case")
        # 2026-11-30: the case is one the person can have — by age and sex
        del_dia = [f for f in filas if f["summary"] in sd._LINEAS_DIA]
        self.assertGreater(len(del_dia), 4)
        for f in del_dia:
            n = sd._LINEAS_DIA.index(f["summary"])
            self.assertTrue(sd.clinica.fits(n, *sd._edad_sexo(f["dni"])), (f["summary"], f["dni"]))
        vistas =_q("SELECT c.diagnoses, c.exams, c.meds, c.notes, c.orden_json, c.receta_token"
                    " FROM consultations c JOIN interviews i ON i.id = c.interview_id"
                    " WHERE i.request_id = ANY(%s)", (dia,))
        self.assertTrue(vistas)
        for v in vistas:
            self.assertTrue(v["diagnoses"] and v["notes"] and v["receta_token"], v)
            self.assertTrue(v["meds"] or v["exams"] or (v["orden_json"] or {}).get("derivaciones_sel"), v)
            self.assertTrue((v["orden_json"] or {}).get("examen"), v)
        # 2026-11-30: the medication the case prescribes is offered on the visit
        # screen, on the first entry of the differential, as written for the age
        con_med = 0
        for f in del_dia:
            n = sd._LINEAS_DIA.index(f["summary"])
            caso = sd.clinica.for_age(n, sd._edad_sexo(f["dni"])[0])
            ofrecida = [(m["nombre"], m["dosis"], m["frecuencia"], m["duracion"])
                        for m in f["differential"][0].get("medicacion", [])]
            self.assertEqual(ofrecida, list(caso["med"]), f["summary"])
            con_med += bool(ofrecida)
        self.assertGreater(con_med, 3)
        # one seeded by an earlier build, without it, is completed in place
        viejo = next(f for f in del_dia if f["differential"][0].get("medicacion"))
        sin = [dict(viejo["differential"][0])] + viejo["differential"][1:]
        sin[0].pop("medicacion")
        _q("UPDATE interviews SET differential = %s::jsonb WHERE id = %s RETURNING id",
           (json.dumps(sin), viejo["id"]))
        self.assertTrue(sd._asegurar_sugerencias())
        self.assertFalse(sd._asegurar_sugerencias())
        self.assertEqual(_q("SELECT differential FROM interviews WHERE id = %s", (viejo["id"],))[0]["differential"],
                         viejo["differential"])
        # 2026-11-30: a chart summary written before the sample history was
        # rewritten (an adult shown with a child's 32 kg) is dropped, and one
        # written since stays
        viejo_dni, nuevo_dni = del_dia[0]["dni"], del_dia[1]["dni"]
        _q("INSERT INTO patient_summaries (dni, doctor_id, resumen, generated_at)"
           " VALUES (%s, 'x', '{}'::jsonb, %s), (%s, 'x', '{}'::jsonb, %s) RETURNING id",
           (viejo_dni, sd._HISTORIA_DE_EJEMPLO_DESDE - timedelta(hours=3),
            nuevo_dni, sd._HISTORIA_DE_EJEMPLO_DESDE + timedelta(minutes=1)))
        self.assertTrue(sd._descartar_resumenes_viejos())
        self.assertFalse(sd._descartar_resumenes_viejos())
        self.assertEqual([r["dni"] for r in _q(
            "SELECT dni FROM patient_summaries WHERE doctor_id = 'x'")], [nuevo_dni])
        _q("DELETE FROM patient_summaries WHERE doctor_id = 'x' RETURNING id")
        # the same tick again rewrites nothing
        with mock.patch.object(sd, "_now", lambda: FROZEN):
            self.assertFalse(sd._asegurar_llegadas_demo())
        # a case dealt before cases had an age band is replaced in place, conversation included
        hta = sd._LINEAS_DIA[2]  # blood pressure follow-up on losartan: from 40
        joven = next(f for f in del_dia if (sd._edad_sexo(f["dni"])[0] or 99) < 40)
        _q("UPDATE interviews SET summary = %s WHERE id = %s RETURNING id", (hta, joven["id"]))
        with mock.patch.object(sd, "_now", lambda: FROZEN):
            self.assertTrue(sd._completar_entrevistas_sembradas())
            self.assertFalse(sd._completar_entrevistas_sembradas())
        nueva = _q("SELECT i.summary, (SELECT count(*) FROM chat_messages m WHERE m.channel ="
                   " 'interview' AND m.key = i.session_key) AS mensajes FROM interviews i"
                   " WHERE i.id = %s", (joven["id"],))[0]
        self.assertNotEqual(nueva["summary"], hta)
        self.assertTrue(sd.clinica.fits(sd._LINEAS_DIA.index(nueva["summary"]), *sd._edad_sexo(joven["dni"])))
        self.assertGreaterEqual(nueva["mensajes"], 6)

    def test_todays_questionnaires_are_filled_at_different_times_before_each_visit(self):
        # 2026-11-29: «My patients» read «35 min ago» on every row — the seed
        # wrote all of them in one go
        sd.seed(force=True)
        triaje = {p["dni"] for p in sd.PACIENTES_TRIAJE}
        inicio = FROZEN.replace(hour=0, minute=0, second=0, microsecond=0)
        filas = _q("SELECT i.created, b.appointment_at FROM interviews i"
                   " JOIN booking_requests b ON b.id = i.request_id"
                   " WHERE i.entry_mode = 'post_booking' AND i.ai_model = 'demo-seed'"
                   " AND b.assigned_doctor_id = %s AND b.appointment_at >= %s"
                   " AND NOT (i.dni = ANY(%s))",
                   (sd._MEDICO_DESTACADO, inicio, sorted(triaje)))
        self.assertGreater(len(filas), 4)
        for f in filas:
            self.assertTrue(inicio <= f["created"] <= FROZEN, f)
            self.assertLess(f["created"], f["appointment_at"], f)
        self.assertGreater(len({f["created"].replace(second=0, microsecond=0) for f in filas}),
                           len(filas) // 2)
        with mock.patch.object(sd, "_now", lambda: FROZEN):
            self.assertFalse(sd._asegurar_llegadas_demo())  # the same tick writes nothing

    def test_each_patient_gets_a_line_about_their_health_and_some_stay_empty(self):
        # «My patients» says one line about the patient, from the health
        # profile (2026-11-29); the demo writes them, no model runs for it
        sd.seed(force=True)
        perfiles = sd.db_clinical.health_profiles_by_dnis(
            [p["dni"] for p in sd.PACIENTES] + list(sd._DNIS_VITRINA))
        self.assertEqual(perfiles["99000003"], {"alergias": ["penicillin"]})
        for pac in sd.PACIENTES_TRIAJE:
            self.assertIn(pac["dni"], perfiles)
        del_resto = [p["dni"] for p in sd.PACIENTES if p["dni"] in perfiles]
        self.assertGreater(len(del_resto), 10)
        self.assertLess(len(del_resto), len(sd.PACIENTES))  # some rows stay empty
        for dni in del_resto:
            (frases,) = perfiles[dni].values()
            self.assertLessEqual(len(", ".join(frases)), sd._PERFIL_LARGO_MAX, frases)  # read whole

    def test_the_people_of_the_agendas_get_a_line_too_and_few_stay_empty(self):
        # most of a doctor's list are people of the agendas (no account): a
        # roster where half the rows said nothing was the 2026-11-29 finding
        todos = sd._perfiles_demo()
        agenda = sd._pacientes_agenda()
        con_linea = [p for p in agenda if p["dni"] in todos]
        self.assertGreater(len(con_linea), len(agenda) * 0.8)
        self.assertLess(len(con_linea), len(agenda))  # a few say nothing
        for lista in (sd.PACIENTES, agenda):
            vacios = [i for i, p in enumerate(lista) if p["dni"] not in todos]
            self.assertTrue(all(b - a >= 8 for a, b in zip(vacios, vacios[1:])), vacios[:6])
        for datos in todos.values():
            (frases,) = datos.values()
            linea = ", ".join(frases)
            if "alergias" in datos:
                linea = "Allergy to " + linea
            self.assertLessEqual(len(linea), sd._PERFIL_LARGO_MAX, linea)
        # a child is never given an adult's line
        chicos = [p for p in agenda if sd._edad(p) < sd._EDAD_PERFIL_CHICO and p["dni"] in todos]
        self.assertTrue(chicos)
        for p in chicos:
            self.assertIn(todos[p["dni"]], sd._PERFILES_CHICO)
        self.assertLessEqual(len(", ".join(sd._CONDICIONES_DESTACADO)), sd._PERFIL_LARGO_MAX)

    def test_a_line_an_earlier_seed_wrote_is_shortened_in_place(self):
        sd.seed(force=True)
        dni = sd.PACIENTES[1]["dni"]
        sd.db_clinical.health_profile_save(dni, {"condiciones": ["High blood pressure, under control"]})
        destacado = sd.DEMO_PATIENT["dni"]
        antes = sd.db_clinical.health_profile_get(destacado)
        viejo = dict(antes["datos"], condiciones=list(sd._CONDICIONES_DESTACADO_ANTES))
        sd.db_clinical.health_profile_save(destacado, viejo, source_interview_id=antes["source_interview_id"])
        self.assertEqual(sd._asegurar_perfiles_demo(), 2)
        perfiles = sd.db_clinical.health_profiles_by_dnis([dni, destacado])
        self.assertEqual(perfiles[dni], {"condiciones": ["Hypertension, under control"]})
        self.assertEqual(perfiles[destacado]["condiciones"], sd._CONDICIONES_DESTACADO)
        self.assertEqual(perfiles[destacado]["medicacion"], antes["datos"]["medicacion"])
        self.assertEqual(sd.db_clinical.health_profile_get(destacado)["source_interview_id"],
                         antes["source_interview_id"])
        self.assertEqual(sd._asegurar_perfiles_demo(), 0)

    def test_the_health_lines_keep_alive_never_writes_over_a_profile(self):
        sd.seed(force=True)
        self.assertEqual(sd._asegurar_perfiles_demo(), 0)  # nothing is missing
        confirmado = {"condiciones": ["Confirmed by the doctor"]}
        sd.db_clinical.health_profile_save("99000004", confirmado)
        _q("DELETE FROM patient_health_profile WHERE dni = %s", ("99000005",))
        self.assertEqual(sd._asegurar_perfiles_demo(), 1)
        perfiles = sd.db_clinical.health_profiles_by_dnis(["99000004", "99000005"])
        self.assertEqual(perfiles["99000004"], confirmado)
        self.assertEqual(perfiles["99000005"], sd._PERFILES_TRIAJE["99000005"])

    def test_a_night_reseed_has_the_waiting_room_live_too(self):
        # 2026-11-29: the day follows the clock, so a reseed at night is a
        # working day as well — who arrived waits its minutes from «now»
        noche = FROZEN.replace(hour=0, minute=5)
        with mock.patch.object(sd, "_now", lambda: noche):
            sd.seed(force=True)
        llegadas = self._llegadas()
        for pac, espera in zip(sd.PACIENTES_TRIAJE, sd._ESPERAS_TRIAJE):
            if espera is not None:
                self.assertEqual(llegadas[pac["dni"]],
                                 ("qr", noche - timedelta(minutes=espera)))
        self.assertEqual([e is None for e in sd._ESPERAS_TRIAJE],
                         [a is None for a in sd._LLEGADAS_TRIAJE])

    def test_their_attendance_histories_differ(self):
        sd.seed(force=True)
        marcas = []
        for pac in sd.PACIENTES_TRIAJE:
            filas = _q("SELECT attendance, appointment_at FROM booking_requests WHERE dni=%s "
                       "AND attendance IS NOT NULL ORDER BY appointment_at", (pac["dni"],))
            self.assertTrue(all(f["appointment_at"] < FROZEN for f in filas))
            marcas.append(tuple(f["attendance"] for f in filas))
        self.assertEqual(tuple(marcas), sd._HISTORIA_TRIAJE)
        self.assertEqual(len(set(marcas)), len(marcas))

    def test_their_appointments_do_not_cover_the_day(self):
        # like Sofía's: a day holding only the showcase is still dealt its queue
        for pac in sd.PACIENTES_TRIAJE:
            _q("INSERT INTO booking_requests (dni, contact, service_id, status, appointment_at) "
               "VALUES (%s,%s,'svc','aprobada',%s)", (pac["dni"], pac["contacto"], FROZEN))
        self.assertFalse(sd.dia_cubierto())

    def test_a_kept_model_answer_is_not_asked_again(self):
        from app.modules.intake import analysis as intake_analysis
        sd.seed(force=True)
        uno = sd.PACIENTES_TRIAJE[2]
        # what a real model would have left: its own triage, summary and name
        _q("UPDATE interviews SET ai_model='google/gemini-3-flash', triage='AMARILLO', "
           "summary='kept answer' WHERE dni = ANY(%s)", (list(sd._DNIS_VITRINA),))
        with mock.patch.object(intake_analysis, "analyze_interview",
                               side_effect=AssertionError("the model was asked again")):
            sd.seed(force=True)
        fila = _q("SELECT triage, summary, ai_model, status FROM interviews WHERE dni=%s",
                  (uno["dni"],))[0]
        # the line the day list shows is the demo's own (2026-11-29); the
        # model's triage and name stay
        self.assertEqual((fila["triage"], fila["summary"], fila["ai_model"], fila["status"]),
                         ("AMARILLO", sd._RESUMENES_TRIAJE[uno["dni"]], "google/gemini-3-flash", "done"))

    def test_an_edited_questionnaire_or_a_fallback_answer_asks_the_model_again(self):
        from app.modules.intake import analysis as intake_analysis
        sd.seed(force=True)
        editado, respaldo = sd.PACIENTES_TRIAJE[2], sd.PACIENTES_TRIAJE[3]
        _q("UPDATE interviews SET ai_model='google/gemini-3-flash', summary='kept answer' "
           "WHERE dni = ANY(%s)", (list(sd._DNIS_VITRINA),))
        _q("UPDATE interviews SET ai_model='fallback' WHERE dni=%s", (respaldo["dni"],))
        otro = dict(editado, transcript=editado["transcript"][:-1] + (("user", "Nada más."),))
        nuevos = tuple(otro if p is editado else p for p in sd.PACIENTES_TRIAJE)
        pedidos = []
        real = intake_analysis.analyze_interview

        def espia(iv, **kw):
            pedidos.append(iv["dni"])
            return real(iv, **kw)

        with mock.patch.object(sd, "PACIENTES_TRIAJE", nuevos), \
                mock.patch.object(intake_analysis, "analyze_interview", espia):
            sd.seed(force=True)
        self.assertEqual(sorted(pedidos), sorted([editado["dni"], respaldo["dni"]]))
        self.assertNotEqual(_q("SELECT summary FROM interviews WHERE dni=%s",
                               (editado["dni"],))[0]["summary"], "kept answer")

    def test_a_lapsed_slot_stays_on_todays_list_and_a_cancelled_one_comes_back(self):
        sd.seed(force=True)
        pasado, cancelado = self._de_hoy()[:2]
        antes = FROZEN - timedelta(hours=1)
        _q("UPDATE booking_requests SET appointment_at=NULL WHERE assigned_doctor_id=%s "
           "AND appointment_at=%s", (sd._MEDICO_DESTACADO, antes))
        _q("UPDATE booking_requests SET appointment_at=%s WHERE id=%s", (antes, pasado["id"]))
        _q("UPDATE booking_requests SET status='cancelada', cancelled_at=%s WHERE id=%s",
           (FROZEN - timedelta(hours=1), cancelado["id"]))
        self.assertTrue(sd._asegurar_turno_destacado())
        hoy = {f["id"]: f for f in self._de_hoy()}
        self.assertEqual(len(hoy), len(sd.PACIENTES_TRIAJE))
        # the walkthrough patient alone chases the clock: these keep their hour
        self.assertEqual(hoy[pasado["id"]]["appointment_at"], antes)
        self.assertEqual((hoy[cancelado["id"]]["status"], hoy[cancelado["id"]]["appointment_at"]),
                         ("aprobada", cancelado["appointment_at"]))

    def test_a_rule_that_reads_the_questionnaire_differently_asks_again(self):
        from app.modules.intake import analysis as intake_analysis
        sd.seed(force=True)
        rojo = sd.PACIENTES_TRIAJE[0]
        _q("UPDATE interviews SET ai_model='google/gemini-3-flash' WHERE dni = ANY(%s)",
           (list(sd._DNIS_VITRINA),))
        # as if an earlier build's rules had found nothing in this transcript
        _q("UPDATE interviews SET red_flags='[]'::jsonb, triage='VERDE' WHERE dni=%s", (rojo["dni"],))
        pedidos = []
        real = intake_analysis.analyze_interview

        def espia(iv, **kw):
            pedidos.append(iv["dni"])
            return real(iv, **kw)

        with mock.patch.object(intake_analysis, "analyze_interview", espia):
            sd.seed(force=True)
        self.assertEqual(pedidos, [rojo["dni"]])
        self.assertEqual(_q("SELECT triage FROM interviews WHERE dni=%s", (rojo["dni"],))[0]["triage"], "ROJO")


class TestPendingRequestsAreFresh(_Base):
    """«Appointment requests» reads as today's work (2026-11-29): the pending
    rows were asked for minutes to ~30 hours ago, each at its own minute, and
    the general-medicine doctor's own list carries handwritten referrals, one
    doubtful, two different non-referrals and a request with no attachment."""

    MG = "medicina-general-riverside-clinic"

    def _pendientes(self):
        return _q("SELECT id, dni, service_id, created, referral_path FROM booking_requests "
                  "WHERE status = 'pendiente' AND (contact LIKE %s OR dni = ANY(%s)) AND contact NOT LIKE %s",
                  ("%" + MARCA, list(sd._DNIS_SEMBRADOS), "%" + sd.MARCA_AGENDA))

    @staticmethod
    def _perfil(row):
        if not row["referral_path"]:
            return None
        base = os.path.basename(row["referral_path"])
        return next(p for p in sd._ORDENES if base.endswith(p["fname"]))

    def test_pending_rows_are_minutes_to_a_day_old_and_not_on_one_minute(self):
        sd.seed(force=True)
        rows = self._pendientes()
        self.assertGreater(len(rows), 20)
        for r in rows:
            self.assertLessEqual(r["created"], FROZEN, r["id"])
            self.assertGreaterEqual(r["created"], FROZEN - timedelta(hours=30), r["id"])
        hoy = [r for r in rows if r["created"].astimezone(tz.tzinfo()).date() == FROZEN.date()]
        self.assertGreater(len(hoy), len(rows) / 2)
        self.assertGreater(len({r["created"].minute for r in rows}), 15)
        self.assertGreater(len({r["created"].second for r in rows}), 15)
        # the person an order names waits for one answer in the whole list
        nombradas = [p["fname"] for p in map(self._perfil, rows) if p and sd._titular_de_orden(p)]
        self.assertEqual(len(nombradas), len(set(nombradas)))
        self.assertGreater(len(nombradas), 8)
        # and nobody waits twice: the same name in three of the first rows read as a script
        dnis = [r["dni"] for r in rows]
        self.assertEqual(sorted(d for d in set(dnis) if dnis.count(d) > 1), [])
        # the decided history keeps natural minutes too
        hechas = _q("SELECT created FROM booking_requests WHERE status <> 'pendiente' "
                    "AND (contact LIKE %s OR dni = ANY(%s)) AND contact NOT LIKE %s",
                    ("%" + MARCA, list(sd._DNIS_SEMBRADOS), "%" + sd.MARCA_AGENDA))
        self.assertGreater(len({r["created"].minute for r in hechas}), 30)

    def test_the_general_medicine_list_is_recent_and_varied(self):
        sd.seed(force=True)
        rows = [r for r in self._pendientes() if r["service_id"] == self.MG]
        self.assertGreaterEqual(len(rows), 6)
        self.assertLess(FROZEN - max(r["created"] for r in rows), timedelta(hours=3))
        perfiles = [self._perfil(r) for r in rows]
        con = [p for p in perfiles if p]
        self.assertTrue(any(p is None for p in perfiles), "a request with no attachment")
        limpias = [p for p in con if p["verdict"] == "parece_correcta"]
        self.assertGreater(len(limpias), len(con) / 2 - 1)
        self.assertGreaterEqual(len(limpias), 3)
        self.assertEqual(len([p for p in con if p["verdict"] == "dudosa"]), 1)
        no_orden = {p["fname"] for p in con if p["verdict"] == "documento_equivocado"}
        self.assertEqual(len(no_orden), 2)
        self.assertNotIn("synthetic-negative-wrong-document-1.jpg", no_orden)
        # one image is one person: nobody waits twice in the same list
        ordenes = [p["fname"] for p in con if p["verdict"] != "documento_equivocado"]
        self.assertEqual(len(ordenes), len(set(ordenes)))

    def test_the_keep_alive_brings_stale_pending_rows_back_to_now(self):
        sd.seed(force=True)
        # a fresh seed is already inside every ceiling: the tick moves nothing
        self.assertEqual(sd._asegurar_pendientes_frescos(), 0)
        viejo = FROZEN - timedelta(days=3)
        _q("UPDATE booking_requests SET created = %s WHERE status = 'pendiente'"
           " AND (contact LIKE %s OR dni = ANY(%s))", (viejo, "%" + MARCA, list(sd._DNIS_SEMBRADOS)))
        _q("INSERT INTO booking_requests (dni, contact, service_id, status, created) "
           "VALUES ('70010000',%s,'svc','pendiente',%s)", ("p" + OTHER, viejo))
        hechas = _q("SELECT id, created FROM booking_requests WHERE status <> 'pendiente' "
                    "AND (contact LIKE %s OR dni = ANY(%s)) ORDER BY id",
                    ("%" + MARCA, list(sd._DNIS_SEMBRADOS)))
        # the zoonosis requests keep the age they were seeded with
        zoonosis = set(sd._CASTRACION.values())
        animales = [r for r in self._pendientes() if r["service_id"] in zoonosis]
        self.assertTrue(animales)
        n = len(self._pendientes()) - len(animales)
        self.assertEqual(sd._asegurar_pendientes_frescos(), n)
        rows = [r for r in self._pendientes() if r["service_id"] not in zoonosis]
        self.assertEqual({r["created"] for r in self._pendientes()
                          if r["service_id"] in zoonosis}, {viejo})
        # a three-day backlog is spread over each row's own ceiling, not piled
        # on the last minutes
        for r in rows:
            edad = FROZEN - r["created"]
            self.assertGreaterEqual(edad, timedelta(seconds=sd._PENDIENTE_MIN_S), r["id"])
            self.assertLessEqual(
                edad, timedelta(seconds=sd._tope_pendiente(r["dni"], r["service_id"])), r["id"])
        self.assertGreater(len({r["created"] for r in rows}), len(rows) / 2)
        edades = sorted(FROZEN - r["created"] for r in rows)
        self.assertGreater(edades[-1] - edades[0], timedelta(hours=6))
        self.assertEqual(sd._asegurar_pendientes_frescos(), 0)
        # one that just outlived its ceiling comes back a few minutes ago
        una = rows[0]["id"]
        tope = sd._tope_pendiente(rows[0]["dni"], rows[0]["service_id"])
        _q("UPDATE booking_requests SET created = %s WHERE id = %s",
           (FROZEN - timedelta(seconds=tope + 60), una))
        self.assertEqual(sd._asegurar_pendientes_frescos(), 1)
        edad = FROZEN - next(r["created"] for r in self._pendientes() if r["id"] == una)
        self.assertGreaterEqual(edad, timedelta(seconds=sd._PENDIENTE_MIN_S))
        self.assertLessEqual(
            edad, timedelta(seconds=sd._PENDIENTE_MIN_S + sd._PENDIENTE_REFRESCO_S))
        # a visitor's own request and the decided history stay where they were
        self.assertEqual(_q("SELECT created FROM booking_requests WHERE contact = %s",
                            ("p" + OTHER,))[0]["created"], viejo)
        self.assertEqual(_q("SELECT id, created FROM booking_requests WHERE status <> 'pendiente' "
                            "AND (contact LIKE %s OR dni = ANY(%s)) ORDER BY id",
                            ("%" + MARCA, list(sd._DNIS_SEMBRADOS))), hechas)
        # fresh rows are left alone: the next tick moves nothing
        self.assertEqual(sd._asegurar_pendientes_frescos(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
