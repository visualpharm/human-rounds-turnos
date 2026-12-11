#!/usr/bin/env python3
"""scripts/seed_demo_all.py — realistic fictional data for the public demo
installation (demo.humanrounds.org), importable by `manage.py demo seed|reset`.

Composes the ideas of the older, narrower seed scripts against the CURRENT
schema (booking_requests' columns were Anglicized after those scripts were
written — `solicitudes`/`estado`/`turno_dt` are gone; the table is
`booking_requests` with `status`/`appointment_at`, see db.py's `_SCHEMA_SQL`):
  - seed_demo_cola.py's idea: a few approved appointments TODAY (some already
    marked "presente") so «Pacientes de hoy» has something to show, plus a
    doctor login to demo the médico view.
  - a NEW generator: ~180 booking requests spread over the last 90 days in a
    realistic state mix (approved/rejected/cancelled/pending), a handful of
    waitlist rows, and a run of patient searches — so Reportes
    (recupero/estadística/capacidad) reads as a real installation instead of
    an empty one. Most of these rows also carry one of the sample order
    images from `packs/example-town/ordenes-demo/` (see that dir's README)
    with a hand-authored `ai_json` matching the image's expected verdict —
    so the admin queue/history shows real, varied AI reads (clean approvals,
    dudosa handwriting/no-stamp cases, an outright wrong document, and two
    foreign-jurisdiction rejections) instead of empty referral cards.
  - a handful of registered patient accounts (db_accounts.create_user) so the admin
    "Pacientes" list isn't empty either.

Sampleton (packs/example-town) grew to ~50 doctors/~70 services 2026-08
(scripts/generate_example_town_catalog.py). This script doesn't seed a
request against every one of them — `_SERVICIOS` below picks ONE
representative bookable (solicitud/solicitud_con_orden) service per
cluster that has a matching doctor at the same center, so the history/queue
read as a real spread of specialties without hand-authoring 45 near-
identical booking profiles. The "pick between several doctors for the SAME
service" angle from seed_demo_solicitudes_multi.py still doesn't apply here
(that fixture belonged to Pinamar's real catalog) — each entry below is
exactly one service, one doctor.

Hard guard: every public entry point (`seed`, `reset`) no-ops with a clear
message unless `demo_installation.enabled()` — pointing this at the real
Pinamar database by mistake (wrong DATABASE_URL) does nothing instead of
wiping real patients.

Marker: every row this script creates is recognizable —
  - booking_requests / users / waitlist: `contact`/`email` ends with
    "@demo.humanrounds.org"
  - searches: `source = "demo-seed"`
`seed()` deletes by that marker before recreating (idempotent: running it
twice yields the exact same rows, since the generator is deterministic, no
`random`). `reset()` instead wipes the tables outright (including whatever a
public visitor typed) and then calls `seed()`.

Run directly:  python3 scripts/seed_demo_all.py [seed|reset]
(same effect as `python3 manage.py demo seed|reset` — this module is what
that subcommand imports.)
"""
import os
import re
import sys
import unicodedata
import zlib
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


import sqlalchemy as sa  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as _pg_insert  # noqa: E402

from app.core import db  # noqa: E402
from app.core import db_accounts  # noqa: E402
from app.core import db_catalog  # noqa: E402
from app.core import db_operators  # noqa: E402
from app.core import db_clinical  # noqa: E402
from app.core import db_chat  # noqa: E402
from app.core import db_values  # noqa: E402
from app.core import schema_model as sm  # noqa: E402
from app.core import sqlcore  # noqa: E402
from app.core import clock  # noqa: E402
from app.core import tz  # noqa: E402
from app.ops import demo_installation  # noqa: E402
from app.core import config  # noqa: E402
from app.patient_web import doctor_photos  # noqa: E402
from app.patient_web import site_catalog  # noqa: E402
from app.cuentas import account_photo  # noqa: E402
import scripts.seed_demo_clinica as clinica  # noqa: E402

ART = tz.tzinfo()
MARCA = "@demo.humanrounds.org"
SEARCH_SOURCE = "demo-seed"
# Published demo credentials are intentionally non-secret and reset with the demo.
PUBLIC_PATIENT_LOGIN = "DemoPaciente2026"
PUBLIC_DOCTOR_LOGIN = "DemoGonzalez2026"

# Sampleton's own catalog (packs/example-town) — NOT Pinamar's. One
# representative appointment-mode service (solicitud/solicitud_con_orden)
# per cluster that has a doctor of that same cluster at that same center —
# "grupos" and "vacunas-prevencion" have no such pairing (every service in
# those two clusters is walk-in only) so they're not represented here.
# Regenerate this list after re-running generate_example_town_catalog.py by
# picking, per cluster, `next(s for s in servicios if s['cluster']==cl and
# s['modo'] in ("solicitud","solicitud_con_orden"))` and the doctor with the
# same `cluster`+`centro`.
_SERVICIOS = [
    ("cardiologia-sampleton-hospital", "sampleton-hospital", "Sergio Ruiz", "ruiz-sergio"),
    ("medicina-general-riverside-clinic", "riverside-clinic", "Juan González", "gonzalez-juan"),
    ("ecografia-general-anexo", "diagnostic-center", "Mónica Herrero", "herrero-monica"),
    ("nutricion-riverside-clinic", "riverside-clinic", "Hernán Benítez", "benitez-hernan"),
    ("ginecologia-obstetricia-maternity", "maternity-center", "Emiliano Molina", "molina-emiliano"),
    ("odontologia-riverside-clinic", "riverside-clinic", "Mariana Núñez", "nunez-mariana"),
    ("otorrinolaringologia-hospital", "sampleton-hospital", "Julieta Cáceres", "caceres-julieta"),
    ("dermatologia-hospital", "sampleton-hospital", "Agustina Conti", "conti-agustina"),
    ("pediatria-maternity", "maternity-center", "Pablo Sánchez", "sanchez-pablo"),
    ("psicologia-riverside-clinic", "riverside-clinic", "Carolina Villalba", "villalba-carolina"),
    ("traumatologia-hospital", "sampleton-hospital", "Ana Rojas", "rojas-ana"),
]

_MOTIVOS_RECHAZO = [
    "No corresponde a este centro de salud",
    "La orden médica está vencida",
    "Falta la firma o el sello del profesional",
]

# Realistic Argentine coastal-town patients (the product owner, 2026-08-01: the old list
# read as a "United Nations sampler" — Chen, Priya, RunningWater, Zanele,
# Watanabe — not a real municipality). Spanish and Italian surnames
# dominate (~55% + ~24%), plus the genuine minority communities actually
# present on the Buenos Aires coast: Syrio-Libanesa ("turcos", one of the
# country's largest historic immigrant communities), the Volga-German and
# Danish colonies of the Atlantic coast/Tandilia area, and Basque and
# Jewish surnames. Two parallel, index-zipped lists (same mechanism as
# before, same discipline as the doctor pool in
# scripts/generate_example_town_catalog.py) — no `random`.
_NOMBRES = [
    "Camila", "Rodrigo", "Sofía", "Diego", "Valentina", "Lucas", "Martina",
    "Marco", "Isabella", "Andrés", "Fernanda", "Miguel", "Agustina", "Thiago",
    "Julieta", "Nicolás", "Catalina", "Facundo", "Delfina", "Ignacio",
    "Renata", "Tomás", "Zoe", "Bruno", "Josefina", "Franco", "Guadalupe",
    "Maximiliano", "Milagros", "Leandro", "Antonella", "Damián", "Brenda",
    "Cristian", "Yamila", "Walter", "Melina", "Osvaldo", "Ayelén", "Norberto",
    "Griselda", "Raúl", "Norma", "Héctor", "Beatriz", "Rubén", "Alicia",
    "Omar", "Yolanda", "Eduardo", "Mariana", "Sergio", "Verónica", "Adrián",
    "Lucía", "Hernán", "Carolina", "Ezequiel", "Marina", "Federico", "Paula",
    "Matías", "Cecilia", "Emiliano", "Rocío", "Gonzalo", "Victoria",
    "Gustavo", "Silvia", "Ricardo", "Claudia", "Daniel", "Gabriela",
    "Alejandro", "Ana", "Pablo", "Laura", "Fernando", "Patricia", "Carlos",
    "María", "Jorge", "Florencia", "Roberto", "Daniela", "Luis", "Micaela",
    "Juan", "Noelia", "Martín", "Elena", "Francisco", "Marisol",
]
_APELLIDOS = [
    "Fernández", "Ibáñez", "González", "Rodríguez", "López", "Díaz",
    "Martínez", "Pérez", "García", "Sánchez", "Romero", "Sosa", "Torres",
    "Álvarez", "Ruiz", "Ramírez", "Flores", "Acosta", "Benítez", "Medina",
    "Herrera", "Suárez", "Aguirre", "Molina", "Ibarra", "Cabrera", "Rojas",
    "Domínguez", "Vega", "Bustos", "Correa", "Peralta", "Núñez", "Ledesma",
    "Maldonado", "Arias", "Cáceres", "Coronel", "Ferreyra", "Vera",
    "Villalba", "Quiroga", "Escobar", "Bravo", "Salas", "Campos", "Juárez",
    "Paz", "Ojeda", "Aguilar", "Guzmán", "Bianchi", "Ferraro", "Rossi",
    "Colombo", "Conti", "Bruno", "Marino", "Costa", "Greco", "Moretti",
    "Fabbri", "Lombardi", "Bertolini", "Rinaldi", "Ferrari", "Gallo",
    "Rizzo", "Testa", "Vitale", "Bianco", "Milano", "Farina", "Selim",
    "Hallal", "Nader", "Abdala", "Chaya", "Yazbek", "Kalil", "Asaad",
    "Schmidt", "Weiss", "Hoffmann", "Larsen", "Andersen", "Etchegoyen",
    "Larrañaga", "Cohen", "Levy", "Wagner", "Bassi", "Simón",
]
assert len(_NOMBRES) == len(_APELLIDOS) == 93
assert len(set(_NOMBRES)) == 93 and len(set(_APELLIDOS)) == 93


def _slug(text):
    """ASCII-only, lowercase, no punctuation — safe as an email local-part."""
    normal = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return "".join(c for c in normal.lower() if c.isalnum())


def _telefono(i):
    """A fictional local cell number in the canonical stored form
    (`accounts._norm_phone`). The account's «Teléfono» shows it; the email
    marker stays in the account's email (25/10: the demo showed an email in
    the phone field). WhatsApp from the demo only reaches the deployment's
    own test phones (`otp_send.notificacion_permitida`)."""
    return f"+549225441{i:04d}"


def _pacientes():
    """Deterministic list of ~93 fictional patients — same content every run
    (no `random`), so `seed()` run twice produces IDENTICAL rows, not just
    identical counts."""
    out = []
    hoy = clock.now()
    for i, (nombre, apellido) in enumerate(zip(_NOMBRES, _APELLIDOS)):
        dni = str(30000000 + i * 137)
        edad_anios = 5 + (i * 61) % 78  # 5..82
        anio = hoy.year - edad_anios
        mes = (i % 12) + 1
        dia = (i * 7) % 27 + 1
        sexo = "F" if i % 2 == 0 else "M"
        contacto = f"{_slug(nombre)}.{_slug(apellido)}{MARCA}"
        out.append(dict(
            dni=dni, nombre=nombre, apellido=apellido,
            nacimiento=date(anio, mes, dia), sexo=sexo,
            contacto=contacto, telefono=_telefono(i),
        ))
    return out


PACIENTES = _pacientes()


def _edad(pac, en=None):
    """Whole years on date `en` (today on the seed's clock by default)."""
    hoy, n = en or _now().date(), pac["nacimiento"]
    return hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))


# The seed's rows span about 90 days back (history, past agendas) and 20
# ahead (agendas); a patient fits a service on every one of those dates when
# he fits on both ends, since the age only grows.
_VENTANA_EDAD = (timedelta(days=-120), timedelta(days=30))


def _atiende(svc, pac):
    """Whether the seed may book `pac` into service `svc` on any date of the
    seed: the catalog's own rule (`site_catalog.service_admits` — no man at
    gynecology, no adult at pediatrics, no child at the elderly check-up),
    plus the demo's realism on top of it: a service open to every age is
    booked by adults, children go to the children's services."""
    infantil = site_catalog._study_audience([svc]) == "ninos"
    for delta in _VENTANA_EDAD:
        edad = _edad(pac, _now().date() + delta)
        if not site_catalog.service_admits(svc, pac["sexo"], edad):
            return False
        if not (infantil or edad > site_catalog._CHILD_AGE_MAX):
            return False
    return True


_SERVICIOS_POR_ID = {}


def _servicio_por_id(svc_id):
    """The untranslated catalog row of a service (its `edad`, name, cluster);
    a service the catalog no longer has is a bare id, which sees anybody."""
    if not _SERVICIOS_POR_ID:
        from app.patient_web import catalog
        _SERVICIOS_POR_ID.update({s["id"]: s for s in catalog.services() or [] if s.get("id")})
    return _SERVICIOS_POR_ID.get(svc_id) or {"id": svc_id}


def _paciente_para(svc_id, inicio, n=None):
    """The first of PACIENTES from index `inicio` on (wrapping within the
    first `n`, all by default) that service `svc_id` sees — deterministic, so
    two seeds deal the same patients; then anyone of PACIENTES the service
    sees; None when nobody does (the caller seeds no row)."""
    svc = _servicio_por_id(svc_id)
    for m in ((n, len(PACIENTES)) if n else (len(PACIENTES),)):
        for k in range(m):
            pac = PACIENTES[(inicio + k) % m]
            if _atiende(svc, pac):
                return pac
    return None

# One canonical walkthrough patient.  Her DNI is the curated Alepo/Marqui
# fixture key, so the patient account, longitudinal doctor roster and chart
# summary all tell one coherent story instead of demonstrating three
# unrelated records.
DEMO_PATIENT = dict(
    dni="99000001", nombre="Sofía", apellido="Herrera",
    nacimiento=date(1953, 8, 11), sexo="F",
    contacto="sofia.herrera@demo.humanrounds.org", telefono=_telefono(9999),
)

# Five more fully fictional patients of the demo doctor's day, each with a
# finished pre-consult questionnaire, so «Pacientes de hoy» shows the whole
# triage range next to Sofía's: from «a la guardia ya» to a routine visit.
# The transcripts are versioned HERE and go through the real intake-analysis
# pipeline like hers; a transcript whose analysis is already stored is never
# sent again (`_recordar_analisis`), so an edit of the text below is what
# costs one model call. The first two carry a deterministic red-flag floor
# (`redflags._RULES`: oppressive chest pain, severe abdominal pain); the
# model grades the other three.
# The showcase questionnaires are written in English (2026-11-28): the demo
# is shown in English, and `app/ai/output_lang` makes the analysis English too.
_P = "What is the main reason for your visit?"
PACIENTES_TRIAJE = (
    dict(
        dni="99000002", nombre="Raúl", apellido="Benítez",
        nacimiento=date(1964, 3, 2), sexo="M",
        contacto="raul.benitez@demo.humanrounds.org", telefono=_telefono(9998),
        transcript=(
            ("assistant", _P),
            ("user", "For the past hour I have felt a tightness in my chest, "
                     "like a weight, and the pain goes down my left arm."),
            ("assistant", "Do you have any other symptoms along with the pain?"),
            ("user", "I am in a cold sweat and I feel nauseous. I get a little "
                     "short of breath when I walk."),
            ("assistant", "Do you have any conditions or take any medication?"),
            ("user", "I have high blood pressure, I take enalapril 10 mg. I have "
                     "smoked a pack a day since I was 20."),
            ("assistant", "Has this happened to you before?"),
            ("user", "Never. My father had a heart attack at 58."),
        ),
    ),
    dict(
        dni="99000003", nombre="Marta", apellido="Quiroga",
        nacimiento=date(1992, 6, 21), sexo="F",
        contacto="marta.quiroga@demo.humanrounds.org", telefono=_telefono(9997),
        transcript=(
            ("assistant", _P),
            ("user", "I have had severe stomach pain, low on the right side, "
                     "since last night."),
            ("assistant", "Have you had a fever, vomiting or any other symptom?"),
            ("user", "A fever of 38.5 this morning and I vomited twice. I do "
                     "not feel like eating."),
            ("assistant", "Does the pain change when you move?"),
            ("user", "It hurts more when I walk and when I cough. It started "
                     "near my navel and then moved down."),
            ("assistant", "Do you have any conditions, allergies or medication?"),
            ("user", "No conditions. I am allergic to penicillin. I took an "
                     "ibuprofen and it did not help."),
        ),
    ),
    dict(
        dni="99000004", nombre="Tomás", apellido="Ledesma",
        nacimiento=date(1998, 1, 14), sexo="M",
        contacto="tomas.ledesma@demo.humanrounds.org", telefono=_telefono(9996),
        transcript=(
            ("assistant", _P),
            ("user", "For four days I have had a cough with yellow phlegm and "
                     "a fever of 38 in the evenings."),
            ("assistant", "Do you have trouble breathing or pain when you breathe?"),
            ("user", "I can breathe fine, but at night I wheeze and I use "
                     "my inhaler more."),
            ("assistant", "Do you have any conditions or take any medication?"),
            ("user", "I have had asthma since I was a child. I use salbutamol "
                     "when I need it, about four times a day lately."),
            ("assistant", "Any other symptoms?"),
            ("user", "A sore throat and tiredness. No allergies to "
                     "medication."),
        ),
    ),
    dict(
        dni="99000005", nombre="Elena", apellido="Sosa",
        nacimiento=date(1958, 10, 5), sexo="F",
        contacto="elena.sosa@demo.humanrounds.org", telefono=_telefono(9995),
        transcript=(
            ("assistant", _P),
            ("user", "My right knee has hurt for two months, mostly when I "
                     "climb stairs."),
            ("assistant", "Was there an injury, swelling or fever?"),
            ("user", "No injury. Sometimes it swells a little in the evening. "
                     "No fever and I can walk."),
            ("assistant", "What have you taken for the pain?"),
            ("user", "Paracetamol 500 mg when it hurts a lot; it only helps partly."),
            ("assistant", "Do you have any conditions or allergies?"),
            ("user", "High cholesterol, I take atorvastatin 20 mg. No allergies."),
        ),
    ),
    dict(
        dni="99000006", nombre="Nicolás", apellido="Paz",
        nacimiento=date(1984, 4, 27), sexo="M",
        contacto="nicolas.paz@demo.humanrounds.org", telefono=_telefono(9994),
        transcript=(
            ("assistant", _P),
            ("user", "I am here for my yearly hypothyroidism check-up and to "
                     "renew my levothyroxine prescription."),
            ("assistant", "Have you had any new symptoms in these months?"),
            ("user", "None. I feel well, my weight is stable and I sleep well."),
            ("assistant", "What dose do you take?"),
            ("user", "Levothyroxine 75 micrograms every morning on an empty stomach."),
            ("assistant", "Do you have recent lab tests?"),
            ("user", "The last one was a year ago and my TSH was normal. I "
                     "would like to repeat it."),
        ),
    ),
)
# Whoever of the demo holds a showcase appointment with the demo doctor.
_DNIS_VITRINA = (DEMO_PATIENT["dni"],) + tuple(p["dni"] for p in PACIENTES_TRIAJE)
# The seed's own people. Their requests carry the contact a hospital's records
# would (`_contacto_turno`: a phone, two, a mail, nothing), so the marker in the
# contact no longer tells every row of theirs: their DNI does (`_sembrada`).
_DNIS_SEMBRADOS = tuple(sorted({DEMO_PATIENT["dni"]} | {p["dni"] for p in PACIENTES_TRIAJE}
                               | {p["dni"] for p in PACIENTES}))


def _sembrada(t):
    """SQL: a row of `t` the seed made for one of its own people — the marker
    in its contact, or one of their DNIs."""
    return sa.or_(t.c.contact.like("%" + MARCA), t.c.dni.in_(_DNIS_SEMBRADOS))


def _SIN_CONTACTO():
    """The two seeded people with no contact at all: a hundred people at 4 %
    can draw none by chance, and a real hospital list always has a couple."""
    gente = [p["dni"] for p in PACIENTES_TRIAJE] + [p["dni"] for p in PACIENTES]
    return frozenset(sorted(gente, key=lambda d: _h("contacto", d), reverse=True)[:2])


def _canal(pac):
    """How seeded person `pac` can be reached (`_CONTACTO_AGENDA`'s shares, the
    same as the agendas' people); None for the walkthrough patient, who keeps
    her mail and phone, and for anyone else."""
    if pac["dni"] == DEMO_PATIENT["dni"] or pac["dni"] not in _DNIS_SEMBRADOS:
        return None
    if pac["dni"] in _SIN_CONTACTO():
        return "ninguno"
    return next(t for corte, t in _CONTACTO_AGENDA if _h("contacto", pac["dni"]) < corte)


def _contacto_turno(pac):
    """The contact a seeded request of `pac` carries (2026-11-30: on the demo
    doctor's screens every patient showed a mail, a phone and WhatsApp). With
    the account's phone, `patient_contact` makes of it: «tel» the phone alone,
    «tel+mail» the mail and the phone, «tel+tel» two phones, «mail» the mail
    alone, «ninguno» nothing."""
    tipo = _canal(pac)
    if tipo is None:
        return pac["contacto"]
    return {"tel": pac["telefono"], "tel+mail": pac["contacto"],
            "tel+tel": f"+5492254{700000 + int(pac['dni']) % 100000:06d}",
            "mail": pac["contacto"], "ninguno": ""}[tipo]


def _telefono_cuenta(pac):
    """The phone on `pac`'s account: none for those reached only by mail or not at all."""
    return "" if _canal(pac) in ("mail", "ninguno") else pac["telefono"]


def _now():
    return clock.now()


# ---------------------------------------------------------------- guard ----

def _guard(nombre_comando):
    if demo_installation.enabled():
        return True
    print(f"manage.py demo {nombre_comando}: no-op — TURNOS_DEMO_MODE no está "
          "prendido (esto NUNCA debe correr contra una instalación real).")
    return False


def dia_cubierto(dia=None):
    """¿Los datos ficticios de la demo ya cubren ese día? (hoy por defecto).

    Coolify corre `manage.py demo seed` como post_deployment_command en
    CADA deploy — y el 2026-08-05 hubo 6 en una mañana. Sin este chequeo,
    cada uno de esos deploys volvía a borrar y recrear 41 cuentas, 180
    solicitudes históricas y 25 búsquedas mientras el contenedor ya estaba
    sirviendo tráfico real: ~11 s de escrituras a la base en cada redeploy,
    de las cuales nada era visible para un paciente (el día ya estaba
    sembrado). demo_refresh.py's propio daemon interno ya evitaba este
    trabajo con la misma lógica (sólo resiembra cuando cambia el día
    calendario) — este chequeo lo mueve ACÁ para que TODO llamador de
    seed(), Coolify incluido, quede protegido igual, no sólo el daemon.

    Cubre el día sólo la COLA de ese día (`cola_del_dia`): el sid del domingo
    deja el próximo turno de Sofía en el lunes, y con esa sola fila el lunes
    se daba por sembrado y la cola quedaba vacía (09.11)."""
    dia = dia or _now().date()
    br = sm.booking_requests
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        sqlcore.run(cur, sa.select(sa.literal_column("1")).select_from(br).where(
            *cola_del_dia(dia),
        ).limit(sa.literal_column("1")))
        return cur.fetchone() is not None


def cola_del_dia(dia):
    """Las condiciones de «turno de la cola de ese día» de la demo: una fila
    marcada, aprobada, con turno ese día y que no es de un paciente-vitrina
    (el próximo turno de Sofía puede caer en un día que el sid todavía no
    armó, y los del triaje se siembran aparte de la cola). La
    misma definición para `dia_cubierto` y `ops/demo_refresh_store`."""
    br = sm.booking_requests
    return (
        _sembrada(br),
        br.c.status == "aprobada",
        sa.or_(br.c.dni.is_(None), br.c.dni.not_in(_DNIS_VITRINA)),
        # the doctors' booked agendas (`_seed_agendas`) are not a day's queue
        br.c.contact.not_like("%" + MARCA_AGENDA),
        # Zoonosis' castrations (`_seed_zoonosis`) are booked for the coming
        # weekdays: tomorrow's would otherwise read as tomorrow's queue
        br.c.animal.is_(None),
        sa.cast(br.c.appointment_at, sa.Date) == dia,
    )


# ------------------------------------------------------------ borrado -------

