"""booking_decisions.py — what the desk decides on a request: approve (with its HSI push), assign, reject,
correct a field the AI read, complete the patient's data, cancel from the desk, restore a cancelled
appointment and mark attendance.

Split out of booking_requests.py (TASK-60, 2026-11-06). `_persist_approval` is also the patient's
auto-confirmation (booking_create) and the panel's appointment moves (admin_appointments). The row shape, the
catalog and the settings stay in booking_requests.py and are called as `bkr.<name>` at call time, so a test
that patches them there still reaches this module.
"""

import re
import copy
import secrets
from datetime import date, datetime, timezone

from app.modules.turnos import booking_requests_store as store
from app.ai import ai_referral
from app.auth import admin_auth
from app.core import clock, db_slots, i18n, tz
from app.modules.turnos import booking_requests as bkr
from app.modules.turnos import booking_capacity
from app.modules.turnos import booking_patient


class OverbookingPolicyDenied(Exception):
    """A shared staff path attempted a disabled/malformed percentage policy."""


# ---- POST /api/admin/requests/<id>/approve ------------------------------------

def _approve_core(identity, row, sid, body, handler=None):
    """POST /api/admin/requests/<id>/approve — pure domain function behind
    the native endpoint (native-migration campaign, W2d follow-up on family
    F7's deliberately-deferred CAS action rows). Typed `identity`/`row`
    (already resolved by the caller via `_staff_row_or_error`) and
    `sid`/`body` (already parsed) in, `(status, payload)` out — EXACTLY the
    same validation order and the same `store.AlreadyProcessed`/
    `store.SlotConflict` CAS handling `_approve` always had, only moved
    verbatim behind this typed boundary; zero change to the compare-and-swap
    semantics `test_integrity_races.py` exercises. `handler` is forwarded
    ONLY to `_persist_approval()` -> `notifications.notify_approved()`
    (best-effort email; already swallows every exception) — never
    read/written here directly, same contract `cancel_request`/
    `_reschedule_core` already established for this pattern."""
    turno_raw = (body.get("turno_dt") or "").strip()
    if not turno_raw:
        return 400, {"error": i18n.t_or("admin.srv.approve.falta_turno", "falta turno_dt", i18n.active())}
    try:
        turno_dt = datetime.fromisoformat(turno_raw.replace("Z", "+00:00"))
    except ValueError:
        return 400, {"error": i18n.t_or("admin.srv.approve.turno_invalido", "turno_dt inválido (usar ISO 8601)", i18n.active())}

    # Operator reassignment (optional): a different service and/or doctor.
    # The override is applied BEFORE the push to HSI so the appointment
    # lands in the correct specialty.
    servicio_id = (body.get("servicio_id") or "").strip() or None
    # The desk always sends the service it shows: an unreadable catalog keeps
    # approving the request's own service as before, and only a «Derivar a»
    # another one waits for the catalog (a retry phrase, not «inválido»).
    if servicio_id and bkr._services() is None:
        if servicio_id != row.get("servicio_id"):
            return 503, {"error": i18n.t_or(
                "booking.error.catalog_unavailable",
                "No pudimos consultar los servicios en este momento. Probá de nuevo en unos minutos.",
                i18n.active())}
    elif servicio_id and not bkr._service_valid(servicio_id):
        return 400, {"error": i18n.t_or("admin.srv.approve.servicio_invalido", "servicio_id inválido", i18n.active())}
    medico = (body.get("medico") or "").strip() or None

    centro_slug = None
    if servicio_id and servicio_id != row.get("servicio_id"):
        row = dict(row)
        row["servicio_id"] = servicio_id
        # The appointment is where the service is: a «Derivar a» a service of
        # another center moves the request there too, or the email, the
        # account and the day queue would send the patient to the old place.
        centro_slug = str((bkr._service_full(servicio_id) or {}).get("centro") or "").strip() or None
        if centro_slug:
            row["centro_slug"] = centro_slug
    else:
        servicio_id = None   # no change → don't touch the column

    # Lab work has no doctor (the product owner, 2026-07-19): if the body carries one
    # anyway (old UI, manual client) it's silently ignored instead of
    # rejecting the approval — the servicio_id already considered is the
    # (possibly reassigned) one from `row`.
    if medico and bkr._is_lab(bkr._service_full(row.get("servicio_id"))):
        medico = None

    # Nunca un médico de otra especialidad (2026-10-23, ver _doctor_pool): el
    # nombrado tiene que estar en el pool del servicio que SE APRUEBA (el
    # derivado, si hubo derivación). El sugerido al paciente ya sale de ese
    # pool. Sin médico se sigue aprobando «a asignar», como siempre.
    if medico and bkr._doctor_serves_service(medico, bkr._service_full(row.get("servicio_id"))) is False:
        return 409, {"error": "medico_no_atiende_servicio"}
    # Approving «a asignar» must not keep a doctor of ANOTHER service that was
    # saved earlier (`/assign` runs against the service before a «Derivar a»,
    # so it cannot check): the approval's UPDATE keeps what the row had.
    if not medico:
        guardado = (row.get("medico_asignado") or "").strip()
        if guardado and bkr._doctor_serves_service(guardado, bkr._service_full(row.get("servicio_id"))) is False:
            store.assign_pending_booking_request(sid, None, None)

    # The catalog id is the doctor's identity (2026-10-23): the busy checks
    # below compare by it, and _persist_approval writes name+id as ONE pair
    # (doctor_appointments.resolve_pair). A name that resolves to no single
    # catalog doctor keeps medico_id None — never blocks the approval.
    medico_id = None
    if medico:
        try:
            from app.modules.turnos import doctor_appointments
            medico_id = doctor_appointments.resolve_doctor_id(medico)
        except Exception:  # noqa: BLE001
            medico_id = None

    sobreturno_raw = body.get("sobreturno", False)
    if not isinstance(sobreturno_raw, bool):
        return 400, {"error": "sobreturno_invalido"}
    sobreturno = sobreturno_raw
    ocupado = bool(medico and booking_capacity._doctor_appointment_busy(medico, turno_dt, sid, medico_id=medico_id))
    ocupado_en_centro = bool(medico and booking_capacity._doctor_appointment_busy(
        medico, turno_dt, sid, center_slug=row.get("centro_slug"), medico_id=medico_id))
    if sobreturno and not ocupado_en_centro:
        return 409, {"error": "sobreturno_requiere_turno_previo"}
    if medico:
        _, motivo_horario = booking_capacity._doctor_appointment_in_schedule(medico, turno_dt, row)
        if motivo_horario:
            return 409, {"error": motivo_horario}
    # A same-doctor/same-minute collision is always a 409 unless staff makes
    # the exceptional action explicit AND the selected doctor's own agenda
    # grants a remaining sobreturno at that time. The public web never sees
    # this capacity; it only exists in the operator approval route.
    if ocupado and not sobreturno:
        return 409, {"error": "turno_medico_tomado"}
    overbooking_policy = None
    if sobreturno:
        permitido, motivo = booking_capacity._overbooking_allowed(medico, turno_dt, row, sid)
        if not permitido:
            return 409, {"error": motivo or "sobreturno_no_habilitado"}

    try:
        updated = _persist_approval(sid, turno_dt, servicio_id=servicio_id,
                                        centro_slug=centro_slug,
                                        medico=medico, medico_id=medico_id,
                                        resuelta_por=identity.get("usuario"),
                                        sobreturno=sobreturno, handler=handler)
    except store.AlreadyProcessed:
        # Status-CAS lost (2026-08-05 data-integrity guards, plan item 1):
        # another approve/reject already resolved this exact row — two
        # clicks on "Aprobar" in two tabs, or the queue and the panel both
        # landing on it at once. Zero side effects: `approve`'s UPDATE
        # never matched a row, so nothing to undo.
        return 409, {"error": i18n.t_or(
            "admin.srv.request.ya_resuelta", "La solicitud ya fue resuelta.",
            i18n.active())}
    except store.SlotConflict:
        # The pre-check above (`_doctor_appointment_busy`) is UX only — this
        # is the real guard: another approval won this exact (médico,
        # horario) in the same instant. Same surface the pre-check already
        # uses, so the operator sees one consistent message either way.
        return 409, {"error": "turno_medico_tomado"}
    except store.OverbookingCapacityReached:
        return 409, {"error": "sobreturno_cupo_agotado"}
    except OverbookingPolicyDenied:
        return 409, {"error": "sobreturno_no_configurado"}
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated)}


