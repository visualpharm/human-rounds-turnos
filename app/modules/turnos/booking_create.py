"""booking_create.py — POST /api/requests: a patient's booking, step by step.

Split out of booking_requests.py (TASK-60, 2026-11-06). `create_request()` runs `_CREATE_STEPS` in order;
each step reads and sets fields of the shared state and returns None to go on, or the (status, body) that
ends the call. Helpers shared with the rest of the booking code stay in booking_requests.py and are called
as `bkr.<name>` at call time, so a test that patches them there still reaches this module.
"""

import secrets
import sys
import urllib.parse
from datetime import date
from types import SimpleNamespace

from app.modules.turnos import booking_requests_store as store
from app.ai import ai_referral
from app.core import format
from app.core import i18n
from app.core import ids as _ids
from app.core import launch_signals
from app.core import log_pii
from app.core import referral_storage
from app.modules.turnos import booking_requests as bkr
from app.modules.turnos import booking_decisions
from app.modules.turnos import booking_referrals


def _lost_after_save(what, b, reason):
    """A side step that failed after the request was ALREADY saved: the request stands (never break here), one
    line with its id and `reason` — `log_pii.exc(exc)`, the exception's type, never its text nor the patient.
    The caller adds its closed launch-signal code (core/launch_signals.py)."""
    print(f"[solicitudes] {what} id={b.sid}: {reason}", file=sys.stderr, flush=True)


# «Contanos tu caso»: enough for a few sentences, never an arbitrary payload.
MAX_PATIENT_NOTE = 1000


def _catalog_error(key, fallback, codigo, status=400):
    return status, {"error": i18n.t_or(key, fallback, i18n.active()), "codigo": codigo}


def _check_catalog_refs(servicio_id, centro_slug, slot_medico_id):
    """None when the references of a patient's booking exist in the catalog,
    else the `(status, payload)` refusal (schema review №10, 2026-10-24: the
    catalog is JSON, the database cannot check these ids — the write points
    do). The service must be listed; the center must be a live catalog center
    AND the one the service belongs to; the doctor of the chosen slot (sent by
    the browser, forgeable) must be a live catalog doctor in the service's
    pool. An unreadable catalog is a refusal (503), never «accept anything»."""
    if bkr._services() is None:
        return _catalog_error(
            "booking.error.catalog_unavailable",
            "No pudimos consultar los servicios en este momento. Probá de nuevo en unos minutos.",
            "catalogo_no_disponible", 503)
    if not bkr._service_valid(servicio_id):
        return 400, {"error": i18n.t_or(
            "booking.error.service_not_found", "servicio inexistente", i18n.active())}
    from app.patient_web import catalog
    try:
        centros = {str(c.get("slug")) for c in (catalog.centers() or [])
                   if isinstance(c, dict) and c.get("slug")}
    except Exception:  # noqa: BLE001 — unreadable catalog: refuse, do not guess
        centros = set()
    try:
        medicos = catalog.doctors() or []
    except Exception:  # noqa: BLE001
        medicos = None
    # Only a reference the booking carries needs its part of the catalog: an
    # unreadable doctor list must read «try again», never «that doctor is gone».
    if (centro_slug and not centros) or (slot_medico_id and medicos is None):
        return _catalog_error(
            "booking.error.catalog_unavailable",
            "No pudimos consultar los servicios en este momento. Probá de nuevo en unos minutos.",
            "catalogo_no_disponible", 503)
    servicio = bkr._service_full(servicio_id) or {}
    if centro_slug:
        if centro_slug not in centros:
            return _catalog_error(
                "booking.error.center_not_found",
                "El centro de este turno ya no está disponible. Volvé a elegir el servicio desde la lista.",
                "centro_inexistente")
        if servicio.get("centro") and servicio["centro"] != centro_slug:
            return _catalog_error(
                "booking.error.center_mismatch",
                "Ese servicio no se atiende en el centro elegido. Volvé a elegir el servicio desde la lista.",
                "centro_no_corresponde")
    if slot_medico_id and not bkr._is_lab(servicio):
        medico = next((m for m in medicos if isinstance(m, dict)
                       and str(m.get("id")) == slot_medico_id and not m.get("rol")), None)
        # A test doctor is never offered to a patient (catalog.is_test_doctor):
        # a forged slot naming it reads exactly like a doctor that is gone.
        if medico is None or catalog.is_test_doctor(medico):
            return _catalog_error(
                "booking.error.doctor_not_found",
                "El profesional que elegiste ya no está disponible. Elegí otro horario.",
                "medico_inexistente")
        # a demo doctor is synthetic (never assigned, see `_auto_confirm_doctor`):
        # it only has to exist; a real one has to be in the service's pool
        if not medico.get("demo") and not bkr._doctor_pool(servicio, [medico]):
            return _catalog_error(
                "booking.error.doctor_not_in_service",
                "Ese profesional no atiende este servicio. Elegí otro horario.",
                "medico_no_atiende_servicio")
    return None


def _patient_age_years(nacimiento):
    """Reuses accounts._age_years (same criterion as edad.js). Lazy
    import, same defensive pattern as _get_user."""
    try:
        from app.cuentas import accounts
        return accounts._age_years(nacimiento)
    except Exception:  # noqa: BLE001
        return None


def _out_of_range(edad_num, edad_cfg):
    if edad_num is None or not isinstance(edad_cfg, dict):
        return False
    mn, mx = edad_cfg.get("min"), edad_cfg.get("max")
    if mn is not None and edad_num < mn:
        return True
    if mx is not None and edad_num > mx:
        return True
    return False


# ---- POST /api/requests (requires a session; identity from the session) --

def _age_rejection(edad_cfg):
    """The patient is outside the service's age range: the range in words and
    where to ask which service fits (the remedy, never the bare code)."""
    from app.patient_web import site_centers
    lang = i18n.active()
    mn, mx = edad_cfg.get("min"), edad_cfg.get("max")
    if mn is not None and mx is not None:
        rango = i18n.tn_or("booking.error.age_range_both", mx, "Este servicio atiende de {min} a {max} año.",
                           "Este servicio atiende de {min} a {max} años.", lang, min=mn, max=mx)
    elif mn is not None:
        rango = i18n.tn_or("booking.error.age_range_min", mn, "Este servicio atiende desde {min} año.",
                           "Este servicio atiende desde los {min} años.", lang, min=mn)
    else:
        rango = i18n.tn_or("booking.error.age_range_max", mx, "Este servicio atiende hasta {max} año.",
                           "Este servicio atiende hasta los {max} años.", lang, max=mx)
    place = site_centers.main_center_text()
    if place:
        salida = i18n.t_or("booking.error.age_desk_center",
                           "Para esta persona, en la admisión te dicen qué servicio corresponde: {place}.",
                           lang, place=place)
    else:
        salida = i18n.t_or("booking.error.age_desk",
                           "Para esta persona, en el centro de salud te dicen qué servicio corresponde.", lang)
    return {"error": "edad_fuera_de_rango", "detalle": rango + " " + salida}