def _delete_marked(cur):
    """Deletes what a previous seed created, CHILDREN FIRST: since Alembic 0032
    the database refuses to delete a parent (a request, an interview, a
    waiting-list entry, an account) that still has rows under it. Every
    selection below is read before its parent goes."""
    marca = "%" + MARCA
    dni = DEMO_PATIENT["dni"]
    br, iv, wl = sm.booking_requests, sm.interviews, sm.waitlist
    # The featured patient is one fictional person every visitor of
    # /account/demo-access signs in as: what a visitor booked or cancelled
    # carries the visitor's contact, not the marker, and would otherwise pile
    # up in her «Mis turnos» from one day to the next.
    de_la_demo = sa.or_(_sembrada(br), _de_agenda(br), br.c.dni == dni, br.c.requester_dni == dni)
    requests = sa.select(br.c.id).where(de_la_demo).correlate(None)
    # `.correlate(None)`: these selections read the very table the DELETE removes from
    # (`DELETE FROM interviews WHERE id IN (SELECT id FROM interviews ...)`), and Core
    # would otherwise correlate the inner SELECT away and fail to render it.
    # `ai_model`: the questionnaires the seed dates months back belong to no visit
    interviews = sa.select(iv.c.id).where(
        sa.or_(iv.c.dni == dni, iv.c.request_id.in_(requests),
               iv.c.ai_model == "demo-seed")).correlate(None)
    waits = sa.select(wl.c.id).where(
        sa.or_(wl.c.email.like(marca), wl.c.request_id.in_(requests))).correlate(None)
    cm = sm.chat_messages
    sqlcore.run(cur, sa.delete(cm).where(
        cm.c.channel == sa.literal_column("'interview'"),
        cm.c["key"].in_(sa.select(iv.c.session_key).where(iv.c.id.in_(interviews)).correlate(None))))
    sqlcore.run(cur, sa.delete(sm.consultations).where(sm.consultations.c.interview_id.in_(interviews)))
    sqlcore.run(cur, sa.delete(sm.patient_summaries).where(sm.patient_summaries.c.dni == dni))
    phv = sm.patient_health_profile
    sqlcore.run(cur, sa.delete(phv).where(sa.or_(phv.c.dni == dni, phv.c.source_interview_id.in_(interviews))))
    sqlcore.run(cur, sa.delete(iv).where(iv.c.id.in_(interviews)))
    sqlcore.run(cur, sa.delete(sm.appointment_offers).where(sm.appointment_offers.c.waitlist_id.in_(waits)))
    sqlcore.run(cur, sa.delete(wl).where(wl.c.id.in_(waits)))
    for child in (sm.attendance_events, sm.appointment_events, sm.slot_holds):
        sqlcore.run(cur, sa.delete(child).where(child.c.request_id.in_(requests)))
    sqlcore.run(cur, sa.delete(br).where(de_la_demo))
    sqlcore.run(cur, sa.delete(sm.searches).where(sm.searches.c.source == SEARCH_SOURCE))
    ev = sm.analytics_events
    sqlcore.run(cur, sa.delete(ev).where(ev.c.jid.like(TRAFICO_PREFIJO + "%")))
    us = sm.users
    # Accounts carry the marker in their email (their «Teléfono» is a phone
    # number); `contact` still catches the rows of seeds before 25/10.
    marked = sa.or_(us.c.email.like(marca), us.c.contact.like(marca))
    for child, column in ((sm.sessions, "dni"), (sm.reset_tokens, "dni"),
                          (sm.dependents, "adult_dni"), (sm.patient_lab_uploads, "uploaded_by_dni"),
                          (sm.patient_animals, "owner_dni")):
        sqlcore.run(cur, sa.delete(child).where(
            child.c[column].in_(sa.select(us.c.dni).where(marked))))
    sqlcore.run(cur, sa.delete(us).where(marked))


# Children before parents (see `_delete_marked`): the database refuses to
# delete a parent that still has rows under it.
_RESET_TABLES = (
    "consultations", "patient_summaries", "clinical_history_records",
    "patient_health_profile", "interviews",
    "appointment_offers", "waitlist", "attendance_events", "appointment_events",
    "slot_holds", "booking_requests", "searches", "chat_messages", "chat_handoffs",
    "sessions", "reset_tokens", "patient_lab_uploads", "dependents", "patient_animals",
    "users",
)


def reset():
    """Wipes EVERY transactional table (including whatever a public visitor
    typed, not just this script's own marked rows) and reseeds. Hard no-op
    unless demo_installation.enabled()."""
    if not _guard("reset"):
        return
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001 (script de demo)
        for tabla in _RESET_TABLES:
            sqlcore.run(cur, sa.delete(sm.metadata.tables[tabla]))
        conn.commit()
    print("reset: tablas transaccionales vacías.")
    seed()


# -------------------------------------------------------------- seeders ----

# The regulars: the history (_historia_idx) brings them back again and again.
# Every fictional patient has an account (TASK-54, 26.10): today's queue
# deals the whole list across the agendas, and «Crear turno» finds a patient
# through their record — someone standing in today's queue without one was
# «Ningún paciente con ese dato».
_N_CUENTAS = 40

# Obras sociales/prepagas reales de Argentina — puramente para que Reportes
# (recupero de costos, SUMAR+) tenga volumen realista que agrupar; nada de
# esto es una afirmación sobre coberturas reales de nadie.
_OBRAS_SOCIALES = [
    ("OSDE", "101"), ("Swiss Medical", "102"), ("IOMA", "103"), ("PAMI", "104"),
    ("Sancor Salud", "105"), ("Unión Personal", "106"), ("OSDEPYM", "107"),
    ("Galeno", "108"), ("Medifé", "109"), ("OMINT", "110"),
]


def _cobertura_de(i):
    """Determinístico por índice — 1 de cada 4 cuentas queda SIN cobertura
    (alimenta SUMAR+, población exclusivamente pública); el resto tiene obra
    social (recupero de costos), alternando origen 'declarada'/'puco' (ocr_dni
    vs padrón SISA vía connectors/puco/puco.py) y una prepaga adicional cada 5ta cuenta."""
    if i % 4 == 3:
        return None
    nombre, rnos = _OBRAS_SOCIALES[i % len(_OBRAS_SOCIALES)]
    obra = {"nombre": nombre, "rnos": rnos, "origen": "puco" if i % 2 else "declarada"}
    cobertura = {"obra_social": obra}
    if i % 5 == 0:
        cobertura["prepaga"] = "Plan 210"
    return cobertura


_CALLES = [
    "Los Aromos", "Los Fresnos", "San Martín", "Belgrano", "Los Tilos",
    "Los Cedros", "Mitre", "Sarmiento", "Los Ceibos", "Rivadavia",
]


def _domicilio_de(i):
    return {
        "calle": _CALLES[i % len(_CALLES)], "numero": str(100 + i * 23 % 900),
        "localidad": "Sampleton", "provincia": "Buenos Aires", "cp": "7167",
        "texto": f"{_CALLES[i % len(_CALLES)]} {100 + i * 23 % 900}, Sampleton",
    }


def _seed_patient_accounts():
    """REGISTERED patient accounts (db_accounts.create_user) so admin "Pacientes"
    isn't empty — with insurance coverage + a domicile on most of them so
    Reportes (recupero de costos, SUMAR+) and the patient list itself read
    like a real installation, not a bare name/DNI row."""
    creadas = 0
    try:
        db_accounts.create_user(
            dni=DEMO_PATIENT["dni"], nombre=DEMO_PATIENT["nombre"],
            apellido=DEMO_PATIENT["apellido"], nacimiento=DEMO_PATIENT["nacimiento"],
            sexo=DEMO_PATIENT["sexo"], contacto=DEMO_PATIENT["telefono"],
            password=PUBLIC_PATIENT_LOGIN, email=DEMO_PATIENT["contacto"],
            cobertura={"obra_social": {"nombre": "IOMA", "rnos": "103",
                                         "origen": "puco"}},
            domicilio={"calle": "Los Aromos", "numero": "101",
                       "localidad": "Sampleton", "provincia": "Buenos Aires",
                       "cp": "7167", "texto": "Los Aromos 101, Sampleton"},
        )
        creadas += 1
    except Exception:  # noqa: BLE001 — idempotencia defensiva
        pass
    for j, pac in enumerate(PACIENTES_TRIAJE):
        try:
            db_accounts.create_user(
                dni=pac["dni"], nombre=pac["nombre"], apellido=pac["apellido"],
                nacimiento=pac["nacimiento"], sexo=pac["sexo"],
                contacto=_telefono_cuenta(pac), password=PUBLIC_PATIENT_LOGIN,
                email=pac["contacto"], cobertura=_cobertura_de(j),
                domicilio=_domicilio_de(j),
            )
            creadas += 1
        except Exception:  # noqa: BLE001 — idempotencia defensiva
            pass
    for i, pac in enumerate(PACIENTES):
        try:
            db_accounts.create_user(
                dni=pac["dni"], nombre=pac["nombre"], apellido=pac["apellido"],
                nacimiento=pac["nacimiento"], sexo=pac["sexo"],
                contacto=_telefono_cuenta(pac), password=PUBLIC_PATIENT_LOGIN,
                email=pac["contacto"], cobertura=_cobertura_de(i),
                domicilio=_domicilio_de(i),
            )
            creadas += 1
        except Exception:  # noqa: BLE001 — ya existe (no debería, recién se borró) u otra falla
            pass
    # The order images' own holders are accounts too: their rows are booking
    # history, so «Pacientes» and the referral-reading card need a real person
    # behind each seeded order.
    for j, titular in enumerate(_ORDEN_HOLDERS_NUEVOS):
        try:
            db_accounts.create_user(
                dni=titular["dni"], nombre=titular["nombre"], apellido=titular["apellido"],
                nacimiento=titular["nacimiento"], sexo=titular["sexo"],
                contacto=titular["telefono"], password=PUBLIC_PATIENT_LOGIN,
                email=titular["contacto"], cobertura=_cobertura_de(j),
                domicilio=_domicilio_de(j),
            )
            creadas += 1
        except Exception:  # noqa: BLE001 — idempotencia defensiva
            pass
    _spread_account_dates()
    print(f"  {creadas} cuentas de paciente creadas")


# The daily reseed recreates every demo account, so all of them were «new
# today»: «Cuentas nuevas por día» drew one bar at «Hoy» over 29 empty days.
_CUENTAS_DIAS = 120


def _spread_account_dates():
    """Each seeded account gets a sign-up day of its own in the last
    _CUENTAS_DIAS days (deterministic by DNI)."""
    us = sm.users
    ahora = _now()
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        dnis = [r["dni"] for r in sqlcore.run(cur, sa.select(us.c.dni).where(
            us.c.email.like("%" + MARCA))).fetchall()]
        for dni in dnis:
            x = zlib.crc32(f"alta|{dni}".encode())
            cuando = ahora - timedelta(days=x % _CUENTAS_DIAS, hours=(x // _CUENTAS_DIAS) % 12)
            sqlcore.run(cur, sa.update(us).where(us.c.dni == dni).values(created=cuando))
        conn.commit()


_TRANSCRIPT_DESTACADO = (
    ("assistant", _P),
    ("user", "I want to check my diabetes and my blood pressure. This week I "
             "forgot my metformin three evenings and my blood pressure pill "
             "two mornings."),
    ("assistant", "Have you had any new symptoms or felt unwell?"),
    ("user", "I have been thirstier and had a mild headache. I have had "
             "nothing in my chest, my breathing is fine, and I have not "
             "fainted or had blurred vision."),
    ("assistant", "What medication do you take, and at what dose?"),
    ("user", "Metformin 850 mg with breakfast and dinner, and losartan 50 mg "
             "in the morning. I have no known allergies."),
    ("assistant", "Do you have recent blood sugar or blood pressure readings?"),
    ("user", "Fasting blood sugar of 145 mg/dL four days ago and blood "
             "pressure of 146/92 mmHg yesterday."),
)

# An analysis that did not come from the model: never kept for the next seed.
_SIN_MODELO = ("fake", "sin_clave_api", "fallback", "fallback_incompleto",
               "entrevista_incompleta", "sin_contenido_clinico", "demo-seed")
# dni -> (transcript, analysis) of the showcase questionnaires the database
# held just before this seed deleted them (`_recordar_analisis`).
_ANALISIS_PREVIOS = {}


def _recordar_analisis():
    """Read, BEFORE the delete, the model's analysis of each showcase
    questionnaire together with the transcript it was made from.

    The daily reseed recreates the same fictional questionnaires; sending
    them to the model every night (and on every forced reseed) spent the
    demo's capped key on an answer it already had. `_sembrar_entrevista`
    writes a remembered analysis back when the transcript is word for word
    the one it read, so the model is called once per version of a
    questionnaire. A reset, a fallback analysis or an edited transcript asks
    the model again. Never worth the seed: a failed read only means one more
    call."""
    _ANALISIS_PREVIOS.clear()
    iv = sm.interviews
    try:
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            filas = sqlcore.run(cur, sa.select(iv).where(
                iv.c.dni.in_(_DNIS_VITRINA), iv.c.status == "done",
                iv.c.triage.is_not(None), iv.c.ai_model.is_not(None),
                iv.c.ai_model.not_in(_SIN_MODELO),
            ).order_by(iv.c.id)).fetchall()
        for fila in filas:
            mensajes = db_chat.chat_history("interview", fila["session_key"], 200)
            _ANALISIS_PREVIOS[fila["dni"]] = (
                tuple((m.get("role"), m.get("content")) for m in mensajes),
                {k: fila[k] for k in ("triage", "summary", "brief", "differential",
                                      "suggested_exams", "red_flags", "ai_model")},
            )
    except Exception as exc:  # noqa: BLE001 — the seed asks the model again
        _ANALISIS_PREVIOS.clear()
        print(f"  aviso: análisis previos sin leer ({type(exc).__name__})")


def _sembrar_entrevista(dni, request_id, transcript):
    """A finished pre-consult questionnaire of a showcase patient, bound to
    its appointment with the demo doctor and analysed by the real pipeline
    (or by what the model already answered for this very transcript)."""
    iv = db_clinical.interview_create(
        doctor_id=_MEDICO_DESTACADO, entry_mode="post_booking",
        request_id=request_id, dni=dni, matched=True,
    )
    for role, content in transcript:
        db_chat.chat_save_message("interview", iv["session_key"],
                                  {"role": role, "content": content})
    from app.modules.intake import redflags
    previo = _ANALISIS_PREVIOS.get(dni)
    # The rule floor is part of a stored analysis (`red_flags` is the scan
    # itself): when the rules read this transcript differently today, the
    # remembered answer is of another build and the pipeline runs again.
    hoy = [f["code"] for f in redflags.evaluate(
        [c for r, c in transcript if r == "user"])["flags"]]
    if previo and previo[0] == tuple(transcript) and hoy == [
            f.get("code") for f in (previo[1]["red_flags"] or []) if isinstance(f, dict)]:
        a = previo[1]
        db_clinical.interview_update_analysis(
            iv["id"], a["triage"], a["summary"], a["brief"] or [], a["differential"] or [],
            a["suggested_exams"] or [], a["red_flags"] or [], a["ai_model"])
    else:
        from app.modules.intake import analysis as intake_analysis
        real_seed_ai = str(os.environ.get("TURNOS_DEMO_SEED_REAL_AI", "1")).lower() \
            not in ("0", "false", "off", "no")
        result = intake_analysis.analyze_interview(
            iv, allow_network_when_fake=real_seed_ai)
        if result and result.get("ai_model") in _SIN_MODELO:
            print("  aviso: el cuestionario ficticio quedó con análisis de respaldo; "
                  "se reintentará en el próximo refresh")
    db_clinical.interview_set_status(iv["id"], "done")
    return iv


# The doctor's day list tells who is in the waiting room and how reliably each
# patient shows up (2026-11-28). By position in PACIENTES_TRIAJE:
#  - minutes before the slot the patient scanned the door sign (None: did not
#    arrive — the list calls that one late once the hour goes by);
#  - past appointments with the demo doctor, oldest first, as attendance marks.
_LLEGADAS_TRIAJE = (10, 7, None, 5, None)
_HISTORIA_TRIAJE = (
    ("presente", "presente", "presente", "presente"),
    ("presente", "ausente", "presente"),
    ("ausente", "presente", "ausente"),
    ("presente", "presente", "presente", "presente", "presente"),
    (),
)
# Minutes a kept-alive arrival reads as «waiting», by the same position: the
# keep-alive holds each wait between that and `_ESPERA_MARGEN_MIN` more, so the
# first one always reads as a long wait (30 min or more) and the others short.
_ESPERAS_TRIAJE = (34, 12, None, 4, None)
_ESPERA_MARGEN_MIN = 15
# The order the triage patients sit in around the clock, by the same position:
# the long wait on the slot before the one that just started, the patient who
# did not arrive on that one (late), the others ahead of the clock.
_ORDEN_VENTANA = (0, 2, 1, 3, 4)
# Of the demo doctor's other patients of the day, by position, who did not come.
_AUSENTES_DIA = (4, 13)
# The doctor's day follows the clock (product owner, 2026-11-29: «at any hour
# the demo reads as a working day: some already seen, a few waiting, a few
# still to come»). In the agenda's own afternoon the rows hold the agenda's
# hours; before it the day starts this long before «now», and in the evening
# it ends this many slots after it — always inside today's date.
_DIA_ANTES_DE_AHORA = timedelta(hours=4)
_DIA_TURNOS_POR_VENIR = 2
def _marcas(linea):
    """A day-list line written with its key phrases in [[...]] → (the plain
    line, the phrases). The list marks the key symptom or suspicion wherever
    it stands, chosen by hand here (the product owner, 2026-11-29)."""
    claves = re.findall(r"\[\[(.+?)\]\]", linea)
    return linea.replace("[[", "").replace("]]", ""), claves


# The one line the day list shows for each showcase patient, its key phrases
# marked: what the person came for first, then what is suspected (the product
# owner, 2026-11-29: «No numbness in the legs» said nothing about the illness).
# The model's triage and brief of the same questionnaire stay; the differential
# and the suggested studies are `clinica.VITRINA`.
_RESUMENES_MARCADOS = {
    "99000001": "[[Diabetes and blood pressure check]] after missed doses \u2014 [[both above target]]: "
                "fasting sugar 145 mg/dL, pressure 146/92.",
    "99000002": "[[Chest pain into the left arm]] for an hour, cold sweat \u2014 "
                "[[suspected heart attack]]; smoker with high blood pressure.",
    "99000003": "[[Lower right belly pain]] since last night, fever 38.5, vomiting \u2014 "
                "[[possible appendicitis]]. Allergic to penicillin.",
    "99000004": "[[Productive cough for four days]], wheezing at night \u2014 [[bronchitis with asthma flare]].",
    "99000005": "[[Right knee pain for two months]], worse on stairs, swells \u2014 "
                "[[likely osteoarthritis]], no injury.",
    "99000006": "[[Hypothyroidism yearly check-up]], feels well on levothyroxine 75 mcg \u2014 "
                "[[renew prescription]] and TSH.",
}
_RESUMENES_TRIAJE = {d: _marcas(s)[0] for d, s in _RESUMENES_MARCADOS.items()}
_CLAVES_TRIAJE = {d: _marcas(s)[1] for d, s in _RESUMENES_MARCADOS.items()}
# What the doctor's other patients of the day said in the questionnaire, by
# position: (triage, the day list's line, its key phrases, the patient's own
# words). The line opens with the complaint and names the suspicion after the
# dash; the rest of each visit, by the same position, is `clinica.CASOS`. No
# model runs for these; sex- and age-neutral on purpose. The patient's own
# words also tell which case a stored questionnaire is (`_CASO_DE_RELATO`):
# changing one orphans the questionnaires seeded with it until the next reseed.
_CASOS_MARCADOS = (
    ("VERDE",
     "[[Sore throat for three days]] with mild fever at night \u2014 [[likely viral pharyngitis]].",
     "My throat has hurt for three days and I get a mild fever at night."),
    ("AMARILLO",
     "[[Lower back pain for a week]] after lifting boxes \u2014 [[muscle strain]], no nerve signs.",
     "My lower back has hurt for a week since I lifted some boxes."),
    ("VERDE",
     "[[Blood pressure follow-up]], home readings around 130/85 on losartan 50 mg \u2014 [[well controlled]].",
     "I come to check my blood pressure. At home it is around 130 over 85."),
    ("AMARILLO",
     "[[Dry cough for three weeks]], worse at night \u2014 [[possible cough-variant asthma]] or reflux.",
     "I have had a dry cough for three weeks, mostly at night."),
    ("VERDE",
     "[[Itchy rash on both forearms]] for five days \u2014 [[contact dermatitis]] from a new detergent.",
     "I have an itchy rash on both forearms since I changed the detergent."),
    ("NARANJA",
     "[[Severe headache with vomiting]] since this morning, light hurts \u2014 suspected "
     "[[first migraine attack]]; rule out bleeding.",
     "Since this morning I have a very strong headache, I vomited and light bothers me."),
    ("VERDE",
     "[[Twisted left ankle]] two days ago, mild swelling \u2014 [[likely sprain]], walks with some pain.",
     "I twisted my left ankle two days ago. It is a bit swollen."),
    ("AMARILLO",
     "[[Burning stomach pain]] after meals for a month \u2014 [[gastritis from frequent ibuprofen]].",
     "For a month my stomach burns after I eat. I take ibuprofen quite often."),
    ("VERDE",
     "[[Right ear pain]] since a swim two days ago \u2014 [[swimmer's ear]], no discharge or fever.",
     "My right ear hurts since I went swimming two days ago."),
    ("VERDE",
     "[[Sneezing and itchy eyes]] for two weeks \u2014 [[seasonal allergic rhinitis]], antihistamine helps partly.",
     "I keep sneezing and my eyes itch, like every spring."),
    ("AMARILLO",
     "[[Fatigue for two months]], sleeps badly, feels weak \u2014 [[rule out anemia and thyroid]].",
     "I have been very tired for two months and I sleep badly."),
    ("VERDE",
     "[[Routine yearly check-up]], no complaints \u2014 asks for [[blood tests]].",
     "I feel fine. I would like my yearly check-up and blood tests."),
    ("AMARILLO",
     "[[Burning when urinating]] for two days, more frequent \u2014 [[likely urinary tract infection]].",
     "It burns when I urinate and I go more often, for two days now."),
    ("VERDE",
     "[[Dizziness on standing up]] this week, drinks little water \u2014 [[orthostatic hypotension]].",
     "I get dizzy for a few seconds when I stand up."),
    ("VERDE",
     "[[Trouble falling asleep]] for three weeks \u2014 [[stress-related insomnia]], no medication.",
     "I cannot fall asleep lately. There is a lot of stress at work."),
    ("AMARILLO",
     "[[Changing mole on the back]], larger and darker over three months \u2014 [[needs dermoscopy]].",
     "A mole on my back has grown and got darker in the last months."),
    ("VERDE",
     "[[Red itchy left eye]] with discharge since yesterday \u2014 [[likely conjunctivitis]], vision unchanged.",
     "My left eye is red and itchy since yesterday."),
    ("AMARILLO",
     "[[Vomiting and diarrhea]] since last night, keeps fluids down \u2014 [[acute gastroenteritis]].",
     "I have been vomiting and have diarrhea since last night."),
    ("VERDE",
     "[[Right wrist pain when typing]], fingers tingle at night \u2014 [[possible carpal tunnel]].",
     "My right wrist hurts when I type, and my fingers tingle at night."),
    ("VERDE",
     "[[Blocked nose and facial pressure]] for ten days after a cold \u2014 [[likely sinusitis]].",
     "My nose has been blocked for ten days and my face feels heavy."),
    ("AMARILLO",
     "[[Three migraines this month]], usual treatment helps less \u2014 [[consider preventive therapy]].",
     "I have had three migraines this month and my pills help less than before."),
    ("VERDE",
     "[[Nosebleeds twice this week]], stop on their own \u2014 [[dry nasal lining]] from heating.",
     "My nose bled twice this week. It stops by itself."),
    ("VERDE",
     "[[Constipation for two weeks]], low fiber diet, no pain or blood \u2014 [[likely functional]].",
     "I have been constipated for two weeks."),
    ("AMARILLO",
     "[[Shoulder pain when raising the arm]] for three weeks \u2014 [[rotator cuff tendinopathy]] after painting a ceiling.",
     "My shoulder hurts when I raise my arm, since I painted a ceiling."),
    ("VERDE",
     "[[Hand eczema flare]] for a week, cracks and itching \u2014 [[needs steroid cream refill]].",
     "My hand eczema is back and I ran out of cream."),
    ("VERDE",
     "[[Tick bite on the leg]], removed yesterday \u2014 small red mark, [[no signs of infection]].",
     "I found a tick on my leg yesterday and took it off."),
    ("AMARILLO",
     "[[Palpitations after coffee]], short episodes this week \u2014 [[likely benign ectopic beats]], ECG to confirm.",
     "My heart races for a moment after I drink coffee."),
    ("VERDE",
     "[[Heel pain with first morning steps]] for a month \u2014 [[plantar fasciitis]], runs twice a week.",
     "My heel hurts with the first steps in the morning."),
)
_CASOS_DIA = tuple((triage, *_marcas(linea), relato) for triage, linea, relato in _CASOS_MARCADOS)
assert len(_CASOS_DIA) == len(clinica.CASOS)
_CASO_DE_RELATO = {c[3]: n for n, c in enumerate(_CASOS_DIA)}
_LINEAS_DIA = tuple(c[1] for c in _CASOS_DIA)
_json = db_values._jsonb  # noqa: SLF001 — the JSON columns, as db_clinical writes them


def _edad_sexo(dni):
    """(whole years, "F"/"M") of the account behind `dni`; (None, None) when
    there is none. A day case is dealt by them (`clinica.case_for`)."""
    try:
        u = db_accounts.get_user(dni) if dni else None
    except Exception:  # noqa: BLE001 - the seed deals an adult's case then
        u = None
    nacimiento = (u or {}).get("nacimiento")
    if isinstance(nacimiento, str):
        try:
            nacimiento = date.fromisoformat(nacimiento[:10])
        except ValueError:
            nacimiento = None
    edad = None
    if nacimiento:
        hoy = _now().date()
        edad = hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))
    return edad, (u or {}).get("sexo") or None


def _caso_para(n0, dni, usados=()):
    return clinica.case_for(n0, *_edad_sexo(dni), usados=usados)