def _assign_core(identity, row, sid, read_body):
    """POST /api/admin/requests/<id>/assign — pure domain function (see
    `_approve_core`'s docstring for the campaign/CAS-preservation context).
    Typed `identity`/`row`/`sid` in, plus `read_body` (a zero-arg callable
    that parses the JSON body — kept as a callable, NOT a pre-parsed dict,
    same reason `_reschedule_core` keeps it a callable: the already-resolved
    409 below must fire BEFORE any body parsing is attempted, exactly as
    the retired `handle()`'s dispatch order did). `(status, payload)` out."""
    # A confirmed turno with no doctor can be given one (2026-12-01); one that already has a doctor,
    # or any other resolved state, is answered before the body is read.
    aprobada = row.get("estado") == "aprobada"
    if aprobada and (row.get("medico_asignado") or row.get("medico_asignado_id")):
        return 409, {"error": i18n.t_or("admin.srv.assign.ya_tiene_medico", "El turno ya tiene médico.", i18n.active())}
    if row.get("estado") != "pendiente" and not aprobada:
        return 409, {"error": i18n.t_or("admin.srv.request.ya_resuelta", "La solicitud ya fue resuelta.", i18n.active())}
    try:
        body = read_body()
    except Exception as exc:  # noqa: BLE001
        return 400, {"error": i18n.t_or("admin.srv.error.json_invalido", "JSON inválido: {motivo}", i18n.active(), motivo=exc)}
    medico_id = str((body or {}).get("medico_id") or "").strip()
    medico_nombre = str((body or {}).get("medico") or "").strip()
    try:
        from app.patient_web import catalog
        medico = next((m for m in catalog.doctors()
                       if not m.get("_borrado")
                       and ((medico_id and str(m.get("id") or "") == medico_id)
                            or (medico_nombre and str(m.get("nombre") or "") == medico_nombre))),
                      None)
    except Exception:  # noqa: BLE001
        medico = None
    if not medico:
        return 400, {"error": i18n.t_or("admin.srv.assign.medico_invalido", "Médico inválido.", i18n.active())}
    resolved_medico_id = str(medico.get("id") or "").strip()
    if aprobada:
        servicio = bkr._service_full(row.get("servicio_id"))
        if bkr._doctor_serves_service(str(medico.get("nombre") or ""), servicio) is False:
            return 409, {"error": "medico_no_atiende_servicio"}
        turno_dt = row.get("turno_dt")
        if turno_dt and not row.get("sobreturno") and booking_capacity._doctor_appointment_busy(
                str(medico.get("nombre") or ""), turno_dt, sid, medico_id=resolved_medico_id):
            return 409, {"error": "turno_medico_tomado"}
    # The assignment makes the patient the doctor's (access_log.may_see): leave the row first, and assign
    # nothing when it cannot be written (security review 2026-11, M-2).
    from app.core import access_log
    try:
        access_log.record(identity, "edicion", row.get("dni"), target_id="assign:%s" % sid)
    except access_log.AccessLogUnavailable as exc:
        status, payload = access_log.error_body(exc)
        return status, payload
    except access_log.AccessLogFailed:
        return 500, {"error": "registro_de_accesos"}
    if aprobada:
        updated = store.assign_approved_without_doctor(
            sid, str(medico.get("nombre") or ""), resolved_medico_id,
            "mesa:" + str((identity or {}).get("usuario") or "admin"))
        if not updated:
            return 409, {"error": i18n.t_or("admin.srv.assign.ya_tiene_medico", "El turno ya tiene médico.", i18n.active())}
        _requeue_hsi_create(updated)
        return 200, {"ok": True, "solicitud": bkr._admin_row(updated)}
    updated = store.assign_pending_booking_request(
        sid, str(medico.get("nombre") or ""), resolved_medico_id)
    if not updated:
        return 409, {"error": i18n.t_or("admin.srv.request.ya_resuelta", "La solicitud ya fue resuelta.", i18n.active())}
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated)}


def _assign_options_core(identity, row, sid):
    """GET /api/admin/requests/<id>/assign-options — the doctors the desk may name on a confirmed turno
    that has none: those of its service, the ones whose hours hold that minute first, then the rest
    (2026-12-01). A turno that is not confirmed-ahead-and-doctorless has nothing to offer: 409."""
    turno_dt = row.get("turno_dt")
    if row.get("estado") != "aprobada" or row.get("medico_asignado") or row.get("medico_asignado_id") or not turno_dt:
        return 409, {"error": i18n.t_or("admin.srv.assign.ya_tiene_medico", "El turno ya tiene médico.", i18n.active())}
    try:
        from datetime import datetime
        from app.patient_web import catalog
        when = turno_dt if isinstance(turno_dt, datetime) else datetime.fromisoformat(str(turno_dt))
        servicio = bkr._service_full(row.get("servicio_id"))
        pool = bkr._doctor_pool(servicio, [m for m in (catalog.doctors() or [])
                                           if isinstance(m, dict) and not m.get("_borrado") and m.get("nombre")])
    except Exception:  # noqa: BLE001 — no catalog or an unreadable minute: nobody to offer
        return 200, {"ok": True, "medicos": []}
    out = []
    for m in pool:
        nombre, mid = str(m.get("nombre") or ""), str(m.get("id") or "")
        try:
            ventana, _ = booking_capacity._doctor_appointment_in_schedule(nombre, when, row, mid or None, staff_capacity=True)
        except Exception:  # noqa: BLE001
            ventana = None
        out.append({"id": mid, "nombre": nombre, "cubre": bool(ventana)})
    out.sort(key=lambda x: (not x["cubre"], x["nombre"].lower()))
    return 200, {"ok": True, "medicos": out}