def _unlinked_dependent_response():
    """The DNI is not a person in this account's care: where to add it."""
    lang = i18n.active()
    return {"error": "paciente_no_vinculado",
            "detalle": i18n.t_or("booking.error.dependent_unlinked",
                                 "Esa persona no está a cargo de tu cuenta. Agregala en Mi cuenta y volvé a pedir el turno.",
                                 lang),
            "accion": {"texto": i18n.t_or("booking.error.dependent_unlinked_action", "Ir a Mi cuenta", lang),
                       "url": "/account"}}


def _held_turno(dni, servicio_id):
    """The one open turno of this person in this service that holds the
    limit (pending, or approved and still ahead), with a day: what the
    refusal names (usability round 8 J106). None when there is none, more
    than one, or the database can't be read — the refusal then stays generic."""
    if not dni or not servicio_id:
        return None
    try:
        from datetime import datetime, timezone
        from app.core import db_booking
        ahora = datetime.now(timezone.utc)
        abiertas = []
        for f in db_booking.requests_of_patient(dni):
            if str(f.get("servicio_id") or "") != str(servicio_id):
                continue
            estado = f.get("estado")
            dt = f.get("turno_dt")
            if estado == "pendiente" or (estado == "aprobada" and (dt is None or dt >= ahora)):
                abiertas.append(f)
        if len(abiertas) != 1:
            return None
        fila = abiertas[0]
        pedido = fila.get("estado") != "aprobada" or not fila.get("turno_dt")
        # a pending request's minute is `requested_at` on the row (Alembic 0037)
        dt = fila.get("requested_at") if pedido else fila.get("turno_dt")
        if dt is None:
            return None
        if pedido:
            from app.patient_web import catalog
            doc = catalog.doctor_doc(fila.get("slot_medico_id")) if fila.get("slot_medico_id") else None
            medico = (doc or {}).get("nombre") or ""
            medico_id = fila.get("slot_medico_id") or ""
        else:
            medico = fila.get("medico_asignado") or ""
            medico_id = fila.get("medico_asignado_id") or fila.get("slot_medico_id") or ""
        from app.notifications import send as notifications
        from app.core import tz
        # the turno's own day in the installation (usability round 35, F7:
        # the chat's cards to move it never offer that same day)
        local = dt.astimezone(tz.tzinfo()) if hasattr(dt, "astimezone") else None
        dia = local.date().isoformat() if local else ""
        # ...and its clock, so a sentence in another language formats both
        # itself (code review of round 37, finding 6)
        hora = local.strftime("%H:%M") if local else ""
        # the doctor's id beside the name: a change compares doctors by id,
        # never by how the desk wrote the name (code review of round 38, finding 10)
        return {"id": fila.get("id"), "pedido": pedido, "dia": dia, "hora": hora,
                "cuando": notifications._friendly_appointment_time(dt, i18n.active()),
                "medico": format.person_name(medico) if str(medico).strip() else "",
                "medico_id": str(medico_id or "")}
    except Exception:  # noqa: BLE001 — the generic sentence still answers
        return None


def _held_sentence(held, nombre_svc, quien=None):
    """«Ya tenés tu turno de X: martes 2 de diciembre, 10:00, con Ana Ruiz.»
    — the same four sentences the notice over the grid says (service.mjs
    `limiteAvisoHtml`), so the two never disagree. `quien`: the first name
    of the person in the account's care the turno is for — «Benjamín ya
    tiene turno de X: …», never «tu turno» for the child's (usability round
    35, F7)."""
    lang = i18n.active()
    if quien:
        return _held_sentence_other(held, nombre_svc, quien, lang)
    if held["pedido"]:
        if held["medico"]:
            return i18n.t_or("booking.error.active_limit_asked_doctor",
                             "Ya pediste un turno de {servicio}: {when}, con {medico}. Se puede tener uno por vez.",
                             lang, servicio=nombre_svc, when=held["cuando"], medico=held["medico"])
        return i18n.t_or("booking.error.active_limit_asked",
                         "Ya pediste un turno de {servicio}: {when}. Se puede tener uno por vez.",
                         lang, servicio=nombre_svc, when=held["cuando"])
    if held["medico"]:
        return i18n.t_or("booking.error.active_limit_held_doctor",
                         "Ya tenés tu turno de {servicio}: {when}, con {medico}. Se puede tener uno por vez.",
                         lang, servicio=nombre_svc, when=held["cuando"], medico=held["medico"])
    return i18n.t_or("booking.error.active_limit_held",
                     "Ya tenés tu turno de {servicio}: {when}. Se puede tener uno por vez.",
                     lang, servicio=nombre_svc, when=held["cuando"])


def _held_sentence_other(held, nombre_svc, quien, lang):
    """`_held_sentence` in the third person, for a person in the account's care."""
    claves = {"servicio": nombre_svc, "when": held["cuando"], "medico": held["medico"], "name": quien}
    if held["pedido"]:
        if held["medico"]:
            return i18n.t_or("booking.error.active_limit_asked_other_doctor",
                             "{name} ya tiene pedido un turno de {servicio}: {when}, con {medico}. "
                             "Se puede tener uno por vez.", lang, **claves)
        return i18n.t_or("booking.error.active_limit_asked_other",
                         "{name} ya tiene pedido un turno de {servicio}: {when}. Se puede tener uno por vez.",
                         lang, **claves)
    if held["medico"]:
        return i18n.t_or("booking.error.active_limit_held_other_doctor",
                         "{name} ya tiene turno de {servicio}: {when}, con {medico}. Se puede tener uno por vez.",
                         lang, **claves)
    return i18n.t_or("booking.error.active_limit_held_other",
                     "{name} ya tiene turno de {servicio}: {when}. Se puede tener uno por vez.",
                     lang, **claves)