def _entrevista_de_caso(n, request_id, dni, entry_mode="post_booking"):
    """A finished questionnaire of day case `n`: the whole conversation, the
    line, the brief, the differential and the suggested studies. None when the
    visit already had one (`interview_create` hands that one back)."""
    triage, linea, claves, relato = _CASOS_DIA[n]
    caso = clinica.CASOS[n]
    nueva = db_clinical.interview_create(
        doctor_id=_MEDICO_DESTACADO, entry_mode=entry_mode,
        request_id=request_id, dni=dni, matched=bool(request_id))
    if nueva.get("ai_model") or nueva.get("status") == "done":
        return None
    for role, content in clinica.transcript(_P, relato, caso):
        db_chat.chat_save_message("interview", nueva["session_key"],
                                  {"role": role, "content": content})
    db_clinical.interview_update_analysis(
        nueva["id"], triage, linea, clinica.brief(caso),
        clinica.differential(clinica.for_age(n, _edad_sexo(dni)[0])),
        list(caso["sug"]), [], "demo-seed", summary_keys=claves)
    db_clinical.interview_set_status(nueva["id"], "done")
    return nueva


def _completar_entrevistas_sembradas():
    """A questionnaire seeded by an earlier build (two messages, a brief of
    one line, no differential) becomes the whole one in place — its dates,
    its visit and its consultation stay. Told apart by a line that is not one
    of today's; the case is the one whose first answer it holds."""
    iv = sm.interviews
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        todas = sqlcore.run(cur, sa.select(
            iv.c.id, iv.c.session_key, iv.c.dni, iv.c.summary).where(
                iv.c.doctor_id == _MEDICO_DESTACADO, iv.c.ai_model == "demo-seed",
                iv.c.status == "done").order_by(iv.c.id)).fetchall()
    hechas = 0
    dados = set()
    for fila in todas:
        vieja = fila["summary"] not in _LINEAS_DIA
        edad, sexo = _edad_sexo(fila["dni"])
        if vieja:
            mensajes = db_chat.chat_history("interview", fila["session_key"], 50)
            relato = next((m.get("content") for m in mensajes if m.get("role") == "user"), None)
            n = _CASO_DE_RELATO.get(relato)
            if n is None:
                continue
        else:
            n = _LINEAS_DIA.index(fila["summary"])
            if clinica.fits(n, edad, sexo):
                continue
            mensajes = ()
        if not clinica.fits(n, edad, sexo):
            # A case dealt before cases had an age band (a child with an
            # adult's complaint and doses): the person gets one that fits,
            # conversation included. The same person always gets the same one.
            n = clinica.case_for(_h("caso", fila["dni"] or fila["id"]) % len(_CASOS_DIA), edad, sexo, dados)
            if not clinica.fits(n, edad, sexo):
                continue  # nobody's case fits (an infant): the row stays, not rewritten every tick
            dados.add(n)
            db_chat.chat_delete_conversation("interview", fila["session_key"])
            mensajes = ()
            # the seeded visit of the old case goes with it: emptied here,
            # `_asegurar_visitas` writes the new case's
            co = sm.consultations
            with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
                sqlcore.run(cur, sa.update(co).where(
                    co.c.interview_id == fila["id"], co.c.created_by == "demo-seed",
                    co.c.superseded_at.is_(None)).values(diagnoses=_json([])))
                conn.commit()
        triage, linea, claves, relato = _CASOS_DIA[n]
        caso = clinica.CASOS[n]
        if len(mensajes) <= 2:
            for role, content in clinica.transcript(_P, relato, caso)[0 if not mensajes else 2:]:
                db_chat.chat_save_message("interview", fila["session_key"],
                                          {"role": role, "content": content})
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sqlcore.run(cur, sa.update(iv).where(iv.c.id == fila["id"]).values(
                triage=triage, summary=linea, summary_keys=_json(list(claves)),
                brief=_json(clinica.brief(caso)), differential=_json(clinica.differential(clinica.for_age(n, edad))),
                suggested_exams=_json(list(caso["sug"]))))
            conn.commit()
        hechas += 1
    return hechas > 0


def _asegurar_sugerencias():
    """Every seeded questionnaire of the day carries its case's differential
    as written for the person's age, suggested medication included: one seeded
    by an earlier build had the differential without it."""
    iv = sm.interviews
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(iv.c.id, iv.c.dni, iv.c.summary, iv.c.differential).where(
            iv.c.doctor_id == _MEDICO_DESTACADO, iv.c.ai_model == "demo-seed",
            iv.c.status == "done", iv.c.summary.in_(_LINEAS_DIA))).fetchall()
    for f in filas:
        n = _LINEAS_DIA.index(f["summary"])
        quiere = clinica.differential(clinica.for_age(n, _edad_sexo(f["dni"])[0]))
        if f["differential"] == quiere:
            continue
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sqlcore.run(cur, sa.update(iv).where(iv.c.id == f["id"]).values(differential=_json(quiere)))
            conn.commit()
        cambio = True
    return cambio


# The sample clinical history of the demo was rewritten on this instant (a
# 34-year-old carried a child's 32 kg and a child's medication). A chart
# summary stored before it keeps the old content: its fingerprint reads the
# count and the last date of the records, both unchanged, and the demo refuses
# the Refresh button. Rewriting the sample again = move this instant forward.
_HISTORIA_DE_EJEMPLO_DESDE = datetime(2026, 11, 30, 17, 30, tzinfo=timezone.utc)


def _descartar_resumenes_viejos():
    """Drops every chart summary written before the sample history it reads
    was rewritten; the next open of the patient writes it again."""
    ps = sm.patient_summaries
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        n = sqlcore.run(cur, sa.delete(ps).where(
            ps.c.generated_at < _HISTORIA_DE_EJEMPLO_DESDE)).rowcount
        conn.commit()
    return n > 0


def _asegurar_vitrina():
    """The showcase patients' line, key phrases, differential and suggested
    studies, over whatever the model answered for the same questionnaire."""
    iv = sm.interviews
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(
            iv.c.id, iv.c.dni, iv.c.summary, iv.c.summary_keys, iv.c.differential,
            iv.c.suggested_exams).where(
                iv.c.doctor_id == _MEDICO_DESTACADO, iv.c.dni.in_(list(_RESUMENES_TRIAJE)),
                iv.c.status == "done", iv.c.triage.is_not(None)).order_by(iv.c.id)).fetchall()
        # the latest questionnaire of each: an older visit keeps its own line
        for f in {f["dni"]: f for f in filas}.values():
            v = clinica.VITRINA[f["dni"]]
            quiere = dict(
                summary=_RESUMENES_TRIAJE[f["dni"]], summary_keys=list(_CLAVES_TRIAJE[f["dni"]]),
                differential=clinica.differential(v),
                suggested_exams=list(v["sug"]))
            if all(f[k] == x for k, x in quiere.items()):
                continue
            sqlcore.run(cur, sa.update(iv).where(iv.c.id == f["id"]).values(
                summary=quiere["summary"], **{k: _json(quiere[k]) for k in quiere if k != "summary"}))
            cambio = True
        conn.commit()
    return cambio


def _visita_de_caso(interview_id, n, dni):
    """What the doctor confirmed for a seen patient of day case `n`, as
    `consult_admin.confirm_payload` would have saved it: the consultation's
    columns, with the prescription and the order composed from them."""
    import secrets
    from app.modules.intake import consult_admin, consult_compose, intake_catalog
    esp = consult_admin._doctor_especialidad(_MEDICO_DESTACADO)  # noqa: SLF001
    v = clinica.visit(clinica.for_age(n, _edad_sexo(dni)[0]), intake_catalog.diagnoses(esp),
                      intake_catalog.exams(esp), intake_catalog.referrals(esp))
    paciente = {"nombre": consult_admin._paciente_nombre(  # noqa: SLF001
        db_clinical.interview_get(interview_id) or {"dni": dni}), "dni": dni or ""}
    receta, orden = consult_compose.compose(
        doctor=consult_admin._doctor_info(_MEDICO_DESTACADO),  # noqa: SLF001
        paciente=paciente, diagnosticos=v["diagnosticos"], estudios=v["estudios"],
        medicacion=v["medicacion"], notas=v["notas"], derivaciones=v["derivaciones"],
        examen=v["examen"], allow_ai=False)
    receta["borrador"] = True
    orden["borrador"] = True
    return dict(diagnoses=v["diagnosticos"], exams=v["estudios"], meds=v["medicacion"],
                notes=v["notas"], receta_json=receta, orden_json=orden,
                receta_token=secrets.token_urlsafe(24), orden_token=secrets.token_urlsafe(24))


def _asegurar_visitas(interview_ids):
    """Every seen patient's consultation holds the whole visit: diagnoses,
    studies, referrals, prescription and instructions. One the seed left
    empty (an earlier build) is filled in place; one a person confirmed in a
    walkthrough is never touched."""
    if not interview_ids:
        return False
    iv, co = sm.interviews, sm.consultations
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        casos = {r["id"]: (_LINEAS_DIA.index(r["summary"]), r["dni"]) for r in sqlcore.run(
            cur, sa.select(iv.c.id, iv.c.dni, iv.c.summary).where(
                iv.c.id.in_(interview_ids), iv.c.ai_model == "demo-seed",
                iv.c.summary.in_(_LINEAS_DIA))).fetchall()}
        consultas = {r["interview_id"]: r for r in sqlcore.run(cur, sa.select(
            co.c.id, co.c.interview_id, co.c.created_by, co.c.diagnoses).where(
                co.c.interview_id.in_(interview_ids),
                co.c.superseded_at.is_(None))).fetchall()}
    cambio = False
    for iid in interview_ids:
        if iid not in casos:
            continue
        previa = consultas.get(iid)
        if previa and (previa["created_by"] != "demo-seed" or previa["diagnoses"]):
            continue
        n, dni = casos[iid]
        v = _visita_de_caso(iid, n, dni)
        if previa and not v["diagnoses"]:
            continue  # nothing to fill it with: not rewritten every tick
        if previa:
            with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
                sqlcore.run(cur, sa.update(co).where(co.c.id == previa["id"]).values(
                    notes=v["notes"], receta_token=v["receta_token"], orden_token=v["orden_token"],
                    **{k: _json(v[k]) for k in ("diagnoses", "exams", "meds", "receta_json", "orden_json")}))
                conn.commit()
            cambio = True
            continue
        try:
            db_clinical.consultation_confirm(
                iid, _MEDICO_DESTACADO, v["diagnoses"], v["exams"], v["meds"], v["notes"],
                v["receta_json"], v["orden_json"], v["receta_token"], v["orden_token"], "demo-seed")
            cambio = True
        except db_clinical.ConsultationExists:
            pass
    return cambio


def _marcar_llegada(cur, interview_id, cuando):
    """The patient scanned the door sign at `cuando`: the one trace of an
    arrival the product has (intake hooks `_llegada`)."""
    iv = sm.interviews
    sqlcore.run(cur, sa.update(iv).where(iv.c.id == interview_id).values(
        entry_mode="qr", created=cuando))


def _seed_triage_patients(turnos, agendas=None):
    """The demo doctor's day beyond Sofía: one approved appointment today and
    one finished questionnaire per patient of `PACIENTES_TRIAJE`. `turnos` are
    the slots `seed()` reserved for them before today's queue was dealt; a
    patient without a slot today (a day his agenda does not open) is skipped.
    Each one also gets an arrival (or none) and a different attendance
    history, so the day list shows who waits, who is late and whom to expect."""
    listos = 0
    llegan = []
    ahora = _now()
    ayer = ahora.date() - timedelta(days=1)
    for n, (pac, turno) in enumerate(zip(PACIENTES_TRIAJE, turnos)):
        if turno is None:
            continue
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            historia = _HISTORIA_TRIAJE[n] if agendas and n < len(_HISTORIA_TRIAJE) else ()
            for k, asistencia in enumerate(historia):
                cuando = agendas.turno(
                    _MEDICO_DESTACADO, ahora - timedelta(days=45 * (len(historia) - k)),
                    hasta=ayer, servicio=_SERVICIO_DEMO)
                _insert_request(
                    cur, pac, _SERVICIO_DEMO, "riverside-clinic",
                    cuando - timedelta(days=3), "aprobada", turno=cuando,
                    medico="Juan González", medico_id=_MEDICO_DESTACADO,
                    asistencia=asistencia, asistencia_en=cuando,
                    resuelto_en=cuando - timedelta(days=2),
                )
            rid = _insert_request(
                cur, pac, _SERVICIO_DEMO, "riverside-clinic",
                ahora - timedelta(days=1), "aprobada", turno=turno,
                medico="Juan González", medico_id=_MEDICO_DESTACADO,
                resuelto_en=ahora - timedelta(hours=20),
            )
            conn.commit()
        iv = _sembrar_entrevista(pac["dni"], rid, pac["transcript"])
        espera = _ESPERAS_TRIAJE[n] if n < len(_ESPERAS_TRIAJE) else None
        if espera is not None:
            llegan.append((iv["id"], espera))
        listos += 1
    print(f"  {listos} pacientes de hoy con entrevista previa y triaje")
    # The day follows the clock at any hour, so who arrived is in the waiting
    # room from the first paint: each one waits its own minutes, exactly.
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for iid, espera in llegan:
            _marcar_llegada(cur, iid, ahora - timedelta(minutes=espera))
        conn.commit()
    _asegurar_llegadas_demo()


def _asegurar_llegadas_demo():
    """Keep the demo doctor's day believable against the clock between reseeds
    (demo_refresh runs this every tick; the seed ends with it). In a working
    hospital the morning is already seen by the afternoon, so:

    - the day's hours follow the clock (`_horas_contra_el_reloj`): the
      agenda's own in its afternoon, earlier in the morning and at night,
      later in the evening, so «now» is always inside the day;
    - the triage patients sit around «now» (`_ORDEN_VENTANA`): they trade
      hours with the doctor's other patients of the day;
    - every other patient before them was seen (`presente`, with a confirmed
      consultation when there is a questionnaire); `_AUSENTES_DIA` did not come;
    - who arrived waits `_ESPERAS_TRIAJE` minutes, up to `_ESPERA_MARGEN_MIN`
      more; before the day's first hour an arrival is left where the seed put it;
    - the other patients have a questionnaire with a line and a triage
      (`_CASOS_DIA`), and the triage patients' line opens with its key finding.

    Marker-scoped like `_asegurar_turno_destacado`; a patient the doctor
    already marked is no longer in the waiting room: it counts as one of the
    others."""
    ahora = _now()
    cambio = False
    for paso in (_asegurar_dia_demo, _asegurar_esperas_demo, _asegurar_entrevistas_pasadas,
                 _repartir_entrevistas_proximas):
        try:
            cambio = paso(ahora) or cambio
        except Exception as exc:  # noqa: BLE001 — the next tick tries again
            print(f"  aviso: el día de la demo no se pudo acomodar ({type(exc).__name__})")
    return cambio


def _hoy_del_medico(cur, ahora):
    """Today's approved, marked appointments of the demo doctor, by hour —
    without the walkthrough patient, whose slot `_asegurar_turno_destacado`
    owns, and without overbookings (they share an hour)."""
    br = sm.booking_requests
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    return sqlcore.run(cur, sa.select(
        br.c.id, br.c.dni, br.c.appointment_at, br.c.attendance,
        br.c.attendance_updated_by).where(
            br.c.assigned_doctor_id == _MEDICO_DESTACADO, _marcada(br),
            br.c.status == "aprobada", br.c.overbooking.is_(False),
            br.c.dni != DEMO_PATIENT["dni"],
            br.c.appointment_at >= hoy, br.c.appointment_at < hoy + timedelta(days=1),
    ).order_by(br.c.appointment_at, br.c.id)).fetchall()


def _horas_contra_el_reloj(cur, ahora, filas):
    """The hours today's rows hold at `ahora`, one per row, in order. The
    number of rows that already started grows with the clock; an hour another
    row of the doctor holds (the walkthrough patient, a visitor's booking) is
    skipped, so that number may step back by one when such an hour passes."""
    br = sm.booking_requests
    paso = timedelta(minutes=_AGENDA_DEMO["cada_min"])
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    fin = hoy + timedelta(days=1)
    ocupadas = {r["appointment_at"] for r in sqlcore.run(cur, sa.select(br.c.appointment_at).where(
        br.c.assigned_doctor_id == _MEDICO_DESTACADO, br.c.overbooking.is_(False),
        br.c.appointment_at >= hoy, br.c.appointment_at < fin,
        br.c.id.notin_([f["id"] for f in filas]))).fetchall()}
    h, m = (int(x) for x in _AGENDA_DEMO["desde"].split(":"))
    abre = hoy + timedelta(hours=h, minutes=m)
    piso = hoy + paso * ((ahora - hoy) // paso)
    n = len(filas) + len(ocupadas)
    if piso - _DIA_ANTES_DE_AHORA < abre:
        inicio = max(hoy, piso - _DIA_ANTES_DE_AHORA)
    else:
        inicio = max(abre, min(piso - paso * (n - 1 - _DIA_TURNOS_POR_VENIR), fin - paso * n))
    horas, hora = [], inicio
    while len(horas) < len(filas) and hora < fin:
        if hora not in ocupadas:
            horas.append(hora)
        hora += paso
    if len(horas) < len(filas):
        return [f["appointment_at"] for f in filas]
    return horas


def _asegurar_dia_demo(ahora):
    br, iv = sm.booking_requests, sm.interviews
    orden = [PACIENTES_TRIAJE[n]["dni"] for n in _ORDEN_VENTANA if n < len(PACIENTES_TRIAJE)]
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = _hoy_del_medico(cur, ahora)
        if not filas:
            return False
        # All five always make the window, marked or not: a mark the doctor
        # leaves during a walkthrough must not shuffle the others' positions.
        ventana = sorted((f for f in filas if f["dni"] in orden),
                         key=lambda f: orden.index(f["dni"]))
        marcado = any(f["attendance"] for f in ventana)
        en_ventana = {f["id"] for f in ventana}
        otros = [f for f in filas if f["id"] not in en_ventana]
        horas = ([f["appointment_at"] for f in filas] if marcado
                 else _horas_contra_el_reloj(cur, ahora, filas))
        empezados = sum(1 for h in horas if h <= ahora)
        desde = max(0, min(empezados - 2, len(horas) - len(ventana)))
        destino = {f["id"]: h for f, h in zip(ventana, horas[desde:])}
        destino.update({f["id"]: h for f, h in zip(
            otros, horas[:desde] + horas[desde + len(ventana):])})
        if marcado:
            # someone in the room was marked: the day holds still until the
            # next reseed — the window stays where it is
            destino = {f["id"]: f["appointment_at"] for f in filas}
            desde = min(n for n, f in enumerate(filas) if f["id"] in en_ventana)
        mover = [f for f in filas if destino[f["id"]] != f["appointment_at"]]
        # What the seed marked is the seed's to redo (it deals one absence in
        # six by the hour it ran at); a mark an operator left stays.
        asistio = {f["id"]: f["attendance"] for f in otros}
        vistos = []
        for k, f in enumerate(otros[:desde]):
            if f["dni"] in orden or (f["attendance"] and f["attendance_updated_by"] != "demo-seed"):
                continue
            marca = "ausente" if k in _AUSENTES_DIA else "presente"
            asistio[f["id"]] = marca
            if f["attendance"] != marca:
                vistos.append((marca, f))
        try:
            # Two passes: the slot is unique per doctor, so no row may land on
            # an hour another one still holds.
            for corrida in (timedelta(seconds=30), timedelta(0)):
                for f in mover:
                    sqlcore.run(cur, sa.update(br).where(br.c.id == f["id"]).values(
                        appointment_at=destino[f["id"]] + corrida))
            for marca, f in vistos:
                sqlcore.run(cur, sa.update(br).where(br.c.id == f["id"]).values(
                    attendance=marca,
                    attendance_updated_at=destino[f["id"]] + timedelta(minutes=12),
                    attendance_updated_by="demo-seed"))
            conn.commit()
            cambio = bool(mover or vistos)
        except Exception:  # noqa: BLE001 — the whole day waits for the next tick
            conn.rollback()
            raise
        ids = [f["id"] for f in filas]
        entrevistas = {r["request_id"]: r["id"] for r in sqlcore.run(cur, sa.select(
            iv.c.id, iv.c.request_id).where(iv.c.request_id.in_(ids))).fetchall()}
        conn.commit()
    cambio = _asegurar_vitrina() or cambio
    cambio = _completar_entrevistas_sembradas() or cambio
    cambio = _asegurar_sugerencias() or cambio
    cambio = _descartar_resumenes_viejos() or cambio
    # Every appointment of the day has a finished questionnaire, whoever did
    # not come included: the row opens the consultation, never an empty card.
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        usados = {_LINEAS_DIA.index(r["summary"]) for r in sqlcore.run(cur, sa.select(
            iv.c.summary).where(iv.c.id.in_(list(entrevistas.values()) or [-1]),
                                iv.c.summary.in_(_LINEAS_DIA))).fetchall()}
    for k, f in enumerate(otros):
        if f["id"] in entrevistas or f["dni"] in orden:
            continue
        n = _caso_para(k % len(_CASOS_DIA), f["dni"], usados)
        nueva = _entrevista_de_caso(n, f["id"], f["dni"])
        if not nueva:
            continue
        usados.add(n)
        entrevistas[f["id"]] = nueva["id"]
        cambio = True
    cambio = _repartir_entrevistas_de_hoy(ahora, [
        (entrevistas[f["id"]], destino[f["id"]], k) for k, f in enumerate(otros)
        if f["id"] in entrevistas and f["dni"] not in orden]) or cambio
    # Who was seen has a confirmed consultation: the row reads «Seen», not
    # «Start visit».
    de_vistos = [entrevistas[f["id"]] for f in otros[:desde]
                 if f["id"] in entrevistas and asistio[f["id"]] == "presente"
                 and f["dni"] not in orden]
    cambio = _asegurar_visitas(de_vistos) or cambio
    return cambio


# «My patients» dates each person's last questionnaire (2026-11-29: every row
# read «35 min ago», the seed wrote them all in one go). Today's are filled
# some time before their own hour — never earlier than today, the day list
# reads only today's — and while that time is still ahead they sit spread
# over the early morning. The people seen in the past weeks answered one
# before their visit, a few only months or a year ago, many never.
_ANTELACION_ENTREVISTA_MIN = (25, 95, 180, 310, 50, 140, 240, 70)
_ENTREVISTAS_PASADAS_TOPE = 60
_ENTREVISTA_SUELTA_DIAS = (130, 215, 300, 390, 450)


def _repartir_entrevistas_de_hoy(ahora, filas):
    """`filas`: (interview id, its appointment's hour, position) of today's
    seeded questionnaires outside the triage window."""
    iv = sm.interviews
    inicio = ahora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=10)
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for iid, hora, k in filas:
            cuando = max(inicio, hora - timedelta(
                minutes=_ANTELACION_ENTREVISTA_MIN[k % len(_ANTELACION_ENTREVISTA_MIN)]))
            if cuando > ahora - timedelta(minutes=2):
                cuando = inicio + timedelta(minutes=13 * k)
                if cuando > ahora - timedelta(minutes=2):
                    continue
            sqlcore.run(cur, sa.update(iv).where(
                iv.c.id == iid, iv.c.entry_mode == "post_booking", iv.c.ai_model == "demo-seed",
                sa.or_(iv.c.created < cuando - timedelta(minutes=1),
                       iv.c.created > cuando + timedelta(minutes=1)),
            ).values(created=cuando))
            cambio = cambio or bool(cur.rowcount)
        conn.commit()
    return cambio


# The coming days' questionnaires (2026-11-29: on a Sunday evening every one of
# Monday's patients read «3 h ago», the hour the seed ran). Each is dated a
# fixed time before its own day starts, so the list reads «1 h ago», «yesterday»,
# «2 days ago» and the date stays put between ticks; one that would land after
# now moves a day earlier (keeping the seed's hour brought «3 h ago» back for
# tomorrow's patients). On its own day `_repartir_entrevistas_de_hoy` takes over.
_ANTES_DEL_DIA_MIN = (150, 420, 900, 1500, 200, 2900, 600, 4400, 75, 1900)


def _repartir_entrevistas_proximas(ahora):
    br, iv = sm.booking_requests, sm.interviews
    manana = ahora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(iv.c.id, iv.c.created, br.c.appointment_at).select_from(
            iv.join(br, iv.c.request_id == br.c.id)).where(
                br.c.assigned_doctor_id == _MEDICO_DESTACADO, _marcada(br),
                br.c.status == "aprobada", br.c.dni != DEMO_PATIENT["dni"],
                br.c.appointment_at >= manana, br.c.appointment_at < manana + timedelta(days=7),
                iv.c.entry_mode == "post_booking",
        ).order_by(br.c.appointment_at, iv.c.id)).fetchall()
        for k, f in enumerate(filas):
            dia = f["appointment_at"].astimezone(ART).replace(hour=0, minute=0, second=0, microsecond=0)
            cuando = dia - timedelta(minutes=_ANTES_DEL_DIA_MIN[k % len(_ANTES_DEL_DIA_MIN)])
            while cuando > ahora - timedelta(minutes=2):
                cuando -= timedelta(days=1)  # still ahead: the same hour a day earlier
            if abs(f["created"] - cuando) < timedelta(minutes=1):
                continue
            sqlcore.run(cur, sa.update(iv).where(iv.c.id == f["id"]).values(created=cuando))
            cambio = cambio or bool(cur.rowcount)
        conn.commit()
    return cambio