def _requeue_hsi_create(updated):
    """A confirmed turno that was never pushed to HSI carries its doctor in the create it still has to
    send: queue it again (an unsettled create is returned as is). One already linked keeps the
    professional HSI knows; changing that is a different operation. Never breaks the assignment."""
    if updated.get("hsi_appointment_id") or not bkr._emr_sync_enabled() or not (updated.get("dni") or "").strip():
        return
    try:
        from app.modules.turnos import hsi_journal
        intent = hsi_journal.enqueue_appointment(updated)
        if intent:
            hsi_journal.replay_item(intent["id"])
    except Exception:  # noqa: BLE001 — the doctor is saved; the resync picks the turno up
        pass


def _owner_of_minute(fila, servicio_id, turno_dt):
    """(name, id) of the doctor whose agenda holds the approved minute, when
    the approval names nobody and the request carries nobody yet; else
    (None, None). A confirmed turno never has an owner-less minute the
    catalog can name (the reception, 2026-12-01: a confirmed Ginecología turno
    that showed no doctor — the desk approved a «Contanos tu caso» request
    without picking one). A minute no agenda holds (or a service with its own
    clock, or lab work) stays without a doctor: the card says so."""
    if (fila.get("medico_asignado") or fila.get("medico_asignado_id")
            or fila.get("assigned_doctor") or fila.get("assigned_doctor_id")
            or fila.get("slot_medico_id") or fila.get("slot_doctor_id")):
        return None, None
    try:
        from app.modules.turnos import booking_create
        sid_servicio = servicio_id or fila.get("servicio_id")
        local = turno_dt.astimezone(tz.tzinfo()) if turno_dt.tzinfo else turno_dt
        owner = bkr._resolve_slot_doctor(
            sid_servicio, local.strftime("%Y-%m-%d"), local.strftime("%H:%M"), live=False)
        return booking_create._auto_confirm_doctor(sid_servicio, owner)
    except Exception:  # noqa: BLE001 — an unresolved owner never blocks the approval
        return None, None


def _slot_capacity(servicio_id, turno_dt):
    """The `slot_capacity` of a doctor-less web approval: how many doctors of the service offer the
    minute (`slot_holds.capacity_at`) — one turno each, so the minute stays bookable while one is free."""
    from app.modules.turnos import slot_holds
    return slot_holds.capacity_at(servicio_id, turno_dt)


def _persist_approval(sid, turno_dt, servicio_id=None, medico=None,
                          medico_id=None, resuelta_por=None, sobreturno=False,
                          overbooking_policy=None, handler=None, slot_capacity=None,
                          centro_slug=None, restaurar=False):
    """Shared approval core (validations ALREADY done by the caller):
    persist + enqueue HSI + release the hold + email. Used by `_approve`
    (operator) and `_create`'s automatic confirmation (auto_confirmar,
    2026-07-24 hospital meeting). `slot_capacity` is passed only by the web
    auto-confirmation: the atomic twin of `slot_holds.try_take`'s "already
    approved" check (see the store's `_enforce_slot_capacity`), and by the
    desk's «Restaurar» of a doctor-less appointment. `restaurar` approves a
    CANCELLED row back (`_desk_restore_core`). Returns the final row."""
    fila_previa = store.get_booking_request(sid) or {}
    if medico or medico_id:
        # Nombre e id juntos (2026-10-23): id + nombre del catálogo, o el
        # nombre tal cual con id None — nunca el id de otro médico.
        try:
            from app.modules.turnos import doctor_appointments
            medico, medico_id = doctor_appointments.resolve_pair(medico, medico_id)
        except Exception:  # noqa: BLE001 — legacy free-text clinician remains valid
            medico_id = None
    if not (medico or medico_id):
        medico, medico_id = _owner_of_minute(fila_previa, servicio_id, turno_dt)
    # All staff paths converge here (queue approval and desk-created
    # appointments).  Deriving here prevents a caller from skipping the
    # band-level atomic policy by merely omitting an optional argument.
    if sobreturno and medico:
        franja, _ = booking_capacity._doctor_appointment_in_schedule(medico, turno_dt, fila_previa, medico_id, staff_capacity=True)
        overbooking_policy = (booking_capacity._percentage_overbooking_policy(
            medico, turno_dt, franja, fila_previa, medico_id) if franja else None)
        if overbooking_policy is False or not franja:
            raise OverbookingPolicyDenied("sobreturno_no_configurado")
        if overbooking_policy:
            # The store receives only the database contract; this identity is
            # for the read-side preflight and should never become a new DB API.
            overbooking_policy = dict(overbooking_policy)
            overbooking_policy.pop("_overbooking_doctor_id", None)
    # Only the restore passes the flag: test fakes of `store.approve` keep their signature.
    restaurar_kw = {"restaurar": True} if restaurar else {}
    if not bkr._emr_sync_enabled(centro_slug or fila_previa.get("centro_slug")) or not (fila_previa.get("dni") or "").strip():
        # A local-only installation deliberately has no clinical EMR handoff.
        # Keep its explicit state rather than manufacturing retry work.
        # No DNI also means no handoff is possible: an appointment loaded
        # with only a note (front desk, 2026-07-27) has no patient to send
        # to HSI, and enqueueing it would leave an eternal retry. It's
        # marked 'skip', which is the truth — it wasn't attempted — instead
        # of 'error', which would invite a retry.
        updated = store.approve(sid, turno_dt, {"estado": "skip"},
                             servicio_id=servicio_id, centro_slug=centro_slug,
                             medico_asignado=medico, medico_asignado_id=medico_id,
                             resuelta_por=resuelta_por, sobreturno=sobreturno,
                             slot_capacity=slot_capacity, **restaurar_kw,
                             **(overbooking_policy or {}))
    else:
        # Persist the local decision as pending before enqueueing or attempting
        # any HSI network I/O.  If this process dies before enqueue, startup
        # backfill deterministically adopts the pending approved row.
        updated = store.approve(sid, turno_dt, {"estado": "pendiente"},
                             servicio_id=servicio_id, centro_slug=centro_slug,
                             medico_asignado=medico, medico_asignado_id=medico_id,
                             resuelta_por=resuelta_por, sobreturno=sobreturno,
                             slot_capacity=slot_capacity, **restaurar_kw,
                             **(overbooking_policy or {}))
        try:
            from app.modules.turnos import hsi_journal
            intent = hsi_journal.enqueue_appointment(updated)
            if intent:
                # Claim this exact item before replaying: it records sending,
                # attempts, and a lease before the first external call. Where
                # the heavy worker runs, its job makes the attempt.
                hsi_journal.first_attempt(intent["id"])
            updated = store.get_booking_request(sid) or updated
        except Exception:  # noqa: BLE001 — pending local decision stays visible
            updated = store.get_booking_request(sid) or updated
    try:
        # The approved request's turno_dt takes over the block (see
        # slot_holds.taken) — the soft-lock hold that held it is no longer needed.
        store.holds_release_booking_request(sid)
    except Exception:  # noqa: BLE001 — the approve ALREADY persisted, never break here
        pass
    try:
        from app.notifications import send as notifications
        notifications.notify_approved(updated, handler)
    except Exception:  # noqa: BLE001 — the approve ALREADY persisted, never break here
        pass
    return updated