def _limit_reached_response(n, abiertas, servicio_id, nombre_svc, dni=None, quien=None):
    """409 payload for the booking_limits guardrail — shared by the
    best-effort pre-check in `_create` (fires in the common case, before a
    slot hold is even taken) and the atomic `LimitReached` it can still
    lose the race against (2026-08-05 data-integrity guards,
    docs/roadmap/data-integrity-guards-plan.md #3): both report the SAME
    error shape, so the client can't tell which one fired."""
    nombre_svc = nombre_svc or i18n.t_or(
        "booking.error.active_limit_generic_service", "este servicio", i18n.active())
    # Singular/plural is decided by the LIMIT (n), same as the original
    # Spanish did — most services allow 1, so this branch is almost always
    # the singular one; kinesiología (limit 10) always plural.
    # The way out is the one «Mis turnos» really offers: «Cambiar día» on the
    # appointment itself (back on that screen since 2026-11-27), which does not
    # count the appointment against the limit.
    held = _held_turno(dni, servicio_id) if n == 1 else None
    if held:
        # The refusal names the turno that holds the limit and moves THAT one
        # (usability round 8 J106): no «si todavía no tiene día» branch for a
        # turno that has a day.
        detalle = _held_sentence(held, nombre_svc, quien)
        url = "/service/" + urllib.parse.quote(str(servicio_id), safe="") + "/book?slots=1&change=" + \
            urllib.parse.quote(str(held["id"]), safe="")
        return {
            "error": "limite_turnos_activos",
            "limite": n,
            "abiertas": abiertas,
            "servicio_id": servicio_id,
            "detalle": detalle,
            "turno_dia": held.get("dia") or "",
            "turno_hora": held.get("hora") or "",
            "accion": {"texto": i18n.t_or("booking.error.active_limit_change_day", "Cambiar día u hora", i18n.active()),
                       "url": url},
        }
    if n == 1:
        detalle = i18n.t_or(
            "booking.error.active_limit_detail_one",
            "Ya tenés {abiertas} turno de {servicio} pedido sin atender, que es el "
            "máximo. Para ir otro día o a otra hora, tocá «Cambiar día u hora» en ese turno, "
            "en Mis turnos. "
            "Si todavía no tiene día, cancelalo y pedí uno nuevo.",
            i18n.active(), abiertas=abiertas, servicio=nombre_svc)
    else:
        detalle = i18n.t_or(
            "booking.error.active_limit_detail_many",
            "Ya tenés {abiertas} turnos de {servicio} pedidos sin atender, que es el "
            "máximo. Para ir otro día o a otra hora, tocá «Cambiar día u hora» en uno de ellos, "
            "en Mis turnos; para pedir uno más, cancelá uno.",
            i18n.active(), abiertas=abiertas, servicio=nombre_svc)
    return {
        "error": "limite_turnos_activos",
        "limite": n,
        "abiertas": abiertas,
        "servicio_id": servicio_id,
        "detalle": detalle,
        "accion": {"texto": i18n.t_or(
            "booking.error.active_limit_action", "Mis turnos", i18n.active()),
            "url": "/account#turnos"},
    }


def _respuesta_idem_existente(fila, slot_medico_id):
    """El mismo shape de éxito que un `/api/requests` fresco devuelve,
    construido a partir de una fila que YA EXISTÍA (dedup por `idem_key`)
    en vez de una que esta llamada acaba de crear. Compartida por el fast
    path (antes de `booking_limits.check`) y el chequeo post-insert más
    abajo — un solo lugar, para que un campo nuevo del shape de éxito no
    pueda desincronizarse entre los dos (2026-08-05 tier 14 fix)."""
    sid = fila["id"]
    out = {"ok": True, "id": sid, "estado": fila.get("estado"),
           "ai": fila.get("ai_json")}
    if fila.get("estado") == "aprobada" and fila.get("turno_dt"):
        out["turno_dt"] = bkr._iso_art(fila["turno_dt"])
    _name_assigned_doctor(out, fila)
    return _with_interview(out, sid, slot_medico_id)


def _name_assigned_doctor(out, fila):
    """An approved turno's answer names the doctor saved on it, the one «Mis
    turnos» shows (usability round 3, J33) — on the first answer, on its
    idempotent repeat and on a lost race alike."""
    medico = ((fila or {}).get("medico_asignado") or "").strip()
    if out.get("estado") == "aprobada" and medico:
        out["medico_asignado"] = format.person_name(medico)
    return out


def _with_interview(out, sid, slot_medico_id):
    """`out` plus the pre-consult interview offer, when there is one, and
    what to bring (`llevar`, the request's Mis turnos list; usability round
    56, J7) — the last fields every success shape of `create_request` carries."""
    entrevista = bkr._entrevista_field(sid, slot_medico_id)
    if entrevista:
        out["entrevista"] = entrevista
    out["llevar"] = bkr.receipt_bring(sid)
    return out


def _idem_answer(idem_key, slot_medico_id):
    """`(200, success)` of the request this `idem_key` already created, or
    None when there is no key or no such request. `create_request` asks three
    times (fast path, limit refusal, lost race) and answers the same."""
    if idem_key:
        existente = store.get_booking_request_by_idem_key(idem_key)
        if existente is not None:
            return 200, _respuesta_idem_existente(existente, slot_medico_id)
    return None


def _birth_date(raw):
    """The ISO date of an account's or dependent's `nacimiento`, None when
    it is empty or malformed."""
    nac_raw = str(raw or "").strip()
    try:
        return date.fromisoformat(nac_raw[:10]) if nac_raw else None
    except ValueError:
        return None


def _step_identity(b):
    """Identity validated from the session: account holder or dependent.
    Sets u, dni, nombre, apellido, sexo, nacimiento, solicitante_dni."""
    u = bkr._user_dict(b.usuario)
    dni = _ids.dni(u.get("dni"))
    if not format.dni_valid_length(dni):
        return 400, {"error": i18n.t_or(
            "booking.error.invalid_account_dni", "la cuenta no tiene un DNI válido",
            i18n.active())}
    nombre = (u.get("nombre") or "").strip()
    apellido = (u.get("apellido") or "").strip()

    sexo = (str(u.get("sexo") or "").strip().upper()) or None
    if sexo is not None and sexo not in ("M", "F", "X"):
        sexo = None

    nacimiento = _birth_date(u.get("nacimiento"))

    solicitante_dni = dni
    paciente_dni = _ids.dni(b.body.get("paciente_dni"))
    if paciente_dni and paciente_dni != solicitante_dni:
        dependiente = store.get_dependent(solicitante_dni, paciente_dni)
        if not dependiente:
            return 403, _unlinked_dependent_response()
        dni = _ids.dni(dependiente.get("dni"))
        nombre = (dependiente.get("nombre") or "").strip()
        apellido = (dependiente.get("apellido") or "").strip()
        sexo = (str(dependiente.get("sexo") or "").strip().upper()) or None
        nacimiento = _birth_date(dependiente.get("nacimiento"))
    b.u, b.dni, b.nombre, b.apellido = u, dni, nombre, apellido
    b.sexo, b.nacimiento, b.solicitante_dni = sexo, nacimiento, solicitante_dni
    return None