def _asegurar_entrevistas_pasadas(ahora):
    """Questionnaires of the demo doctor's past agenda patients, dated in the
    past. Bound to the visit they came for, or — the ones from months ago —
    to none: those carry the seed's `ai_model`, which the marked delete takes."""
    br, iv = sm.booking_requests, sm.interviews
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(br.c.id, br.c.dni, br.c.appointment_at).where(
            br.c.assigned_doctor_id == _MEDICO_DESTACADO, _de_agenda(br),
            br.c.status == "aprobada", br.c.attendance == "presente",
            br.c.appointment_at < hoy,
        ).order_by(br.c.appointment_at.desc(), br.c.id)).fetchall()
        # A standalone one counts whenever it was written: a tick that died
        # before re-dating it must not seed a second one tomorrow.
        tienen = {r["dni"] for r in sqlcore.run(cur, sa.select(iv.c.dni).where(
            iv.c.doctor_id == _MEDICO_DESTACADO, iv.c.ai_model == "demo-seed",
            sa.or_(iv.c.created < hoy, iv.c.request_id.is_(None)))).fetchall()}
        # interview_bind hands back a visit's own interview instead of a new
        # one, so a visit that has any is never written over.
        con_entrevista = {r["request_id"] for r in sqlcore.run(cur, sa.select(iv.c.request_id).where(
            iv.c.request_id.in_([f["id"] for f in filas] or [-1]))).fetchall()}
    ultimo = {}
    for f in filas:
        ultimo.setdefault(f["dni"], f)  # the newest visit
    nuevos = []
    for dni, f in sorted(ultimo.items()):
        h = _h("entrevista-pasada", dni)
        if dni in tienen or h < 40:
            continue  # already has one, or never answered one
        if h < 80 and f["id"] in con_entrevista:
            continue
        if h < 80:
            nuevos.append((dni, f["id"], f["appointment_at"] - timedelta(hours=2 + h % 46)))
        else:
            dias = _ENTREVISTA_SUELTA_DIAS[h % len(_ENTREVISTA_SUELTA_DIAS)]
            nuevos.append((dni, None, hoy - timedelta(days=dias, hours=-(9 + h % 9))))
    nuevos = nuevos[:max(0, _ENTREVISTAS_PASADAS_TOPE - len(tienen))]
    creadas = 0
    for dni, rid, cuando in nuevos:
        nueva = _entrevista_de_caso(_caso_para(_h("caso", dni) % len(_CASOS_DIA), dni), rid, dni,
                                    entry_mode="post_booking" if rid else "qr")
        if not nueva:
            continue  # bound by someone else between the read and now
        creadas += 1
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            sqlcore.run(cur, sa.update(iv).where(iv.c.id == nueva["id"]).values(
                created=cuando, updated=cuando, analyzed_at=cuando))
            conn.commit()
    return creadas > 0


def _asegurar_esperas_demo(ahora):
    iv, br = sm.interviews, sm.booking_requests
    esperas = {p["dni"]: m for p, m in zip(PACIENTES_TRIAJE, _ESPERAS_TRIAJE) if m is not None}
    cambio = False
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        dia = _hoy_del_medico(cur, ahora)
        if not dia or ahora < dia[0]["appointment_at"] - timedelta(minutes=20):
            return False  # a night reseed: nobody is in the waiting room yet
        filas = sqlcore.run(cur, sa.select(iv.c.id, iv.c.dni, iv.c.created).select_from(
            iv.join(br, br.c.id == iv.c.request_id)).where(
                iv.c.dni.in_(tuple(esperas)), iv.c.entry_mode == "qr",
                _marcada(br), br.c.status == "aprobada",
                br.c.attendance.is_(None),
                br.c.appointment_at >= ahora.replace(hour=0, minute=0, second=0, microsecond=0),
        )).fetchall()
        for fila in filas:
            base = timedelta(minutes=esperas[fila["dni"]])
            espera = ahora - fila["created"]
            if base <= espera <= base + timedelta(minutes=_ESPERA_MARGEN_MIN):
                continue
            try:
                _marcar_llegada(cur, fila["id"], ahora - base)
                conn.commit()
                cambio = True
            except Exception:  # noqa: BLE001 — this row waits for the next tick
                conn.rollback()
    return cambio


# «My patients» says one line about each patient — their health profile, never
# the last interview (product owner, 2026-11-29). The demo runs no model for
# it: the lines are written here, in English like the rest of the showcase,
# short enough to be read whole in its column (30 characters at most: 32 were cut in the 240 px column at 1440). The
# five triage patients say what their own questionnaire says; of the rest —
# the people with an account and the people of the agendas alike — seven in
# eight get a line, by position, and the others stay empty: a patient we know
# nothing about has an empty cell.
_PERFIL_LARGO_MAX = 30
_PERFILES_TRIAJE = {
    "99000002": {"condiciones": ["High blood pressure", "Smoker"]},
    "99000003": {"alergias": ["penicillin"]},
    "99000004": {"condiciones": ["Asthma since childhood"]},
    "99000005": {"condiciones": ["High cholesterol, on statins"]},
    "99000006": {"condiciones": ["Hypothyroidism, under control"]},
}
_PERFILES_CUALQUIERA = (
    {"condiciones": ["Regular check-ups, all fine"]},
    {"condiciones": ["Asthmatic, under control"]},
    {"antecedentes": ["Broke a finger once"]},
    {"condiciones": ["Seasonal allergies"]},
    {"antecedentes": ["Tonsils removed, no issues"]},
    {"condiciones": ["Wears glasses, healthy"]},
    {"antecedentes": ["Sprained an ankle last year"]},
)
_PERFILES_ADULTO = (
    {"condiciones": ["Hypertension, under control"]},
    {"condiciones": ["Type 2 diabetes, on metformin"]},
    {"condiciones": ["High cholesterol, on diet"]},
    {"antecedentes": ["Knee surgery in 2021"]},
    {"condiciones": ["Mild back pain, comes and goes"]},
)
_PERFILES_CHICO = (
    {"condiciones": ["Regular check-ups, all fine"]},
    {"condiciones": ["Vaccines up to date"]},
    {"condiciones": ["Mild eczema, under control"]},
    {"condiciones": ["Seasonal allergies"]},
)
_EDAD_PERFIL_ADULTO = 45
_EDAD_PERFIL_CHICO = 12
# A line an earlier seed wrote and the one that replaced it: the keep-alive
# rewrites these (and only these) in a profile that already exists, so a demo
# seeded before the lines were shortened shows the short ones.
_PERFILES_REEMPLAZO = {
    "High blood pressure, under control": "Hypertension, under control",
    "High cholesterol, on atorvastatin": "High cholesterol, on statins",
    "Tonsils removed, no issues since": "Tonsils removed, no issues",
    "Wears glasses, otherwise healthy": "Wears glasses, healthy",
}
# The walkthrough patient's two conditions, as her line reads them.
_CONDICIONES_DESTACADO = ["Type 2 diabetes", "Hypertension"]
_CONDICIONES_DESTACADO_ANTES = ["Type 2 diabetes", "High blood pressure"]