def _mark_attendance_core(identity, sid, read_body):
    """Pure domain function behind `_mark_attendance` (see that function's
    own docstring for the full behavior — unchanged verbatim here). Typed
    `identity` (already resolved by the caller — admin/operador/medico/
    admisionista, per `admin_auth.require_admin(permitir_medico=True,
    permitir_admisionista=True)`) and `sid` in, plus `read_body` (a zero-arg
    callable — same reason `_assign_core` keeps it a callable: the
    medico-ownership and centro-scope checks below must run BEFORE any body
    parsing is attempted. `(status, payload)` out."""
    if identity.get("rol") == "medico":
        from app.modules.turnos import doctor_appointments
        medico_id = store.operator_doctor_id(identity["usuario"])
        row_actual = store.get_booking_request(sid) if medico_id else None
        medico = doctor_appointments.doctor_of(medico_id) if medico_id else None
        if (not medico_id or not row_actual
                or not doctor_appointments._belongs_to(row_actual, medico_id, (medico or {}).get("nombre") or "")):
            return 404, {"error": i18n.t_or("admin.srv.error.solicitud_no_encontrada", "solicitud no encontrada", i18n.active())}
    # Center-scoped access (2026-07-24): a restricted account doesn't mark
    # attendance on an appointment at another center. 404 not 403, same as
    # above: if it can't see it, it doesn't exist for that account.
    centros_ok = admin_auth.centros_permitidos(identity)
    if centros_ok is not None:
        fila = store.get_booking_request(sid)
        if not fila or (fila.get("centro_slug") or "") not in centros_ok:
            return 404, {"error": i18n.t_or("admin.srv.error.solicitud_no_encontrada", "solicitud no encontrada", i18n.active())}
    try:
        body = read_body()
    except Exception as exc:  # noqa: BLE001
        return 400, {"error": i18n.t_or("admin.srv.error.json_invalido", "JSON inválido: {motivo}", i18n.active(), motivo=exc)}
    asistencia = str(body.get("asistencia") or "").strip().lower()
    if asistencia not in ("presente", "ausente"):
        return 400, {"error": "asistencia_invalida"}
    try:
        row = store.mark_attendance(sid, asistencia, identity.get("usuario") or "operador")
    except ValueError as exc:
        code = str(exc)
        return (409 if code == "asistencia_no_elegible" else 400), {"error": code}
    if not row:
        return 404, {"error": i18n.t_or("admin.srv.error.solicitud_no_encontrada", "solicitud no encontrada", i18n.active())}

    hsi_sync = "sin_turno_hsi_vinculado"
    if row.get("hsi_appointment_id") and bkr._emr_sync_enabled():
        try:
            from app.modules.turnos import hsi_journal as durable_hsi
            durable_hsi.enqueue_attendance(row, asistencia)
            durable_hsi.first_attempt()
            after = store.get_booking_request(sid) or row
            hsi_sync = after.get("hsi_estado") or "pendiente"
            row = after
        except Exception:  # noqa: BLE001 — the local mark/audit log was already confirmed
            hsi_sync = "pendiente"
    mundo = store.attendance_world(row.get("centro_slug"))
    resumen = (store.attendance_summary_dni(row.get("dni"), bkr._no_show_limit(), mundo=mundo)
               if mundo else store.attendance_summary_dni(row.get("dni"), bkr._no_show_limit()))
    admin_row = bkr._admin_row(row)
    admin_row["asistencia_resumen"] = resumen
    admin_row["no_show_limit"] = bkr._no_show_limit()
    # Marking a no-show changes the ranking on the spot: the row that goes
    # back to the client must carry it recalculated, not the pre-mark one.
    from app.modules.turnos import patient_ranking
    admin_row["ranking"] = (patient_ranking.by_dni(row.get("dni"), mundo=mundo) if mundo
                            else patient_ranking.by_dni(row.get("dni")))
    # The database announces this change itself: the deferred trigger on
    # booking_requests (Alembic 0048/0049) bumps the day revision and writes
    # the durable, non-PHI queue event at commit; the SSE feed replays it.
    return 200, {"ok": True, "solicitud": admin_row, "hsi_sync": hsi_sync,
                 **db_slots.day_revision_answer(row.get("turno_dt"))}


# ---- POST /api/admin/requests/<id>/reject -------------------------------------

def _reject_core(identity, sid, body, handler=None):
    """POST /api/admin/requests/<id>/reject — pure domain function (see
    `_approve_core`'s docstring for the campaign/CAS-preservation context).
    Typed `identity`/`sid`/already-parsed `body` in, `(status, payload)`
    out — the SAME `store.AlreadyProcessed` CAS handling `_reject` always
    had, moved verbatim. `handler` is forwarded ONLY to
    `notifications.notify_rejected()` (best-effort email; already swallows
    every exception) — never read/written here directly."""
    motivo = (body.get("motivo") or "").strip()
    if not motivo:
        return 400, {"error": i18n.t_or("admin.srv.reject.falta_motivo", "falta el motivo del rechazo", i18n.active())}
    try:
        updated = store.reject(sid, motivo, resuelta_por=identity.get("usuario"))
    except store.AlreadyProcessed:
        # Status-CAS lost (2026-08-05 data-integrity guards, plan item 1):
        # another approve/reject already resolved this row — no side effects.
        return 409, {"error": i18n.t_or(
            "admin.srv.request.ya_resuelta", "La solicitud ya fue resuelta.",
            i18n.active())}
    try:
        # Rejected: the slot becomes free for anyone again.
        store.holds_release_booking_request(sid)
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.notifications import send as notifications
        notifications.notify_rejected(updated, handler)
    except Exception:  # noqa: BLE001
        pass
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated)}