def _step_no_show(b):
    """Repeated no-shows: the limit protects only the web channel for the
    final clinical DNI (also when it's a dependent). Never blocks the
    front desk or staff, who don't go through this patient endpoint."""
    # Counted inside the world of the service asked for: a missed castration never closes the
    # hospital's web booking, and the hospital's no-shows never close Zoonosis' (2026-11-27).
    servicio = bkr._service_full(str(b.body.get("servicio_id") or "").strip()) or {}
    mundo = store.attendance_world(servicio.get("centro"))
    resumen_asistencia = (store.attendance_summary_dni(b.dni, bkr._no_show_limit(), mundo=mundo)
                          if mundo else store.attendance_summary_dni(b.dni, bkr._no_show_limit()))
    if not resumen_asistencia.get("bloqueado_web"):
        return None
    # The desk that lifts it is a named place — the installation's main
    # center (responsable del producto 23.10) — never «el hospital o el centro de salud».
    from app.patient_web import site_centers
    # A booking for an animal names its own desk (Zoonosis), not the hospital (2026-11-27).
    zoo = site_centers.animal_center_place(str(b.body.get("servicio_id") or "").strip())
    place = site_centers.place_text(zoo) if zoo else site_centers.main_center_text()
    detalle = (i18n.t_or(
        "booking.error.no_show_blocked_detail_center",
        "Por tus ausencias recientes, este turno no se puede pedir por la web. "
        "Acercate a la admisión y te ayudamos: {place}.",
        i18n.active(), place=place) if place else i18n.t_or(
        "booking.error.no_show_blocked_detail",
        "Por tus ausencias recientes, este turno no se puede pedir por la web. "
        "Acercate al centro de salud para que te ayudemos.",
        i18n.active()))
    return 403, {
        "error": "bloqueado_por_ausencias",
        "faltas": resumen_asistencia.get("faltas", 0),
        "limite": bkr._no_show_limit(),
        "detalle": detalle,
        "centro": zoo or site_centers.main_center_place(),
    }


def _step_fields(b):
    """What the patient typed, clamped, and the catalog references it names.
    Sets contacto, preferencia, nota_paciente, servicio_id, centro_slug,
    slot_medico_id, idem_key."""
    body = b.body
    # contact CAN come from the body (patient confirms/edits it in step 3)
    b.contacto = ((body.get("contacto") or b.u.get("contacto") or "").strip() or None)
    # time preference the patient picks after uploading the referral (day +
    # band); it's a preference, not a booked appointment — the hospital
    # honors it on confirmation. Clamped to a short text so we don't store
    # arbitrary payloads.
    b.preferencia = ((body.get("preferencia") or "").strip()[:120]) or None
    # «Contanos tu caso» (the reference-deployment counterpart, 2026-10-17): with no free slot, the patient
    # says why they can't wait and the desk contacts them to evaluate it.
    # Free text, clamped; only travels with a request that holds no slot.
    b.nota_paciente = (str(body.get("caso") or "").strip()[:MAX_PATIENT_NOTE]) or None
    # Since 2026-11-07 the case is a short chat (modules/intake/case_chat):
    # its token travels here and the chat moves into the request once it
    # exists (_bind_case_chat); `caso` still carries the patient's words.
    b.caso_chat = str(body.get("caso_chat") or "").strip()[:80] or None

    b.servicio_id = (body.get("servicio_id") or "").strip()
    b.centro_slug = (body.get("centro_slug") or "").strip()
    if not b.servicio_id:
        return 400, {"error": i18n.t_or(
            "booking.error.missing_service", "falta servicio_id", i18n.active())}
    if not b.centro_slug:
        # A request for an animal center's service always carries its center: attendance is counted
        # per world by the center, and a row without one would count as the hospital's (2026-11-27).
        centro = (bkr._service_full(b.servicio_id) or {}).get("centro") or ""
        if (store.attendance_world(centro) or ("",))[0] == "zoo":
            b.centro_slug = centro

    # The doctor whose block the patient picked the slot from (catalog id,
    # optional). It ONLY feeds the pre-consult interview offer — a doctor's
    # own override can be ON while the system default is OFF, and without
    # this the success page could never know (the request has no assigned
    # doctor yet). It never assigns the appointment. Parsed here (not further
    # down) because the limit pre-check below also needs it (doctor → service
    # → site resolution) and idem_key's fast path right after does too.
    b.slot_medico_id = str(body.get("slot_medico_id") or "").strip() or None
    # The time came from the any-doctor grid: kept on the row, so a change
    # opens on every doctor and not on the minute's holder (round 44, A).
    b.cualquiera = body.get("cualquiera") is True

    # Service, center and slot doctor must exist in the catalog (and belong
    # together): the database holds them as plain text, so this is the check.
    refusal = _check_catalog_refs(b.servicio_id, b.centro_slug, b.slot_medico_id)
    if refusal:
        return refusal
    b.idem_key = (body.get("idem_key") or "").strip() or None
    return None


def _step_idem_fast_path(b):
    """Confirmá idempotency, FAST PATH (2026-08-05 tier 14 fix, plan item 4;
    docs/roadmap/data-integrity-guards-plan.md #4): looked up BEFORE
    `booking_limits.check` on purpose. That pre-check doesn't know about
    `idem_key` — it counts every 'pendiente'/'aprobada' row for this DNI,
    INCLUDING the one this very idem_key already created, so a doubled tap
    or a client retry on a limite=1 service (most of them) got a 409
    "límite_turnos_activos" instead of the same success the first call
    already sent — reproducible even SEQUENTIALLY, no concurrency needed.
    A hit here returns that original response verbatim and skips every
    side effect below (referral file move, AI pass, notification) instead
    of repeating them on the same row — that's what the OLD post-insert
    `ya_resuelta` check (further down) couldn't guarantee for a losing
    thread of a real race, see `create_booking_request_with_limit`'s
    `_ya_existia` marker. Absent/empty idem_key (older clients, or a
    band-only submit) → no dedup, identical to before."""
    return _idem_answer(b.idem_key, b.slot_medico_id)


def _step_animal(b):
    """A service of a «mascotas» center (Zoonosis) is booked for an ANIMAL of the account, chosen by its
    `animal_id` (animals are added on the account, never typed here). An animal that is already neutered
    is not booked for the castration service — the answer says so and where to go instead — and an
    animal holds one open booking per service. Sets `animal` (the copy the request keeps) or None for
    every other service."""
    from app.modules.turnos import animal_booking
    answer, b.animal = animal_booking.resolve(b)
    return answer