def _perfil_por_posicion(i, pac):
    """The line of the i-th person of a list, or None: one in eight has none."""
    if i % 8 == 6:
        return None
    edad = _edad(pac)
    if edad < _EDAD_PERFIL_CHICO:
        pozo = _PERFILES_CHICO
    elif edad >= _EDAD_PERFIL_ADULTO and i % 2:
        pozo = _PERFILES_ADULTO
    else:
        pozo = _PERFILES_CUALQUIERA
    return dict(pozo[(i // 2) % len(pozo)])


def _perfiles_demo():
    """{dni: datos} — deterministic, like `_pacientes`: two seeds write the
    same lines. The people of the agendas (`_pacientes_agenda`) get theirs
    too — they are most of a doctor's list. Sofía's profile is
    `_seed_featured_patient`'s."""
    out = {dni: dict(datos) for dni, datos in _PERFILES_TRIAJE.items()}
    for lista in (PACIENTES, _pacientes_agenda()):
        for i, pac in enumerate(lista):
            datos = _perfil_por_posicion(i, pac)
            if datos:
                out[pac["dni"]] = datos
    return out


def _perfil_acortado(datos, destacado=False):
    """`datos` with the lines an earlier seed wrote replaced, or None when
    nothing in it is one of them. `destacado`: the walkthrough patient's own
    profile, whose pair of conditions changed as a pair."""
    nuevo, cambio = dict(datos or {}), False
    for campo, frases in (datos or {}).items():
        if not isinstance(frases, list):
            continue
        cortas = [_PERFILES_REEMPLAZO.get(f, f) if isinstance(f, str) else f for f in frases]
        if destacado and campo == "condiciones" and frases == _CONDICIONES_DESTACADO_ANTES:
            cortas = list(_CONDICIONES_DESTACADO)
        if cortas != frases:
            nuevo[campo], cambio = cortas, True
    return nuevo if cambio else None


def _asegurar_perfiles_demo():
    """Give each demo patient its line about their health (demo_refresh runs
    this every tick, `seed()` after every reseed): only people the seed itself
    booked (the marker in the request's contact), and only where no profile
    exists yet — a profile a doctor of the demo confirmed from an interview
    is never written over; the one thing rewritten is a line an earlier seed
    wrote (`_PERFILES_REEMPLAZO`). Returns how many it wrote."""
    perfiles = _perfiles_demo()
    br = sm.booking_requests
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        sembrados = {str(r["dni"]) for r in sqlcore.run(cur, sa.select(br.c.dni).distinct().where(
            _sembrada(br), br.c.dni.in_(tuple(perfiles)))).fetchall()}
    existentes = db_clinical.health_profiles_by_dnis(sembrados | {DEMO_PATIENT["dni"]})
    escritos = 0
    for dni in sorted(sembrados - set(existentes)):
        db_clinical.health_profile_save(dni, perfiles[dni])
        escritos += 1
    for dni, datos in sorted(existentes.items()):
        corto = _perfil_acortado(datos, destacado=dni == DEMO_PATIENT["dni"])
        if corto:
            # keeps the interview the profile came from (the walkthrough's)
            previo = db_clinical.health_profile_get(dni)
            db_clinical.health_profile_save(dni, corto, source_interview_id=previo.get("source_interview_id"))
            escritos += 1
    return escritos


def _seed_featured_patient(agendas=None, proximamente=None):
    """The end-to-end patient/doctor walkthrough for the public demo.

    Sofia has prior visits visible in her account, a near-term appointment
    with the demo doctor, a completed pre-consult interview, and the curated
    Alepo/Marqui history keyed by her DNI.  The chart summary is generated
    here once; the normal hourly pre-generation daemon keeps it fresh.

    Every visit sits on a slot of its doctor's agenda (`AgendaDemo`); the
    upcoming one is `_turno_destacado`'s, reserved before today's queue is
    dealt so the two never share a slot.
    """
    agendas = agendas or AgendaDemo()
    ahora = _now()
    proximamente = proximamente or _turno_destacado(agendas)
    pasadas = [
        ("medicina-general-riverside-clinic", "riverside-clinic",
         "Juan González", "gonzalez-juan",
         ahora - timedelta(days=420), "presente"),
        ("cardiologia-sampleton-hospital", "sampleton-hospital",
         "Sergio Ruiz", "ruiz-sergio",
         ahora - timedelta(days=250), "presente"),
        ("ecografia-general-anexo", "diagnostic-center",
         "Mónica Herrero", "herrero-monica",
         ahora - timedelta(days=120), "presente"),
    ]
    request_ids = []
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for servicio, centro, medico, medico_id, cuando, asistencia in pasadas:
            cuando = agendas.turno(medico_id, cuando, hasta=ahora.date() - timedelta(days=1),
                                   servicio=servicio)
            rid = _insert_request(
                cur, DEMO_PATIENT, servicio, centro, cuando - timedelta(days=2),
                "aprobada", turno=cuando,
                medico=medico, medico_id=medico_id,
                asistencia=asistencia, asistencia_en=cuando,
                resuelto_en=cuando - timedelta(days=1),
            )
            request_ids.append(rid)
        upcoming_id = _insert_request(
            cur, DEMO_PATIENT, "medicina-general-riverside-clinic", "riverside-clinic",
            ahora - timedelta(days=1), "aprobada", turno=proximamente,
            medico="Juan González", medico_id="gonzalez-juan",
            resuelto_en=ahora - timedelta(hours=20),
        )
        # A SECOND future appointment, days out with another service, so
        # «Mis turnos» keeps a future approved appointment even after the
        # today-one is cancelled by a visitor (or the day ends): the demo
        # always has both «Cancelar turno» and «Al calendario» to show.
        # `en_agenda`, not `turno`: no slot from tomorrow on means no second
        # appointment, never one in the past.
        futuro = agendas.en_agenda("ruiz-sergio", ahora + timedelta(days=3),
                                   desde=ahora.date() + timedelta(days=1),
                                   servicio="cardiologia-sampleton-hospital")
        if futuro:
            _insert_request(
                cur, DEMO_PATIENT, "cardiologia-sampleton-hospital", "sampleton-hospital",
                ahora - timedelta(days=1), "aprobada", turno=futuro,
                medico="Sergio Ruiz", medico_id="ruiz-sergio",
                resuelto_en=ahora - timedelta(hours=22),
            )
        conn.commit()

    iv = _sembrar_entrevista(DEMO_PATIENT["dni"], upcoming_id, _TRANSCRIPT_DESTACADO)
    db_clinical.health_profile_save(
        DEMO_PATIENT["dni"],
        {"medicacion": ["Metformin 850 mg with breakfast and dinner", "Losartan 50 mg in the morning"],
         "condiciones": list(_CONDICIONES_DESTACADO),
         "alergias": [], "antecedentes": ["Laparoscopic gallbladder removal"]},
        source_interview_id=iv["id"],
    )

    try:
        from app.ai import chart_summary
        chart_summary.generate(DEMO_PATIENT["dni"], "gonzalez-juan", force=True)
    except Exception as exc:  # noqa: BLE001 — la demo igual queda navegable
        print(f"  aviso: resumen de Sofía se generará en el próximo tick ({exc})")
    print("  recorrido de Sofía Herrera listo (cuenta, historia, turno y consulta)")


# ------------------------------------------------------- órdenes demo ------
# The synthetic sample order images (packs/example-town/ordenes-demo/, see its
# README) get cycled onto history rows with a hand-authored ai_json blob
# matching the verdict `ai_referral.analyze_referral_3pass` would actually
# produce for that image — field names/enum values confirmed against
# ai_referral.py (verdict/documento/campos shape), not paraphrased from the
# README's prose. `estados`: which booking status this order profile may
# legitimately land on — a jurisdiction-invalid/wrong-document/illegible
# order can be `pendiente` or `rechazada` (with the matching MOTIVOS_STD
# reason), never `aprobada` (that combination is nonsensical); a clean or
# merely-dudosa order can additionally be `aprobada`/`cancelada`. Every
# profile includes "pendiente" so a cycle mismatch always has a safe
# fallback (see _seed_history).
_ORDENES_DEMO_DIR = os.path.join(ROOT, "packs", "example-town", "ordenes-demo")
_MODELO_IA = "z-ai/glm-5.3-flash"

_ORDENES = [
    dict(fname="synthetic-clean-digital-ecografia-1.jpg", verdict="parece_correcta",
         especialidad="Ecografía", diagnostico="Dolor abdominal inespecífico",
         practicas=["Ecografía abdominal completa"], medico="Dra. Marina Soler", matricula="00000",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="synthetic-clean-digital-laboratorio-1.jpg", verdict="parece_correcta",
         especialidad="Laboratorio", diagnostico="Control general",
         practicas=["Hemograma completo", "Glucemia", "Hepatograma", "Orina completa"],
         medico="Dra. Paula Ríos", matricula="00001",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="synthetic-clean-digital-resonancia-1.jpg", verdict="parece_correcta",
         especialidad="Diagnóstico por imágenes",
         diagnostico="Dolor persistente luego de lesión deportiva",
         practicas=["Resonancia magnética de rodilla derecha sin contraste"],
         medico="Dr. Esteban Luna", matricula="00002",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="synthetic-bad-handwriting-ecografia-1.jpg", verdict="dudosa",
         especialidad="Ecografía", diagnostico="Control de embarazo",
         practicas=["Ecografía obstétrica"], medico="Dra. Celina Prado", matricula="00003",
         motivo_lectura="la indicación manuscrita contiene una corrección",
         motivo="La orden no se lee con claridad.",
         estados=("aprobada", "pendiente", "rechazada")),
    dict(fname="synthetic-derivacion-neurologia-1.jpg", verdict="parece_correcta",
         especialidad="Neurología", diagnostico="Cefaleas recurrentes",
         practicas=["Interconsulta con Neurología"],
         medico="Dra. Abril Sosa", matricula="00004",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="synthetic-negative-wrong-document-1.jpg", verdict="documento_equivocado",
         tipo="una factura de peluquería canina", sin_datos=True,
         motivo="El documento subido no es una orden médica.",
         estados=("pendiente", "rechazada")),
    dict(fname="synthetic-two-license-cardiologia-1.jpg", verdict="parece_correcta",
         especialidad="Cardiología", diagnostico="Palpitaciones episódicas y control de soplo",
         practicas=["Interconsulta con Cardiología"],
         medico="Dr. Simón Vera", matricula="00005 / 00006",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="bad-handwriting-cardiologia-1.jpg", verdict="dudosa",
         especialidad="Cardiología", diagnostico="Soplo cardíaco a evaluar",
         practicas=["Interconsulta con Cardiología"], medico="Dr. Marcelo Suárez", matricula="88214",
         motivo_lectura="la letra manuscrita es difícil de confirmar con certeza",
         motivo="La orden no se lee con claridad.",
         estados=("aprobada", "pendiente", "rechazada")),
    dict(fname="bad-handwriting-laboratorio-2.jpg", verdict="dudosa",
         especialidad="Laboratorio",
         practicas=["Hemograma", "Glucemia", "Orina completa", "Colesterol"],
         medico="Dra. Patricia Núñez",
         motivo_lectura="no hay sello ni matrícula legible junto a la firma",
         motivo="Falta la firma o la matrícula del médico.",
         estados=("aprobada", "pendiente", "rechazada")),
    dict(fname="bad-handwriting-traumatologia-3.jpg", verdict="parece_correcta",
         especialidad="Traumatología", diagnostico="Esguince de tobillo",
         practicas=["Radiografía de tobillo izquierdo frente y perfil"],
         medico="Dr. Hugo Beltrán", matricula="102337",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="photographed-folded-laboratorio-1.jpg", verdict="parece_correcta",
         especialidad="Laboratorio", diagnostico="Control de rutina",
         practicas=["Hemograma", "Glucemia", "Orina completa"],
         medico="Dra. Fernanda Costa", matricula="33012",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="photographed-folded-imagenes-2.jpg", verdict="parece_correcta",
         especialidad="Diagnóstico por imágenes",
         practicas=["Ecografía renal y vesical"], medico="Dr. Julián Torres", matricula="97145",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="english-referral-1.jpg", verdict="parece_correcta",
         especialidad="Cardiology", diagnostico="Chest pain / shortness of breath",
         practicas=["Cardiology consultation"], medico="Dr. Susan Whitfield", matricula="48213",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="portuguese-sus-referral.jpg", verdict="dudosa",
         especialidad="Cardiologia", diagnostico="Dor torácica atípica",
         practicas=["Interconsulta com Cardiologia"], medico="Dr. Ricardo Almeida",
         jurisdiccion_detectada="Brasil",
         motivo="La orden fue emitida en otra jurisdicción y no corresponde a este centro.",
         estados=("pendiente", "rechazada")),
    dict(fname="foreign-jurisdiction-chile-interconsulta.jpg", verdict="dudosa",
         especialidad="Traumatología", medico="Dra. Carolina Reyes",
         practicas=["Interconsulta con Traumatología"],
         jurisdiccion_detectada="Chile",
         motivo="La orden fue emitida en otra jurisdicción y no corresponde a este centro.",
         estados=("pendiente", "rechazada")),
    # 2026-11-29: handwritten referrals, photographed on a desk — what a
    # general-medicine, psychology or nutrition request really brings — and
    # two more things a patient uploads instead of an order.
    dict(fname="handwritten-medicina-general-1.jpg", verdict="parece_correcta",
         especialidad="Medicina general", diagnostico="HTA en estudio",
         practicas=["Control y seguimiento de hipertensión arterial"],
         medico="Dr. Andrés Quiroga", matricula="51234",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="handwritten-medicina-general-2.jpg", verdict="parece_correcta",
         especialidad="Medicina general", diagnostico="Diabetes tipo 2",
         practicas=["Control clínico y seguimiento"],
         medico="Dra. Lorena Paz", matricula="60872",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="handwritten-medicina-general-3.jpg", verdict="dudosa",
         especialidad="Medicina general", diagnostico="Cansancio y mareos",
         practicas=["Control"],
         motivo_lectura="no hay sello ni matrícula junto a la firma y una línea está tachada",
         motivo="Falta la firma o la matrícula del médico.",
         estados=("aprobada", "pendiente", "rechazada")),
    dict(fname="handwritten-medicina-general-4.jpg", verdict="parece_correcta",
         especialidad="Medicina general", diagnostico="Hernia inguinal derecha",
         practicas=["Evaluación prequirúrgica"],
         medico="Dr. Pablo Iriarte", matricula="55210",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="handwritten-medicina-general-5.jpg", verdict="parece_correcta",
         especialidad="Medicina general", diagnostico="Bronquitis a descartar",
         practicas=["Evaluación por tos persistente de 3 semanas"],
         medico="Dra. Nora Benegas", matricula="49027",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="handwritten-psicologia-1.jpg", verdict="parece_correcta",
         especialidad="Psicología", diagnostico="Trastorno de ansiedad",
         practicas=["Evaluación y acompañamiento"],
         medico="Dra. Julia Ocampo", matricula="47781",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="handwritten-nutricion-1.jpg", verdict="parece_correcta",
         especialidad="Nutrición", diagnostico="Sobrepeso y colesterol elevado",
         practicas=["Plan alimentario"],
         medico="Dr. Ramiro Funes", matricula="58306",
         estados=("aprobada", "pendiente", "cancelada")),
    dict(fname="negative-pharmacy-receipt-1.jpg", verdict="documento_equivocado",
         tipo="un ticket de farmacia", sin_datos=True,
         motivo="El documento subido no es una orden médica.",
         estados=("pendiente", "rechazada")),
    dict(fname="negative-lab-result-1.jpg", verdict="documento_equivocado",
         tipo="un informe de resultados de laboratorio", sin_datos=True,
         motivo="El documento subido no es una orden médica.",
         estados=("pendiente", "rechazada")),
]
_ORDENES_BY_FNAME = {o["fname"]: o for o in _ORDENES}

# The person each sample order image actually NAMES. A seeded row that carries
# an order belongs to THIS person — the demo panel shows the image right next
# to its AI reading, and the two must agree (2026-11-10: the reading said
# «Fernanda Romero, 08/11/2026» over an image that says «Camila Fernández,
# 14/03/2026»). `dni` is the row/account key (the image's printed number where
# it has one, else a demo service number; a holder whose name is one of
# PACIENTES carries none here and takes that patient's — one person, one
# account, see the loop below); `dni_orden` is what the reading
# should claim — the printed DNI, or None for images that show none (a foreign
# document, a SUS card) so the reading honestly says it found no DNI. Names,
# births and sexes are transcribed from the images themselves.
_ORDEN_HOLDERS = {
    "synthetic-clean-digital-ecografia-1.jpg": dict(
        nombre="Lucía", apellido="Varela", dni="00000000", dni_orden="00000000",
        nacimiento=date(1990, 7, 15), sexo="F"),
    "synthetic-clean-digital-laboratorio-1.jpg": dict(
        nombre="Tomás", apellido="Benítez", dni="00000001", dni_orden="00000001",
        nacimiento=date(1990, 5, 15), sexo="M"),
    "synthetic-clean-digital-resonancia-1.jpg": dict(
        nombre="Amira", apellido="Costa", dni="00000002", dni_orden="00000002",
        nacimiento=date(1990, 9, 12), sexo="F"),
    "synthetic-bad-handwriting-ecografia-1.jpg": dict(
        nombre="Nadia", apellido="Ferrer", dni="00000003", dni_orden="00000003",
        nacimiento=date(1987, 11, 2), sexo="F"),
    "synthetic-derivacion-neurologia-1.jpg": dict(
        nombre="Ivo", apellido="Mansilla", dni="00000004", dni_orden="00000004",
        nacimiento=date(1996, 8, 12), sexo="M"),
    "synthetic-two-license-cardiologia-1.jpg": dict(
        nombre="Rocío", apellido="Lagos", dni="00000005", dni_orden="00000005",
        nacimiento=date(1992, 4, 15), sexo="F"),
    # these two images name the seed's own first two patients: no `dni` here,
    # the loop below makes each ONE person with that patient
    "bad-handwriting-cardiologia-1.jpg": dict(
        nombre="Camila", apellido="Fernández", dni_orden=None,
        nacimiento=date(1990, 6, 5), sexo="F"),
    "bad-handwriting-laboratorio-2.jpg": dict(
        nombre="Rodrigo", apellido="Ibáñez", dni_orden=None,
        nacimiento=date(1985, 2, 11), sexo="M"),
    "bad-handwriting-traumatologia-3.jpg": dict(
        nombre="Amara", apellido="Okafor", dni="99100003", dni_orden=None,
        nacimiento=date(1993, 9, 17), sexo="F"),
    "photographed-folded-laboratorio-1.jpg": dict(
        nombre="Diego", apellido="Silva", dni="32112456", dni_orden="32112456",
        nacimiento=date(1992, 5, 20), sexo="M"),
    "photographed-folded-imagenes-2.jpg": dict(
        nombre="Grace", apellido="Costa", dni="38123456", dni_orden="38123456",
        nacimiento=date(1988, 4, 25), sexo="F"),
    "english-referral-1.jpg": dict(
        nombre="John", apellido="Miller", dni="99100004", dni_orden=None,
        nacimiento=date(1985, 3, 14), sexo="M"),
    "portuguese-sus-referral.jpg": dict(
        nombre="Thiago", apellido="Ferreira", dni="99100005", dni_orden=None,
        nacimiento=date(1990, 9, 12), sexo="M"),
    "foreign-jurisdiction-chile-interconsulta.jpg": dict(
        nombre="Paciente", apellido="Ejemplo", dni="99100006", dni_orden=None,
        nacimiento=date(1980, 1, 1), sexo="F"),
    # the handwritten sheets print a name and a DNI, never a birth date: the
    # birth dates here are the demo's own
    "handwritten-medicina-general-1.jpg": dict(
        nombre="Elena", apellido="Duarte", dni="27456118", dni_orden="27456118",
        nacimiento=date(1979, 3, 8), sexo="F"),
    "handwritten-medicina-general-2.jpg": dict(
        nombre="Mateo", apellido="Rivas", dni="41203557", dni_orden="41203557",
        nacimiento=date(1998, 10, 21), sexo="M"),
    "handwritten-medicina-general-3.jpg": dict(
        nombre="Olga", apellido="Brizuela", dni="99100007", dni_orden=None,
        nacimiento=date(1958, 6, 30), sexo="F"),
    "handwritten-medicina-general-4.jpg": dict(
        nombre="Raúl", apellido="Montenegro", dni="24618305", dni_orden="24618305",
        nacimiento=date(1975, 1, 17), sexo="M"),
    "handwritten-medicina-general-5.jpg": dict(
        nombre="Marta", apellido="Leiva", dni="30512944", dni_orden="30512944",
        nacimiento=date(1983, 12, 4), sexo="F"),
    "handwritten-psicologia-1.jpg": dict(
        nombre="Bruno", apellido="Acosta", dni="35870264", dni_orden="35870264",
        nacimiento=date(1991, 2, 9), sexo="M"),
    "handwritten-nutricion-1.jpg": dict(
        nombre="Sofía", apellido="Maidana", dni="38914720", dni_orden="38914720",
        nacimiento=date(1995, 7, 26), sexo="F"),
}
_PACIENTE_POR_NOMBRE = {(_p["nombre"], _p["apellido"]): _p for _p in PACIENTES}
for _j, _tit in enumerate(_ORDEN_HOLDERS.values()):
    # An image that names one of the seed's own patients IS that patient — one
    # person, one account («Pacientes» listed two Camila Fernández with one
    # email otherwise): the holder takes the patient's account keys, the
    # patient takes the birth date and sex the image prints.
    _mismo = _PACIENTE_POR_NOMBRE.get((_tit["nombre"], _tit["apellido"]))
    if _mismo:
        _mismo.update(nacimiento=_tit["nacimiento"], sexo=_tit["sexo"])
        _tit.update(dni=_mismo["dni"], contacto=_mismo["contacto"], telefono=_mismo["telefono"])
    _tit.setdefault("contacto", f"{_slug(_tit['nombre'])}.{_slug(_tit['apellido'])}{MARCA}")
    _tit.setdefault("telefono", _telefono(9100 + _j))
assert len({_tit["dni"] for _tit in _ORDEN_HOLDERS.values()}) == len(_ORDEN_HOLDERS)
# the holders that are NOT one of PACIENTES: the accounts the seed adds for them
_ORDEN_HOLDERS_NUEVOS = [_tit for _tit in _ORDEN_HOLDERS.values()
                         if (_tit["nombre"], _tit["apellido"]) not in _PACIENTE_POR_NOMBRE]


def _titular_de_orden(perfil):
    """The person a seeded order row belongs to: the image's own holder when
    the profile names one, else the caller's patient (wrong-document rows have
    no holder — the image isn't an order about anybody)."""
    return _ORDEN_HOLDERS.get(perfil["fname"]) if perfil else None


def _campo(valor, coincide=None, acuerdo=None):
    if acuerdo is None:
        acuerdo = 1.0 if valor not in (None, []) else 0.0
    return {"valor": valor, "coincide": coincide, "acuerdo": acuerdo}


def _fecha_orden(i):
    """Fecha de emisión plausible y determinística (entre 2 y 23 días atrás).
    Una orden real SIEMPRE trae fecha: sin ella
    `ai_referral._verdict_3pass` la manda a «dudosa», y hace bien. Sólo los
    perfiles que declaran `falta=("fecha",)` — porque la imagen de verdad no
    la tiene — quedan sin fecha."""
    return (_now() - timedelta(days=2 + (i * 3) % 22)).strftime("%d/%m/%Y")


def _cobertura_orden(i):
    """3 de cada 4 órdenes traen obra social + número de afiliado; la cuarta
    es población exclusivamente pública. Sale de `_OBRAS_SOCIALES`, la misma
    lista que usan las cuentas — no una segunda lista paralela."""
    if i % 4 == 3:
        return None, None
    nombre, prefijo = _OBRAS_SOCIALES[i % len(_OBRAS_SOCIALES)]
    return nombre, f"{prefijo}-{4200000 + i * 3571}-01"


def _campos_orden(perfil, pac, i):
    """campos.* shape from ai_referral.py's real _verdict_3pass. The reading
    names the person ON THE IMAGE when the profile has a holder
    (`_ORDEN_HOLDERS`) — the panel shows the image beside its reading and the
    two must agree. dni/paciente match the seeded row (identity-mismatch isn't
    part of this image set's test matrix, only handwriting/jurisdiction/
    wrong-document are); `dni` is None for images that print no DNI of their
    own. Everything else comes from the profile."""
    if perfil.get("sin_datos"):
        return {k: _campo(None if k != "practicas" else [])
                for k in ("dni", "especialidad", "diagnostico", "practicas",
                          "paciente", "medico", "matricula", "fecha",
                          "prepaga", "afiliado")}
    titular = _ORDEN_HOLDERS.get(perfil["fname"])
    if titular is not None:
        pac = titular  # the row and the reading both belong to the image's person
    dni_orden = titular.get("dni_orden") if titular is not None else pac["dni"]
    especialidad = perfil.get("especialidad")
    falta = set(perfil.get("falta") or ())
    prepaga, afiliado = _cobertura_orden(i)
    fecha = None if "fecha" in falta else _fecha_orden(i)
    return {
        "dni": _campo(dni_orden, coincide=(True if dni_orden else None)),
        "especialidad": _campo(especialidad, coincide=(True if especialidad else None)),
        "diagnostico": _campo(perfil.get("diagnostico")),
        "practicas": _campo(perfil.get("practicas") or []),
        "paciente": _campo(f"{pac['nombre']} {pac['apellido']}", coincide=True),
        "medico": _campo(perfil.get("medico")),
        "matricula": _campo(perfil.get("matricula")),
        "fecha": _campo(fecha),
        "prepaga": _campo(prepaga),
        "afiliado": _campo(afiliado),
    }


def _ai_json_orden(perfil, pac, i):
    """Builds a full ai_json blob shaped exactly like
    ai_referral.analyze_referral_3pass's return value (verdict/resumen/
    campos/documento/pases/confianza/modelo/costo_usd/preparacion), phrased
    the same way the real reconciliation code phrases each verdict."""
    verdict = perfil["verdict"]
    especialidad = perfil.get("especialidad")
    medico = perfil.get("medico")
    matricula = perfil.get("matricula")
    campos = _campos_orden(perfil, pac, i)
    # Mismo cálculo que ai_referral._verdict_3pass: lo que le falta a la orden
    # se deriva de los campos, nunca se escribe a mano perfil por perfil.
    faltantes = []
    if not campos["medico"]["valor"] and not campos["matricula"]["valor"]:
        faltantes.append("firma_matricula")
    if not campos["fecha"]["valor"]:
        faltantes.append("fecha")
    documento = {"es_orden": True, "tipo": None,
                 "jurisdiccion_valida": True, "jurisdiccion_detectada": None,
                 "campos_faltantes": faltantes}
    if verdict == "documento_equivocado":
        tipo = perfil["tipo"]
        resumen = f"El documento no parece una orden médica: parece {tipo}."
        documento = {"es_orden": False, "tipo": tipo,
                     "jurisdiccion_valida": True, "jurisdiccion_detectada": None,
                     "campos_faltantes": []}
        confianza = 0.85
    elif verdict == "ilegible":
        resumen = "La orden no se pudo leer con claridad — revisala a mano."
        documento = dict(documento, campos_faltantes=[])
        confianza = 0.2
    elif perfil.get("jurisdiccion_detectada"):
        detectada = perfil["jurisdiccion_detectada"]
        resumen = (f"La orden parece emitida en otra jurisdicción ({detectada}), "
                   "no en la de este centro.")
        documento = {"es_orden": True, "tipo": None,
                     "jurisdiccion_valida": False, "jurisdiccion_detectada": detectada,
                     "campos_faltantes": faltantes}
        confianza = 0.85
    elif faltantes:
        # Identidad y especialidad cierran, pero a la orden le falta lo que la
        # hace una orden. Redactado igual que el código real.
        motivos = []
        if "firma_matricula" in faltantes:
            motivos.append("no se lee la firma ni la matrícula del médico")
        if "fecha" in faltantes:
            motivos.append("la orden no tiene fecha de emisión")
        resumen = "Revisar: " + "; ".join(motivos) + "."
        confianza = 0.6
    elif verdict == "parece_correcta":
        # Mismo giro que ai_referral.py: el DNI cuando la imagen lo trae,
        # si no el nombre del paciente.
        partes = ["DNI coincide" if campos["dni"]["valor"]
                  else "el nombre del paciente coincide"]
        if especialidad:
            partes.append(f"especialidad {especialidad}")
        if medico:
            firma = medico + (f" {matricula}" if matricula else "")
            partes.append(f"firma {firma}")
        resumen = "Los campos analizables parecen correctos: " + ", ".join(partes) + "."
        confianza = 0.9
    else:  # "dudosa" genérica (letra difícil / sin sello) — no bloquea, la revisa un humano
        motivo_lectura = perfil.get("motivo_lectura", "no se pudieron confirmar todos los datos de la orden")
        resumen = f"Revisar: {motivo_lectura}."
        confianza = 0.5
    costo = round(0.0004 + (i % 5) * 0.00015, 6)
    return {
        "verdict": verdict, "resumen": resumen, "campos": campos,
        "documento": documento, "pases": 1, "confianza": confianza,
        "modelo": _MODELO_IA, "costo_usd": costo,
        "preparacion": [], "preparacion_no_reconocidos": [],
    }


def _adjuntar_orden(cur, sid, perfil, pac, i):
    """Points the row at the sample image WHERE IT ALREADY LIVES — inside the
    pack, baked into the container image — and attaches
    referral_path/referral_mime/ai_json with a raw UPDATE on the SAME
    cursor/transaction as the INSERT (db_booking.set_referral/save_ai open their OWN
    connection each, which wouldn't see this row until the caller's
    conn.commit() — that would silently no-op).

    It used to COPY the file into booking_requests.REFERRALS_DIR to mimic
    where a real patient upload lands. That looked right and was wrong:
    `data/` is NOT a persistent volume in prod, so every redeploy wiped
    `data/ordenes/` while the rows survived in Postgres, and `_admin_row`
    correctly reported `tiene_orden=false` for all of them — the demo showed
    152 requests whose referral had evaporated (the product owner, 2026-08-05: "there are
    no images of the orders"). The daily re-seed didn't rescue them either:
    it only fires when the calendar day turns, and `seed_assets()` (which
    does run on every boot) only restored the doctor portraits.

    Pointing at the pack removes the failure mode instead of adding
    machinery to recover from it: the file can't go missing, the row is
    self-describing (the filename IS which sample it is), and nothing has to
    be copied on boot. The pack is only ever read — `stream_referral` opens
    the path, and nothing in the app deletes a referral file."""
    src = os.path.join(_ORDENES_DEMO_DIR, perfil["fname"])
    if not os.path.isfile(src):
        return False
    ai_json = _ai_json_orden(perfil, pac, i)
    br = sm.booking_requests
    sqlcore.run(cur, sa.update(br).where(br.c.id == sid).values(
        referral_path=src, referral_mime="image/jpeg", ai_json=ai_json))
    return True


def referrals_rotas():
    """True when the demo's own rows claim a referral that isn't on disk.

    The state left behind by the copy-into-`data/ordenes` era (see
    `_adjuntar_orden`), and by any future redeploy that wipes a path outside
    the pack. Scoped to the demo's marker, so a real installation's genuine
    uploads are never counted — and never repaired by deleting anything."""
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        br = sm.booking_requests
        sqlcore.run(cur, sa.select(br.c.referral_path).where(
            _sembrada(br), br.c.referral_path.is_not(None)))
        return any(not os.path.exists(r["referral_path"]) for r in cur.fetchall())


def _insert_request(cur, pac, servicio_id, centro_slug, created, estado,
                     turno=None, medico=None, medico_id=None,
                     asistencia=None, asistencia_en=None,
                     motivo_rechazo=None, resuelto_en=None,
                     cancelado_en=None, preferencia=None):
    sqlcore.run(cur, sa.insert(sm.booking_requests).values(
        dni=pac["dni"], first_name=pac["nombre"], last_name=pac["apellido"],
        birth_date=pac["nacimiento"], sex=pac["sexo"], contact=_contacto_turno(pac),
        service_id=servicio_id, center_slug=centro_slug, status=estado,
        appointment_at=turno, assigned_doctor=medico, assigned_doctor_id=medico_id,
        attendance=asistencia, attendance_updated_at=asistencia_en,
        attendance_updated_by=("demo-seed" if asistencia else None),
        rejection_reason=motivo_rechazo, resolved_by=("demo-seed" if resuelto_en else None),
        resolved_at=resuelto_en, cancelled_at=cancelado_en, time_preference=preferencia,
        requester_dni=pac["dni"], created=created,
    ).returning(sm.booking_requests.c.id))
    return cur.fetchone()["id"]


# One in every _LIBRE_CADA slots of a doctor's day is left empty. The day has
# to READ as a working day — nearly full, with the odd gap the front desk can
# still give away (that gap is a feature of the day view: `_free_of_day`).
_LIBRE_CADA = 7

# Services with no doctor in Sampleton (lab-like): they make up the
# «Sin médico asignado» group of the day view, on their own fixed hours.
# Laboratorio/Radiografía at the diagnostics annex are the realistic
# doctorless case (lab/imaging techs, not physicians) — every OTHER
# specialist service now has a named doctor via `_SERVICIOS` above.
# Both are «Lunes a viernes» in the pack's horario and have no agenda of
# their own, so the days are stated here (0 = Sunday, as in the pack): on a
# Saturday or Sunday the day view shows no lab and no X-ray (2026-11-08).
_LUNES_A_VIERNES = (1, 2, 3, 4, 5)
_SIN_MEDICO_HOY = (
    ("laboratorio-anexo", "diagnostic-center", (7, 0), (9, 0), _LUNES_A_VIERNES),
    ("radiografia-anexo", "diagnostic-center", (8, 0), (10, 0), _LUNES_A_VIERNES),
)



def _sin_medico_del_dia(dia):
    """The doctor-less groups of `dia`, shaped like `_agenda_de_hoy`'s."""
    semana = dia.isoweekday() % 7
    return [(None, None, svc_id, centro, _horas_fijas(desde, hasta))
            for svc_id, centro, desde, hasta, dias in _SIN_MEDICO_HOY
            if semana in dias]


# Sample order image per service of the day — only the ones whose profile
# ALLOWS an approved appointment (`estados`), so the image, the AI reading and
# the row's status stay consistent with each other.
_ORDEN_HOY_POR_SERVICIO = {
    "ecografia": "synthetic-clean-digital-ecografia-1.jpg",
    "cardiologia": "bad-handwriting-cardiologia-1.jpg",
}


def libres_de(horas):
    """Which slots of that agenda stay empty (indices).

    One in every _LIBRE_CADA, and a short agenda that would otherwise come
    out 100% full gives up its last one: a day with no free slot at all has
    nothing to show in the day view's «ver horarios libres», which is half
    of what the front desk uses that screen for."""
    libres = {i for i in range(len(horas)) if i % _LIBRE_CADA == _LIBRE_CADA - 1}
    if not libres and len(horas) >= 3:
        libres = {len(horas) - 1}
    return libres


def _servicio_de_medico(medico_id):
    for svc_id, centro, nombre, mid in _SERVICIOS:
        if mid == medico_id:
            return svc_id, centro, nombre
    return None


class AgendaDemo:
    """Every slot of a demo doctor's agenda, day by day, and the ones a
    seeded appointment already took.

    The windows are the doctor's real ones, read through the very code the
    day view and the slot generator use (`doctor_appointments.
    _windows_and_exceptions`: the services that manage the doctor's schedule,
    else its centers' windows, else the legacy flat agenda; then
    `_minutes_of_day` with `cerrado`/`extra` resolved), so a seeded
    appointment always sits on a slot that exists. The printed agenda
    (/admin/cola/print, 08.11) showed every demo appointment under «Turnos
    fuera de la agenda»: the featured patient's came at «now + 18 h» and the
    history at arbitrary hours. No appointment of a demo doctor is seeded
    outside its agenda, and no two share a slot.

    `servicio` narrows the windows to the ones of that service: a doctor of
    a cluster runs several services, each in its own hours, and the demo
    patient's Cardiología landed at 07:00 inside the ECG's window while the
    service page said «8 a 12» (15.11). Without a window of that service the
    doctor's whole agenda is used; slots are taken per doctor either way."""

    def __init__(self):
        from app.patient_web import catalog
        self._medicos = {m.get("id"): m for m in catalog.doctors() or []}
        self._ventanas = {}
        self._ocupados = set()

    def medicos(self):
        """The hospital's doctors. The veterinarian of the animals center is
        left out: her days are booked by `_seed_zoonosis` alone (an animal and
        its owner), never by the agendas' people, and her account is the
        demo's own («veterinaria»)."""
        return [m for m in self._medicos.values() if not _atiende_animales(m)]

    def _de(self, medico_id, servicio):
        from app.modules.turnos import doctor_appointments as da
        from app.modules.turnos import doctor_windows
        clave = (medico_id, servicio)
        if clave not in self._ventanas:
            m = self._medicos.get(medico_id)
            ventanas = ([], [])
            if m and servicio:
                fuentes, _managed = doctor_windows.sources(m)
                franjas, excepciones = [], []
                for f in fuentes:
                    if f["servicio"] == servicio:
                        franjas += f["franjas"]
                        excepciones += f["excepciones"]
                    elif f["servicio"] is None:
                        franjas += [b for b in f["franjas"] if b.get("servicio") == servicio]
                        excepciones += f["excepciones"]
                ventanas = (franjas, excepciones)
            if m and not ventanas[0]:
                ventanas = da._windows_and_exceptions(m)  # noqa: SLF001
            self._ventanas[clave] = ventanas
        return self._ventanas[clave]

    def horas(self, medico_id, dia, servicio=None):
        """["HH:MM", …] the doctor's agenda (for `servicio`) opens on `dia`."""
        from app.modules.turnos import doctor_appointments as da
        franjas, excepciones = self._de(medico_id, servicio)
        return da._minutes_of_day(franjas, excepciones, dia.isoformat())  # noqa: SLF001

    def libres(self, medico_id, dia, servicio=None):
        return [h for h in self.horas(medico_id, dia, servicio)
                if (medico_id, dia, h) not in self._ocupados]

    def ocupar(self, medico_id, cuando):
        self._ocupados.add((medico_id, cuando.date(), cuando.strftime("%H:%M")))

    def en_agenda(self, medico_id, cuando, desde=None, hasta=None, ocupar=True, servicio=None):
        """The free slot of the doctor's agenda nearest to `cuando`: its own
        day first, then one day later, one earlier, two later… (up to two
        weeks), only between `desde` and `hasta` (dates, inclusive) and never
        TODAY — today belongs to `_seed_today_queue` alone. None when the
        doctor has no free slot in that range (or is not in the catalog)."""
        hoy = _now().date()
        minuto = cuando.hour * 60 + cuando.minute
        for paso in range(29):
            dia = cuando.date() + timedelta(days=(paso + 1) // 2 * (1 if paso % 2 else -1))
            if dia == hoy or (desde and dia < desde) or (hasta and dia > hasta):
                continue
            horas = self.libres(medico_id, dia, servicio)
            if not horas:
                continue
            hora = min(horas, key=lambda h: (abs(int(h[:2]) * 60 + int(h[3:]) - minuto), h))
            turno = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]),
                             tzinfo=ART)
            if ocupar:
                self.ocupar(medico_id, turno)
            return turno
        return None

    def turno(self, medico_id, cuando, desde=None, hasta=None, ocupar=True, servicio=None):
        """`en_agenda` within `desde`…`hasta`, else the nearest slot before
        `hasta` at all; `cuando` itself (moved off today) only for a doctor
        with no agenda."""
        hallado = (self.en_agenda(medico_id, cuando, desde, hasta, ocupar, servicio)
                   or self.en_agenda(medico_id, cuando, None, hasta, ocupar, servicio))
        if hallado:
            return hallado
        return cuando - timedelta(days=1) if cuando.date() == _now().date() else cuando


def _agenda_de_hoy(agendas=None):
    """[(medico_id, nombre, servicio_id, centro, ["HH:MM", …]), …] — TODAY's
    real slots, read from the catalog's own agendas through the very code
    the day view uses (`doctor_appointments._minutes_of_day`). Seeding off
    the agenda instead of hardcoded hours is what makes the demo's day
    hold together: every appointment sits on a slot that exists, the "free
    slots" toggle shows genuine gaps, and the day refills by itself
    whenever the agendas change."""
    agendas = agendas or AgendaDemo()
    dia = _now().date()
    out = []
    for m in agendas.medicos():
        mid = m.get("id")
        svc = _servicio_de_medico(mid)
        if not svc:
            continue
        horas = agendas.horas(mid, dia, svc[0])
        if horas:
            out.append((mid, m.get("nombre") or svc[2], svc[0], svc[1], horas))
    return out


# The featured patient's appointment with the demo doctor (the walkthrough:
# her pre-consult interview waits for him). It is a slot of his agenda: the
# FIRST free slot after the current hour, so the walkthrough (her card, her
# interview, «Iniciar consulta») is on screen at any time of day — not just
# in the morning. `_asegurar_turno_destacado` keeps it ahead of the clock
# between reseeds.
_MEDICO_DESTACADO = "gonzalez-juan"

# The demo service and doctor run EVERY day, 8 to 20, so the demo's scenarios
# (a future approved appointment, the doctor's day) exist on any date and at
# any hour the demo is shown — a weekday-morning-only catalog made the demo
# empty after noon and on weekends. Declared as a catalog OVERLAY the seed
# re-asserts idempotently (demo-only, never the pack: the pack is generated),
# so it also follows the pack across regenerations instead of freezing it.
_SERVICIO_DEMO = "medicina-general-riverside-clinic"
_AGENDA_DEMO = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "08:00", "hasta": "20:00", "cada_min": 20}
# `horario` is a PARSED string (hours.mjs / site_schedule): it must name the
# days the way the pack does — «Todos los días…» parses to no openings at all.
_HORARIO_DEMO = "Lunes a domingo de 8 a 20 h"


def _restaurar_medicos_sin_centro():
    """Drop a doctor overlay that names a center this catalog does not have,
    so the doctor goes back to the pack's own row.

    A September edit left Carlos Wu on Pinamar's «caps-sur» in the demo's
    overlay; the daily refresh never touched it and the panel showed
    «Centro sin nombre». Only doctors the pack itself holds are restored —
    a doctor created in the panel is never deleted here. Returns True when
    a row was dropped."""
    from app.patient_web import catalog
    centros = {c.get(catalog.id_key("centros")) for c in catalog.base_items("centros")}
    filas_centros = db_catalog.catalog_list("centros")
    centros |= {f.get("id") for f in filas_centros}
    centros -= {f.get("id") for f in filas_centros if f.get("borrado")}
    base = {m.get("id") for m in catalog.base_items("medicos")}
    cambios = False
    for fila in db_catalog.catalog_list("medicos"):
        if fila.get("borrado"):
            continue  # deleted in the panel: dropping the row would bring the doctor back
        doc = fila.get("doc") or {}
        nombrados = {doc.get("centro")} | {c.get("centro") for c in doc.get("centros") or []}
        nombrados.discard(None)
        nombrados.discard("")
        if fila.get("id") in base and nombrados - centros:
            db_catalog.catalog_delete_row("medicos", fila.get("id"))
            cambios = True
    return cambios