# ---- POST /api/admin/requests/<id>/campos --------------------------------------
#
# The operator corrects a value the AI misread (2026-07-17 handoff: "make
# all this data editable, and show the edited states"). Closed whitelist —
# `practicas` is never editable (read-only chips), nor are `prepaga`/
# `afiliado` (informational, no coincide). Persists in
# ai_json.campos[campo] = {valor, editado:true, ...} — recomputing
# `coincide` is cheap (same ai_referral helpers the rest of the module
# already uses) and is only attempted for dni/paciente; the rest stays "not
# comparable" after a manual edit.

EDITABLE_FIELDS = {"dni", "paciente", "especialidad", "diagnostico", "medico", "matricula", "fecha"}


_MAX_VALUE_LEN = 300


def _edit_field_core(row, sid, body):
    """POST /api/admin/requests/<id>/campos — pure domain function (see
    `_approve_core`'s docstring for the campaign context). Typed `row`/
    `sid`/already-parsed `body` in (`identity` is unused by this business
    logic; authorization and row resolution happen in the native router).
    `(status, payload)` out. `store.DbUnavailable` propagates
    uncaught to the caller, same as the original's redundant
    `except store.DbUnavailable: raise`."""
    campo = str(body.get("campo") or "").strip()
    if campo not in EDITABLE_FIELDS:
        return 400, {"error": i18n.t_or("admin.srv.editfield.campo_invalido", "campo inválido", i18n.active())}
    valor = body.get("valor")
    valor = None if valor is None else str(valor).strip()
    if valor and len(valor) > _MAX_VALUE_LEN:
        return 400, {"error": i18n.t_or("admin.srv.editfield.valor_largo", "valor demasiado largo", i18n.active())}

    ai_json = copy.deepcopy(row.get("ai_json") or {})
    campos = ai_json.setdefault("campos", {})
    c = dict(campos.get(campo) or {}) if isinstance(campos.get(campo), dict) else {}
    c["valor"] = valor or None
    c["editado"] = True

    if campo == "dni":
        dni_sol = ai_referral._digits(row.get("dni"))
        dni_leido = ai_referral._digits(valor)
        c["coincide"] = (dni_leido == dni_sol) if (dni_leido and dni_sol) else None
    elif campo == "paciente":
        nombre_sol = " ".join(x for x in (row.get("nombre"), row.get("apellido")) if x).strip()
        c["coincide"] = ai_referral._name_matches(valor, nombre_sol) if (valor and nombre_sol) else None
    else:
        # the rest of the editable fields don't have a cheap comparison to
        # recompute server-side (especialidad/medico/matricula/fecha/
        # diagnostico) — after a manual edit they stay "not comparable",
        # never a ✓/✗ mark that's no longer known to still be true.
        c.pop("coincide", None)

    campos[campo] = c
    store.save_ai(sid, ai_json)
    return 200, {"ok": True, "campos": campos}


# ---- POST /api/admin/requests/<id>/patient-data ------------------------------

_PATIENT_DATA_KEYS = ("nombre", "apellido", "nacimiento", "sexo")


_MAX_NAME_LEN = 80


def _operator(identity):
    """The username the change log names: the staff account that edits."""
    return str((identity or {}).get("usuario") or "?")


def _patient_data_core(identity, row, sid, body):
    """The desk completes what HSI needs to register this patient (names,
    birth date, sex) at the moment the appointment is loaded into HSI, and it
    is kept here so nobody is asked twice. Any subset of the four keys; an
    empty value is refused rather than erasing what is stored.

    The booking row is what the day queue reads, so it is always written. The
    patient's own account only gains what it was missing: a value the patient
    entered themselves is never replaced from the desk through this path."""
    if not isinstance(body, dict):
        return 400, {"error": "datos inválidos"}
    campos = {}
    for k in _PATIENT_DATA_KEYS:
        if k not in body:
            continue
        v = str(body.get(k) or "").strip()
        if not v:
            return 400, {"error": f"{k} vacío"}
        if k in ("nombre", "apellido"):
            if len(v) > _MAX_NAME_LEN:
                return 400, {"error": f"{k} demasiado largo"}
        elif k == "sexo":
            v = v.upper()
            if v not in ("F", "M", "X"):
                return 400, {"error": "sexo inválido (M, F o X)"}
        else:
            try:
                nac = date.fromisoformat(v) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None
            except ValueError:
                nac = None
            if nac is None or nac > clock.utcnow().date() or nac.year < 1900:
                return 400, {"error": "nacimiento inválido (usar AAAA-MM-DD)"}
        campos[k] = v
    if not campos:
        return 400, {"error": "faltan datos (nombre, apellido, nacimiento o sexo)"}

    actor = _operator(identity)
    actual = store.update_booking_patient_data(sid, campos, actor=actor) or row
    dni = str(row.get("dni") or "").strip()
    cuenta = store.get_user(dni) if dni else None
    if cuenta:
        faltantes = {k: v for k, v in campos.items() if not cuenta.get(k)}
        if faltantes:
            store.user_admin_update(dni, faltantes, actor=actor)
    return 200, {"ok": True, "paciente": {
        "nombre": actual.get("nombre") or None,
        "apellido": actual.get("apellido") or None,
        "nacimiento": str(actual.get("nacimiento") or "") or None,
        "sexo": actual.get("sexo") or None,
    }}


# ---- GET /api/admin/requests/<id>/changes, POST .../changes/<id>/restore ----------
#
# The log of the desk's edits of the patient's data (`patient_data_changes`, alembic 0050): who changed
# which field from which value to which. The reading is a clinical-adjacent read of personal data, so
# it leaves its access row (the request is already scoped to staff that may see this patient). A
# restore writes the old value back through the same two edit paths (so it is logged too, naming the
# row it undid) and is refused when it would leave a name, surname, birth date or sex empty.

def _changes_core(identity, row, sid):
    from app.core import access_log
    dni = str(row.get("dni") or "").strip()
    try:
        access_log.record(identity, "ficha", dni, target_id="cambios:%s" % sid)
    except access_log.AccessLogUnavailable as exc:
        return access_log.error_body(exc)
    except access_log.AccessLogFailed:
        return 500, {"error": "registro_de_accesos"}
    # The account's rows and THIS turno's rows: another turno's edits are not restorable here.
    items = store.patient_changes_history(dni, 60, request_id=sid) if dni else []
    return 200, {"ok": True, "items": [_change_item(c) for c in items]}