def _step_booking_limit(b):
    """How many appointments of this service the patient may hold at once
    (booking_limits.py): 1 for most specialties, more where a series is the
    normal case (kinesiología). Checked here, on the patient's own POST, and
    never on the panel's — the front desk is not subject to a web guardrail.
    It runs BEFORE taking the slot hold below: refusing after the soft-lock
    would park a slot nobody ends up using. This is a best-effort PRE-check
    (count in its own transaction, same as always) — it saves the common
    case from wasting a slot hold and a referral/AI pass, but it is NOT what
    closes the race between two concurrent POSTs from the same patient:
    that's `create_booking_request_with_limit` below, which counts and
    inserts under one advisory lock (2026-08-05 data-integrity guards,
    docs/roadmap/data-integrity-guards-plan.md #3).
    Sets slot_dia, slot_hora, limite_medico_id, limite_info."""
    from app.modules.turnos import booking_limits
    # Doctor-level `turnos_activos_max` overrides: when the patient picked a
    # concrete slot, the doctor for the limit check is the one who OWNS that
    # slot in the catalog — resolved server-side, never the client-sent
    # slot_medico_id (forgeable, and absent for wizard-picked slots). A slot
    # that resolves to no doctor (service-owned agenda, or unresolvable)
    # falls back to the service-level limit. The client's slot_medico_id only
    # picks among the doctors who really hold the minute (a doctor's own page
    # offers his window, not the union).
    b.slot_dia = (b.body.get("slot_dia") or "").strip() or None
    b.slot_hora = (b.body.get("slot_hora") or "").strip() or None
    b.limite_medico_id = (
        bkr._resolve_slot_doctor(b.servicio_id, b.slot_dia, b.slot_hora, prefer=b.slot_medico_id)
        if (b.slot_dia and b.slot_hora) else b.slot_medico_id)
    if getattr(b, "animal", None):
        # An animal's booking is limited per animal (`_step_animal`), not per person: one person books
        # several animals for the same service.
        from app.cuentas import animals as _animals
        b.limite_info = {"limite": _animals.MAX_ANIMALS, "abiertas": 0}
        return None
    permitido, b.limite_info = booking_limits.check(b.dni, b.servicio_id, b.limite_medico_id)
    if permitido:
        return None
    # Re-check idem_key right before rejecting (2026-08-05 tier 14 fix):
    # under real concurrency, a sibling call with the SAME idem_key can
    # commit its insert in the window between our fast path above and
    # this best-effort count — since idem_key is unique, the ONLY row
    # that can push `abiertas` over the limit right now IS that sibling's
    # (this dni+servicio has no other traffic that idem_key didn't
    # already dedup), so it's always safe to treat a hit here as "that
    # was me" and answer success instead of a false 409.
    answer = _idem_answer(b.idem_key, b.slot_medico_id)
    if answer is not None:
        return answer
    info = b.limite_info
    return 409, _limit_reached_response(
        info.get("limite", 1), info.get("abiertas", 0),
        b.servicio_id, info.get("servicio_nombre"), dni=b.dni)


def _step_age_gate(b):
    """Server-side age gate: the client already validates it (edad.js),
    but an adult can't book pediatrics for themself by sending the POST
    directly. `nacimiento` here is already the FINAL one (account holder
    or dependent — the identity step resolved it)."""
    edad_cfg = (bkr._service_full(b.servicio_id) or {}).get("edad") or {}
    if _out_of_range(_patient_age_years(b.nacimiento), edad_cfg):
        return 400, _age_rejection(edad_cfg)
    return None


def _step_slot_hold(b):
    """Soft-lock of the chosen appointment (2026-07-16, see slot_holds.py):
    the wizard sends slot_dia/slot_hora/hold_token when the patient chose a
    concrete time (band-only still sends nothing here). Taking it is
    attempted BEFORE creating the request — if someone else just grabbed
    it, 409 and nothing gets created; the client picks again without
    losing the rest of the wizard. Sets hold_token and slot_dt (None for a
    band-only request). idem_key, slot_medico_id and slot_dia/slot_hora are
    already parsed by the steps above."""
    b.hold_token = (b.body.get("hold_token") or "").strip() or None
    b.slot_dt = None
    if not (b.slot_dia or b.slot_hora):
        return None
    if not (b.slot_dia and b.slot_hora and bkr._SLOT_DAY_RE.match(b.slot_dia)
            and bkr._SLOT_TIME_RE.match(b.slot_hora)):
        return 400, {"error": i18n.t_or(
            "booking.error.invalid_slot", "slot_dia/slot_hora inválidos",
            i18n.active())}
    b.slot_dt = bkr._slot_dt_art(b.slot_dia, b.slot_hora)
    if b.slot_dt is None:
        return 400, {"error": i18n.t_or(
            "booking.error.invalid_slot", "slot_dia/slot_hora inválidos",
            i18n.active())}
    from app.modules.turnos import booking_horizon
    horizon_error = booking_horizon.check_slot(
        b.servicio_id, b.slot_dia, b.slot_hora, doctor_id=b.limite_medico_id)
    if horizon_error:
        return 409, horizon_error
    try:
        from app.modules.turnos import slot_holds
        # A logged-in patient holds under the account's token, whichever
        # device sends (2026-11-15): the slot the desktop held is the phone's too.
        cuenta = slot_holds.owner_token(bkr._user_dict(b.usuario)) if b.usuario else None
        if cuenta and b.hold_token and b.hold_token != cuenta \
                and not b.hold_token.startswith("acct-"):
            try:
                store.hold_release(b.hold_token)   # its browser hold moves to the account
            except Exception:  # noqa: BLE001 — a leftover loose hold just expires
                pass
        b.hold_token = cuenta or b.hold_token or secrets.token_urlsafe(16)
        tomado = slot_holds.try_take(b.servicio_id, b.slot_dia, b.slot_hora, b.hold_token,
                                     doctor_id=getattr(b, "limite_medico_id", None))
    except Exception:  # noqa: BLE001 — fail CLOSED (2026-08-05 data-integrity
        # guards, plan item 7): a slot_holds/DB hiccup is treated as NOT
        # acquired, never as silent success. Reverts the old "don't block
        # the booking" degrade — that let two patients past the soft-lock
        # at the exact moment a DB blip made the collision more likely,
        # not less; the patient just gets the normal retry solución below.
        tomado = False
    if not tomado:
        # A hold bound to a request is nobody's to retake (db_slots.hold_acquire),
        # so a doubled tap whose sibling committed between the fast path and this
        # take finds its own slot «taken»: idem_key is unique, a hit is that sibling.
        answer = _idem_answer(b.idem_key, b.slot_medico_id)
        if answer is not None:
            return answer
        return 409, {"error": "turno_tomado"}
    return None