def _asegurar_catalogo_demo():
    """Idempotently re-assert the demo's own catalog overlay: the demo service
    open every day 8-20 and symptom capture on for the demo doctor.

    The overlay doc is rebuilt from the PACK's current base item on every
    call, so a pack change flows through (a stale overlay would otherwise
    freeze the row at whatever the pack said when it was first written).
    Returns True when something changed."""
    from app.patient_web import catalog
    cambios = False
    for tipo, id_, editar in (
        ("servicios", _SERVICIO_DEMO, lambda d: (d.update(agenda=dict(_AGENDA_DEMO), horario=_HORARIO_DEMO), d)[1]),
        ("medicos", _MEDICO_DESTACADO, lambda d: (d.update(entrevista_habilitada=True), d)[1]),
    ):
        base = next((it for it in catalog.base_items(tipo) if it.get(catalog.id_key(tipo)) == id_), None)
        if base is None:
            continue  # a pack without the demo's showcase row: nothing to overlay
        fila = db_catalog.catalog_get(tipo, id_)
        # what the write would store: it never adds the pack-only fields to a row
        doc = db_catalog.without_new_pack_only(tipo, editar(dict(base)), (fila or {}).get("doc"))
        if fila is None or fila.get("borrado") or (fila.get("doc") or {}) != doc:
            db_catalog.catalog_upsert(tipo, id_, doc)
            cambios = True
    cambios = _restaurar_medicos_sin_centro() or cambios
    cambios = _asegurar_veterinaria() or cambios
    if cambios:
        catalog.invalidate()
    return cambios


# ------------------------------------------------------------- Zoonosis ----
# The animals center of the demo (the pack's `animales` center) is a world of
# its own: its own administrator, its veterinarian, the animals of a few
# accounts and their castration requests. Nobody of the hospital sees them
# (`admin_auth._HospitalScope`), so they are seeded apart from the hospital's
# queue, history and agendas.
_CENTRO_ZOONOSIS = "sampleton-zoonosis"
_CASTRACION = {"perro": "castracion-perro-zoonosis", "gato": "castracion-gato-zoonosis"}
_FRANJA_ZOONOSIS = {"dias": [1, 2, 3, 4, 5], "desde": "09:00", "hasta": "13:00", "cada_min": 30}
_VETERINARIA_ID = "mendez-laura"
_CLUSTER_ZOONOSIS = "zoonosis"
_HORAS_ZOONOSIS = ("09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "12:30")

# What the seed creates there. `dueno`: an index of PACIENTES (adults), None
# for the walkthrough patient — she holds neutered cats (the cat castration
# step offers neither of them, only the new-animal form) and a dog she can
# still book for.
# `pedido`: ("pendiente", hours ago) | ("aprobada", n-th coming weekday, slot)
# | ("atendida", days ago, slot); `respuestas` by question id, as the booking
# step sends them (`animal_questions.answers_for` keeps only the valid ones).
_ANIMALES_DEMO = (
    dict(dueno=None, especie="gato", nombre="Mishi", raza="Común europeo", sexo="F", edad=6,
         peso=4.2, altura=None, pedido=("atendida", 21, 1),
         respuestas={"cria": "Más de 6 meses", "celo": "No", "salud": "No"}),
    dict(dueno=None, especie="perro", nombre="Toby", raza="Mestizo", sexo="M", edad=3,
         peso=14.5, altura=45, pedido=None, respuestas={}),
    # neutered elsewhere, said so by the owner: no date, so his own form in «Mis animales» can still untick it
    dict(dueno=None, especie="gato", nombre="Pelusa", raza="Mestizo", sexo="M", edad=4,
         peso=5.0, altura=None, pedido=None, respuestas={}, castrado=True),
    dict(dueno=1, especie="perro", nombre="Luna", raza="Mestiza", sexo="F", edad=2,
         peso=18.0, altura=50, pedido=("pendiente", 3),
         respuestas={"cria": "Nunca", "celo": "No", "salud": "No"}),
    dict(dueno=3, especie="perro", nombre="Kira", raza="Labrador", sexo="F", edad=4,
         peso=27.5, altura=56, pedido=("pendiente", 30),
         respuestas={"cria": "Menos de 2 meses", "celo": "No", "salud": "No"}),
    dict(dueno=2, especie="gato", nombre="Simón", raza="Siamés", sexo="M", edad=1,
         peso=3.8, altura=None, pedido=("aprobada", 0, 1), respuestas={"salud": "No sé"}),
    dict(dueno=6, especie="perro", nombre="Rocco", raza="Bulldog francés", sexo="M", edad=2,
         peso=11.0, altura=32, pedido=("aprobada", 0, 3), respuestas={"salud": "Sí"}),
    dict(dueno=7, especie="gato", nombre="Nina", raza="Común europeo", sexo="F", edad=1,
         peso=3.1, altura=None, pedido=("aprobada", 1, 0),
         respuestas={"cria": "Nunca", "celo": "En celo", "salud": "No"}),
)


def _veterinaria_doc():
    """The veterinarian's catalog row (fictional, like every doctor of the
    pack). «Veterinaria» is the pack's specialty of the «Zoonosis» cluster,
    the cluster of the center's three services, so she is in their pool: the
    desk of Zoonosis can assign her a castration request (the card used to
    say there was no doctor for the service — 2026-11-27). The services keep
    their own hours, so what the public pages offer does not change. No
    `genero`: that field is the pack's alone (`db_catalog.PACK_ONLY_FIELDS`),
    an overlay-born row never holds it."""
    franja = dict(_FRANJA_ZOONOSIS)
    return {
        "id": _VETERINARIA_ID, "nombre_pila": "Laura", "apellido": "Méndez",
        "nombre": "Laura Méndez", "especialidad": "Veterinaria", "cluster": _CLUSTER_ZOONOSIS,
        "centro": _CENTRO_ZOONOSIS,
        "centros": [{"centro": _CENTRO_ZOONOSIS, "franjas": [dict(franja)], "excepciones": []}],
        "agenda": {"franjas": [dict(franja)], "excepciones": []},
        "matricula": {"numero": "40999", "provincia": "Buenos Aires", "estado": "Activo",
                      "confianza": "high", "fuente": "ficticio"},
    }


def _hay_zoonosis():
    """Whether this catalog has the animals center the demo seeds (a pack
    without it gets no veterinarian, no accounts and no animals)."""
    from app.patient_web import catalog
    try:
        return bool(catalog.center_animals(_CENTRO_ZOONOSIS))
    except Exception:  # noqa: BLE001 — no catalog: nothing to seed there
        return False


def _atiende_animales(medico):
    from app.patient_web import catalog
    centros = {medico.get("centro")} | {c.get("centro") for c in medico.get("centros") or []}
    return any(catalog.center_animals(c) for c in centros if c)


def _asegurar_veterinaria():
    """The veterinarian as a catalog overlay row (the pack is generated and
    never edited by hand). True when the row was written."""
    if not _hay_zoonosis():
        return False
    doc = _veterinaria_doc()
    fila = db_catalog.catalog_get("medicos", _VETERINARIA_ID)
    if fila is not None and not fila.get("borrado") and (fila.get("doc") or {}) == doc:
        return False
    db_catalog.catalog_upsert("medicos", _VETERINARIA_ID, doc)
    return True


def _asegurar_operador_zoonosis(usuario, rol, medico_id=None):
    """One of the two demo accounts of the animals center, held to that center
    alone. Nobody signs in with its password (the demo opens it by link,
    read-only), so it gets a random one once and keeps it: a reseed must not
    end a visitor's session."""
    import secrets
    centros = [_CENTRO_ZOONOSIS]
    actual = db_operators.operator_get(usuario)
    if actual is None:
        db_operators.operator_create(usuario, secrets.token_urlsafe(32), rol=rol,
                                     medico_id=medico_id, centros=centros)
    elif (actual.get("rol") != rol or not actual.get("activo")
          or list(actual.get("centros") or []) != centros
          or (actual.get("medico_id") or None) != medico_id):
        db_operators.operator_update(usuario, rol=rol, activo=True, medico_id=medico_id,
                                     centros=centros)
    if rol == "medico" and actual is None:
        # the first-day onboarding is a doctor's step; hers is done (once)
        db_operators.operator_complete_onboarding(usuario)


def _asegurar_cuentas_zoonosis():
    """«zoonosis» (the center's administrator) and «veterinaria» (its doctor):
    what /admin/demo-zoonosis-access and /admin/demo-vet-access sign in as."""
    if not _hay_zoonosis():
        return False
    _asegurar_operador_zoonosis(demo_installation.demo_zoonosis_user(), "zoonosis_admin")
    _asegurar_operador_zoonosis(demo_installation.demo_vet_user(), "medico", _VETERINARIA_ID)
    return True


def _dueno_de(a):
    return DEMO_PATIENT if a["dueno"] is None else PACIENTES[a["dueno"]]


def _animal_sembrado(a):
    """Whether the owner already holds this seed animal (by name): a run cut
    short, or a visitor's own animal on the walkthrough account, must not stop
    the rest from being seeded, nor seed the same animal twice."""
    from app.core import db_animals
    nombre = a["nombre"].casefold()
    return any(str(x.get("nombre") or "").casefold() == nombre
               for x in db_animals.list_animals(_dueno_de(a)["dni"]))


def _dia_habil(desde, n):
    """The n-th working day (Monday to Friday, the castration hours) from
    `desde` on, `desde` itself being number 0 when it is one."""
    dia = desde
    while True:
        if dia.isoweekday() <= 5:
            if n == 0:
                return dia
            n -= 1
        dia += timedelta(days=1)


def _hora_de_castracion(cur, dia, slot):
    """`dia` at the veterinarian's slot number `slot`, or the next one she
    still has free that day (a visitor's own approved booking keeps its
    minute: one approved appointment per doctor and minute). None when the
    morning is full."""
    br = sm.booking_requests
    for hora in _HORAS_ZOONOSIS[slot:] + _HORAS_ZOONOSIS[:slot]:
        turno = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
        if sqlcore.run(cur, sa.select(br.c.id).where(
                br.c.status == "aprobada", br.c.assigned_doctor_id == _VETERINARIA_ID,
                br.c.appointment_at == turno).limit(1)).fetchone() is None:
            return turno
    return None


def _seed_zoonosis():
    """The animals of a few accounts and their castration requests: pending
    ones for the desk to read (each with the answers of the booking step),
    approved ones on the coming working days — so the center's «Pacientes de
    hoy» and the veterinarian's day are never empty on a weekday — and one
    visit that already happened, which left the walkthrough patient's cat
    neutered. Every request names the SERVICE; the approved ones are the
    veterinarian's. Does nothing once the animals are there (the marked delete
    of a full reseed takes them with their owners)."""
    if not _hay_zoonosis():
        return 0
    faltan = [a for a in _ANIMALES_DEMO if not _animal_sembrado(a)]
    if not faltan:
        return 0
    from app.modules.turnos import animal_booking, animal_questions
    from app.core import db_animals
    ahora = _now()
    hoy = ahora.date()
    veterinaria = _veterinaria_doc()["nombre"]
    br = sm.booking_requests
    hechas = 0
    for a in faltan:
        pac = _dueno_de(a)
        pedido = a["pedido"]
        valores = dict(species=a["especie"], name=a["nombre"], breed=a["raza"], sex=a["sexo"],
                       birth_year=hoy.year - a["edad"], weight_kg=a["peso"], height_cm=a["altura"],
                       neutered=bool(a.get("castrado")))
        animal = db_animals.save_animal(pac["dni"], valores)
        if not pedido:
            continue
        # the request keeps the animal as it was when it was asked for: not neutered yet
        copia = animal_booking.snapshot(animal, pac["dni"])
        respuestas, _falta = animal_questions.answers_for(animal, a["respuestas"])
        if respuestas:
            copia["respuestas"] = respuestas
        svc = _CASTRACION[a["especie"]]
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            if pedido[0] == "pendiente":
                sid = _insert_request(cur, pac, svc, _CENTRO_ZOONOSIS,
                                      ahora - timedelta(hours=pedido[1]), "pendiente")
            else:
                atendida = pedido[0] == "atendida"
                dia = hoy - timedelta(days=pedido[1]) if atendida else _dia_habil(hoy, pedido[1])
                while atendida and dia.isoweekday() > 5:
                    dia -= timedelta(days=1)
                turno = _hora_de_castracion(cur, dia, pedido[2])
                if turno is None:
                    continue
                created = min(turno, ahora) - timedelta(days=4, hours=3)
                sid = _insert_request(
                    cur, pac, svc, _CENTRO_ZOONOSIS, created, "aprobada", turno=turno,
                    medico=veterinaria, medico_id=_VETERINARIA_ID,
                    asistencia="presente" if atendida else None,
                    asistencia_en=turno + timedelta(minutes=20) if atendida else None,
                    resuelto_en=created + timedelta(hours=5))
            sqlcore.run(cur, sa.update(br).where(br.c.id == sid).values(animal=copia))
            conn.commit()
        hechas += 1
        if pedido[0] == "atendida":
            db_animals.mark_neutered(pac["dni"], animal["id"], on=turno.date())
    print(f"  Zoonosis: {len(faltan)} animales, {hechas} pedidos de castración")
    return hechas


def _slots_tomados(cur, medico_id, sid):
    """Every appointment time of `medico_id` another live booking holds (DB
    truth — the in-memory `AgendaDemo` only lives inside a seed run)."""
    br = sm.booking_requests
    return {r["appointment_at"] for r in sqlcore.run(cur, sa.select(br.c.appointment_at).where(
        br.c.assigned_doctor_id == medico_id,
        br.c.status.in_(("aprobada", "pendiente")),
        br.c.id != sid,
        br.c.appointment_at.is_not(None))).fetchall()}


def _slot_libre_destacado(cur, sid, desde_dt):
    """The demo doctor's first agenda slot of `desde_dt`'s day, from that
    moment on, that no other booking holds; None once that day's agenda is
    over. Never a slot outside the agenda: on the demo a row outside the
    doctor's hours reads as a bug (decision 2026-11-08)."""
    ocupados = _slots_tomados(cur, _MEDICO_DESTACADO, sid)
    abre = tuple(int(x) for x in _AGENDA_DEMO["desde"].split(":"))
    cierra = tuple(int(x) for x in _AGENDA_DEMO["hasta"].split(":"))
    dia = desde_dt.date()
    for hora in _horas_fijas(abre, cierra, cada_min=_AGENDA_DEMO["cada_min"]):
        cuando = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
        if cuando >= desde_dt and cuando not in ocupados:
            return cuando
    return None


# A cancellation younger than this is the current visitor's own (round 31, J1):
# the keep-alive leaves it alone, so the account page and the chat agree on it.
_CANCELACION_RESPETADA_MIN = 30


def _cancelacion_reciente(fila, ahora):
    cancelada = fila["cancelled_at"]
    if fila["status"] != "cancelada" or not cancelada:
        return False
    return cancelada > ahora - timedelta(minutes=_CANCELACION_RESPETADA_MIN)


def _asegurar_turno_destacado():
    """Keep the walkthrough alive between reseeds (demo_refresh runs this
    every tick): the featured patient's TODAY appointment with the demo
    doctor stays approved and, while his agenda has a slot left, in the
    future.

    A visitor of the patient demo can cancel her appointment (the only demo
    session that writes); time itself passes the slot as the day goes on.
    Both are repaired here with a plain marker-scoped UPDATE, the same write
    style the seed itself uses (these are the seed's own fictional rows being
    re-asserted, not a panel action; the seed never writes
    appointment_events):

    - with the demo doctor, a LAPSED slot moves to the next free slot of the
      same day, and a cancelled appointment still ahead of the clock comes
      back on its own slot once the cancellation is older than
      `_CANCELACION_RESPETADA_MIN` (a fresh one is the current visitor's) (the next free one only when somebody took it
      meanwhile). After the day's last slot nothing moves: the appointment
      stays on today's list, approved, where the doctor's «Hoy» still shows
      her card — never on tomorrow's, never outside the agenda — and the
      midnight reseed deals the new day;
    - her appointment with another service is only ever restored in place,
      and only while its slot is still free — otherwise it stays cancelled
      until the reseed.

    Each row is its own transaction: one that cannot be written (a slot taken
    between the read and the write) never undoes the others. Nothing found
    simply returns: a reseed rebuilds everything anyway."""
    ahora = _now()
    br = sm.booking_requests
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(br).where(
            br.c.dni.in_(_DNIS_VITRINA), _sembrada(br),
            br.c.appointment_at.is_not(None),
            br.c.appointment_at >= ahora.replace(hour=0, minute=0, second=0, microsecond=0),
        ).order_by(br.c.appointment_at)).fetchall()
        cambio = False
        for fila in filas:
            sid, medico_id, actual = fila["id"], fila["assigned_doctor_id"], fila["appointment_at"]
            vencido = actual < ahora
            vivo = fila["status"] == "aprobada" and not fila["cancelled_at"]
            if vivo and not vencido:
                continue
            if _cancelacion_reciente(fila, ahora):
                continue  # the visitor just cancelled it: the account and the chat say so
            if vivo and fila["dni"] != DEMO_PATIENT["dni"]:
                # A triage patient whose hour passed stays on its slot (the
                # day keep-alive seats it around the clock): only the
                # walkthrough needs a slot ahead of the clock.
                continue
            if medico_id == _MEDICO_DESTACADO:
                persigue = vencido and fila["dni"] == DEMO_PATIENT["dni"]
                desde = ahora + timedelta(minutes=10) if persigue else actual
                destino = _slot_libre_destacado(cur, sid, desde) or actual
            elif vencido:
                continue
            else:
                destino = actual
            if destino == actual and (vivo or actual in _slots_tomados(cur, medico_id, sid)):
                continue  # the day's agenda is over, or somebody holds her slot
            try:
                sqlcore.run(cur, sa.update(br).where(br.c.id == sid).values(
                    status="aprobada", cancelled_at=None, appointment_at=destino))
                conn.commit()
                cambio = True
            except Exception:  # noqa: BLE001 — this row waits for the next tick
                conn.rollback()
        return cambio


def _turno_destacado(agendas):
    ahora = _now()
    hoy = ahora.date()
    libres_hoy = agendas.libres(_MEDICO_DESTACADO, hoy)
    futuras = [h for h in libres_hoy if h > ahora.strftime("%H:%M")]
    # Later today; once his day's agenda is over, the day's LAST free slot —
    # she stays on today's list (the doctor lands on «Hoy»), never tomorrow's.
    dia, horas = hoy, futuras or libres_hoy[-1:]
    for n in range(1, 15):
        if horas:
            break
        dia = hoy + timedelta(days=n)
        horas = agendas.libres(_MEDICO_DESTACADO, dia)
    if not horas:
        return ahora + timedelta(hours=18)  # a catalog without the demo doctor
    hora = horas[0]
    turno = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
    agendas.ocupar(_MEDICO_DESTACADO, turno)
    return turno