def _installation_iso(value):
    """ISO-8601 in the installation's zone (`tz.py`); "" when the row has no instant."""
    if isinstance(value, datetime):
        return tz.iso(value if value.tzinfo else value.replace(tzinfo=timezone.utc)) or ""
    return str(value or "")


def _change_item(c):
    return {
        "id": c.get("id"), "target": c.get("target"), "request_id": c.get("request_id"),
        "field": c.get("field"), "old": c.get("old_value") or "", "new": c.get("new_value") or "",
        "operator": c.get("operator"), "at": _installation_iso(c.get("changed_at")),
        "restores_id": c.get("restores_id"),
    }


def patient_changes_list(dni, limit=100, identity=None):
    """The patient file's view (`/admin/pacientes`): ALL the person's rows, the account's and every turno's.
    The caller already opened the file through `access_log.check`."""
    from app.modules.turnos import booking_requests
    seen = {}

    def visible(c):
        # A turno row is shown only when this session may see that turno (the same rule as the restore).
        sid = c.get("request_id")
        if identity is None or c.get("target") != "turno" or sid is None:
            return True
        if sid not in seen:
            seen[sid] = booking_requests._staff_row_or_error(identity, sid)[1] is None
        return seen[sid]
    return {"ok": True, "items": [_change_item(c) for c in store.patient_changes_history(dni, limit) if visible(c)]}


def patient_restore_change(identity, dni, change_id):
    """Restore from the patient file: an account row goes back through the account edit; a turno row through
    that turno's own copy, which must be one this session may see (what it cannot see does not exist for it)."""
    from app.modules.turnos import booking_requests
    change = store.patient_change_get(change_id)
    if not change or str(change.get("dni") or "") != dni:
        return 404, {"error": i18n.t_or("admin.srv.changes.no_encontrado",
                                        "Ese cambio no existe.", i18n.active())}
    if change.get("target") == "turno":
        sid = change.get("request_id")
        row, err = booking_requests._staff_row_or_error(identity, sid)
        if err is not None:
            return err
        return _restore_change_core(identity, row, sid, change_id)
    return _restore_change_core(identity, {"dni": dni}, None, change_id)


def _restore_change_core(identity, row, sid, change_id):
    from app.core import access_log, db_patient_changes as pc
    dni = str(row.get("dni") or "").strip()
    change = store.patient_change_get(change_id)
    if not change or str(change.get("dni") or "") != dni:
        return 404, {"error": i18n.t_or("admin.srv.changes.no_encontrado",
                                        "Ese cambio no existe.", i18n.active())}
    campo = change.get("field")
    valor = str(change.get("old_value") or "")
    if campo in pc.NEVER_EMPTY and not valor.strip():
        return 409, {"error": i18n.t_or(
            "admin.srv.changes.vacio", "No se puede restaurar un valor vacío: ese dato es obligatorio.",
            i18n.active())}
    es_turno = change.get("target") == "turno"
    if es_turno and (change.get("request_id") != sid or campo not in _PATIENT_DATA_KEYS):
        return 409, {"error": i18n.t_or("admin.srv.changes.otro_turno",
                                        "Ese cambio es de otro turno.", i18n.active())}
    cuenta = None if es_turno else store.get_user(dni)
    if not es_turno and not cuenta:
        return 404, {"error": i18n.t_or("admin.srv.changes.no_encontrado",
                                        "Ese cambio no existe.", i18n.active())}
    try:
        access_log.record(identity, "edicion", dni, target_id="restaurar:%s" % change_id)
    except access_log.AccessLogUnavailable as exc:
        return access_log.error_body(exc)
    except access_log.AccessLogFailed:
        return 500, {"error": "registro_de_accesos"}
    actor = _operator(identity)
    # Only the latest word on a field can be undone: after a later edit, or a restore already made,
    # putting the old value back would silently revert somebody's correction. The check runs INSIDE
    # the edit's transaction, under the row lock (`db_patient_changes.guard_restore`).
    try:
        if es_turno:
            store.update_booking_patient_data(sid, {campo: valor}, actor=actor, restores_id=change_id)
        else:
            store.user_admin_update(dni, {campo: valor}, actor=actor, restores_id=change_id)
    except pc.StaleRestore:
        return 409, {"error": i18n.t_or(
            "admin.srv.changes.desactualizado",
            "Ese dato ya cambió después o ya se restauró: no se puede volver atrás desde acá.", i18n.active())}
    return 200, {"ok": True}


# ---- POST /api/admin/requests/<id>/cancel (the desk cancels) -----------------
#
# La contraparte técnica (hospital, 2026-10-19): «Hay que tener la opción de cancelar/eliminar
# turno» — the desk had no way to take an appointment out of «Pacientes de
# hoy». Cancel, never delete: the row and its history stay (same rule as
# «Deshabilitar, nunca eliminar»), the slot frees up exactly as when the
# patient cancels, and the patient is told by email.

def _desk_cancel_core(identity, row, sid, handler=None):
    """Typed `identity`/`row` (already scoped by `_staff_row_or_error`) in,
    `(status, payload)` out."""
    estado = row.get("estado")
    if estado not in ("pendiente", "aprobada"):
        return 409, {"error": i18n.t_or(
            "admin.srv.cancel.no_cancelable", "Ese turno ya no está activo.", i18n.active())}
    turno_dt = row.get("turno_dt")
    if estado == "aprobada" and turno_dt and turno_dt <= clock.utcnow():
        return 409, {"error": i18n.t_or(
            "admin.srv.cancel.turno_pasado",
            "Ese turno ya pasó: marcá la asistencia en lugar de cancelarlo.", i18n.active())}
    emr_selected = bkr._emr_sync_enabled(row.get("centro_slug"))
    updated = store.cancel(sid, actor=identity.get("usuario"),
                           skip_hsi_without_connector=not emr_selected,
                           pending_hsi_with_connector=emr_selected)
    if updated is None:
        return 409, {"error": i18n.t_or(
            "admin.srv.cancel.no_cancelable", "Ese turno ya no está activo.", i18n.active())}
    updated = booking_patient._after_cancel(sid, estado, turno_dt, updated, emr_selected)
    try:
        from app.notifications import send as notifications
        notifications.notify_cancelled(updated, handler)
    except Exception:  # noqa: BLE001
        pass
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated),
                 **db_slots.day_revision_answer(updated.get("turno_dt") or turno_dt)}


# ---- POST /api/admin/requests/<id>/reschedule (the desk moves an appointment) -
#
# The product owner, 2026-11-25 (hospital meeting): cancelling was not enough,
# the desk also has to move a turno. «Reprogramar» on the turno card picks
# another day/time of the SAME doctor and service, with the rules of the desk's
# own booking (`admin_appointments`: the doctor's agenda, the doctor's other
# turnos, the desk's hold on the minute). The old minute is freed (waitlist
# re-offer), the event «reasignada» records who moved it, HSI gets the move
# through the journal, and the patient gets the approval email with the new time.