def _step_referral(b):
    """Resolve the referral: by token (analyzed earlier) or inline (legacy).
    Sets orden_token, orden_bytes, orden_mime, orden_filename, stored_ai,
    pending_path."""
    b.orden_token = (b.body.get("orden_token") or "").strip() or None
    b.orden_bytes, b.orden_mime, b.orden_filename = None, None, None
    b.stored_ai, b.pending_path, b.pending_ref = None, None, None

    if b.orden_token:
        meta = booking_referrals._load_pending(b.orden_token)
        ref = {"orden_key": (meta or {}).get("orden_key"), "orden_path": (meta or {}).get("orden_path")}
        if meta and referral_storage.present(ref):
            b.pending_ref = ref
            b.pending_path = meta.get("orden_path")
            b.orden_mime = meta.get("orden_mime")
            b.orden_filename = meta.get("orden_filename")
            b.stored_ai = meta.get("ai")
        # expired/nonexistent token -> continue without a referral (doesn't block)
    elif b.body.get("orden"):
        try:
            b.orden_bytes, b.orden_mime, b.orden_filename = booking_referrals._decode_referral(b.body.get("orden"))
        except ValueError as e:
            return 400, {"error": str(e)}
        if len(b.orden_bytes) > bkr.MAX_REFERRAL_BYTES:
            return 413, {"error": i18n.t_or(
                "booking.error.file_too_large", "el archivo es muy pesado",
                i18n.active())}
    return None


def _step_persist(b):
    """Persist the request: count-and-insert ATOMICALLY under an advisory
    lock scoped to (dni, servicio_id) — the real guard against the same
    patient's limit race, and (via idem_key) against a doubled Confirmá tap
    (2026-08-05 data-integrity guards, plan items 3-4). Sets fila and sid."""
    try:
        b.fila = store.create_booking_request_with_limit(
            b.dni, b.nombre, b.apellido, b.nacimiento, b.contacto, b.servicio_id, b.centro_slug,
            b.limite_info.get("limite", 1), orden_mime=b.orden_mime, sexo=b.sexo,
            preferencia_horario=b.preferencia, solicitante_dni=b.solicitante_dni,
            slot_medico_id=b.slot_medico_id, idem_key=b.idem_key, cualquiera=b.cualquiera,
            actor=bkr._patient_actor(b.dni, b.solicitante_dni),
            nota_paciente=None if b.slot_dt is not None else b.nota_paciente,
            # The appointment asked for outlives its hold (rejection and
            # cancellation delete the hold): «Mis solicitudes» still says
            # which one it was (the product owner 26.10).
            turno_pedido=b.slot_dt,
            # Taken and bound to the new request in its own transaction: the
            # account's token is the same on every device, so the loose take
            # of `_step_slot_hold` lets two of them through at once. From here
            # the hold blocks until the appointment's own time (a past slot
            # blocks nothing); approval hands the block to turno_dt, rejection
            # and cancellation free the slot.
            hold=((b.servicio_id, b.slot_dia, b.slot_hora, b.hold_token, b.slot_dt)
                  if b.slot_dt is not None and b.hold_token else None))
    except store.SlotTaken:
        # Another request got this slot between the loose take and this
        # write (the same account from another device, or anyone after the
        # loose hold was moved), or was confirmed on it: nothing was created.
        # (A doubled tap never gets here: the same idem_key is the same
        # patient and service, so it waits on the limit lock and is answered
        # with its sibling's row inside the creation.)
        return 409, {"error": "turno_tomado"}
    except store.LimitReached as e:
        # Lost the race the best-effort check above missed: a sibling
        # request from the SAME patient took the last slot in the window
        # between that check and this atomic insert. Nothing was created —
        # release the slot hold this call took, since nothing will use it:
        # that slot's only, the account's other device may have moved on.
        if b.slot_dt is not None and b.hold_token:
            try:
                store.hold_release(b.hold_token, slot=(b.servicio_id, b.slot_dia, b.slot_hora))
            except Exception:  # noqa: BLE001
                pass
        # Belt-and-suspenders idem_key re-check (2026-08-05 tier 14 fix): the
        # lock-scoped re-check inside `create_booking_request_with_limit`
        # already makes THIS exception impossible for our own idem_key's
        # row, but a stray retry-of-the-retry landing here anyway should
        # still resolve to success rather than a false 409, same rule as the
        # other two idem_key checks above.
        answer = _idem_answer(b.idem_key, b.slot_medico_id)
        if answer is not None:
            return answer
        return 409, _limit_reached_response(
            e.limite, e.abiertas, b.servicio_id, b.limite_info.get("servicio_nombre"), dni=b.dni)
    b.sid = b.fila["id"]
    # `_ya_existia` (2026-08-05 tier 14 fix) is the RELIABLE signal, set by
    # `create_booking_request_with_limit` itself, for "this call fetched a
    # row that already existed" vs "this call's own INSERT won" — status
    # alone can't tell them apart: a losing thread of a real concurrent race
    # gets back the winner's row, and on a service without auto_confirmar
    # that row is STILL 'pendiente', identical to what a fresh insert looks
    # like (the old `fila.get("estado") != "pendiente"` heuristic missed
    # exactly this: a losing thread would fall through and re-run the rest
    # of `_create` — referral file move, AI pass, notification — on the
    # SAME row a second time).
    if b.idem_key is not None and bool(b.fila.get("_ya_existia")):
        # Confirmá idempotency (plan item 4): a doubled tap or a
        # post-timeout retry landed on a request that already finished
        # processing (referral, AI, auto-confirmation, notification) —
        # report its CURRENT state as success, with none of that repeated.
        return 200, _respuesta_idem_existente(b.fila, b.slot_medico_id)
    _bind_case_chat(b)
    return None


def _step_animal_attach(b):
    """The animal's copy goes onto the saved request. The request stands whatever happens here: a failed
    write is one line in the log, the desk still sees the booking (without the animal's line)."""
    if not b.animal:
        return None
    try:
        from app.core import db_chat
        db_chat.animal_set(b.sid, b.animal)
    except Exception as exc:  # noqa: BLE001
        _lost_after_save("animal_set", b, log_pii.exc(exc))
    return None


def _bind_case_chat(b):
    """«Contanos tu caso» chat → this new request (intake hook; module off
    or a failure → the request stands with its `caso` text alone). Only a
    request that holds no slot carries a case, same as its note."""
    if not b.caso_chat or b.slot_dt is not None:
        return
    try:
        from app.core import app_modules
        app_modules.hooks.call("case_chat_bind", b.caso_chat, b.sid, b.u)
    except Exception:  # noqa: BLE001 — the request was ALREADY created
        pass


