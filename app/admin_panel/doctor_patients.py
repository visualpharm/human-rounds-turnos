"""doctor_patients.py — «Mis pacientes» (rol médico, 2026-08-01): el roster
LONGITUDINAL de un médico — todo paciente alguna vez referido, no sólo el de
hoy (eso es «Pacientes de hoy», doctor_appointments.py). It is a patient list,
not a triage queue (product owner, 2026-11-29): whoever has an appointment
coming is first, soonest first, everyone else by name; each row says the
patient's age, attendance and one line about their health (`salud`, from the
health profile — what the person lives with, never the last interview).

  GET /api/admin/doctor-patients[?medico=<id>]
    - rol medico: SIEMPRE sus propios pacientes (medico_id de la cuenta,
      operator_doctor_id) — el query param se ignora, mismo criterio que
      day-queue (doctor_appointments._day_queue).
    - rol admin/operador: ?medico=<id> elige a quién mirar; sin parámetro,
      lista vacía + el picker de médicos (más simple que inventar "todos los
      pacientes de todos los médicos", que ya es la sección Pacientes).

Cada paciente combina dos fuentes independientes (db_clinical.patients_of_doctor +
db_clinical.interviews_of_doctor, ver sus docstrings): una solicitud referida a este
médico por id, o una entrevista previa cuyo doctor_id es este médico —
incluye las que nunca matchearon una solicitud (QR sin turno). Best-effort:
si el módulo intake está apagado o su lectura falla, el roster sigue
mostrando los pacientes con turno, sólo sin columna de entrevista.

The native FastAPI router in `doctor_patients_router.py` owns the HTTP
boundary. This module contains only its synchronous domain functions.
"""

import unicodedata
from datetime import datetime, timezone

from app.core import access_log
from app.core import db_clinical
from app.core import patient_contact
from app.core.status_error import MessageStatusError
from app.modules.turnos import doctor_appointments
from app.core import tz as _tz

_ART = _tz.tzinfo()  # instalación (zoneinfo, DST-safe — ver tz.py)


class DoctorPatientsError(MessageStatusError):
    """A 400 the caller turns into `{"error": str(exc)}` at `.status`."""


def build_payload(identity, medico_param):
    """Pure port of `_list`'s body (post-gate) — `medico_param` is the raw
    (possibly empty/None) `?medico=` query value."""
    # Sólo el admin elige de qué médico ver la lista; todo otro rol (el
    # médico, y desde K10 un rol propio con «atención médica») ve la de SU
    # médico vinculado, diga lo que diga ?medico=. Con «todos los pacientes»
    # (responsable del producto, 2026-10-23) elige como el admin; sin ?medico= arranca por la de
    # su médico vinculado, si tiene (la pantalla del médico no lo manda).
    acotado = access_log.scoped(identity)

    if acotado:
        medico_id = access_log.doctor_id(identity)
        if not medico_id:
            raise DoctorPatientsError(400, "cuenta_sin_medico")
    else:
        medico_id = (medico_param or "").strip() or None
        if not medico_id and identity.get("rol") != "admin":
            medico_id = access_log.doctor_id(identity) or None

    if not medico_id:
        return {"medico_id": None, "medico": None, "items": [],
                "medicos": _medicos_opciones()}

    medico = _doctor_of(medico_id)
    # The last interview only exists for a doctor with the pre-consult
    # interview on (product owner, 2026-10-27): off, neither its column nor its
    # data travel — same flag and rule as «Mis turnos». The line about the
    # person (`salud`, 2026-11-29) is the health profile and travels either way.
    entrevista_activa = doctor_appointments._intake_on_for(medico)
    items = _build(medico_id, entrevista_activa)
    # The list says one line of each patient's health profile and links their
    # last interview: every patient shown goes into the access log.
    access_log.record_many(identity, "mis_pacientes", [(i.get("dni"), medico_id) for i in items])
    payload = {
        "medico_id": medico_id,
        "medico": (medico or {}).get("nombre") or None,
        "entrevista_activa": entrevista_activa,
        "items": items,
    }
    if not acotado:
        payload["medicos"] = _medicos_opciones()
    return payload


def _doctor_of(medico_id):
    try:
        return doctor_appointments.doctor_of(medico_id)
    except Exception:  # noqa: BLE001
        return None