def _desk_move_error(body):
    """The desk helpers answer with machine codes the booking form maps itself;
    the card's toast has no such map, so the codes become the sentence here."""
    code = str((body or {}).get("error") or "")
    sentences = {
        "turno_tomado": ("turno_tomado", "Ese horario ya fue tomado."),
        "turno_medico_tomado": ("turno_medico_tomado", "Ese médico ya tiene un turno a esa hora."),
        "medico_no_atiende_servicio": ("medico_no_atiende",
                                       "Ese médico no atiende este servicio."),
        "turno_medico_sin_agenda": ("medico_sin_agenda", "Ese horario está fuera de la agenda del médico."),
    }
    if code not in sentences:
        return body
    key, text = sentences[code]
    return {**body, "error": i18n.t_or("admin.srv.reschedule." + key, text, i18n.active())}


def _desk_not_movable(reason):
    """The sentence for a turno the row lock found no longer movable (the route's first read was stale)."""
    if reason == "inactivo":
        return i18n.t_or("admin.srv.reschedule.no_reprogramable", "Ese turno ya no está activo.", i18n.active())
    if reason == "asistencia":
        return i18n.t_or("admin.srv.reschedule.con_asistencia",
                         "Ese turno ya tiene la asistencia marcada: no se puede mover.", i18n.active())
    if reason == "sobreturno":
        return i18n.t_or("admin.srv.reschedule.sobreturno",
                         "Un sobreturno no se mueve: cancelalo y cargá otro.", i18n.active())
    if reason == "ya_movido":
        return i18n.t_or("admin.srv.reschedule.ya_movido",
                         "Ese turno ya se movió: se actualizó desde otro lugar.", i18n.active())
    if reason == "hsi":
        return i18n.t_or("admin.srv.reschedule.en_hsi",
                         "Ese turno ya está en HSI: se mueve de horario, no de médico ni de centro.", i18n.active())
    return i18n.t_or("admin.srv.reschedule.turno_pasado",
                     "Ese turno ya pasó: marcá la asistencia en lugar de reprogramarlo.", i18n.active())


def _desk_reschedule_core(identity, row, sid, body, handler=None, destino=None, liberar_lista=True,
                          esperado=False):
    """Typed `identity`/`row` (already scoped by `_staff_row_or_error`) and the
    parsed `body` ({dia, hora}) in, `(status, payload)` out. `destino` ({servicio_id, medico}), only
    from the group reschedule of a closed agenda (`group_resched`): the turno lands on that service
    and doctor (another center included) instead of its own; everything else is this same path.
    `liberar_lista=False` (the group move) does not re-offer the vacated minute to the waitlist: it
    sits inside a closed agenda and nobody may take it. `esperado=True` (the group move) makes the store
    check, under the row lock, that the turno still sits at the minute `row` was read at: a second
    process that read the same old minute gets `ya_movido` and nobody is told twice."""
    from app.admin_panel import admin_appointments
    from app.admin_panel.native_json import ApiError
    if not isinstance(body, dict):
        return 400, {"error": "datos inválidos"}
    turno_actual = row.get("turno_dt")
    # An overbooking sits on top of another turno and spends a quota: it is cancelled and booked
    # again through those checks. The same sentences answer the locked recheck in the store.
    for motivo, falla in (
            ("inactivo", row.get("estado") != "aprobada"),
            ("pasado", not turno_actual or turno_actual <= clock.utcnow()),
            ("asistencia", bool(row.get("asistencia"))),
            ("sobreturno", bool(row.get("sobreturno")))):
        if falla:
            return 409, {"error": _desk_not_movable(motivo)}
    servicio_id = row.get("servicio_id")
    viejo_servicio_id = servicio_id
    token = None
    try:
        if destino:
            servicio_id = destino["servicio_id"]
        servicio = admin_appointments._appointment_service(identity, servicio_id)
        dia, hora, turno_dt = admin_appointments._appointment_minute(servicio, body)
        if turno_dt <= clock.utcnow():
            raise ApiError({"error": "dia/hora inválidos"}, status=400)
        if turno_actual and turno_dt == turno_actual and not destino:
            # Same minute: nothing moves, nobody is notified, no event is written.
            return 409, {"error": i18n.t_or(
                "admin.srv.reschedule.mismo_horario",
                "Ese turno ya está en ese horario: elegí otro día u hora.", i18n.active())}
        medico = admin_appointments._appointment_doctor(
            identity, None, servicio,
            {"medico": destino.get("medico") if destino else row.get("medico_asignado")}, False, turno_dt)
        token = admin_appointments._take_desk_hold(servicio_id, medico, dia, hora, turno_dt)
    except ApiError as e:
        return e.status, _desk_move_error(e.body)

    actor = "mesa:" + str(identity.get("usuario") or "admin")
    try:
        emr = bkr._emr_sync_enabled(servicio.get("centro"))
        try:
            to_agenda = None
            if destino:
                from app.modules.turnos import doctor_appointments
                nombre, medico_id = doctor_appointments.resolve_pair(medico, None)
                to_agenda = {"servicio_id": servicio_id, "centro_slug": servicio.get("centro"),
                             "medico": nombre, "medico_id": medico_id}
            updated = store.reassign_appointment(
                sid, turno_dt, {"estado": "pendiente" if emr else "skip"},
                actor=actor, slot_capacity=None if medico else _slot_capacity(servicio_id, turno_dt),
                desk_move=True, destino=to_agenda,
                esperado_dt=turno_actual if esperado else None)
        except store.SlotConflict:
            return 409, {"error": _desk_move_error({"error": "turno_medico_tomado"})["error"]}
        except store.NotMovable as nm:
            return 409, {"error": _desk_not_movable(nm.reason)}
        if updated is None:
            return 409, {"error": i18n.t_or(
                "admin.srv.reschedule.no_reprogramable", "Ese turno ya no está activo.", i18n.active())}
        # A hold the patient's own reschedule linked to this request would
        # keep the OLD minute hidden from everyone.
        try:
            store.holds_release_booking_request(sid)
        except Exception:  # noqa: BLE001
            pass
        if emr:
            try:
                from app.modules.turnos import hsi_journal
                if row.get("hsi_appointment_id"):
                    hsi_journal.enqueue_reassign(row, turno_dt)
                    hsi_journal.first_attempt()
                else:
                    hsi_journal.first_attempt(move_row=updated)
                updated = store.get_booking_request(sid) or updated
            except Exception:  # noqa: BLE001 — the journal persists the intent and retries
                pass
    finally:
        if token:
            db_slots.hold_release(token)
    try:
        from app.notifications import send as notifications
        notifications.notify_rescheduled(updated, handler=handler)
    except Exception:  # noqa: BLE001
        pass
    if liberar_lista:
        try:
            from app.modules.turnos import waitlist
            waitlist.release_slot(viejo_servicio_id, row.get("centro_slug"), turno_actual, handler=handler)
        except Exception:  # noqa: BLE001
            pass
    # The revision floor is the OLD day's: the card was opened on that day's screen, and a stale read
    # of it would bring the moved turno back. (A move inside one day counts the same day.)
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated),
                 **db_slots.day_revision_answer(turno_actual)}


