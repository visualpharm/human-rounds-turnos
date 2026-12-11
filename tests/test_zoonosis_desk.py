"""test_zoonosis_desk.py — el centro de Zoonosis: turno de mostrador por DNI con los
datos de la mascota (opcionales), sin HSI, y una cuenta de Zoonosis que sólo ve su
agenda (2026-11-26).

Correr: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_zoonosis_desk.py

El centro lo marcan dos interruptores del propio centro, editables en el panel
(`animales`, `hsi_off`): ningún código nombra a Zoonosis.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_set(TURNOS_FAKE_AI="1")
_env.process_set(MAIL_ENABLED="0")
_env.process_defaults(TURNOS_ADMIN_PASS="test-pass-123")

from app.core import db  # noqa: E402
from app.core import db_booking  # noqa: E402
from app.core import db_accounts  # noqa: E402
from app.auth import admin_auth  # noqa: E402
from app.patient_web import catalog  # noqa: E402
from app.admin_panel import admin_appointments, admin_appointments_router  # noqa: E402
from app.modules.turnos import booking_requests, booking_create, hsi_journal  # noqa: E402
from app.core import tz  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_app = FastAPI()
_app.include_router(admin_appointments_router.router)
from app.core import deps as _early_deps  # noqa: E402
_early_deps.install_early_response(_app)
from app.core import api_body as _api_body  # noqa: E402
_api_body.install(_app)
_CLIENT = TestClient(_app)

from app.admin_panel import admin_animals_router  # noqa: E402
_app_animals = FastAPI()
_app_animals.include_router(admin_animals_router.router)
_early_deps.install_early_response(_app_animals)
_api_body.install(_app_animals)
_CLIENT_ANIMALS = TestClient(_app_animals)

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_zoonosis_desk", seed=lambda: db_booking.get_booking_request(-1))


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason


def tearDownModule():
    _db.tear_down()


_AGENDA = {"franjas": [{"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "09:00", "hasta": "12:00", "cada_min": 30}],
           "excepciones": []}
_SERVICIOS = {"servicios": [
    {"id": "castracion-perro", "nombre": "Castración de perro", "centro": "zoonosis",
     "categoria": "Consultorios", "modo": "solicitud", "castracion": True, "agenda": _AGENDA},
    {"id": "cardio-hosp", "nombre": "Cardiología", "centro": "hospital",
     "cluster": "cardiologia", "categoria": "Consultorios", "modo": "solicitud",
     "agenda": {"dias": [1, 2, 3, 4, 5], "desde": "09:00", "hasta": "12:00", "cada_min": 20}},
]}
_CENTROS = {"centros": [
    {"slug": "hospital", "name": "Hospital", "address": "Av. 1"},
    {"slug": "zoonosis", "name": "Zoonosis", "address": "Ruta 2", "animales": True, "hsi_off": True},
]}


def _write_fixtures(webdir):
    os.makedirs(webdir, exist_ok=True)
    for name, doc in (("servicios.json", _SERVICIOS), ("centros-salud.json", _CENTROS),
                      ("medicos.json", {"medicos": []})):
        with open(os.path.join(webdir, name), "w", encoding="utf-8") as f:
            json.dump(doc, f)


def _admin_headers():
    return {"Cookie": "st_admin=" + admin_auth._mint_token(admin_auth._admin_user(), "admin")}


def _un_dia():
    return (datetime.now(tz.tzinfo()).date() + timedelta(days=2)).isoformat()


class ZoonosisDeskTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        with db._connect() as c, c.cursor() as cur:
            cur.execute("TRUNCATE booking_requests, users, catalog, slot_holds, patient_animals RESTART IDENTITY CASCADE")
        self._tmp = tempfile.mkdtemp(prefix="zoonosis-desk-test-")
        _write_fixtures(os.path.join(self._tmp, "webdata"))
        _env.set_env(self, TURNOS_WEBDATA_DIR=os.path.join(self._tmp, "webdata"))
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        from app.modules.turnos import slot_holds
        slot_holds._TAKEN_CACHE["ts"] = 0
        db_accounts.create_user("30111222", "Sofía", "Herrera", "1953-08-11", "F",
                                "2254550001", "secreto123", email="sofia@example.com")

    def tearDown(self):
        catalog._JSON_CACHE.clear()
        catalog.invalidate()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _crear(self, body):
        return _CLIENT.request("POST", "/api/admin/appointments", json=body, headers=_admin_headers())

    def _body(self, **kw):
        body = {"dni": "30111222", "servicio_id": "castracion-perro", "dia": _un_dia(), "hora": "09:30"}
        body.update(kw)
        return body

    # ---- los interruptores del centro -------------------------------------

    def test_los_interruptores_del_centro_se_leen(self):
        self.assertTrue(catalog.center_animals("zoonosis"))
        self.assertTrue(catalog.center_hsi_off("zoonosis"))
        self.assertFalse(catalog.center_animals("hospital"))
        self.assertFalse(catalog.center_hsi_off("hospital"))
        self.assertFalse(catalog.center_hsi_off(None))

    # ---- el turno por DNI con la mascota ------------------------------------

    def test_turno_por_dni_con_los_datos_de_la_mascota(self):
        h = self._crear(self._body(animal={"especie": "Perro", "nombre": "Firulais", "sexo": "Macho",
                                           "edad": "3 años", "nota": "  muerde   un poco "}))
        self.assertEqual(h.status_code, 200, h.json())
        row = db_booking.get_booking_request(h.json()["id"])
        # los datos de la persona salen de su ficha por el DNI
        self.assertEqual(row["nombre"], "Sofía")
        self.assertEqual(row["estado"], "aprobada")
        self.assertEqual(row["animal"], {"especie": "Perro", "nombre": "Firulais", "sexo": "Macho",
                                         "edad": "3 años", "nota": "muerde un poco"})

    def test_la_mascota_es_opcional(self):
        h = self._crear(self._body())
        self.assertEqual(h.status_code, 200, h.json())
        self.assertIsNone(db_booking.get_booking_request(h.json()["id"]).get("animal"))
        h = self._crear(self._body(hora="10:00", animal={}))
        self.assertEqual(h.status_code, 200, h.json())
        self.assertIsNone(db_booking.get_booking_request(h.json()["id"]).get("animal"))

    def test_un_campo_ajeno_de_la_mascota_no_se_guarda(self):
        h = self._crear(self._body(animal={"especie": "Gato", "cuit": "20-1"}))
        self.assertEqual(db_booking.get_booking_request(h.json()["id"])["animal"], {"especie": "Gato"})

    def test_mascota_que_no_es_un_objeto_400(self):
        h = self._crear(self._body(animal="Firulais"))
        self.assertEqual(h.status_code, 400)
        self.assertEqual(h.json()["error"], "animal_invalido")

    def test_un_centro_sin_el_interruptor_ignora_la_mascota(self):
        dia = datetime.now(tz.tzinfo()).date() + timedelta(days=1)
        while dia.isoweekday() > 5:
            dia += timedelta(days=1)
        h = self._crear({"dni": "30111222", "servicio_id": "cardio-hosp", "dia": dia.isoformat(),
                         "hora": "09:20", "animal": {"especie": "Perro"}})
        self.assertEqual(h.status_code, 200, h.json())
        self.assertIsNone(db_booking.get_booking_request(h.json()["id"]).get("animal"))

    def test_la_agenda_propia_ofrece_sus_horarios(self):
        h = _CLIENT.request("GET", "/api/admin/appointment-slots?servicio_id=castracion-perro",
                            headers=_admin_headers())
        self.assertEqual(h.status_code, 200, h.text)
        self.assertTrue(h.json().get("libres"), h.json())

    # ---- sin HSI --------------------------------------------------------------

    def test_el_centro_sin_HSI_no_manda_nada_aunque_HSI_este_conectado(self):
        with mock.patch.object(booking_requests.connectors, "resolve", return_value=("hsi", object())):
            self.assertTrue(booking_requests._emr_sync_enabled("hospital"))
            self.assertFalse(booking_requests._emr_sync_enabled("zoonosis"))
            self.assertFalse(admin_appointments._hsi_status({}, True, "zoonosis")["conectado"])
            self.assertTrue(admin_appointments._hsi_status({}, True, "hospital")["conectado"])

    def test_el_turno_de_un_centro_sin_HSI_no_ofrece_ni_la_extension(self):
        h = self._crear(self._body())
        self.assertEqual(h.status_code, 200, h.json())
        hsi = h.json()["hsi"]
        self.assertFalse(hsi["conectado"])
        self.assertIsNone(hsi["extension"])
        self.assertIsNone(hsi["instalar"])
        self.assertEqual(db_booking.get_booking_request(h.json()["id"])["hsi_estado"], "skip")

    def test_el_diario_de_HSI_no_encola_un_turno_de_un_centro_sin_HSI(self):
        self.assertIsNone(hsi_journal.enqueue_appointment({"id": 1, "centro_slug": "zoonosis"}))

    def test_un_create_ya_encolado_de_un_centro_sin_HSI_se_cierra_sin_enviar(self):
        item = {"operation": "create", "payload": {"id": 7}}
        local = {"id": 7, "centro_slug": "zoonosis", "estado": "aprobada", "hsi_appointment_id": None}
        with mock.patch.object(hsi_journal, "_local_row", return_value=local), \
                mock.patch.object(hsi_journal, "_settle", return_value="settled") as settle, \
                mock.patch.object(hsi_journal.connectors, "resolve",
                                  side_effect=AssertionError("no debe resolver el conector")):
            self.assertEqual(hsi_journal._replay_one(item), "settled")
        self.assertEqual(settle.call_args.kwargs["booking_status"], "skip")

    def test_la_fila_del_panel_marca_el_centro_sin_HSI_y_dice_el_animal(self):
        h = self._crear(self._body(animal={"especie": "Perro", "nombre": "Firulais", "sexo": "hembra",
                                           "edad": "3 años"}))
        row = booking_requests._admin_row(db_booking.get_booking_request(h.json()["id"]))
        self.assertIs(row.get("hsi_off"), True)
        self.assertTrue(row["animal_texto"].startswith("Perro, Firulais, "))
        self.assertTrue(row["animal_texto"].endswith("3 años"))
        h = self._crear({"dni": "30111222", "servicio_id": "cardio-hosp", "dia": _un_dia(), "hora": "09:20"})
        if h.status_code == 200:
            otra = booking_requests._admin_row(db_booking.get_booking_request(h.json()["id"]))
            self.assertNotIn("hsi_off", otra)
            self.assertNotIn("animal_texto", otra)

    def test_la_cola_del_dia_lleva_hsi_off_y_el_animal_al_turno(self):
        from app.modules.turnos import doctor_appointments
        self.assertTrue(doctor_appointments._center_hsi_off("zoonosis"))
        self.assertFalse(doctor_appointments._center_hsi_off("hospital"))

    def test_la_hoja_impresa_dice_el_animal(self):
        from app.modules.turnos import agenda_print
        row = {"id": 1, "dni": "30111222", "nombre": "Sofia", "apellido": "Herrera",
               "animal": {"especie": "Gato", "nombre": "Misu"}}
        self.assertEqual(agenda_print.print_row(row)["animal"], "Gato, Misu")
        self.assertEqual(agenda_print.print_row({"id": 2, "dni": "30111222"})["animal"], "")

    # ---- la cuenta de Zoonosis ve sólo su agenda ---------------------------------

    def test_una_cuenta_de_zoonosis_no_saca_turno_en_otro_centro(self):
        with mock.patch.object(admin_appointments.admin_auth, "centros_permitidos", return_value={"zoonosis"}):
            propio = self._crear(self._body())
            ajeno = self._crear({"dni": "30111222", "servicio_id": "cardio-hosp",
                                 "dia": _un_dia(), "hora": "09:20"})
            slots_ajenos = _CLIENT.request("GET", "/api/admin/appointment-slots?servicio_id=cardio-hosp",
                                           headers=_admin_headers())
            slots_propios = _CLIENT.request("GET", "/api/admin/appointment-slots?servicio_id=castracion-perro",
                                            headers=_admin_headers())
        self.assertEqual(propio.status_code, 200, propio.json())
        self.assertEqual(ajeno.status_code, 404)
        # la agenda de otro centro no existe para esa cuenta: sin horarios
        self.assertEqual(slots_ajenos.status_code, 200)
        self.assertEqual(slots_ajenos.json()["libres"], [])
        self.assertTrue(slots_propios.json()["libres"])

    def test_una_cuenta_de_otro_centro_no_ve_la_agenda_de_zoonosis(self):
        with mock.patch.object(admin_appointments.admin_auth, "centros_permitidos", return_value={"hospital"}):
            h = self._crear(self._body())
            s = _CLIENT.request("GET", "/api/admin/appointment-slots?servicio_id=castracion-perro",
                                headers=_admin_headers())
        self.assertEqual(h.status_code, 404)
        self.assertEqual(s.json()["libres"], [])

    # ---- el conteo del año ------------------------------------------------------

    def test_el_conteo_del_anio_cuenta_por_servicio_y_mes_y_acota_por_centro(self):
        from app.admin_panel import reports
        dia = datetime.now(tz.tzinfo()).date() + timedelta(days=2)
        self.assertEqual(self._crear(self._body()).status_code, 200)
        self.assertEqual(self._crear(self._body(hora="10:00")).status_code, 200)
        habil = dia
        while habil.isoweekday() > 5:
            habil += timedelta(days=1)
        h = self._crear({"dni": "30111222", "servicio_id": "cardio-hosp", "dia": habil.isoformat(), "hora": "09:20"})
        self.assertEqual(h.status_code, 200, h.json())
        # An open year stops at today: turnos still ahead have not been given.
        self.assertEqual(reports._desk_count_payload(dia.year, None)["total"], 0)
        real = reports.store.reports_year_rows
        with mock.patch.object(reports.store, "reports_year_rows",
                               lambda desde, hasta: real(desde, f"{dia.year + 1:04d}-01-01")):
            todo = reports._desk_count_payload(dia.year, None)
            mia = reports._desk_count_payload(dia.year, {"zoonosis"})
            ajena = reports._desk_count_payload(dia.year, {"otro-centro"})
            rows = reports._desk_count_csv_rows(dia.year, {"zoonosis"})
        self.assertEqual(todo["total"], 3)
        self.assertEqual(mia["total"], 2)
        self.assertEqual([s["id"] for s in mia["servicios"]], ["castracion-perro"])
        self.assertEqual(mia["servicios"][0]["meses"][dia.month - 1], 2)
        self.assertEqual(sum(mia["meses"]), 2)
        self.assertEqual(ajena["total"], 0)
        self.assertFalse(mia["cerrado"])
        self.assertTrue(reports._desk_count_payload(dia.year - 1, None)["cerrado"])
        self.assertEqual(rows[-1][0], "Total")
        self.assertEqual(rows[-1][-1], 2)

    # ---- el público SÍ reserva en Zoonosis, con su animal (2026-11-26) ------------------

    def test_el_paciente_puede_reservar_en_un_centro_de_mesa(self):
        # the desk-only refusal is gone: the person asks for the service, not for a doctor
        self.assertIsNone(booking_create._check_catalog_refs("castracion-perro", "zoonosis", None))
        self.assertIsNone(booking_create._check_catalog_refs("cardio-hosp", "hospital", None))

    def test_el_publico_ve_la_grilla_de_un_servicio_de_zoonosis(self):
        from app.patient_web import patient_site_router
        out = patient_site_router._service_slots_only("castracion-perro", None, None, None)
        self.assertTrue(out.get("medicos"))

    def test_el_chat_ya_no_dice_que_zoonosis_no_reserva(self):
        from app.modules.chat import chat_tools
        from app.patient_web import site_catalog
        zoo = site_catalog._service_by_id("castracion-perro")
        self.assertNotIn("en el centro", chat_tools._nota_sin_reserva(zoo))

    # ---- los animales de la cuenta (2026-11-26) ------------------------------------------

    def _animal(self, dni="30111222", **over):
        from app.core import db_animals
        values = {"species": "perro", "name": "Rocky", "breed": "mestizo", "sex": "M",
                  "birth_year": datetime.now().year - 3, "weight_kg": 18}
        values.update(over)
        return db_animals.save_animal(dni, values)

    def _reserva(self, animal_id, dni="30111222", respuestas=None):
        from types import SimpleNamespace
        body = {"animal_id": animal_id, "respuestas": {"salud": "No"} if respuestas is None else respuestas}
        return SimpleNamespace(solicitante_dni=dni, servicio_id="castracion-perro", body=body)

    def test_las_preguntas_de_la_castracion_se_piden_segun_el_animal_y_viajan_con_la_solicitud(self):
        from app.modules.turnos import animal_booking, animal_questions
        macho, hembra = self._animal(), self._animal(name="Luna", sex="F")
        self.assertEqual([q["id"] for q in animal_questions.for_animal({"especie": "perro", "sexo": "macho"})], ["salud"])
        self.assertEqual([q["id"] for q in animal_questions.for_animal(
            {"especie": "perro", "sexo": "hembra"})], ["cria", "celo", "salud"])
        answer, snap = animal_booking.resolve(self._reserva(hembra["id"]))  # falta la cria
        self.assertEqual((answer[0], answer[1]["error"]), (400, "pregunta_sin_responder"))
        self.assertIn("cría", answer[1]["detalle"])
        full = {"cria": "Menos de 2 meses", "celo": "No", "salud": "No"}
        answer, snap = animal_booking.resolve(self._reserva(hembra["id"], respuestas=full))
        self.assertIsNone(answer)  # la respuesta no rechaza: lo decide el personal
        self.assertEqual([(a["id"], a["respuesta"]) for a in snap["respuestas"]],
                         [("cria", "Menos de 2 meses"), ("celo", "No"), ("salud", "No")])
        self.assertIn("¿Hace cuánto tuvo cría?", snap["respuestas"][0]["pregunta"])
        answer, _ = animal_booking.resolve(self._reserva(macho["id"], respuestas={"salud": "Quizás"}))
        self.assertEqual(answer[1]["error"], "pregunta_sin_responder")  # una opción que no existe

    def test_las_preguntas_las_edita_el_admin_de_zoonosis_y_vuelven_a_la_cuenta(self):
        from app.core import db_animals, db_catalog
        from app.modules.turnos import animal_questions
        self.addCleanup(db_catalog.catalog_delete_row, "zoo", "questions")
        a = self._animal(sex="F")
        items =[{"id": "cria", "texto": "¿Cuándo fue el último parto?", "opciones": ["Nunca", "Hace poco"],
                  "sexos": ["hembra"]}]
        saved, err = animal_questions.save(items)
        self.assertIsNone(err)
        self.assertEqual(animal_questions.load()[0]["texto"], "¿Cuándo fue el último parto?")
        self.assertEqual(animal_questions.save([{"texto": "x", "opciones": ["solo una"]}])[0], None)
        self.assertEqual(animal_questions.save([{"texto": "", "opciones": ["a", "b"]}])[0], None)
        self.assertEqual(saved[0]["requerida"], True)
        self.assertEqual(db_animals.last_answers("30111222", [a["id"]]), {})

    def test_cada_cuenta_ve_solo_sus_animales(self):
        from app.core import db_animals
        db_accounts.create_user("30111333", "Ana", "Paz", "1980-01-01", "F", "2254550002", "secreto123",
                                email="ana@example.com")
        mio = self._animal()
        self.assertEqual([a["nombre"] for a in db_animals.list_animals("30111222")], ["Rocky"])
        self.assertEqual(db_animals.list_animals("30111333"), [])
        self.assertIsNone(db_animals.get_animal("30111333", mio["id"]))
        self.assertIsNone(db_animals.save_animal("30111333", {"name": "X"}, animal_id=mio["id"]))
        self.assertFalse(db_animals.remove_animal("30111333", mio["id"]))
        self.assertTrue(db_animals.remove_animal("30111222", mio["id"]))
        self.assertEqual(db_animals.list_animals("30111222"), [])

    def test_un_animal_sin_elegir_o_ajeno_no_reserva(self):
        from app.modules.turnos import animal_booking
        status, body = animal_booking.resolve(self._reserva(None))[0]
        self.assertEqual((status, body["error"]), (400, "animal_requerido"))
        ajeno = self._animal()
        db_accounts.create_user("30111333", "Ana", "Paz", "1980-01-01", "F", "2254550002", "secreto123",
                                email="ana@example.com")
        status, body = animal_booking.resolve(self._reserva(ajeno["id"], dni="30111333"))[0]
        self.assertEqual((status, body["error"]), (400, "animal_requerido"))

    def test_un_animal_castrado_no_se_anota_a_la_castracion(self):
        # One sentence and «Elegir otro animal» back to the service: the wizard never offers a neutered
        # animal for castration, so this only answers a direct POST or a list gone stale (Ivan 2026-11-28).
        from app.core import db_animals
        from app.modules.turnos import animal_booking
        a = self._animal(neutered=True)
        answer, snap = animal_booking.resolve(self._reserva(a["id"]))
        self.assertEqual(answer[0], 409)
        self.assertEqual(answer[1], {"error": "animal_ya_castrado", "detalle": "Rocky ya está castrado.",
                                     "accion": {"texto": "Elegir otro animal", "url": "/service/castracion-perro"}})
        self.assertIsNone(snap)
        self.assertTrue(db_animals.get_animal("30111222", a["id"])["castrado"])

    def test_la_castracion_que_anoto_el_centro_se_rechaza_igual_sin_contacto(self):
        from app.core import db_animals
        from app.modules.turnos import animal_booking
        a = self._animal()
        self.assertTrue(db_animals.mark_neutered("30111222", a["id"]))
        self._con_contacto(whatsapp="2254 55-1234", phone="2254 49-1111")
        status, body = animal_booking.resolve(self._reserva(a["id"]))[0]
        self.assertEqual((status, body["error"]), (409, "animal_ya_castrado"))
        self.assertEqual(set(body), {"error", "detalle", "accion"}, "no second way out, no center contact")
        self.assertEqual(body["accion"]["texto"], "Elegir otro animal")

    def _con_contacto(self, **contacto):
        from app.patient_web import site_centers
        centros = {"zoonosis": {"slug": "zoonosis", "name": "Zoonosis Sur", "address": "Ruta 2", "animales": True,
                                **contacto},
                   "hospital": {"slug": "hospital", "name": "Hospital", "address": "Av. 1", "phone": "2254 49-0000"}}
        p = mock.patch.object(site_centers, "_centers_by_slug", return_value=centros)
        p.start()
        self.addCleanup(p.stop)

    def test_el_rechazo_por_castrada_concuerda_con_el_sexo(self):
        from app.modules.turnos import animal_booking
        luna = self._animal(name="Luna", sex="F", neutered=True)
        rocky = self._animal(neutered=True)
        self.assertEqual(animal_booking.resolve(self._reserva(luna["id"]))[0][1]["detalle"], "Luna ya está castrada.")
        self.assertEqual(animal_booking.resolve(self._reserva(rocky["id"]))[0][1]["detalle"], "Rocky ya está castrado.")

    def _con_especies(self, con_hermano=True):
        """The catalog with a species on each castration service: dogs and, as its sibling, cats."""
        from app.modules.turnos import booking_requests as bkr
        from app.patient_web import catalog
        perro = dict(_SERVICIOS["servicios"][0], especie="perro")
        gato = dict(perro, id="castracion-gato", nombre="Castración de gato", especie="gato")
        por_id = {"castracion-perro": perro, "castracion-gato": gato}
        lista = [perro, gato, _SERVICIOS["servicios"][1]] if con_hermano else [gato, _SERVICIOS["servicios"][1]]
        for p in (mock.patch.object(bkr, "_service_full", side_effect=por_id.get),
                  mock.patch.object(catalog, "services", return_value=lista)):
            p.start()
            self.addCleanup(p.stop)

    def _reserva_de(self, servicio_id, animal_id):
        b = self._reserva(animal_id)
        b.servicio_id = servicio_id
        return b

    def test_un_animal_de_otra_especie_no_se_anota_y_va_al_servicio_de_la_suya(self):
        from app.modules.turnos import animal_booking
        self._con_especies()
        perro, gato = self._animal(), self._animal(name="Mishi", species="gato")
        answer, snap = animal_booking.resolve(self._reserva_de("castracion-gato", perro["id"]))
        self.assertEqual((answer[0], answer[1]["error"]), (400, "animal_otra_especie"))
        self.assertIsNone(snap)
        self.assertIn("Rocky", answer[1]["detalle"])
        self.assertEqual(answer[1]["detalle"], "Castración de gato no es para Rocky.")
        self.assertEqual(answer[1]["accion"], {"texto": "Pedir Castración de perro", "url": "/service/castracion-perro"})
        self.assertNotIn("accion2", answer[1])
        answer, _ = animal_booking.resolve(self._reserva_de("castracion-perro", gato["id"]))
        self.assertEqual((answer[0], answer[1]["error"]), (400, "animal_otra_especie"))
        self.assertEqual(answer[1]["accion"]["url"], "/service/castracion-gato")
        # its own species: the species never refuses it
        for servicio, animal in (("castracion-perro", perro), ("castracion-gato", gato)):
            answer, _ = animal_booking.resolve(self._reserva_de(servicio, animal["id"]))
            self.assertTrue(answer is None or answer[1]["error"] != "animal_otra_especie", answer)

    def test_la_otra_especie_se_dice_antes_que_la_castracion_sin_contacto(self):
        from app.modules.turnos import animal_booking
        self._con_especies()
        self._con_contacto(phone="2254 49-1111")
        gato = self._animal(name="Mishi", species="gato", neutered=True)
        status, body = animal_booking.resolve(self._reserva_de("castracion-perro", gato["id"]))[0]
        self.assertEqual((status, body["error"]), (400, "animal_otra_especie"))
        # Already neutered: the cat's own castration would only refuse it again, so it is not offered.
        self.assertEqual(body["accion"], {"texto": "Elegir otro animal", "url": "/service/castracion-perro"})
        self.assertNotIn("accion2", body)

    def test_la_otra_especie_lleva_al_servicio_de_la_suya(self):
        from app.modules.turnos import animal_booking
        self._con_especies()
        gato = self._animal(name="Mishi", species="gato")
        status, body = animal_booking.resolve(self._reserva_de("castracion-perro", gato["id"]))[0]
        self.assertEqual((status, body["error"]), (400, "animal_otra_especie"))
        self.assertEqual(body["accion"]["url"], "/service/castracion-gato")

    def test_sin_servicio_para_su_especie_la_salida_son_sus_otros_animales(self):
        from app.modules.turnos import animal_booking
        self._con_especies(con_hermano=False)
        perro = self._animal()
        status, body = animal_booking.resolve(self._reserva_de("castracion-gato", perro["id"]))[0]
        self.assertEqual((status, body["error"]), (400, "animal_otra_especie"))
        self.assertEqual(body["accion"], {"texto": "Elegir otro animal", "url": "/service/castracion-gato"})
        self.assertEqual(body["detalle"], "Castración de gato no es para Rocky.")

    def test_un_servicio_sin_especie_en_el_catalogo_no_filtra(self):
        from app.modules.turnos import animal_booking
        gato = self._animal(name="Mishi", species="gato")
        answer, _ = animal_booking.resolve(self._reserva(gato["id"]))
        self.assertTrue(answer is None or answer[1]["error"] != "animal_otra_especie", answer)

    def test_la_tarjeta_del_turno_nombra_la_foto_del_medico_solo_si_esta_subida(self):
        from app.modules.turnos import booking_requests as bkr
        from app.patient_web import doctor_photos
        fila = {"id": 1, "estado": "aprobada", "medico_asignado_id": "mendez-laura", "dni": "30111222"}
        with mock.patch.object(doctor_photos, "photo_url", return_value=None):
            self.assertNotIn("medico_foto_url", bkr._public_row(dict(fila)))
        with mock.patch.object(doctor_photos, "photo_url", return_value="/doctor-photo/mendez-laura?v=7") as foto:
            self.assertEqual(bkr._public_row(dict(fila))["medico_foto_url"], "/doctor-photo/mendez-laura?v=7")
            foto.assert_called_once_with("mendez-laura")
        with mock.patch.object(doctor_photos, "photo_url", side_effect=OSError("disk")):
            self.assertNotIn("medico_foto_url", bkr._public_row(dict(fila)))

    def test_el_lugar_de_un_servicio_de_animales_es_su_centro_y_no_el_principal(self):
        from app.patient_web import site_centers
        self._con_contacto(phone="2254 49-1111")
        lugar = site_centers.animal_center_place("castracion-perro")
        self.assertEqual((lugar["nombre"], lugar["url"]), ("Zoonosis Sur", "/center/zoonosis"))
        self.assertEqual(site_centers.place_text(lugar), "Zoonosis Sur, Ruta 2")
        self.assertIsNone(site_centers.animal_center_place("cardio-hosp"))
        self.assertIsNone(site_centers.animal_center_place("no-existe"))
        self.assertIsNone(site_centers.animal_center_place(None))

    def test_un_animal_sin_castrar_reserva_y_queda_su_copia(self):
        from app.modules.turnos import animal_booking
        a = self._animal()
        answer, snap = animal_booking.resolve(self._reserva(a["id"]))
        self.assertIsNone(answer)
        self.assertEqual((snap["animal_id"], snap["nombre"], snap["especie"]), (a["id"], "Rocky", "Perro"))
        self.assertEqual(snap["peso_kg"], 18.0)

    def test_el_animal_se_marca_castrado_al_atender_su_turno(self):
        from app.core import db_animals
        from app.modules.turnos import animal_booking
        a = self._animal()
        row = {"dni": "30111222", "servicio_id": "castracion-perro", "animal": {"animal_id": a["id"]}}
        self.assertTrue(animal_booking.after_visit(row))
        hecho = db_animals.get_animal("30111222", a["id"])
        self.assertTrue(hecho["castrado"])
        self.assertTrue(hecho["castrado_en"])
        self.assertFalse(animal_booking.after_visit(row))  # idempotente
        self.assertFalse(animal_booking.after_visit({"dni": "30111222", "servicio_id": "castracion-perro"}))

    def test_la_cuenta_agrega_edita_y_quita_sus_animales(self):
        from app.cuentas import animals
        u = {"dni": "30111222"}
        r = animals._save_animal_core(u, {"especie": "perro", "nombre": " Rocky ", "raza": "mestizo",
                                          "sexo": "macho", "edad_anios": "3", "peso_kg": "18,5"})
        self.assertEqual(r.status, 200)
        a = r.json_body["animal"]
        self.assertEqual((a["nombre"], a["sexo"], a["edad_anios"], a["peso_kg"]), ("Rocky", "macho", 3, 18.5))
        self.assertEqual(len(animals._animals_core(u).json_body["animales"]), 1)
        # la altura sirve cuando no se sabe el peso
        r = animals._save_animal_core(u, {"id": a["id"], "especie": "perro", "nombre": "Rocky", "altura_cm": "45"})
        self.assertEqual(r.json_body["animal"]["altura_cm"], 45)
        self.assertEqual(animals._delete_animal_core(u, {"id": a["id"]}).status, 200)
        self.assertEqual(animals._delete_animal_core(u, {"id": a["id"]}).status, 404)
        self.assertEqual(animals._animals_core(u).json_body["animales"], [])

    def test_los_datos_del_animal_se_validan_con_una_frase_clara(self):
        from app.cuentas import animals
        u = {"dni": "30111222"}
        for body in ({"nombre": ""}, {"nombre": "A", "especie": "dragon"}, {"nombre": "A", "sexo": "x"},
                     {"nombre": "A", "edad_anios": "abc"}, {"nombre": "A", "edad_anios": "40"},
                     {"nombre": "A", "peso_kg": "900"}, {"nombre": "A", "altura_cm": "500"}):
            r = animals._save_animal_core(u, body)
            self.assertEqual(r.status, 400, body)
            self.assertTrue(r.json_body["error"], body)

    def test_solo_la_visita_deja_castrado_para_siempre(self):
        from app.core import db_animals
        from app.cuentas import animals
        u = {"dni": "30111222"}
        # lo que la persona tildó por su cuenta, lo puede corregir
        a = self._animal(neutered=True)
        r = animals._save_animal_core(u, {"id": a["id"], "nombre": "Rocky", "castrado": False})
        self.assertFalse(r.json_body["animal"]["castrado"])
        # lo que dejó la visita atendida, no
        db_animals.mark_neutered("30111222", a["id"])
        r = animals._save_animal_core(u, {"id": a["id"], "nombre": "Rocky", "castrado": False})
        self.assertTrue(r.json_body["animal"]["castrado"])

    def test_el_validador_del_centro_normaliza_los_interruptores(self):
        out, err = catalog._validate_center({"slug": "x", "name": "X", "animales": 1, "hsi_off": "si"}, True)
        self.assertIsNone(err)
        self.assertIs(out.get("animales"), True)
        self.assertIs(out.get("hsi_off"), True)
        out, err = catalog._validate_center({"slug": "y", "name": "Y", "animales": False, "hsi_off": ""}, True)
        self.assertNotIn("animales", out)
        self.assertNotIn("hsi_off", out)

    # ---- la pantalla Animales y sus preguntas (2026-11-26) --------------------------------------

    def _visita(self, animal, servicio="castracion-perro"):
        import sqlalchemy as sa
        from app.core import schema_model as sm, sqlcore
        rid = db_booking.create_booking_request("30111222", "Sofía", "Herrera", "1953-08-11", "2254550001",
                                                servicio, "zoonosis")
        with db._connect() as conn, conn.cursor() as cur:
            sqlcore.run(cur, sa.update(sm.booking_requests).where(sm.booking_requests.c.id == rid).values(
                animal={"animal_id": animal["id"], "nombre": animal["nombre"]}))
        return rid

    def _como(self, scope, permisos):
        """Cuenta con ese alcance de centros y esos permisos (Zoonosis = {'zoonosis'})."""
        for p in (mock.patch.object(admin_auth, "centros_permitidos", lambda identity: scope),
                  mock.patch.object(admin_auth, "active_permissions", lambda: set(permisos)),
                  mock.patch.object(admin_auth, "zoonosis_center_ids", lambda: {"zoonosis"})):
            p.start()
            self.addCleanup(p.stop)

    def test_animales_de_escritorio_con_dueno_y_visitas(self):
        from app.core import db_animals
        rocky, luna = self._animal(), self._animal(name="Luna", sex="F")
        self._visita(rocky)
        rows = db_animals.desk_list()
        self.assertEqual([r["nombre"] for r in rows], ["Luna", "Rocky"])  # el más nuevo primero
        by = {r["nombre"]: r for r in rows}
        self.assertEqual(by["Rocky"]["dueno"]["dni"], "30111222")
        self.assertEqual(by["Rocky"]["dueno"]["nombre"], "Sofía Herrera")
        self.assertEqual([v["servicio"] for v in by["Rocky"]["visitas"]], ["castracion-perro"])
        self.assertEqual(by["Luna"]["visitas"], [])

    def test_la_cuenta_del_hospital_no_ve_animales_y_la_de_zoonosis_si(self):
        self._animal()
        self._como({"hospital"}, {"solicitudes", "pacientes"})
        r = _CLIENT_ANIMALS.request("GET", "/api/admin/animals", headers=_admin_headers())
        # The hospital's world has no animals at all: the route itself is closed to it (403), it
        # is not an empty list (tests/test_zoonosis_isolation.py holds the gate).
        self.assertEqual(r.status_code, 403)
        self._como({"zoonosis"}, {"animales"})
        r = _CLIENT_ANIMALS.request("GET", "/api/admin/animals", headers=_admin_headers())
        self.assertEqual([a["nombre"] for a in r.json()["animales"]], ["Rocky"])
        self._como(None, {"animales"})  # el administrador general también
        r = _CLIENT_ANIMALS.request("GET", "/api/admin/animals", headers=_admin_headers())
        self.assertEqual(len(r.json()["animales"]), 1)

    def test_solo_el_administrador_de_zoonosis_edita_las_preguntas(self):
        from app.modules.turnos import animal_questions
        nueva = [{"texto": "¿Tiene alguna enfermedad?", "opciones": ["Sí", "No"], "especies": ["perro"],
                  "sexos": [], "requerida": True}]
        self._como({"zoonosis"}, {"animales"})  # la mesa: lee, no edita
        r = _CLIENT_ANIMALS.request("GET", "/api/admin/animal-questions", headers=_admin_headers())
        self.assertEqual((r.status_code, r.json()["editable"]), (200, False))
        r = _CLIENT_ANIMALS.request("PUT", "/api/admin/animal-questions", json={"preguntas": nueva},
                                    headers=_admin_headers())
        self.assertEqual(r.status_code, 403)
        self._como({"hospital"}, {"animales", "usuarios"})  # el hospital nunca
        r = _CLIENT_ANIMALS.request("PUT", "/api/admin/animal-questions", json={"preguntas": nueva},
                                    headers=_admin_headers())
        self.assertEqual(r.status_code, 403)
        self._como({"zoonosis"}, {"animales", "usuarios"})  # el administrador de Zoonosis
        r = _CLIENT_ANIMALS.request("PUT", "/api/admin/animal-questions", json={"preguntas": nueva},
                                    headers=_admin_headers())
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual([q["texto"] for q in animal_questions.load()], ["¿Tiene alguna enfermedad?"])

    def test_una_pregunta_sin_opciones_se_rechaza(self):
        self._como({"zoonosis"}, {"animales", "usuarios"})
        r = _CLIENT_ANIMALS.request("PUT", "/api/admin/animal-questions", headers=_admin_headers(),
                                    json={"preguntas": [{"texto": "¿Algo?", "opciones": []}]})
        self.assertEqual(r.status_code, 400, r.json())


    # ---- el camino del dueño: el animal en Mis turnos, su turno en Mis animales, la edad en meses (2026-11-27)

    _GUIAS = [
        {"id": "vacuna", "match": ["vacuna", "castracion"], "traer": ["Carnet de vacunas"], "preparacion": []},
        {"id": "castracion-animal", "animales": True, "match": ["castracion"],
         "traer": ["Tu DNI", "Correa o transportadora"], "preparacion": ["Ayuno de 8 horas"]},
    ]

    def _con_guias(self):
        from app.patient_web import site_catalog
        p = mock.patch.object(site_catalog, "_preparations", return_value=[dict(g) for g in self._GUIAS])
        p.start()
        self.addCleanup(p.stop)

    def _turno_de(self, animal, **valores):
        import sqlalchemy as sa
        from app.core import schema_model as sm, sqlcore
        rid = self._visita(animal)
        if valores:
            with db._connect() as conn, conn.cursor() as cur:
                sqlcore.run(cur, sa.update(sm.booking_requests).where(sm.booking_requests.c.id == rid).values(**valores))
        return rid

    def test_mis_turnos_trae_el_animal_del_turno(self):
        from app.modules.turnos import booking_requests as bkr
        rid = self._visita(self._animal())
        fila = [r for r in db_booking.list_by_dni("30111222") if r["id"] == rid][0]
        self.assertEqual(fila["animal"]["nombre"], "Rocky")
        self.assertEqual(bkr._public_row(fila)["animal_nombre"], "Rocky")

    def test_la_tarjeta_del_turno_de_un_animal_lleva_la_guia_de_animales(self):
        from app.modules.turnos import booking_requests as bkr
        self._con_guias()
        rid = self._visita(self._animal())
        fila = [r for r in db_booking.list_by_dni("30111222") if r["id"] == rid][0]
        guias = bkr._public_row(fila)["preparacion"]
        self.assertEqual([g["id"] for g in guias], ["castracion-animal"])
        # sin animal en el turno, la tarjeta no inventa una guía
        sin = db_booking.create_booking_request("30111222", "Sofía", "Herrera", "1953-08-11", "2254550001",
                                                "castracion-perro", "zoonosis")
        fila = [r for r in db_booking.list_by_dni("30111222") if r["id"] == sin][0]
        self.assertEqual(bkr._public_row(fila)["preparacion"], [])

    def test_la_guia_es_de_personas_o_de_animales_nunca_de_las_dos(self):
        from app.patient_web import site_preparation
        self._con_guias()
        self.assertEqual(site_preparation._prep_match("Castración de perro", animales=True)["id"], "castracion-animal")
        self.assertEqual(site_preparation._prep_match("Castración de perro")["id"], "vacuna")
        # la vacuna de un animal no muestra la preparación de la vacuna de una persona
        self.assertIsNone(site_preparation._prep_match("Vacuna antirrábica", animales=True))
        self.assertEqual(site_preparation.prep_for_service(catalog.service_by_id("castracion-perro"))["id"],
                         "castracion-animal")
        self.assertIsNone(site_preparation.prep_for_service(catalog.service_by_id("cardio-hosp")))

    def test_mis_animales_muestra_el_turno_que_viene_y_que_llevar(self):
        from app.cuentas import animals
        self._con_guias()
        rocky, luna = self._animal(), self._animal(name="Luna", sex="F")
        cuando = datetime.now(tz.tzinfo()) + timedelta(days=3)
        rid = self._turno_de(rocky, status="aprobada", appointment_at=cuando)
        pasado = self._turno_de(luna, status="aprobada", appointment_at=cuando - timedelta(days=9))
        by = {a["nombre"]: a for a in animals._animals_core({"dni": "30111222"}).json_body["animales"]}
        turnos = by["Rocky"]["turnos"]
        self.assertEqual([(t["id"], t["estado"], t["servicio_nombre"]) for t in turnos],
                         [(rid, "aprobada", "Castración de perro")])
        self.assertEqual(turnos[0]["turno"][:10], cuando.date().isoformat())
        self.assertEqual(turnos[0]["llevar"], ["Tu DNI", "Correa o transportadora"])
        # un turno que ya pasó no es «el que viene»
        self.assertTrue(pasado)
        self.assertEqual(by["Luna"]["turnos"], [])

    def test_un_pedido_pendiente_cuenta_con_la_hora_que_pidio(self):
        from app.core import db_animals
        rocky = self._animal()
        pedido = datetime.now(tz.tzinfo()) + timedelta(days=5)
        sin_hora = self._turno_de(rocky)
        con_hora = self._turno_de(rocky, requested_at=pedido)
        self._turno_de(rocky, status="cancelada")
        turnos = db_animals.open_bookings("30111222")[rocky["id"]]
        # primero el que tiene fecha; el cancelado no figura
        self.assertEqual([t["id"] for t in turnos], [con_hora, sin_hora])
        self.assertIsNone(turnos[1]["turno"])
        self.assertEqual(db_animals.open_bookings("99999999"), {})

    def test_mis_animales_ofrece_pedir_el_turno_de_cada_animal(self):
        # Ronda 7z, hallazgo 69: en «Mis animales» un animal sin turno tenía sólo Editar/Quitar.
        from app.cuentas import animals
        self._con_especies()
        rocky = self._animal()
        self._animal(name="Mishi", species="gato", neutered=True)
        self._animal(name="Toto", species="otro")
        by = {a["nombre"]: a for a in animals._animals_core({"dni": "30111222"}).json_body["animales"]}
        self.assertEqual(by["Rocky"]["reservar"], {"servicio": "castracion-perro", "servicio_nombre": "Castración de perro"})
        # castrado, u otra especie, sin otro servicio que lo tome: no hay botón que lleve a un rechazo
        self.assertIsNone(by["Mishi"]["reservar"])
        self.assertIsNone(by["Toto"]["reservar"])
        # con su turno ya pedido para ese servicio, tampoco
        self._turno_de(rocky)
        by = {a["nombre"]: a for a in animals._animals_core({"dni": "30111222"}).json_body["animales"]}
        self.assertIsNone(by["Rocky"]["reservar"])

    def test_un_servicio_sin_turnos_no_se_ofrece_desde_mis_animales(self):
        # Un servicio por orden de llegada nunca ofrece turnos: el botón no lleva a él.
        from app.cuentas import animals
        self._con_especies()
        llegada = dict(_SERVICIOS["servicios"][0], especie="perro", modo="walkin")
        self.assertEqual(animals._animal_services([llegada]), [])
        self.assertEqual(animals._animal_services([dict(llegada, apertura_mismo_dia=True)]), [dict(llegada, apertura_mismo_dia=True)])

    def test_un_servicio_con_aviso_activo_no_se_ofrece_desde_mis_animales(self):
        # Pinamar: «Vacuna antirrábica temporalmente no disponible» en su página; el botón principal
        # de «Mis animales» no puede llevar a lo que la misma página pide consultar antes.
        from app.cuentas import animals
        from app.patient_web import site_catalog
        self._con_especies()
        servicio = dict(_SERVICIOS["servicios"][0], especie="perro")
        aviso = {"id": "falta", "title": "Temporalmente no disponible", "service_ids": [servicio["id"]]}
        with mock.patch.object(site_catalog, "_announcements", return_value=[aviso]):
            self.assertEqual(animals._animal_services([servicio]), [])
        with mock.patch.object(site_catalog, "_announcements", return_value=[]):
            self.assertEqual(animals._animal_services([servicio]), [servicio])
        propio = dict(servicio, announcement={"body": "Sin dosis por ahora"})
        with mock.patch.object(site_catalog, "_announcements", return_value=[]):
            self.assertEqual(animals._animal_services([propio]), [])

    def test_un_pedido_pendiente_con_la_hora_ya_pasada_no_es_el_turno_que_viene(self):
        # «Mis turnos» lo pone en Anteriores como «No llegó a confirmarse»: «Mis animales» no puede
        # decir a la vez «pedido, falta la confirmación» (ronda 7z, hallazgo 71), ni ese pedido
        # vencido impide pedir de nuevo.
        from app.core import db_animals
        rocky = self._animal()
        self._turno_de(rocky, requested_at=datetime.now(tz.tzinfo()) - timedelta(days=2))
        self.assertEqual(db_animals.open_bookings("30111222"), {})
        self.assertEqual(db_animals.open_services("30111222"), {})
        self.assertIsNone(db_animals.open_request_of("30111222", rocky["id"], "castracion-perro"))
        # uno con la hora por delante sí guarda su lugar
        vigente = self._turno_de(rocky, requested_at=datetime.now(tz.tzinfo()) + timedelta(days=2))
        self.assertEqual(db_animals.open_request_of("30111222", rocky["id"], "castracion-perro"), vigente)

    def test_los_emails_del_turno_de_un_animal_llevan_su_guia(self):
        from app.notifications import send
        self._con_guias()
        prep = send._prep_of({"ai_json": {}, "animal": {"animal_id": 1}, "servicio_id": "castracion-perro"})
        self.assertEqual([p.get("id") for p in prep], ["castracion-animal"])
        # el turno de una persona no toma la guía de animales; la orden leída manda
        self.assertEqual(send._prep_of({"ai_json": {}, "servicio_id": "castracion-perro"}), [])
        leida = [{"id": "x"}]
        self.assertEqual(send._prep_of({"ai_json": {"preparacion": leida}, "animal": {"animal_id": 1},
                                        "servicio_id": "castracion-perro"}), leida)

    def test_la_guia_para_animales_conserva_su_marca_al_guardarse(self):
        doc, err = catalog._validate_preparation(
            {"nombre": "Castración", "match": ["castracion"], "animales": True}, True)
        self.assertIsNone(err)
        self.assertIs(doc["animales"], True)
        doc, _ = catalog._validate_preparation({"nombre": "Eco", "match": ["eco"], "animales": "no"}, True)
        self.assertNotIn("animales", doc)

    def test_el_peso_va_en_la_linea_del_animal(self):
        """The veterinarian doses by the weight: the card and the row of «Pacientes de hoy» both
        show `animal_texto`, so the weight the owner loaded closes that line."""
        from app.core import animal_text
        rocco = {"especie": "Perro", "nombre": "Rocco", "raza": "Bulldog francés", "sexo": "macho",
                 "edad_anios": 2, "peso_kg": 11.0}
        self.assertEqual(animal_text.line(rocco), "Perro, Rocco, Bulldog francés, Macho, 2 años, 11 kg")
        self.assertTrue(animal_text.line(dict(rocco, peso_kg=4.5)).endswith(", 4,5 kg"))
        for sin_peso in (None, 0, "", True):
            self.assertTrue(animal_text.line(dict(rocco, peso_kg=sin_peso)).endswith("2 años"), sin_peso)

    def test_el_hsi_no_se_le_ofrece_a_zoonosis(self):
        """Animals never go to HSI and the gate refuses the extension's route to a Zoonosis
        account, so neither «Pacientes de hoy» nor Solicitudes offers it the extension."""
        from app.auth import admin_auth
        from app.core import hsi_extension
        from app.modules.turnos import booking_queue, booking_requests, doctor_appointments
        donde = {"url": "https://example.test/ext", "tienda": True}
        mesa = {"usuario": "mesa", "rol": "admisionista"}
        with mock.patch.object(hsi_extension, "install", lambda: donde), \
                mock.patch.object(hsi_extension, "store_url", lambda: "https://example.test/ext"), \
                mock.patch.object(booking_requests, "_emr_sync_enabled", lambda: False):
            for es_zoo, espera in ((False, donde), (True, None)):
                with mock.patch.object(admin_auth, "is_zoonosis_identity", lambda i, z=es_zoo: z):
                    self.assertEqual(doctor_appointments.hsi_install(mesa), espera)
                    status, cola = booking_queue._admin_list_core(mesa, {})
                    self.assertEqual(status, 200)
                    self.assertEqual(cola["hsi_instalar"], espera)
                    self.assertEqual(bool(cola["hsi_extension"]), not es_zoo)
                    self.assertIs(cola["emr_sync_active"], False)

    def test_el_veterinario_no_tiene_entrevista_previa(self):
        """«Entrevista previa» is the interview of a person before the visit: the veterinarian's
        day carries no switch for it, a hospital doctor's day keeps it."""
        from app.modules.turnos import doctor_appointments as da
        cfg = {"efectivo": True, "override": None, "cartel_url": "/x"}
        quien = {"usuario": "vet", "rol": "medico"}
        with mock.patch.object(da.db_operators, "operator_doctor_id", lambda u: "vet"), \
                mock.patch.object(da, "doctor_of", lambda mid: {"id": "vet", "nombre": "Laura Mendez"}), \
                mock.patch.object(da, "_entrevista_config", lambda mid, doc: cfg), \
                mock.patch.object(da, "_entrevistas_sin_turno", lambda *a: []):
            for es_zoo, espera in ((True, None), (False, cfg)):
                with mock.patch.object(admin_auth, "is_zoonosis_identity", lambda i, z=es_zoo: z):
                    dia = da.day_queue_data(quien, da._today_art_iso(), None)
                self.assertEqual(dia["entrevista_config"], espera, es_zoo)

    def test_la_busqueda_sin_nadie_ese_dia_dice_el_turno_de_otro_dia(self):
        """A search that finds nobody on the day shown names that person's next appointments on
        other days — by the owner or by the animal — inside the account's own centres only."""
        from datetime import datetime, timedelta, timezone
        from app.modules.turnos import doctor_appointments as da
        hoy = datetime.fromisoformat(da._today_art_iso() + "T12:00:00").replace(tzinfo=da._ART)
        def fila(i, dias, nombre, apellido, centro, animal=None):
            return {"id": i, "dni": str(30000000 + i), "nombre": nombre, "apellido": apellido,
                    "centro_slug": centro, "animal": animal,
                    "turno_dt": (hoy + timedelta(days=dias)).astimezone(timezone.utc)}
        filas = [fila(1, 0, "Marco", "Pérez", "zoo"),
                 fila(2, 3, "Marco", "Pérez", "zoo", {"especie": "Gato", "nombre": "Nina"}),
                 fila(3, 4, "Marco", "Pérez", "hospital"),
                 fila(4, 5, "Sofía", "González", "zoo", {"especie": "Perro", "nombre": "Rocco"})]
        vistos = []
        quien = {"usuario": "mesa", "rol": "operador"}
        dia = da._today_art_iso()
        with mock.patch.object(da.db_booking, "list_approved_future", lambda *a, **k: list(filas)), \
                mock.patch.object(da.db_slots, "approved_calendar_groups", lambda: []), \
                mock.patch.object(admin_auth, "centros_permitidos", lambda i: {"zoo"}), \
                mock.patch.object(da, "_log_shown", lambda i, a, t: vistos.extend(x["id"] for x in t)):
            def otros(q):
                return da.queue_calendar_data(quien, dia, dia, dia, q=q).get("otros_dias")
            por_dueno = otros("marco perez")
            self.assertEqual([(t["paciente"], t["animal_texto"]) for t in por_dueno],
                             [("Marco Pérez", "Gato, Nina")])
            self.assertEqual(por_dueno[0]["dia"], (hoy + timedelta(days=3)).date().isoformat())
            self.assertEqual(set(por_dueno[0]), {"dia", "hora", "paciente", "animal_texto"})
            self.assertEqual(vistos, [2])
            self.assertEqual([t["paciente"] for t in otros("rocco")], ["Sofía González"])
            self.assertEqual([t["paciente"] for t in otros("30000004")], ["Sofía González"])
            self.assertEqual([t["paciente"] for t in otros("30.000.004")], ["Sofía González"])
            # never the species, a loose digit or the middle of a word: it would name anyone
            self.assertEqual(otros("perro"), [])
            self.assertEqual(otros("gato 3"), [])
            self.assertEqual(otros("arco"), [])
            self.assertEqual(otros("30 000"), [])
            self.assertEqual(otros("ma"), [])
            self.assertEqual(otros("nadie"), [])
            self.assertIsNone(otros(None))

    def test_la_edad_de_un_cachorro_se_dice_en_meses(self):
        from app.core import animal_text, db_animals
        from app.cuentas import animals
        from datetime import date
        u = {"dni": "30111222"}
        a = animals._save_animal_core(u, {"nombre": "Coco", "edad_meses": "8"}).json_body["animal"]
        self.assertEqual((a["edad_anios"], a["edad_meses"]), (0, 8))
        self.assertEqual(animal_text.age_text(a["edad_anios"], a["edad_meses"]), "8 meses")
        self.assertEqual(animal_text.age_text(0, 1), "1 mes")
        self.assertEqual(animal_text.age_text(3, None), animal_text.age_text(3))
        # «0,5» años escrito a mano son seis meses, nunca «0,5»
        a = animals._save_animal_core(u, {"nombre": "Mora", "edad_anios": "0,5"}).json_body["animal"]
        self.assertEqual((a["edad_anios"], a["edad_meses"]), (0, 6))
        # desde los dos años la edad se dice en años
        a = animals._save_animal_core(u, {"nombre": "Toby", "edad_meses": "30"}).json_body["animal"]
        self.assertEqual((a["edad_anios"], a["edad_meses"]), (2, None))
        # la edad en años enteros sigue igual, sin mes
        a = animals._save_animal_core(u, {"nombre": "Rex", "edad_anios": "3"}).json_body["animal"]
        self.assertEqual((a["edad_anios"], a["edad_meses"]), (3, None))
        self.assertEqual(animals._save_animal_core(u, {"nombre": "X", "edad_meses": "-2"}).status, 400)
        # el mes de nacimiento hace crecer la edad sola
        hoy = date(2026, 11, 27)
        self.assertEqual(db_animals.birth_of(months=8, today=hoy), (2026, 3))
        self.assertEqual(db_animals.birth_of(months=11, today=hoy), (2025, 12))
        self.assertEqual(db_animals._age(2026, 3, today=hoy), (0, 8))
        self.assertEqual(db_animals._age(2026, 11, today=hoy), (0, 1))  # recién nacido: «1 mes», nunca 0
        self.assertEqual(db_animals._age(2025, 3, today=hoy), (1, None))
        self.assertEqual(db_animals._age(2023, None, today=hoy), (3, None))
        self.assertEqual(db_animals._age(None, None, today=hoy), (None, None))

    def test_la_copia_del_animal_en_el_turno_lleva_los_meses(self):
        from app.cuentas import animals
        from app.modules.turnos import animal_booking
        a = animals._save_animal_core({"dni": "30111222"}, {"especie": "perro", "nombre": "Coco", "sexo": "macho",
                                                            "edad_meses": "8", "peso_kg": "6"}).json_body["animal"]
        answer, snap = animal_booking.resolve(self._reserva(a["id"]))
        self.assertIsNone(answer)
        self.assertEqual(snap.get("edad_meses"), 8)

    def test_la_pagina_de_un_centro_de_animales_dice_veterinarios(self):
        from app.patient_web import site_centers
        self.assertTrue(site_centers.sees_animals("zoonosis"))
        self.assertFalse(site_centers.sees_animals("hospital"))
        self.assertFalse(site_centers.sees_animals(None))
        titulo, palabras = site_centers.professionals_wording(True)
        self.assertEqual(titulo, "Veterinarios")
        self.assertEqual(palabras["medico"]["label"], "Veterinario")
        titulo, palabras = site_centers.professionals_wording(False)
        self.assertNotEqual(titulo, "Veterinarios")
        self.assertEqual(palabras, {})

    def test_los_servicios_de_un_centro_de_animales_no_nombran_la_orden_medica(self):
        from app.patient_web import site_listing, site_page_centers

        def columnas(slug):
            c = [x for x in catalog.centers() if x.get("slug") == slug][0]
            svs = [s for s in catalog.services() if s.get("centro") == slug]
            self.assertTrue(svs, slug)
            with mock.patch.object(site_listing, "_cols", wraps=site_listing._cols) as cols:
                site_page_centers._center_services_html(c, svs, "", False)
            return cols.call_args.args

        self.assertNotIn("orden", columnas("zoonosis"))
        self.assertIn("proximo", columnas("zoonosis"))
        self.assertIn("orden", columnas("hospital"))


if __name__ == "__main__":
    unittest.main()