def _step_referral_file(b):
    """Put the referral file where the request owns it, in core/file_store under `ordenes/<id>.<ext>`:
    the pending one moved to its final key, or the inline bytes. Sets orden_key and, with the local
    volume, orden_path (the same file)."""
    sid = b.sid
    b.orden_path, b.orden_key = None, None
    data = None
    if b.pending_ref:  # move the pending file to its final key
        try:
            data = referral_storage.read(b.pending_ref)
            if data is None:
                raise FileNotFoundError("the pending order file is gone")
        except OSError as exc:
            data = None
            _lost_after_save("la orden no se pudo guardar", b, log_pii.exc(exc))
            launch_signals.handled("booking_referral_failed")
    elif b.orden_bytes is not None:  # inline (legacy/tests)
        data = b.orden_bytes
    if data is not None:
        try:
            key = referral_storage.final_key(
                sid, booking_referrals._ext_for(b.orden_bytes, b.orden_mime, b.orden_filename))
            referral_storage.put(key, data, b.orden_mime)
            b.orden_key, b.orden_path = key, referral_storage.local_path(key)
        except (OSError, ValueError) as exc:  # ValueError: an id that makes no key — never without an answer
            _lost_after_save("la orden no se pudo guardar", b, log_pii.exc(exc))
            launch_signals.handled("booking_referral_failed")
    if b.pending_ref:
        if b.orden_key:
            try:
                referral_storage.delete(b.pending_ref)
            except OSError:
                pass  # the pending file expires with its token (48 h)
        booking_referrals._discard_pending_meta(b.orden_token)
    if b.orden_key:
        try:
            store.set_referral(sid, b.orden_path, b.orden_mime, orden_key=b.orden_key)
        except Exception as exc:  # noqa: BLE001 — the request was ALREADY created, don't break here
            _lost_after_save("la orden no quedo atada a la solicitud", b, log_pii.exc(exc))
            launch_signals.handled("booking_referral_failed")
        else:
            booking_referrals.ask_mask({"id": sid, "orden_mime": b.orden_mime})  # the staff switch finds it ready
    return None


def _jobs_queued():
    from app.core import jobs
    return jobs.queued_mode()


def _step_analysis(b):
    """ai_json: reuse the saved analysis, or run 3 passes inline. Sets ai_json."""
    solicitud = {"dni": b.dni, "nombre": b.nombre, "apellido": b.apellido,
                 "servicio_id": b.servicio_id,
                 "especialidad": bkr._service_name(b.servicio_id),
                 "filename": b.orden_filename}
    if b.stored_ai is not None:
        # The token was created before login and didn't yet know the account
        # holder. Reconciling NOW avoids "Looks correct" against a
        # DNI/name that's visibly someone else's in the admin queue.
        b.ai_json = ai_referral.reconcile_with_request(b.stored_ai, solicitud)
    elif _jobs_queued():
        # Where the heavy-queue worker runs the reading is never done in the request (owner 2026-11-30):
        # the request enters the queue «to be read» and the reprocess reads it (from the content cache
        # when the upload's own job already did).
        b.ai_json = ai_referral.pending_ai_3pass()
    else:
        with referral_storage.local_copy({"orden_key": b.orden_key, "orden_path": b.orden_path}) as readable:
            b.ai_json = ai_referral.analyze_referral_3pass(readable, b.orden_mime, solicitud)
    try:
        store.save_ai(b.sid, b.ai_json)
    except store.DbUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 — the request was ALREADY created, don't break here
        _lost_after_save("la lectura de la orden no quedo guardada", b, log_pii.exc(exc))
        launch_signals.handled("booking_ai_save_failed")
    return None


def _step_auto_confirmation(b):
    """Automatic confirmation (hospital meeting 2026-07-24): a `solicitud`
    mode service with auto_confirmar (e.g. health check) skips the queue —
    the chosen appointment gets approved instantly. Requires a CONCRETE
    time (the soft-lock above already guaranteed it was free); with
    band-only it stays pending as always (someone still has to set the
    time). The email sent is the appointment-confirmed one, not "we
    received your request". If approval fails, the request stays
    pending — it's never lost.
    Same-day openings confirm themselves by definition: the listing opens
    today and the person goes today — there's no window for anyone to
    review it (the reference-deployment counterpart, 2026-07-24: "yo sé que voy a ir y ya lo saco,
    pero ese día" — I know I'm going and I'll just take it, same day).
    That's why it doesn't also need to be marked "confirmed by the
    hospital"."""
    sid, ai_json = b.sid, b.ai_json
    if not (b.allow_auto_confirmation and b.slot_dt is not None
            and _confirms_itself(bkr._service_full(b.servicio_id) or {})):
        return None
    try:
        from app.modules.turnos import slot_holds
        # The doctor of the slot the patient picked goes onto the turno
        # (the reference-deployment counterpart, 2026-10-24: a self-booked Cirugía turno appeared in
        # «Sin médico asignado» though she had chosen the doctor's slot).
        auto_medico, auto_medico_id = _auto_confirm_doctor(b.servicio_id, b.limite_medico_id)
        if not (auto_medico or auto_medico_id) and _owner_expected(b.servicio_id):
            # No agenda holds the minute: confirming it would leave a confirmed
            # turno nobody owns (salud, 2026-12-01). The desk gets the request
            # and names the doctor, as for any request that needs a person.
            return None
        booking_decisions._persist_approval(sid, b.slot_dt, medico=auto_medico, medico_id=auto_medico_id,
                          resuelta_por="auto:web", slot_capacity=slot_holds.capacity_at(b.servicio_id, b.slot_dt))
        out = {"ok": True, "id": sid, "estado": "aprobada",
               "turno_dt": b.slot_dt.isoformat(), "ai": ai_json}
        # The receipt names the doctor «Mis turnos» will name for this same
        # turno (usability round 3, J33: the receipt said the center assigns
        # one while the list already showed who).
        _name_assigned_doctor(out, {"medico_asignado": auto_medico})
        # Approved: the doctor just put onto the turno decides the interview
        # offer, the same one its confirmation email asks about.
        return 200, _with_interview(out, sid, auto_medico_id)
    except (store.AlreadyProcessed, store.SlotConflict):
        # A concurrent duplicate of THIS exact request (same idem_key,
        # near-simultaneous retry) got approved — or lost the slot race —
        # first. Report its real current state instead of silently
        # mis-reporting "pendiente" and sending a second notification below.
        try:
            actual = store.get_booking_request(sid) or b.fila
        except Exception:  # noqa: BLE001 — worst case, report the pre-conflict row
            actual = b.fila
        out = {"ok": True, "id": sid, "estado": actual.get("estado") or "pendiente",
               "ai": ai_json}
        if actual.get("estado") == "aprobada" and actual.get("turno_dt"):
            out["turno_dt"] = bkr._iso_art(actual["turno_dt"])
        _name_assigned_doctor(out, actual)
        return 200, _with_interview(out, sid, b.slot_medico_id)
    except Exception:  # noqa: BLE001 — falls back to the normal pending path
        return None