# ---- POST /api/admin/requests/<id>/restore (the desk undoes a cancel) --------
#
# The product owner, 2026-11-05, on the patient file: if it was cancelled, maybe reschedule
# it or bring it back. «Restaurar» puts a cancelled
# APPOINTMENT back exactly as it was — same time, doctor, service — only while
# that time is still ahead and nobody else holds it; otherwise the file offers
# «Reprogramar» alone (a new appointment through the desk's own form). It is an
# ordinary desk approval: same doctor checks, the CAS, the audit event
# («restaurada»), the approval email. No booking limit: limits bind only the
# patient's own POST, never the desk (CLAUDE.md invariant).

def _patient_archived(dni):
    """True when the request's patient has an account and it is archived. No
    account (a desk-only patient) is not archived."""
    from app.core import db_accounts
    u = db_accounts.get_user(str(dni or "").strip()) if dni else None
    return bool(u) and u.get("activo") is False


def restore_blocker(row, held=None, archived=None):
    """None when the desk may restore this cancelled row, else the reason code.
    `row` is a wire-format request carrying `cancelled_from` (the patient
    file's read) or not (then it is read here). `held` is
    `slot_holds.held_or_offered()`, passed in when checking many rows;
    `archived` likewise (the file is one patient), else read here."""
    if row.get("estado") != "cancelada":
        return "no_restaurable"
    previo = row["cancelled_from"] if "cancelled_from" in row else store.cancelled_from(row.get("id"))
    if previo != "aprobada":
        return "no_restaurable"   # a request never had a place in the agenda
    if row.get("sobreturno"):
        # An overbooking sits on top of another turno and spends a quota;
        # «Reprogramar» books it again through those checks.
        return "no_restaurable"
    turno_dt = row.get("turno_dt")
    if not turno_dt or turno_dt <= clock.utcnow():
        return "turno_pasado"
    if archived is None:
        archived = _patient_archived(row.get("dni"))
    if archived:
        # Archiving cancelled it; the patient comes back first (their own
        # «Restaurar» on the file), then the turno — never an approved turno
        # for someone who cannot sign in (2026-11-06).
        return "paciente_archivado"
    if _restore_service_closed(row.get("servicio_id"), turno_dt.astimezone(bkr._ART)):
        return "no_restaurable"
    if bkr._emr_sync_enabled() and (row.get("hsi_appointment_id")
                                    or (row.get("hsi_estado") or "skip") != "skip"):
        # Its EMR appointment is cancelled (or being cancelled) there; a second
        # create for the same slot would hash to the first one's key and land
        # nowhere. A new appointment («Reprogramar») goes through cleanly.
        return "restaurar_con_hsi"
    if held is None:
        from app.modules.turnos import slot_holds
        held = slot_holds.held_or_offered()
    local = turno_dt.astimezone(bkr._ART)
    if (str(row.get("servicio_id") or ""), local.strftime("%Y-%m-%d"), local.strftime("%H:%M")) in held:
        return "turno_tomado"   # a web patient is choosing it or the waitlist was offered it
    medico = (row.get("medico_asignado") or "").strip()
    medico_id = row.get("medico_asignado_id")
    if medico:
        if booking_capacity._doctor_appointment_busy(medico, turno_dt, row.get("id"), medico_id=medico_id):
            return "turno_medico_tomado"
        _, motivo = booking_capacity._doctor_appointment_in_schedule(medico, turno_dt, row, medico_id)
        if motivo:
            return motivo
    elif store.slot_taken(row.get("servicio_id"), turno_dt, row.get("id")):
        return "turno_tomado"
    return None


def _restore_service_closed(servicio_id, local):
    """True when the catalog lists the service and it no longer gives this turno:
    walk-in now, or a same-day listing on another day (walk-in never offers
    appointments, on any surface). A catalog that cannot be read refuses."""
    try:
        from app.patient_web import catalog, site_availability
        servicio = next((s for s in catalog.services() if str(s.get("id")) == str(servicio_id)), None)
        if servicio is None:
            return False   # a service gone from the catalog: the turno was real, undoing a mistake is fine
        if not site_availability._books_by_mode(servicio):
            return True
        return bool(site_availability._opens_same_day(servicio)) and local.date() != clock.today()
    except Exception:  # noqa: BLE001 — fail closed: «Reprogramar» stays
        return True


def _desk_restore_core(identity, row, sid, handler=None):
    """Typed `identity`/`row` (already scoped by `_staff_row`, the desk's cancel
    scope) in, `(status, payload)` out. Holds the minute (the desk's own hold,
    as «Crear turno» does) from the last check until the write, so a patient
    cannot pick it in between."""
    from app.modules.turnos import slot_holds
    held = slot_holds.held_or_offered()   # read before our own hold joins it
    motivo = restore_blocker(row, held)
    if motivo:
        return 409, {"error": motivo}
    local = row["turno_dt"].astimezone(bkr._ART)
    token = "mesa:" + secrets.token_urlsafe(12)
    try:
        tomado = slot_holds.take_for_restore(
            str(row.get("servicio_id") or ""), local.strftime("%Y-%m-%d"), local.strftime("%H:%M"), token)
    except Exception:  # noqa: BLE001 — fail closed, as `admin_appointments._take_desk_hold`
        tomado = False
    if not tomado:
        return 409, {"error": "turno_tomado"}
    medico = (row.get("medico_asignado") or "").strip() or None
    try:
        # Again under the hold: a desk booking written since the first check is seen now.
        motivo = restore_blocker(row, held)
        if motivo:
            return 409, {"error": motivo}
        updated = _persist_approval(
            sid, row["turno_dt"], medico=medico, medico_id=row.get("medico_asignado_id"),
            resuelta_por=identity.get("usuario"), handler=handler,
            slot_capacity=None if medico else _slot_capacity(row.get("servicio_id"), row["turno_dt"]),
            restaurar=True)
    except store.AlreadyProcessed:
        return 409, {"error": "no_restaurable"}
    except store.SlotConflict:
        return 409, {"error": "turno_medico_tomado" if medico else "turno_tomado"}
    finally:
        store.hold_release(token)
    return 200, {"ok": True, "solicitud": bkr._admin_row(updated)}