def _turno_de_triaje(agendas):
    """The demo doctor's FIRST free slot of today, whatever the clock says;
    None once his day has none left. The day list is ordered by hour, so the
    patients who answered the questionnaire open it at any time of the day,
    an evening reseed included — unlike the walkthrough patient, they need no
    slot ahead of the clock."""
    hoy = _now().date()
    libres = agendas.libres(_MEDICO_DESTACADO, hoy)
    if not libres:
        return None
    hora = libres[0]
    turno = datetime(hoy.year, hoy.month, hoy.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
    agendas.ocupar(_MEDICO_DESTACADO, turno)
    return turno


def _horas_fijas(desde, hasta, cada_min=30):
    h, m = desde
    fin = hasta[0] * 60 + hasta[1]
    out = []
    while h * 60 + m < fin:
        out.append(f"{h:02d}:{m:02d}")
        m += cada_min
        h, m = h + m // 60, m % 60
    return out


def _seed_today_queue(agendas=None):
    """TODAY's approved appointments — «Pacientes de hoy» (#cola) needs a
    live, believable day, not 90-day history.

    Every doctor's agenda for today is filled almost completely (one slot in
    _LIBRE_CADA stays free), plus the two doctor-less services. What already
    happened by the time this runs is marked: mostly «presente», one in six
    «ausente», and the last two are deliberately left unmarked so the day
    view shows its "N turnos pasaron sin registrar asistencia" warning —
    that nudge is half of what that screen is for.

    Because this reads TODAY's agenda, re-running it tomorrow produces
    tomorrow's day: that is how the demo stays current (demo_refresh.py runs
    it every day just after midnight). Also (re)creates the médico login so
    the doctor-only view has something to show."""
    medianoche = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    ayer = _now() - timedelta(days=1)
    ahora = _now()

    agendas = agendas or AgendaDemo()
    grupos = _agenda_de_hoy(agendas)
    grupos += _sin_medico_del_dia(medianoche.date())

    filas, reservadas = [], 0
    for gi, (medico_id, medico, svc_id, centro, horas) in enumerate(grupos):
        libres = libres_de(horas)
        # A slot already taken (the featured patient's) is neither filled again nor free.
        tomadas = (set(horas) - set(agendas.libres(medico_id, medianoche.date(), svc_id))
                   if medico_id else set())
        for hi, hora in enumerate(horas):
            if hora in tomadas:
                reservadas += 1
                continue
            if hi in libres:
                continue  # the slot the front desk can still give away
            if _paciente_para(svc_id, 0) is None:
                continue  # nobody the service sees: the slot stays free, not occupied
            hh, mm = (int(x) for x in hora.split(":"))
            cuando = medianoche.replace(hour=hh, minute=mm)
            if medico_id:
                agendas.ocupar(medico_id, cuando)
            filas.append((medico_id, medico, svc_id, centro, cuando, gi, hi))

    # Attendance is decided over the day as a whole (not per doctor), so the
    # "not yet registered" tail is the last couple of slots of the DAY.
    filas.sort(key=lambda f: (f[4], f[5]))
    pasados = [i for i, f in enumerate(filas) if f[4] <= ahora]
    sin_registrar = set(pasados[-2:])

    con_orden, con_orden_svc = 0, set()
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for idx, (medico_id, medico, svc_id, centro, cuando, _gi, _hi) in enumerate(filas):
            # A couple of rows carry a synthetic referral image, and only where
            # one belongs: a sample order whose specialty matches the
            # service, never a cardiology order stapled to a pediatrics
            # appointment. Most rows have nothing to read, as in real life.
            # The row that carries one belongs to the person ON the image
            # (`_ORDEN_HOLDERS`): the panel shows the image beside its reading.
            fname = next((f for pref, f in _ORDEN_HOY_POR_SERVICIO.items()
                          if svc_id.startswith(pref)), None)
            perfil = (_ORDENES_BY_FNAME[fname]
                      if fname and con_orden < 3 and svc_id not in con_orden_svc else None)
            perfil = _si_lo_atiende(svc_id, perfil)
            pac = _titular_de_orden(perfil) or _paciente_para(svc_id, idx * 7 + cuando.day)
            if pac is None:
                continue
            asis = None
            if cuando <= ahora and idx not in sin_registrar:
                asis = "ausente" if idx % 6 == 5 else "presente"
            sid = _insert_request(cur, pac, svc_id, centro, ayer,
                                  "aprobada", turno=cuando, medico=medico,
                                  medico_id=medico_id, asistencia=asis,
                                  asistencia_en=(cuando if asis else None),
                                  # Resolved within hours of asking, like the
                                  # history rows (3 h): same-instant approvals
                                  # dragged the report's «hours to resolve»
                                  # median to 0.0 h on the demo.
                                  resuelto_en=ayer + timedelta(hours=1 + idx % 5))
            if perfil:
                # one try per service, attached or not: a sample image missing
                # from the pack must not hand the service's whole day to its
                # holder
                con_orden_svc.add(svc_id)
                if _adjuntar_orden(cur, sid, perfil, pac, idx):
                    con_orden += 1
        conn.commit()
    libres = sum(len(g[4]) for g in grupos) - len(filas) - reservadas
    print(f"  {len(filas)} turnos de hoy creados en {len(grupos)} agendas "
          f"({libres} horarios libres, {con_orden} con orden adjunta)")

    usuario = "gonzalez"
    actual = db_operators.operator_get(usuario)
    if actual:
        # The password is rewritten only when it no longer matches: a new hash
        # (fresh salt) of the same password closes the doctor session a visitor
        # holds, because the cookie is bound to the stored hash.
        from app.auth import password_hashing
        misma = password_hashing.verify_and_update(
            db_operators.operator_pass_hash(usuario) or "", PUBLIC_DOCTOR_LOGIN)[0]
        db_operators.operator_update(usuario, rol="medico", activo=True,
                          password=None if misma else PUBLIC_DOCTOR_LOGIN,
                          medico_id="gonzalez-juan")
    else:
        db_operators.operator_create(usuario, PUBLIC_DOCTOR_LOGIN, rol="medico",
                          medico_id="gonzalez-juan")
    # The demo doctor is a doctor already at work — profile, agendas and a full
    # day — so its account is «Perfil completo», never «Invitado», and its
    # login opens the day's work instead of the first-day onboarding
    # (audit 2026-11-05). Idempotent: the first completion time stays.
    db_operators.operator_complete_onboarding(usuario)
    print("  operador 'gonzalez' listo (rol medico, clave DemoGonzalez2026)")


def _historia_idx(i):
    """Which fictional patient booking #i (of _seed_history) belongs to.
    1 of every 3 rows revisits someone WITH a registered account (index <
    _N_CUENTAS) instead of marching flatly through all 40 — so a chunk of
    patients build up real history (repeat visits, a rejection, a no-show)
    on their own profile instead of every patient having exactly one row."""
    if i % 3 == 2:
        return i % _N_CUENTAS
    return (i + 10) % len(PACIENTES)


def _paciente_historia(svc_id, i):
    """Booking #i's patient (`_historia_idx`), moved on to the next one the
    service sees — a revisit stays among the account holders."""
    if i % 3 == 2:
        return _paciente_para(svc_id, _historia_idx(i), _N_CUENTAS)
    return _paciente_para(svc_id, _historia_idx(i))


def _paciente_libre(svc_id, i, ocupados):
    """Booking #i's patient when nobody in `ocupados` is meant, else the next
    one of PACIENTES the service sees who is not there; None when none is."""
    svc = _servicio_por_id(svc_id)
    inicio = _historia_idx(i)
    for k in range(len(PACIENTES)):
        pac = PACIENTES[(inicio + k) % len(PACIENTES)]
        if pac["dni"] not in ocupados and _atiende(svc, pac):
            return pac
    return None


def _si_lo_atiende(svc_id, perfil):
    """The order profile, unless the person its image names is somebody this
    service does not see (the wrong-document image names nobody and stays)."""
    titular = _titular_de_orden(perfil)
    if titular and not _atiende(_servicio_por_id(svc_id), titular):
        return None
    return perfil


# An order belongs to the request it is attached to (TASK-58, 26.10): the
# panel showed «Especialidad: Neurología ✓ coincide» on a gynecology request
# because the history dealt the sample orders out regardless of service.
# A profile that names a specialty goes only to that specialty's service
# (its slug opens the service id); the wrong-document one, which names
# none, now and then lands anywhere — a desk does receive those.
_ESPECIALIDAD_ALIAS = {"cardiology": "cardiologia", "medicinageneral": "medicina-general"}
# What a patient uploads instead of an order — an invoice, a pharmacy ticket,
# a lab report — taken in turn, so no list shows the same one on every row
# (2026-11-29: every request of the general-medicine doctor carried the
# dog-grooming invoice).
_NO_ORDENES = sorted((p for p in _ORDENES if not p.get("especialidad")),
                     key=lambda p: p["fname"])
# General medicine has orders of its own AND gets one of those now and then.
_CON_NO_ORDENES = ("medicina-general",)


def _perfiles_para(svc_id, i):
    """The order profiles row `i` of that service may carry, best first."""
    propios = []
    for p in _ORDENES:
        esp = p.get("especialidad")
        if not esp:
            continue
        clave = _ESPECIALIDAD_ALIAS.get(_slug(esp), _slug(esp))
        if svc_id.startswith(clave):
            propios.append(p)
    no_orden = _NO_ORDENES[(i // 8) % len(_NO_ORDENES)]
    # a service with ONE image of its own: one person, so a third of its rows
    if propios and not (len(propios) == 1 and i % 3):
        if i % 8 == 0 and svc_id.startswith(_CON_NO_ORDENES):
            return [no_orden]
        k = i % len(propios)
        return propios[k:] + propios[:k]
    return [no_orden] if i % 4 == 0 else []


def _perfil_para(svc_id, i):
    return next(iter(_perfiles_para(svc_id, i)), None)


def _estado_con_orden(perfil, estado, i):
    """The status a row of the cycle's `estado` takes with that order: its own
    when the profile allows it, else a deterministic pick within the profile's
    allowed set — NOT a hardcoded "pendiente" (a foreign-jurisdiction order
    must also show up as a real rejection with its reason)."""
    if estado in perfil["estados"]:
        return estado
    return perfil["estados"][i % len(perfil["estados"])]


# A pending request of the demo is FRESH: asked for between a few minutes and
# about 30 hours ago, most of them today (2026-11-29: the requests screen
# showed three months of unanswered requests, all on the reseed's minute).
# Each row has its own ceiling — a third never older than 5 hours, most within
# 14 — and its own second inside it, both off `_h`.
_PENDIENTE_TOPES_H = ((35, 5), (75, 14), (100, 30))
_PENDIENTE_MIN_S = 180
_PENDIENTE_REFRESCO_S = 40 * 60


def _tope_pendiente(dni, svc_id):
    """How old, in seconds, that patient's pending request of that service
    may get. Keyed on what the stored row carries, so the seed and the
    keep-alive read the SAME ceiling (a ceiling off the loop index on one side
    and off the row id on the other re-timed a fifth of a fresh seed)."""
    h = _h("pend-tope", f"{dni}|{svc_id}")
    return next(horas for hasta, horas in _PENDIENTE_TOPES_H if h < hasta) * 3600


def _fraccion(etiqueta, clave, total):
    """A deterministic point of 0..total, finer than `_h`'s hundred steps."""
    return (_h(etiqueta, clave) * 100 + _h(etiqueta + "-b", clave)) * total // 10000


def _edad_pendiente(clave, dni, svc_id):
    """The age in seconds the pending row `clave` is seeded with."""
    return _PENDIENTE_MIN_S + _fraccion("pend-edad", clave,
                                        _tope_pendiente(dni, svc_id) - _PENDIENTE_MIN_S)


def _asegurar_pendientes_frescos():
    """Keep the requests screen current between reseeds (demo_refresh runs
    this every tick): a pending demo request that outlived its own ceiling
    (`_tope_pendiente`) is asked for again a few minutes ago, so at any hour
    the list reads as today's work — some minutes old, some from last night —
    and never piles up. Marker-scoped and pending-only: a request a visitor
    answered, a visitor's own request, the agendas' rows and the zoonosis
    requests (seeded at an age of their own, `_ANIMALES_DEMO`) are left alone.
    One UPDATE per row, like `_asegurar_llegadas_demo`."""
    ahora = _now()
    br = sm.booking_requests
    movidas = 0
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(br.c.id, br.c.dni, br.c.service_id, br.c.created).where(
            br.c.status == "pendiente", _sembrada(br),
            br.c.contact.not_like("%" + MARCA_AGENDA),
            br.c.service_id.not_in(tuple(_CASTRACION.values())),
            br.c.created < ahora - timedelta(hours=_PENDIENTE_TOPES_H[0][1]),
        )).fetchall()
        for fila in filas:
            tope = _tope_pendiente(fila["dni"], fila["service_id"])
            if fila["created"] > ahora - timedelta(seconds=tope):
                continue
            clave = f"{fila['id']}|{ahora.date()}"
            if fila["created"] < ahora - timedelta(seconds=2 * tope):
                # a backlog (the first tick after an upgrade, a daemon that was
                # down): spread it over each row's own ceiling, like a seed —
                # sixty requests «a few minutes ago» read as a script
                edad = _PENDIENTE_MIN_S + _fraccion("pend-atraso", clave, tope - _PENDIENTE_MIN_S)
            else:
                edad = _PENDIENTE_MIN_S + _fraccion("pend-refresco", clave, _PENDIENTE_REFRESCO_S)
            nueva = ahora - timedelta(seconds=edad)
            try:
                sqlcore.run(cur, sa.update(br).where(
                    br.c.id == fila["id"], br.c.status == "pendiente").values(created=nueva))
                conn.commit()
                movidas += 1
            except Exception:  # noqa: BLE001 — this row waits for the next tick
                conn.rollback()
    return movidas


def _seed_history(agendas=None):
    """~180 booking requests over the last 90 days, realistic state mix, so
    Reportes (recupero/estadística/capacidad) has a real shape to show and a
    subset of patients read as returning patients, not one-off rows.

    5 of every 6 rows (i % 6 != 5) also get one of the sample order
    images cycled on deterministically — the remaining 1-in-6 legitimately
    has no order (real-world variance, not every request needs a referral).
    The row's `estado` comes from the same `ciclo_estados` cycle as before,
    EXCEPT when that estado isn't in the attached order profile's allowed
    set (`_ORDENES[...]["estados"]`, see its definition above) — e.g. the
    cycle can't land "aprobada" on a wrong-document/illegible/foreign-
    jurisdiction order, so it falls back to "pendiente" (always allowed)
    instead, keeping every row's estado/ai_json combination internally
    consistent.

    Every appointment date sits on a free slot of its doctor's agenda
    (`AgendaDemo.en_agenda`), never today and never before the request:
    the doctor's calendar and the printed agenda of a past day read as a
    working day, not as a scatter of night-time visits."""
    agendas = agendas or AgendaDemo()
    ayer = _now().date() - timedelta(days=1)
    n = 180
    ciclo_estados = (["aprobada"] * 4 + ["pendiente"] * 2
                     + ["rechazada"] * 2 + ["cancelada"])
    creadas = {"aprobada": 0, "pendiente": 0, "rechazada": 0, "cancelada": 0}
    waitlist_rows = []
    ordenes_adjuntas = 0
    abiertas = set()  # images of the pending rows that carry an order
    # the people who already wait for an answer; the owners whose animal waits
    # for its castration (`_seed_zoonosis`, seeded after the history) among them
    pend_dni = {_dueno_de(a)["dni"] for a in _ANIMALES_DEMO
                if a["pedido"] and a["pedido"][0] == "pendiente"}
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for i in range(n):
            dias_atras = 2 + (i * 87 // n)
            svc_id, centro, doc, doc_id = _SERVICIOS[i % len(_SERVICIOS)]

            estado = ciclo_estados[i % len(ciclo_estados)]
            perfil = None
            for candidato in (_perfiles_para(svc_id, i) if i % 6 != 5 else ()):
                if _si_lo_atiende(svc_id, candidato) is None:
                    break
                # the person an image names waits for ONE answer, in the whole
                # list (the same name five times in the first rows read as a
                # script): the next image of the service takes the row instead
                titular = _titular_de_orden(candidato)
                if (titular
                        and _estado_con_orden(candidato, estado, i) == "pendiente"
                        and (candidato["fname"] in abiertas
                             or titular["dni"] in pend_dni)):
                    continue
                perfil = candidato
                break
            # An order row belongs to the person the image itself names
            # (`_ORDEN_HOLDERS`), so the history row and the AI reading of
            # its order agree on WHO the order is about.
            pac = _titular_de_orden(perfil) or _paciente_historia(svc_id, i)
            if pac is None:
                continue
            tiene_orden = perfil is not None
            if tiene_orden:
                estado = _estado_con_orden(perfil, estado, i)
                if estado == "pendiente":
                    abiertas.add(perfil["fname"])
            if estado == "pendiente" and pac["dni"] in pend_dni:
                # one waiting request per person in the whole list: the same
                # name two or three times among the first rows read as a script
                pac = _paciente_libre(svc_id, i, pend_dni) if not _titular_de_orden(perfil) else None
                if pac is None:
                    continue
            if estado == "pendiente":
                pend_dni.add(pac["dni"])
            creadas[estado] += 1
            if estado == "pendiente":
                # what the desk still has to answer came in today or last
                # night, never weeks ago (`_asegurar_pendientes_frescos`)
                created = _now() - timedelta(seconds=_edad_pendiente(i, pac["dni"], svc_id))
            else:
                # a decided request stays in its place of the 90 days, at a
                # minute and second of its own: every row used to carry the
                # reseed's own minute
                created = _now() - timedelta(days=dias_atras, hours=i % 24,
                                             minutes=_h("hist-m", i) * 60 // 100,
                                             seconds=_h("hist-s", i) * 60 // 100)

            kwargs = dict(medico=doc, medico_id=doc_id)
            pasado = False
            if estado == "aprobada":
                turno = agendas.turno(doc_id, created + timedelta(days=2, hours=i % 6),
                                      desde=(created + timedelta(days=1)).date(), hasta=ayer,
                                      servicio=svc_id)
                # the newest requests: the slot found may come before the
                # request would have; the request is then made two days earlier
                created = min(created, turno - timedelta(days=2))
                pasado = turno < _now()
                kwargs.update(
                    turno=turno,
                    resuelto_en=created + timedelta(hours=3),
                    asistencia=("presente" if pasado and i % 3 else
                                ("ausente" if pasado and i % 3 == 0 else None)),
                    asistencia_en=(turno + timedelta(minutes=10) if pasado else None),
                )
            elif estado == "rechazada":
                motivo = (perfil["motivo"] if tiene_orden and perfil.get("motivo")
                          else _MOTIVOS_RECHAZO[i % len(_MOTIVOS_RECHAZO)])
                kwargs.update(
                    resuelto_en=created + timedelta(hours=5),
                    motivo_rechazo=motivo,
                )
            elif estado == "cancelada":
                # a cancelled appointment gave its slot back: it takes none
                turno = agendas.turno(doc_id, created + timedelta(days=3),
                                      desde=(created + timedelta(days=2)).date(), ocupar=False,
                                      servicio=svc_id)
                kwargs.update(turno=turno, cancelado_en=created + timedelta(days=1))
            # "pendiente": no extra fields — still waiting on the hospital.

            sid = _insert_request(cur, pac, svc_id, centro, created, estado, **kwargs)
            if tiene_orden and _adjuntar_orden(cur, sid, perfil, pac, i):
                ordenes_adjuntas += 1
            if estado == "aprobada" and pasado and i % 5 == 0:
                # a few of the "already happened" ones want a sooner slot next
                # time — feeds the waitlist for realism.
                waitlist_rows.append((sid, pac, svc_id, centro, turno))
        conn.commit()

        for sid, pac_w, svc_w, centro_w, turno_w in waitlist_rows:
            sqlcore.run(cur, sa.insert(sm.waitlist).values(
                request_id=sid, dni=pac_w["dni"], email=pac_w["contacto"], service_id=svc_w,
                center_slug=centro_w, appointment_at=turno_w, active=sa.true()))
        conn.commit()
    print(f"  {n} solicitudes históricas creadas ({creadas}), "
          f"{ordenes_adjuntas} con orden adjunta, "
          f"{len(waitlist_rows)} en lista de espera")


# ------------------------------------------------- the doctors' agendas ----
#
# 2026-11-15: the demo read as dead — 11 appointments on 8 549 slots of the
# next 14 days, «Ocupación 14 días» filled for 1 doctor of 68, every report
# point at zero. Today's queue and the 180-row history only ever touched the
# eleven `_SERVICIOS` doctors. This part books EVERY doctor's agenda: from
# tomorrow to 14 days out (each doctor its own share, more near, less far,
# 40-50 % over the whole demo), and the last eight weeks with attended,
# missed and cancelled visits. Never a full day: a patient of the demo always
# finds free hours.
#
# The agenda's patients carry their own contact suffix (MARCA_AGENDA, still a
# MARCA suffix: the marked delete takes them) so the day-coverage check
# (`cola_del_dia`) never takes tomorrow's agenda for tomorrow's QUEUE — the
# midnight reseed would then skip the day. A contact, not an audit column:
# staff actions rewrite `resolved_by`, never the patient's contact.
MARCA_AGENDA = "+agenda" + MARCA
# Every day a visit can be asked for is booked, so the requests made each day
# stay level up to today (14 days left the last week a sixth short).
_AGENDA_DIAS_FUTUROS = 19
_AGENDA_DIAS_PASADOS = 56
# How far ahead a visit is asked for: 1 to this many days. The future fill
# divides by what is left of it, so it must reach past the agenda's last day.
_AGENDA_ANTELACION = 20
# The share of the doctor's own base a day ends with, past or future alike.
_AGENDA_LLENO = 1.2
assert _AGENDA_DIAS_FUTUROS < _AGENDA_ANTELACION
# A day is never booked above this share, and keeps at least one free slot.
_AGENDA_TOPE = 85
# The walkthrough doctor's days stay visibly open for a visitor booking them.
_AGENDA_TOPE_DESTACADO = 50
_N_PACIENTES_AGENDA = 1200
# The agenda's DNIs: a range of their own (`_pacientes_agenda`). Since the
# agenda's contacts became phones as much as mails (2026-11-29: every row
# showed one envelope), the range — not the contact's suffix — is what tells
# an agenda row: a phone carries no marker. Staff never rewrite a request's DNI.
_DNI_AGENDA_DESDE = 31230000
_DNI_AGENDA_PASO = 53
_DNI_AGENDA_HASTA = _DNI_AGENDA_DESDE + _DNI_AGENDA_PASO * (_N_PACIENTES_AGENDA - 1)


def _de_agenda(t):
    """SQL: a row of `t` belongs to one of the agenda's patients. The DNI is
    text: the range is compared as an integer, only on all-digit DNIs."""
    return sa.case((t.c.dni.op("~")("^[0-9]{8}$"), sa.cast(t.c.dni, sa.BigInteger)),
                   else_=None).between(_DNI_AGENDA_DESDE, _DNI_AGENDA_HASTA)


def _marcada(t):
    """SQL: a request the seed made — its contact carries the marker, or it
    is an agenda patient's (whose contact may be a bare phone)."""
    return sa.or_(_sembrada(t), _de_agenda(t))


# How the agenda's people can be reached, the way a hospital's records read
# (2026-11-29): most a cell phone (the panel adds its WhatsApp), some a phone
# and a mail, a few two phones, a fifth a mail alone, a handful nothing.
_CONTACTO_AGENDA = ((50, "tel"), (64, "tel+mail"), (74, "tel+tel"), (96, "mail"), (100, "ninguno"))
# How reliably each of them comes, one trait per person instead of one flat
# chance per visit (every patient read «comes always»): (share up to, chance
# of missing a visit in %). And a share of people new to the hospital, never
# booked on a past day, so their attendance reads empty.
_ASISTENCIA_AGENDA = ((55, 4), (80, 20), (93, 40), (100, 65))
_NUEVOS_AGENDA = 18


def _contacto_agenda(k, nombre, apellido):
    """The contact of agenda patient `k` (`_CONTACTO_AGENDA`). A mail keeps
    MARCA_AGENDA, a phone is a fictional Pinamar cell number."""
    tipo = next(t for corte, t in _CONTACTO_AGENDA if _h("contacto", k) < corte)
    tel = f"+5492254{500000 + k * 7:06d}"
    mail = f"{_slug(nombre)}.{_slug(apellido)}.{k}{MARCA_AGENDA}"
    return {"tel": tel, "tel+mail": f"{tel} / {mail}",
            "tel+tel": f"{tel} / +5492254{600000 + k * 11:06d}",
            "mail": mail, "ninguno": ""}[tipo]


def _falta_agenda(pac):
    """Chance in % that agenda patient `pac` misses a visit (`_ASISTENCIA_AGENDA`)."""
    x = _h("asistencia", pac["dni"])
    return next(p for corte, p in _ASISTENCIA_AGENDA if x < corte)


def _nuevo_agenda(pac):
    """Whether `pac` is new to the hospital: never booked on a past day."""
    return _h("nuevo", pac["dni"]) < _NUEVOS_AGENDA
_MODOS_CON_TURNO = ("solicitud", "solicitud_con_orden")
# Off in the seed tests that are not about the agendas: ~21 000 rows a seed.
LLENAR_AGENDAS = True


def _h(*partes):
    """Deterministic spread in 0..99 — the seed never uses `random`."""
    return zlib.crc32("|".join(str(p) for p in partes).encode()) % 100


def _pacientes_agenda():
    """1 200 more fictional people for the agendas. No accounts: most of a
    hospital's patients are booked at the desk or by phone and never sign
    up. Name pairs that the `PACIENTES` zip never makes; DNIs in a range of
    their own, clear of the seed's 30 000 000 + i·137 and of every DNI the
    tests write."""
    out = []
    hoy = _now().date()
    n = len(_NOMBRES)
    for k in range(_N_PACIENTES_AGENDA):
        a, q = k % n, k // n + 1
        nombre, apellido = _NOMBRES[a], _APELLIDOS[(a + q) % n]
        edad = 1 + (k * 37) % 88
        nacimiento = date(hoy.year - edad, (k % 12) + 1, (k * 5) % 27 + 1)
        if edad == 1:
            # the youngest are babies of 5 to 13 months, the ones a newborn
            # screening (edad.max 1) still sees on every date of the seed
            nacimiento = hoy - timedelta(days=150 + (k // 88) * 20)
        out.append(dict(
            dni=str(_DNI_AGENDA_DESDE + k * _DNI_AGENDA_PASO), nombre=nombre, apellido=apellido,
            nacimiento=nacimiento,
            sexo="F" if a % 2 == 0 else "M",
            contacto=_contacto_agenda(k, nombre, apellido),
        ))
    return out


def _pool_de(svc, pool):
    """The people of `pool` this service sees (`_atiende`)."""
    return [p for p in pool if _atiende(svc, p)]


class _LugaresDelMedico:
    """Where and under which service each slot of one doctor's day is booked.

    The doctor's agenda comes one source per center or managing service
    (`doctor_windows.sources`, the same the printed day sheet and the public
    page read), so a slot belongs to the center whose window it falls in —
    never a Tuesday appointment at the center the doctor only works on
    Mondays. The service is the window's own (a managing service or a band's
    `servicio` tag) when it books, else the doctor's first booking service of
    its specialty at that center; a window with neither (a walk-in desk) is
    never booked."""

    def __init__(self, m, servicios):
        from app.modules.turnos import doctor_windows
        from app.patient_web import catalog
        self.id = m.get("id")
        self.nombre = m.get("nombre") or ""
        self._fuentes, _ = doctor_windows.sources(m, servicios)
        self._reservables = {s["id"]: s for s in servicios
                             if s.get("modo") in _MODOS_CON_TURNO and s.get("id")}
        clusters = catalog.doctor_clusters(m)
        # {center: [service ids]}: the doctor's own service first, then the
        # bookable services of its specialty at that center, by id
        self._por_centro = {}
        propio = _servicio_de_medico(self.id)
        if propio and propio[0] in self._reservables:
            self._por_centro[propio[1]] = [propio[0]]
        for s in sorted(self._reservables.values(), key=lambda s: s["id"]):
            if s.get("cluster") in clusters and s["id"] not in self._por_centro.get(s.get("centro"), []):
                self._por_centro.setdefault(s.get("centro"), []).append(s["id"])

    def servicio(self, svc_id):
        return self._reservables[svc_id]

    def _abre(self, svc_id, dia, hora):
        """Whether service `svc_id`'s own hours hold `hora` on `dia`: a
        service with no agenda of its own holds any hour of its doctors."""
        agenda = self._reservables[svc_id].get("agenda") or {}
        bandas = agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])
        if not bandas:
            return True
        semana = dia.isoweekday() % 7
        return any(semana in b["dias"] and b["desde"] <= hora < b["hasta"] for b in bandas)

    def del_dia(self, dia):
        """{"HH:MM": service id} for the slots of `dia` this doctor books.

        A window with no service of its own is booked under the first of the
        doctor's services at that center whose own hours hold the slot: the
        tomography doctor's Tuesday 10:00 was booked as «Ecografía
        abdominal», a service that opens Monday, Wednesday and Friday
        (demo review 2026-11-15)."""
        from app.modules.turnos import doctor_appointments as da
        out = {}
        for f in self._fuentes:
            for banda in f["franjas"] or []:
                svc = next((x for x in (banda.get("servicio"), f["servicio"])
                            if x in self._reservables), None)
                candidatos = [svc] if svc else self._por_centro.get(f["centro"], [])
                candidatos = [x for x in candidatos
                              if self._reservables[x].get("centro") == f["centro"]]
                if not candidatos:
                    continue
                for hora in da._minutes_of_day([banda], f["excepciones"], dia):  # noqa: SLF001
                    elegido = next((x for x in candidatos if self._abre(x, dia, hora)), None)
                    if elegido:
                        out.setdefault(hora, elegido)
        return out


def _base_de(mid):
    """The doctor's own booked share, 30..65 %: some agendas busy, some not."""
    return _AGENDA_TOPE_DESTACADO - 15 if mid == _MEDICO_DESTACADO else 30 + _h("base", mid) % 36


def _fila(pac, svc, medico, estado, turno, created, solicitante=None, **extra):
    fila = dict(
        dni=pac["dni"], first_name=pac["nombre"], last_name=pac["apellido"],
        birth_date=pac["nacimiento"], sex=pac["sexo"], contact=_contacto_turno(pac),
        service_id=svc["id"], center_slug=svc.get("centro"), status=estado, appointment_at=turno,
        assigned_doctor=medico.nombre, assigned_doctor_id=medico.id, attendance=None,
        attendance_updated_at=None, attendance_updated_by=None, rejection_reason=None,
        resolved_by=None, resolved_at=None, cancelled_at=None, time_preference=None,
        requester_dni=(solicitante or pac)["dni"], created=created)
    fila.update(extra)
    return fila


class _Pacientes:
    """The agenda's patient pool, split once per service (children, women)."""

    def __init__(self):
        self.todos = _pacientes_agenda()
        self.adultos = [p for p in self.todos if _edad(p) > site_catalog._CHILD_AGE_MAX]
        self._por_servicio = {}

    def de(self, svc):
        if svc["id"] not in self._por_servicio:
            self._por_servicio[svc["id"]] = _pool_de(svc, self.todos)
        return self._por_servicio[svc["id"]]

    def elegir(self, svc, *semilla, pasado=False):
        """(patient, requester): a child's appointment is booked by an adult;
        (None, None) when nobody of the pool fits the service — the slot
        stays free rather than booking someone it does not see. A past day
        never books someone new to the hospital (`_nuevo_agenda`)."""
        pool = self.de(svc)
        if pasado:
            clave = ("pasado", svc["id"])
            if clave not in self._por_servicio:
                self._por_servicio[clave] = [p for p in pool if not _nuevo_agenda(p)]
            pool = self._por_servicio[clave]
        if not pool:
            return None, None
        x = zlib.crc32("|".join(map(str, semilla)).encode())
        pac = pool[x % len(pool)]
        adulto = self.adultos[(x // 7) % len(self.adultos)]
        return pac, (adulto if _edad(pac) <= site_catalog._CHILD_AGE_MAX else None)


def _filas_del_dia(agendas, medico, dia, ahora, pacientes):
    """The rows of one doctor's day: the slots it books (occupied in the
    ledger) and, now and then, a cancelled visit that gave its slot back."""
    mid = medico.id
    lugares = medico.del_dia(dia)
    total = agendas.horas(mid, dia)
    libres = [h for h in agendas.libres(mid, dia) if h in lugares]
    if len(total) < 2 or len(libres) < 2:
        return []
    distancia = (dia - ahora.date()).days
    pct = _base_de(mid)
    if distancia > 0:
        # Booked so far, never booked later: a visit is asked for 1 to
        # _AGENDA_ANTELACION days ahead, so of a day `distancia` away only
        # the share asked for at least that far ahead exists yet — 130 % of
        # the doctor's share tomorrow, 46 % in two weeks. A flat future fill
        # booked in the last days put 3.2 thousand requests in the current
        # week against 2 thousand in every other one. A past day ends at the
        # SAME share (_AGENDA_LLENO): with tomorrow at 130 % against 90 % for
        # a past day, the last two weeks asked for a fifth more visits.
        pct = pct * _AGENDA_LLENO * (_AGENDA_ANTELACION + 1 - distancia) / _AGENDA_ANTELACION
    else:
        pct = pct * _AGENDA_LLENO
    pct += _h("dia", mid, dia) % 17 - 8
    tope = _AGENDA_TOPE_DESTACADO if mid == _MEDICO_DESTACADO else _AGENDA_TOPE
    pct = max(0, min(pct, tope))
    ya = len(total) - len(agendas.libres(mid, dia))
    n = min(round(len(total) * pct / 100) - ya, len(libres) - 1)
    elegidas = sorted(libres, key=lambda h: (_h("slot", mid, dia, h), h))[:max(n, 0)]
    filas = []
    for hora in sorted(elegidas):
        svc = medico.servicio(lugares[hora])
        turno = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
        x = _h("fila", mid, dia, hora)
        pac, solicitante = pacientes.elegir(svc, "pac", mid, dia, hora, pasado=distancia < 0)
        if pac is None:
            continue
        if distancia > 0:
            # asked for between _AGENDA_ANTELACION days before the visit and now
            created = ahora - timedelta(days=x % (_AGENDA_ANTELACION + 1 - distancia),
                                        hours=6 + x % 9)
        else:
            created = turno - timedelta(days=1 + x % _AGENDA_ANTELACION, hours=x % 9)
            if created > ahora - timedelta(hours=6):
                created = ahora - timedelta(hours=6 + x % 40)
        # its own minute and second: every row carried the reseed's minute
        created -= timedelta(seconds=_fraccion("fila-s", f"{mid}|{dia}|{hora}", 3600))
        resuelto = created + timedelta(hours=1 + x % 5)
        agendas.ocupar(mid, turno)
        extra = dict(resolved_by="demo-seed", resolved_at=resuelto)
        if distancia < 0:
            # the past: each person misses at their own rate (_falta_agenda);
            # ~83 % of the visits came overall
            falto = _h("falta", mid, dia, hora) < _falta_agenda(pac)
            extra.update(attendance="ausente" if falto else "presente",
                         attendance_updated_by="demo-seed",
                         attendance_updated_at=turno + timedelta(minutes=10))
        filas.append(_fila(pac, svc, medico, "aprobada", turno, created, solicitante, **extra))
    # About one cancelled visit for every eight booked: the patient called it
    # off and the slot went back to the agenda (it occupies nothing).
    n_cancel = (len(elegidas) + _h("ncancel", mid, dia) % 8) // 8
    resto = sorted((h for h in libres if h not in elegidas),
                   key=lambda h: (_h("cancel", mid, dia, h), h))
    for hora in sorted(resto[:n_cancel]):
        svc = medico.servicio(lugares[hora])
        turno = datetime(dia.year, dia.month, dia.day, int(hora[:2]), int(hora[3:]), tzinfo=ART)
        x = _h("filac", mid, dia, hora)
        pac, solicitante = pacientes.elegir(svc, "cancel", mid, dia, hora, pasado=distancia < 0)
        if pac is None:
            continue
        created = min(turno - timedelta(days=2 + x % 15), ahora - timedelta(hours=8 + x % 30))
        created -= timedelta(seconds=_fraccion("filac-s", f"{mid}|{dia}|{hora}", 3600))
        cancelado = min(created + (turno - created) / 2, ahora - timedelta(hours=1))
        filas.append(_fila(pac, svc, medico, "cancelada", turno, created, solicitante,
                           cancelled_at=cancelado))
    return filas


def _ocupar_lo_que_hay(agendas, desde, hasta):
    """Marks in the ledger every approved slot already in the database: a
    demo visitor's own booking (not a marked row, a reseed keeps it) holds
    its slot, and the database allows one approved appointment per doctor
    and minute (`booking_requests_doctor_slot_uniq`)."""
    br = sm.booking_requests
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        filas = sqlcore.run(cur, sa.select(br.c.assigned_doctor_id, br.c.appointment_at).where(
            br.c.status == "aprobada", br.c.assigned_doctor_id.is_not(None),
            br.c.appointment_at >= desde, br.c.appointment_at < hasta)).fetchall()
    for f in filas:
        agendas.ocupar(f["assigned_doctor_id"], f["appointment_at"].astimezone(ART))


def _seed_agendas(agendas):
    """Books every doctor's agenda around what the seed and the visitors
    already hold (today's queue, the history, the walkthrough patient)."""
    from app.patient_web import catalog
    ahora = _now()
    hoy = ahora.date()
    inicio = datetime(hoy.year, hoy.month, hoy.day, tzinfo=ART)
    _ocupar_lo_que_hay(agendas, inicio - timedelta(days=_AGENDA_DIAS_PASADOS),
                       inicio + timedelta(days=_AGENDA_DIAS_FUTUROS + 1))
    servicios = catalog.services() or []
    pacientes = _Pacientes()
    filas, medicos = [], 0
    for m in sorted(agendas.medicos(), key=lambda m: str(m.get("id"))):
        if not m.get("id"):
            continue
        medico = _LugaresDelMedico(m, servicios)
        antes = len(filas)
        for d in range(-_AGENDA_DIAS_PASADOS, _AGENDA_DIAS_FUTUROS + 1):
            if d == 0:
                continue  # today belongs to `_seed_today_queue` alone
            filas += _filas_del_dia(agendas, medico, hoy + timedelta(days=d), ahora, pacientes)
        medicos += len(filas) > antes
    if filas:
        # one prepared INSERT run over every row: ~21 000 rows, compiled once
        insert = sqlcore.prepare(sa.insert(sm.booking_requests).values(
            {k: sa.bindparam("v_" + k) for k in filas[0]}))
        with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
            insert.run_many(cur, [{"v_" + k: v for k, v in f.items()} for f in filas])
            conn.commit()
    futuras = sum(1 for f in filas if f["status"] == "aprobada" and f["appointment_at"] > ahora)
    print(f"  agendas: {len(filas)} turnos en {medicos} médicos "
          f"({futuras} por venir en {_AGENDA_DIAS_FUTUROS} días)")


# Most doctors of a working installation have an account, at every stage of
# it; some still have none. Deterministic per doctor; the walkthrough doctor
# keeps its own («gonzalez», `_seed_today_queue`). Accounts are not marked
# rows: a reseed keeps them, and a doctor that has one is left as it is.
_CUENTA_SIN = 40          # 0..39: no account
_CUENTA_COMPLETA = 70     # 40..69: «Perfil completo»
_CUENTA_INGRESO = 85      # 70..84: logged in, profile not finished
_CUENTA_INVITADO = 95     # 85..94: invited; 95..99: «Sin invitar»


def _seed_doctor_accounts(agendas):
    from app.admin_panel import admin_users
    from app.auth import password_hashing
    import secrets
    t = sm.operators
    ph = None
    hechas = 0
    tienen = db_operators.operator_doctor_ids()
    for m in sorted(agendas.medicos(), key=lambda m: str(m.get("id"))):
        mid = m.get("id")
        h = _h("cuenta", mid)
        if not mid or mid == _MEDICO_DESTACADO or h < _CUENTA_SIN or str(mid) in tienen:
            continue
        # one hash for every account of the run: nobody logs in with these
        ph = ph or password_hashing.hash_password(secrets.token_urlsafe(32))
        try:
            with db._connect() as conn:  # noqa: SLF001
                # the name check and the create share one transaction, as in
                # `admin_users.provision_doctor_account`
                usuario = admin_users._available_username(  # noqa: SLF001
                    admin_users.doctor_username_base(m), cur=conn.cursor())
                db_operators.operator_create(usuario, rol="medico", medico_id=str(mid), pass_hash=ph,
                                             activo=h < _CUENTA_INVITADO, connection=conn)
                conn.commit()
        except db_operators.OperatorConflict:
            continue  # a visitor took the name meanwhile: this doctor stays without one
        if h < _CUENTA_INVITADO:
            db_operators.operator_update(usuario, activo=True, invited=True)
        if h < _CUENTA_INGRESO:
            with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
                sqlcore.run(cur, sa.update(t).values(
                    last_access=_now() - timedelta(days=1 + h % 9, hours=h % 7)).where(
                    t.c.username == usuario))
                conn.commit()
        if h < _CUENTA_COMPLETA:
            db_operators.operator_complete_onboarding(usuario)
        hechas += 1
    print(f"  {hechas} cuentas de médico nuevas")


_QUERIES = [
    ("pediatria", 6), ("vacunas", 9), ("radiografia", 4), ("cardiologia", 7),
    ("laboratorio", 11), ("nutricion", 3), ("turno urgente", 0),
    ("ecografia", 5), ("medicina general", 8), ("vacunatorio", 6),
    ("hospital de sampleton", 2), ("riverside clinic", 4), ("turno pediatra", 5),
    ("analisis de sangre", 9), ("chequeo general", 3), ("nutricionista", 2),
    ("cardiologo", 6), ("vacuna antigripal", 4), ("rayos x", 3),
    ("consulta clinica", 7), ("guardia", 1), ("centro de salud", 5),
    ("turno con orden", 4), ("estudios", 6), ("consultorio", 2),
]


def _seed_searches():
    """`source` doubles as this script's marker (SEARCH_SOURCE) — the table
    has no separate column for the referring page, so the realistic-origin
    idea from searches.py's real callers doesn't survive here; only the query
    + result count do."""
    n = len(_QUERIES)
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        for i, (q, resultados) in enumerate(_QUERIES):
            ts = _now() - timedelta(days=2 + (i * 85 // n), hours=i % 20)
            sqlcore.run(cur, sa.insert(sm.searches).values(
                ts=ts, q=q, results=resultados, source=SEARCH_SOURCE))
        conn.commit()
    print(f"  {n} búsquedas creadas")


# The anonymous visit stream behind «Visitas» (analytics_events): the demo
# had 6 visits in 30 days next to a thousand patients with an appointment.
# Every visit is synthetic. Its event ids keep the stream's contract (23 hex
# digits, the first 13 the millisecond, so the export pages them), and its
# visit id `jid` starts with this prefix: a real jid is base36, never holds
# «-», so the next seed deletes exactly these rows.
TRAFICO_PREFIJO = "demo-"
_TRAFICO_DIAS = 35
# A day's requests made on the web, and how many visits end in one.
_TRAFICO_WEB = 0.55
_TRAFICO_CONVERSION = 0.18
_TRAFICO_MIN_VISITAS = 40
_TRAFICO_LOTE = 1500
_TRAFICO_ORIGENES = (("direct", 40), ("www.google.com", 34), ("lm.facebook.com", 12),
                     ("l.instagram.com", 8), ("web.whatsapp.com", 6))
_TRAFICO_EQUIPOS = (("mobile", 72), ("desktop", 23), ("tablet", 5))
_TRAFICO_IDIOMAS = (("es", 93), ("en", 4), ("pt", 3))


def _por_peso(opciones, x):
    """The option whose cumulative weight (out of 100) holds `x` in 0..99."""
    acum = 0
    for valor, peso in opciones:
        acum += peso
        if x < acum:
            return valor
    return opciones[-1][0]


def _seed_traffic():
    """Visits of the public site for the last _TRAFICO_DIAS days, sized by
    the requests the seed made each day: the web's share of them is the
    number of visits that reach «done», the rest of the funnel (landing,
    search, a doctor or service page, the slots, the submit) grows around it.
    Deterministic, like the rest of the seed."""
    from app.patient_web import catalog
    t, br = sm.analytics_events, sm.booking_requests
    ahora = _now()
    desde = (ahora - timedelta(days=_TRAFICO_DIAS - 1)).astimezone(ART).date()
    dia_de = sa.func.date(sa.func.timezone("America/Argentina/Buenos_Aires", br.c.created))
    servicios = [s.get("id") for s in catalog.services() or [] if s.get("id")]
    medicos = [m.get("id") for m in catalog.doctors() or [] if m.get("id")]
    centros = [c.get("slug") for c in catalog.centers() or [] if c.get("slug")]
    filas, total, visitas_total = [], 0, 0

    def evento(clave, ts, tipo, **campos):
        # A step that would land after now (a visit begun minutes ago) is not
        # written: the stream holds no event from the future.
        if ts > ahora:
            return
        ms = int(ts.timestamp() * 1000)
        filas.append(dict({c: None for c in ("route", "rid", "ref", "lang", "device", "jid", "pl",
                                              "q", "n", "origin", "step", "service")},
                          id=f"{ms:013x}{zlib.crc32(clave.encode()):010x}",
                          ts=ts, type=tipo, **campos))

    def volcar(cur):
        nonlocal filas, total
        for i in range(0, len(filas), _TRAFICO_LOTE):
            total += sqlcore.run(cur, _pg_insert(t).values(filas[i:i + _TRAFICO_LOTE])
                                 .on_conflict_do_nothing(index_elements=[t.c.id])).rowcount
        filas = []

    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        por_dia = {r["d"]: r["n"] for r in sqlcore.run(cur, sa.select(
            dia_de.label("d"), sa.func.count().label("n")).where(
            br.c.created >= datetime(desde.year, desde.month, desde.day, tzinfo=ART)).group_by(dia_de)).fetchall()}
        for k in range(_TRAFICO_DIAS):
            dia = desde + timedelta(days=k)
            hechas = round(por_dia.get(dia, 0) * _TRAFICO_WEB)
            visitas = max(_TRAFICO_MIN_VISITAS, round(hechas / _TRAFICO_CONVERSION))
            for v in range(visitas):
                x = zlib.crc32(f"visita|{dia}|{v}".encode())
                inicio = datetime(dia.year, dia.month, dia.day, 7 + x % 16, (x // 16) % 60,
                                  (x // 960) % 60, tzinfo=ART)
                if inicio > ahora:
                    continue
                jid = f"{TRAFICO_PREFIJO}{x:08x}{v:04x}"
                base = f"{dia:%Y%m%d}-{v}-"
                comun = {"lang": _por_peso(_TRAFICO_IDIOMAS, _h("idioma", dia, v)),
                         "device": _por_peso(_TRAFICO_EQUIPOS, _h("equipo", dia, v)), "jid": jid}
                entrada = _h("entrada", dia, v)
                ruta, rid = ("/", None) if entrada < 50 else ("/doctors", None) if entrada < 65 else (
                    ("/service/:id", servicios[x % len(servicios)]) if entrada < 85 and servicios else
                    ("/doctor/:id", medicos[x % len(medicos)]) if entrada < 97 and medicos else
                    ("/center/:slug", centros[x % len(centros)]) if centros else ("/", None))
                evento(base + "0", inicio, "page_view", route=ruta, rid=rid,
                       ref=_por_peso(_TRAFICO_ORIGENES, _h("origen", dia, v)), **comun)
                ts = inicio
                termina = v < hechas
                if _h("busca", dia, v) < 35:
                    q, resultados = _QUERIES[x % len(_QUERIES)]
                    ts += timedelta(seconds=20 + x % 40)
                    evento(base + "1", ts, "search", q=q, n=resultados, jid=jid)
                abre = termina or _h("abre", dia, v) < 45
                if abre and medicos:
                    ts += timedelta(seconds=30 + x % 90)
                    evento(base + "2", ts, "page_view", route="/doctor/:id",
                           rid=medicos[(x // 7) % len(medicos)], ref="internal", **comun)
                svc = servicios[(x // 11) % len(servicios)] if servicios else None
                if termina or (abre and _h("horarios", dia, v) < 55):
                    ts += timedelta(seconds=15 + x % 45)
                    evento(base + "3", ts, "step", step="slots_shown", service=svc, jid=jid)
                    if termina or _h("envia", dia, v) < 25:
                        ts += timedelta(seconds=60 + x % 120)
                        evento(base + "4", ts, "step", step="submit", service=svc, jid=jid)
                    if termina:
                        ts += timedelta(seconds=2 + x % 6)
                        evento(base + "5", ts, "step", step="done", service=svc, jid=jid)
                visitas_total += 1
            if len(filas) >= _TRAFICO_LOTE * 4:
                volcar(cur)
        volcar(cur)
        conn.commit()
    print(f"  {visitas_total} visitas anónimas del sitio en {_TRAFICO_DIAS} días ({total} eventos)")


_FOTOS_MEDICOS_DIR = os.path.join(ROOT, "packs", "example-town", "fotos-medicos")


# El retrato del paciente del recorrido va aparte: Sofía Herrera tiene 72 años
# y antes reusaba la foto de una médica, así que la ficha del paciente mostraba
# una profesional de guardapolvo.
_FOTO_PACIENTE = "paciente-demo.jpg"


def _seed_doctor_photos():
    """Put the pack's fictional portraits into the file store (each doctor's photo, once).

    Every file is named `<doctor-id>.jpg`, so the copy is a straight rename-free
    pass instead of the old hand-written 3-entry map — that map pointed at
    filenames (`perez-juan`) matching no catalog ID, so all 50 demo doctors fell
    back to initials. Regenerate the assets with
    `scripts/gen_demo_doctor_photos.py`; this runs on every demo seed, so the
    daily refresh (demo_refresh.py) restores them if the volume is wiped.
    """
    if not os.path.isdir(_FOTOS_MEDICOS_DIR):
        return
    # core/file_store (2026-11-30): each portrait is a version of the doctor's photo; one the store
    # already has is left as it is, so a boot is one listing and nothing else.
    ya = doctor_photos.stored_ids("doctors")
    copiadas = 0
    for nombre in sorted(os.listdir(_FOTOS_MEDICOS_DIR)):
        mid = nombre[:-len(".jpg")]
        if not nombre.endswith(".jpg") or nombre == _FOTO_PACIENTE or mid in ya:
            continue
        with open(os.path.join(_FOTOS_MEDICOS_DIR, nombre), "rb") as fh:
            doctor_photos.publish_plain(mid, fh.read())
        copiadas += 1
    pacientes = _seed_patient_photo()
    print(f"  {copiadas} fotos de médicos y {pacientes} foto de paciente copiadas")


def _seed_patient_photo():
    """The featured patient's account photo, in core/file_store under the account id (account_photo.put),
    when the account exists and has none yet. Returns 1 when it wrote one."""
    patient_source = os.path.join(_FOTOS_MEDICOS_DIR, _FOTO_PACIENTE)
    if not os.path.isfile(patient_source):
        return 0
    written = 0
    for user_id in account_photo.user_ids(DEMO_PATIENT["dni"]):
        if not account_photo.keys_of(user_id):
            with open(patient_source, "rb") as fh:
                account_photo.put(user_id, fh.read())
            written = 1
    return written


def _drop_patient_photos():
    """Before the reseed deletes the demo accounts: their photos go too (a new account is a new id)."""
    for dni in _DNIS_SEMBRADOS:
        for user_id in account_photo.user_ids(dni):
            account_photo.remove(user_id, "demo reseed")


def _seed_language_config():
    """The demo exposes every shipped language in shared chrome and lets the
    browser's Accept-Language pick the first one (2026-09-11: no explicit
    LANG_DEFAULT — an Italian visitor arriving from humanrounds.org's
    Italian page, or straight from an Italian browser, reads the demo in
    Italian; an explicit default would outrank the browser and pin
    everyone to Spanish). Order is the shipped one, `es` first, so a
    browser with no usable preference still lands on the pack's own
    language."""
    from app.core import i18n
    codes = [c for c in i18n.LANGUAGE_NAMES if c in i18n.available_locales()]
    config.guardar({"LANGUAGES": ",".join(codes), "LANG_DEFAULT": "",
                    "LANG_SWITCHER_MODE": "nav"})
    print(f"  idioma: {','.join(codes)} habilitados, default por Accept-Language, switcher visible")


def seed_assets():
    """Copy the pack's demo IMAGES into the runtime volume, and nothing else.

    Split out of seed() because the two have opposite cadences. seed() is a
    delete-then-recreate of the day's fictional rows and only runs when the
    calendar day changes (demo_refresh.py), so a deploy that ships new pack
    assets on an already-seeded day left them invisible until the next
    midnight — that is how the 50 demo portraits landed on 2026-08-04 and the
    demo still showed «+8» circles with no faces. Copying files is idempotent
    and touches no visitor state, so this half runs on every boot instead."""
    if not _guard("seed_assets"):
        return
    _seed_doctor_photos()


def seed(force=False):
    """Marker-based delete-then-recreate — idempotent, safe to run daily
    (Coolify's scheduled task) or by hand. Hard no-op unless
    demo_installation.enabled().

    `force=False` (the default, and what Coolify's post_deployment_command
    calls) skips the actual delete-then-recreate when `dia_cubierto()` says
    today's data is already there — a same-day redeploy still refreshes the
    pack's photos and language config (cheap, and the whole point of
    running this on every boot per seed_assets()'s docstring), but doesn't
    re-touch 200+ rows nobody asked to change. `force=True` (`--force` on
    the CLI, or demo_refresh.py's own daily rollover) always reseeds."""
    if not _guard("seed"):
        return
    demo_installation.apply_safety_defaults()
    _seed_language_config()
    _seed_doctor_photos()
    # The catalog overlay is asserted on EVERY call, before the day-coverage
    # check: an already-seeded day still gets the demo's every-day service and
    # the doctor's symptom capture the moment this code ships (the queue keeps
    # its old slots until the midnight reseed; the extra hours are simply free).
    # Never worth the day's data: a failed overlay leaves the pack's own hours
    # and the keep-alive retries it within five minutes.
    try:
        if _asegurar_catalogo_demo():
            print("  catálogo de la demo actualizado: el servicio demo atiende "
                  "todos los días de 8 a 20, entrevista habilitada para su médico")
    except Exception as exc:  # noqa: BLE001 — the seed goes on with the pack's hours
        print(f"  catálogo de la demo sin actualizar ({type(exc).__name__}); "
              "se reintenta en el próximo ciclo")
    # The two accounts of the animals center, on every call too: their demo
    # links answer 503 until both exist.
    try:
        _asegurar_cuentas_zoonosis()
    except Exception as exc:  # noqa: BLE001 — the hospital's demo does not wait for Zoonosis
        print(f"  cuentas de Zoonosis sin actualizar ({type(exc).__name__})")
    if not force and dia_cubierto():
        # a day seeded before the animals center existed gets its animals now,
        # not at midnight
        try:
            _seed_zoonosis()
        except Exception as exc:  # noqa: BLE001 — never worth the day's data
            print(f"  Zoonosis sin sembrar ({type(exc).__name__})")
        print("demo seed: el día ya estaba sembrado; sólo se actualizaron "
              "fotos e idioma.")
        return
    _recordar_analisis()
    _drop_patient_photos()
    with db._connect() as conn, conn.cursor() as cur:  # noqa: SLF001
        _delete_marked(cur)
        conn.commit()
    _SERVICIOS_POR_ID.clear()  # the catalog of THIS seed, overlay included
    _seed_patient_accounts()
    _seed_patient_photo()
    # One ledger of every demo doctor's slots for the whole seed: the
    # featured patient's appointment is reserved first (ahead of the clock),
    # then the triage patients take the day's first free slots, today's queue
    # fills around them, the history takes the free slots of past days.
    agendas = AgendaDemo()
    proximo = _turno_destacado(agendas)
    de_triaje = [_turno_de_triaje(agendas) for _ in PACIENTES_TRIAJE]
    _seed_today_queue(agendas)
    _seed_history(agendas)
    _seed_featured_patient(agendas, proximo)
    try:
        _seed_triage_patients(de_triaje, agendas)
    except Exception as exc:  # noqa: BLE001 — never worth the rest of the seed
        print(f"  pacientes con triaje sin sembrar ({type(exc).__name__})")
    if LLENAR_AGENDAS:
        _seed_agendas(agendas)
        _seed_doctor_accounts(agendas)
        try:
            _asegurar_entrevistas_pasadas(_now())
        except Exception as exc:  # noqa: BLE001 — the next tick tries again
            print(f"  entrevistas pasadas sin sembrar ({type(exc).__name__})")
    try:
        print(f"  {_asegurar_perfiles_demo()} pacientes con su línea de salud")
    except Exception as exc:  # noqa: BLE001 — never worth the rest of the seed
        print(f"  líneas de salud sin sembrar ({type(exc).__name__})")
    try:
        _seed_zoonosis()
    except Exception as exc:  # noqa: BLE001 — never worth the rest of the seed
        print(f"  Zoonosis sin sembrar ({type(exc).__name__})")
    _seed_searches()
    _seed_traffic()
    print("demo seed: listo.")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    cmd = argv[0] if argv else "seed"
    if cmd == "reset":
        reset()
    elif cmd == "seed":
        seed()
    else:
        print(f"uso: {sys.argv[0]} [seed|reset]", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