def _medicos_opciones():
    """[{id,nombre}] para el picker admin/operador — sin las filas rol
    (Enfermería/Técnico/Administrativo) que no ven pacientes propios."""
    try:
        from app.patient_web import catalog
        return sorted(
            ({"id": m.get("id"), "nombre": m.get("nombre")}
             for m in catalog.doctors() if m.get("id") and m.get("nombre") and not m.get("rol")),
            key=lambda m: (m.get("nombre") or "").lower(),
        )
    except Exception:  # noqa: BLE001
        return []


def _entrevistas_de_doctor(medico_id):
    """This doctor's pre-consult interviews (modules/intake), by NAME: the
    "interviews_of_doctor" hook that modules/intake/app.py registers.
    Best-effort: if the intake module is off or its read fails, [] — the
    roster keeps showing patients with appointments, only without the
    interview column (hooks.call() fires nothing while the module is off
    and swallows an exception from a body that blows up)."""
    try:
        from app.core import app_modules
        res = app_modules.hooks.call("interviews_of_doctor", medico_id)
        return res[0] if res else []
    except Exception:  # noqa: BLE001
        return []


def _build(medico_id, con_entrevistas=True):
    try:
        solicitudes = db_clinical.patients_of_doctor(medico_id)
    except Exception:  # noqa: BLE001
        solicitudes = []

    entrevistas = _entrevistas_de_doctor(medico_id) if con_entrevistas else []

    ahora = datetime.now(timezone.utc)
    por_dni = {}

    def paciente(dni):
        return por_dni.setdefault(dni, {
            "dni": dni, "nombre": None, "nacimiento": None, "contacto": None,
            "_ultima_entrevista": None, "_proximo_turno": None, "ultimo_turno": None,
        })

    for r in solicitudes:
        dni = str(r.get("dni") or "").strip()
        if not dni:
            continue
        p = paciente(dni)
        nombre = " ".join(x for x in (r.get("nombre"), r.get("apellido")) if x).strip()
        if nombre and not p["nombre"]:
            p["nombre"] = nombre
        if not p.get("_solicitud"):
            # the NEWEST request decides who to call (solicitudes come
            # newest first) — same rule as «Mis turnos», core/patient_contact.py
            p["_solicitud"] = r
            p["_centro"] = r.get("centro_slug")
        if not p["nacimiento"] and r.get("nacimiento"):
            p["nacimiento"] = str(r.get("nacimiento"))
        turno_dt = r.get("turno_dt")
        if r.get("estado") == "aprobada" and turno_dt and turno_dt >= ahora:
            actual = p["_proximo_turno"]
            if not actual or turno_dt < actual["_dt"]:
                p["_proximo_turno"] = {"_dt": turno_dt, "fecha": turno_dt.astimezone(_ART).isoformat()}
        elif r.get("estado") == "aprobada" and turno_dt:
            dia = turno_dt.astimezone(_ART).date().isoformat()
            if not p["ultimo_turno"] or dia > p["ultimo_turno"]:
                p["ultimo_turno"] = dia

    for iv in entrevistas:
        dni = str(iv.get("dni") or "").strip()
        if not dni:
            continue
        p = paciente(dni)
        nombre = " ".join(x for x in (iv.get("entered_name"), iv.get("entered_surname")) if x).strip()
        if nombre and not p["nombre"]:
            p["nombre"] = nombre
        creado = iv.get("created")
        actual = p["_ultima_entrevista"]
        if not actual or (creado and (not actual["_dt"] or creado > actual["_dt"])):
            p["_ultima_entrevista"] = {
                "_dt": creado,
                "id": iv.get("id"),
                "triage": iv.get("triage"),
                "resumen": iv.get("summary"),
                "estado": iv.get("status"),
                "fecha": _tz.iso(creado),
            }

    solicitudes_contacto = [p.get("_solicitud") or {"dni": dni} for dni, p in por_dni.items()]
    try:
        usuarios = db_clinical.users_by_dnis(sorted(set(por_dni) | set(patient_contact.personas_de(solicitudes_contacto))))
    except Exception:  # noqa: BLE001
        usuarios = {}
    con_solicitud = {dni for dni, p in por_dni.items() if p.get("_solicitud")}
    for dni, p in por_dni.items():
        u = usuarios.get(dni)
        if u:
            nombre_cta = " ".join(x for x in (u.get("nombre"), u.get("apellido")) if x).strip()
            if nombre_cta:
                p["nombre"] = nombre_cta
            if u.get("nacimiento"):
                p["nacimiento"] = str(u.get("nacimiento"))
        s = p.pop("_solicitud", None) or {}
        p.update(patient_contact.contacto(dni, s.get("solicitante_dni"), s.get("contacto"), usuarios))

    # The line about the person, their age and their attendance are read only
    # for this doctor's OWN patients — someone with a request on this doctor's
    # agenda (`db_clinical.doctor_has_patient`). A DNI typed into a door-QR
    # interview that matched no appointment is on the list with its interview,
    # and nothing else of that person travels. A Zoonosis request is keyed by
    # the owner's DNI: the owner's health and age are not the animal's.
    propios = {dni: p for dni, p in por_dni.items() if dni in con_solicitud}
    for dni, p in por_dni.items():
        if dni not in propios or _es_zoonosis(p.get("_centro")):
            p["nacimiento"] = None
    perfiles = _perfiles([dni for dni, p in propios.items() if not _es_zoonosis(p.get("_centro"))])
    asistencia = _asistencia(propios)

    items = []
    for dni, p in por_dni.items():
        iv = p.pop("_ultima_entrevista")
        turno = p.pop("_proximo_turno")
        orden_turno = turno.pop("_dt") if turno else None
        if iv:
            iv.pop("_dt", None)
        p.pop("_centro", None)
        p["ultima_entrevista"] = iv
        p["proximo_turno"] = turno
        p["salud"] = _salud(perfiles.get(dni))
        if asistencia.get(dni):
            p["ranking"] = asistencia[dni]
        items.append((orden_turno, p))

    # A patient list, not a triage queue (product owner, 2026-11-29): whoever
    # comes next is first, soonest appointment first; everyone else by name.
    def clave(par):
        orden_turno, p = par
        return (orden_turno is None, orden_turno or ahora, _plano(p.get("nombre")), str(p.get("dni") or ""))

    items.sort(key=clave)
    return [p for _, p in items]