def _answer_pending(b):
    """The request stays pending: tell the desk (never breaks the booking —
    it was ALREADY created) and answer 200."""
    try:
        from app.notifications import send as notifications
        notifications.notify_received(
            {"id": b.sid, "nombre": b.nombre, "apellido": b.apellido, "dni": b.dni,
             "solicitante_dni": b.solicitante_dni, "servicio_id": b.servicio_id,
             "centro_slug": b.centro_slug, "preferencia_horario": b.preferencia,
             "medico_asignado_id": b.slot_medico_id, "ai_json": b.ai_json},
            None)
    except Exception:  # noqa: BLE001 — the request was ALREADY created, never break here
        pass

    out = {"ok": True, "id": b.sid, "estado": "pendiente", "ai": b.ai_json}
    return 200, _with_interview(out, b.sid, b.slot_medico_id)


# What create_request runs, in order: each step reads and sets fields of the
# shared state and returns None to go on, or the (status, body) that ends
# the call. The answers and writes are pinned by test_create_request_steps.
_CREATE_STEPS = (
    _step_identity, _step_no_show, _step_fields, _step_idem_fast_path, _step_animal,
    _step_booking_limit, _step_age_gate, _step_slot_hold, _step_referral,
    _step_persist, _step_animal_attach, _step_referral_file, _step_analysis,
    _step_auto_confirmation,
)


def create_request(usuario, body, *, allow_auto_confirmation=True):
    """Create a patient's booking from an already-resolved identity and body.

    This is the canonical transport-free operation used by the patient API,
    chat, WhatsApp and MCP. Notification links use the installation's pinned
    base URL; no HTTP request or handler-shaped object crosses this boundary.
    """
    state = SimpleNamespace(usuario=usuario, body=body,
                            allow_auto_confirmation=allow_auto_confirmation)
    answer = None
    for step in _CREATE_STEPS:
        answer = step(state)
        if answer is not None:
            break
    if answer is None:
        answer = _answer_pending(state)
    return _with_channels(answer)


def _with_channels(answer):
    """Where the confirmation reaches the person (`avisos`: "email", "whatsapp"), from the same
    rule the notices use (`send.move_channels`), so the success page names only a channel that
    will actually write — WhatsApp notices are off unless the installation turns them on (round
    7z, 72). Unknown -> the field is left out and the page keeps its own wording."""
    status, payload = answer
    if status != 200 or not isinstance(payload, dict) or payload.get("ok") is False or not payload.get("id"):
        return answer
    try:
        from app.notifications import send as notifications
        row = store.get_booking_request(payload["id"])
        if row:
            payload["avisos"] = notifications.move_channels(row)
    except Exception:  # noqa: BLE001 — the booking persisted; the page falls back to its wording
        pass
    return answer


def _confirms_itself(servicio):
    """Whether a turno of this service confirms itself on sending: the
    service says so (`auto_confirmar`), or it is a same-day opening, where
    nobody is left to review it. The ONE rule the confirmation
    (`_step_auto_confirmation`) and the hold's name (`confirming_doctor`)
    both ask, so Confirmá never names someone the confirmation would not
    put on the turno (code review of usability round 22); the rule itself is
    `site_availability.confirms_itself`, which the page's sign reads too
    (code review of usability round 36, finding 5)."""
    from app.patient_web import site_availability
    return site_availability.confirms_itself(servicio or {})


def confirming_doctor(servicio_id, slot_dia, slot_hora, prefer=None, servicio=None):
    """{"id", "nombre"} of the doctor a turno of this service at (dia, hora)
    will carry when it confirms itself on sending, or None. «Confirmá tu
    solicitud» names that person through the slot hold, and the receipt then
    names the one the confirmation put on the turno: both come out of the
    same `_resolve_slot_doctor` → `_auto_confirm_doctor`, so the two screens
    cannot disagree (usability round 22, J6). A request the desk reviews
    names nobody here: the desk may assign anyone, and Confirmá keeps saying
    the center assigns one. `servicio`: the service record the caller
    already loaded (the slot hold has it), else it is read here — once, and
    handed to both resolutions."""
    if servicio is None:
        servicio = bkr._service_full(servicio_id) or {}
    if not _confirms_itself(servicio):
        return None
    nombre, medico_id = _auto_confirm_doctor(
        servicio_id,
        bkr._resolve_slot_doctor(servicio_id, slot_dia, slot_hora, prefer=prefer, servicio=servicio),
        servicio=servicio)
    nombre = format.person_name(nombre)
    return {"id": medico_id, "nombre": nombre} if medico_id and nombre else None


def _owner_expected(servicio_id):
    """Whether a turno of this service must name a doctor: it confirms itself
    by `auto_confirmar`, its minutes come out of its doctors' agendas (no clock
    of its own), it is not lab work, and it has doctors in its pool."""
    try:
        from app.modules.turnos import schedule_policy
        from app.patient_web import catalog
        servicio = bkr._service_full(servicio_id) or {}
        if not servicio.get("auto_confirmar") or bkr._is_lab(servicio) \
                or schedule_policy.has_schedule(servicio):
            return False
        return bool(bkr._doctor_pool(servicio, catalog.doctors() or []))
    except Exception:  # noqa: BLE001 — unreadable catalog: confirm as before
        return False


def _auto_confirm_doctor(servicio_id, medico_id, servicio=None):
    """(name, id) of the catalog doctor an automatically confirmed web turno
    belongs to, or (None, None). `medico_id` is the slot's owner resolved on
    the server (else the id the wizard sent, which is forgeable): either way
    it only counts when that doctor is in the service's pool — the same rule
    the desk's approval verifies (`_doctor_pool`) — so a crafted id never puts
    a doctor of another specialty on a turno. Lab work has no doctor.
    `servicio`: the service record when the caller already has it."""
    if not medico_id:
        return None, None
    try:
        from app.patient_web import catalog
        if servicio is None:
            servicio = bkr._service_full(servicio_id)
        if not servicio or bkr._is_lab(servicio):
            return None, None
        medico = catalog.doctor_by_id(medico_id)
        if not medico or not bkr._doctor_pool(servicio, [medico]):
            return None, None
        return str(medico.get("nombre") or "") or None, str(medico["id"])
    except Exception:  # noqa: BLE001 — an unresolved doctor never blocks the confirmation
        return None, None