def _plano(texto):
    """A name as it sorts: no case, no accents; a patient with no name goes last."""
    texto = unicodedata.normalize("NFD", str(texto or "").strip().lower())
    return "".join(c for c in texto if not unicodedata.combining(c)) or "￿"


def _perfiles(dnis):
    """The health profile of each of these patients, one query. Best-effort:
    the list never goes down over its one line about the patient."""
    try:
        return db_clinical.health_profiles_by_dnis(list(dnis))
    except Exception:  # noqa: BLE001
        return {}


def _es_zoonosis(centro_slug):
    """Whether the patient's newest request is at a centre that sees animals."""
    try:
        from app.modules.turnos import booking_requests_store as store
        mundo = store.attendance_world(centro_slug)
        return bool(mundo) and mundo[0] == "zoo"
    except Exception:  # noqa: BLE001
        return False


def _asistencia(por_dni):
    """The attendance ranking of each patient, one query per world (Zoonosis
    and the hospital never score each other's visits) — the same datum and the
    same best-effort contract as «Mis turnos» (doctor_appointments._add_ranking)."""
    try:
        from app.modules.turnos import booking_requests_store as store
        from app.modules.turnos import patient_ranking
        por_mundo = {}
        for dni, p in por_dni.items():
            por_mundo.setdefault(store.attendance_world(p.get("_centro")), []).append(dni)
        out = {}
        for mundo, dnis in por_mundo.items():
            out.update(patient_ranking.by_dnis(dnis, mundo=mundo) if mundo else patient_ranking.by_dnis(dnis))
        return out
    except Exception:  # noqa: BLE001
        return {}


# What the one line says, in the order it is looked for: what the person lives
# with, then what happened to them, then what they must not be given. The
# medication is the chart's business, not the list's.
_SALUD_CAMPOS = ("condiciones", "antecedentes", "alergias")


def _salud(datos):
    """{"tipo", "items"} — the first field of the health profile that says
    something, as short phrases — or None: a patient we know nothing about has
    an empty cell, never a placeholder."""
    if not isinstance(datos, dict):
        return None
    for campo in _SALUD_CAMPOS:
        valor = datos.get(campo)
        if isinstance(valor, str):
            valor = [valor]
        if not isinstance(valor, list):
            continue
        frases, vistas = [], set()
        for x in valor:
            if isinstance(x, dict):  # the shapes modules/intake/health_profile accepts
                x = x.get("texto") or x.get("text") or x.get("nombre")
            frase = " ".join(str(x or "").split()) if isinstance(x, (str, int, float)) else ""
            frase = frase.lstrip("-•* ")[:160].strip()
            if frase and frase.lower() not in vistas:
                vistas.add(frase.lower())
                frases.append(frase)
        if frases:
            return {"tipo": campo, "items": frases}
    return None
