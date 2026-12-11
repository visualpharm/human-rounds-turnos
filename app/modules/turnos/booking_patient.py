"""booking_patient.py — what a patient does with their own requests: list them, open one, cancel it,
reschedule it and opt in or out of the waitlist.

Split out of booking_requests.py (TASK-60, 2026-11-06). `_after_cancel` (the release and the waitlist
re-offer after a cancellation) is also the desk's cancel (booking_decisions). The public row shape, the
session helpers and the settings stay in booking_requests.py and are called as `bkr.<name>` at call time, so
a test that patches them there still reaches this module.
"""

import re
import secrets
from datetime import datetime, timezone

from app.modules.turnos import booking_requests_store as store
from app.core import format
from app.core import ids as _ids
from app.cuentas import claim_gate
from app.modules.turnos import booking_requests as bkr
from app.modules.turnos import booking_capacity


# ---- GET /api/requests?dni= -------------------------------------------------

def _waitlist_active(sid):
    """True if that request has an active waitlist opt-in. Never breaks
    loading the request if the table/database isn't available (best-effort,
    same contract as the rest of this module's side reads)."""
    try:
        return store.waitlist_active(sid)
    except Exception:  # noqa: BLE001
        return False


def _public_detail(row, viewer_dni=None):
    """The same public projection as the list (`_public_row`, which already
    brings medico_asignado), plus whether "notify me if an earlier slot
    opens up" is active (the list rows carry it too, `_with_waitlist`).
    Everything else stays hidden
    just like in `_public_row` (no raw ai_json, contact, orden_path, or HSI
    ids). `viewer_dni`: the account reading it (`_public_row`)."""
    out = bkr._public_row(row, viewer_dni=viewer_dni)
    out["lista_espera_activo"] = _waitlist_active(row.get("id")) if row.get("id") is not None else False
    if out.get("id") is not None:
        # Pendiente sin médico asignado: decide el médico del bloque elegido
        # (slot_medico_id) — mismo criterio que la CTA de "Solicitud enviada".
        entrevista = bkr._entrevista_field(
            out["id"], row.get("medico_asignado_id") or row.get("slot_medico_id"),
            incluir_estado=True)
        if entrevista:
            out["entrevista"] = entrevista
    return out


def _with_relationship(rows, holder_dni):
    """Name who each row is for (usability round 6, #41): `paciente_vinculo`
    is None on the account holder's own rows and the relationship saved with
    the person in care on theirs ("otro" when that person is no longer saved,
    so a row for someone else is never read as the holder's). The client words
    it with dependents.mjs `vinculoMeta`, the same as the wizard's Confirmá.
    Best-effort: a failed lookup leaves the name alone, never breaks the list."""
    others = [r for r in rows if r.get("paciente_dni") and r.get("paciente_dni") != holder_dni]
    vinculos = {}
    if others:
        try:
            vinculos = {d.get("dni"): d.get("vinculo") for d in (store.list_dependents(holder_dni) or [])}
        except Exception:  # noqa: BLE001
            vinculos = {}
    for r in rows:
        if r.get("paciente_nombre"):
            # the one name formatter: «ELSA PRUEBA» reads «Elsa Prueba»
            r["paciente_nombre"] = format.person_name(r["paciente_nombre"])
        dni = r.get("paciente_dni")
        r["paciente_vinculo"] = None if not dni or dni == holder_dni else (vinculos.get(dni) or "otro")
    return rows


def _patient_detail_core(usuario, sid):
    """GET /api/requests/<id> — the detail of ONE own request. Typed
    `usuario` (session identity, already resolved by the caller via
    `_get_user()`) and `sid` (the numeric id — the caller already declined a
    non-numeric one via the shared terminal-404 contract) in, `(status,
    payload)` out.

    Owner = the patient (dni) OR the adult who requested it
    (solicitante_dni), the same criterion as `list_by_dni` and the
    .ics: if the parent sees the child's row in the list, they must be able
    to open it. Someone else's request → 404 (not 403: we don't confirm it
    exists)."""
    if not usuario:
        return 401, {"error": "auth_requerida"}
    dni = _ids.dni(bkr._user_dict(usuario).get("dni"))
    row = store.get_booking_request(sid)
    if claim_gate.hidden(dni) or not row or dni not in (row.get("dni"), row.get("solicitante_dni")):
        return 404, {"error": "no_encontrado"}
    return 200, {"solicitud": _with_relationship([_public_detail(row, viewer_dni=dni)], dni)[0]}


def _parse_emr_appointment_dt(value):
    """Parse the EMR's confirmed timestamp into canonical ART, or None.

    The bridge timestamp is installation-local. Accept a legacy naive ISO value as
    ART, but normalize any offset-bearing value so equality and persistence do
    not depend on the Python process timezone.
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=bkr._ART)
    return dt.astimezone(bkr._ART)


def patient_rows(dni, only_ids=None):
    """Public appointment rows for an already-authenticated patient.

    The account HTML uses the same projection to embed its first render and
    avoid the old /account -> /api/account/me -> /api/requests waterfall.
    Identity still comes from the server-side session; callers must never pass
    a DNI supplied by the browser. `only_ids` (a set of request ids) projects
    just those requests and no EMR imports: «Mis animales» needs a few rows,
    not the whole history.
    """
    if claim_gate.hidden(dni):
        return []  # an account the desk has not confirmed sees no history (TASK-68)
    rows = store.list_by_dni(dni)
    if only_ids is not None:
        rows = [r for r in rows if r.get("id") in only_ids]
        return _with_waitlist(_with_relationship([bkr._public_row(r, viewer_dni=dni) for r in rows], dni))
    imported = []
    for r in store.hsi_appointments_by_dni(dni):
        appt, schedule = r.get("appointment") or {}, r.get("schedule") or {}
        specialty = schedule.get("specialty") or "Turno registrado en EMR"
        when = _parse_emr_appointment_dt(appt.get("scheduled_at"))
        imported.append({"id": f"hsi-{r['hsi_appointment_id']}", "servicio_id": "hsi-importado",
                         "servicio_nombre": specialty, "estado": "aprobada", "turno_dt": bkr._iso_art(when),
                         "turno_pasado": bkr._appointment_has_elapsed({"turno_dt": when}),
                         "hsi_imported": True,
                         "medico_asignado": format.person_name(schedule.get("professional_name")),
                         "created": None})
    # «Qué llevar» from the reader's side (code review of round 48, R3)
    return _with_waitlist(_with_relationship([bkr._public_row(r, viewer_dni=dni) for r in rows], dni)) + imported


def _with_waitlist(rows):
    """Every own row says whether «Avisame si se libera un turno antes» is on
    (`lista_espera_activo`), the same state the detail gives: Mis turnos
    draws the checkbox from the list row, so a row without it showed the
    opt-in as off right after the patient turned it on (usability round 23
    J1). One query for the whole list; a failed lookup reads as off, never
    breaks the list."""
    try:
        active = store.waitlist_active_ids([r.get("id") for r in rows])
    except Exception:  # noqa: BLE001
        active = set()
    for r in rows:
        r["lista_espera_activo"] = r.get("id") in active
    return rows


def _patient_list_core(usuario):
    """GET /api/requests — the session's own requests. Typed `usuario`
    (session identity, already resolved by the caller via `_get_user()`)
    in, `(status, payload)` out.

    Identity ALWAYS comes from the session — never from the client's
    ?dni=. The old "no session honors ?dni=" fallback was an IDOR: anyone
    could list any DNI's requests (PHI) without authenticating. No session
    -> 401, same contract as POST /api/requests."""
    dni = None
    if usuario:
        dni = _ids.dni(bkr._user_dict(usuario).get("dni")) or None
    if not dni:
        return 401, {"error": "auth_requerida"}
    return 200, {"solicitudes": patient_rows(dni)}


# ---- GET /api/requests/<id>/order (the patient's own uploaded order) ----------

def own_referral(dni, sid):
    """The order the patient uploaded with their own request, so the card's
    «Tu orden» opens what they sent (usability round 5 J71), as
    `(status, is_json, body, content_type, headers)`. Only the account that
    made the request or the person it is for; anyone else's id answers 404,
    never 403. Served sandboxed: this is the origin holding the session."""
    if dni is None:
        return 401, True, {"error": "auth_requerida"}, None, {}
    row = store.get_booking_request(sid)
    if not row or dni not in (row.get("dni"), row.get("solicitante_dni")):
        return 404, True, {"error": "no_encontrado"}, None, {}
    from app.modules.turnos import booking_referrals
    return booking_referrals._referral_stream_response(row, sandbox=True)


# ---- POST /api/requests/<id>/cancel (patient cancels their own) ---------------

def cancel_request(dni, sid):
    """Cancel a patient's own booking from typed identity and numeric id."""
    if dni is None:
        return 401, {"error": "auth_requerida"}
    row = store.get_booking_request(sid)
    if not row or dni not in (row.get("dni"), row.get("solicitante_dni")):
        return 404, {"error": "no_encontrado"}

    estado = row.get("estado")
    if estado not in ("pendiente", "aprobada"):
        return 400, {"error": "no_cancelable"}
    turno_dt = row.get("turno_dt")
    if estado == "aprobada":
        ahora = datetime.now(timezone.utc)
        if not turno_dt or turno_dt <= ahora:
            return 400, {"error": "turno_pasado"}

    emr_selected = bkr._emr_sync_enabled(row.get("centro_slug"))
    updated = store.cancel(sid, actor=bkr._patient_actor(row.get("dni"), dni),
                           skip_hsi_without_connector=not emr_selected,
                           pending_hsi_with_connector=emr_selected)
    if updated is None:
        return 400, {"error": "no_cancelable"}

    updated = _after_cancel(sid, estado, turno_dt, updated, emr_selected)
    return 200, {"ok": True, "solicitud": _public_detail(updated, viewer_dni=dni),
                 "aviso_apagado": _waitlist_confirmed_off(sid)}


def _waitlist_confirmed_off(sid):
    """True only when the waitlist read after the cancel's opt-out succeeded and
    found no active notice: the confirmation says «Ya no te avisamos…» on that
    alone (code review of usability round 53, R6). The opt-out is best-effort
    and `_waitlist_active` reads a failure as off, so neither proves it."""
    try:
        return not store.waitlist_active(sid)
    except Exception:  # noqa: BLE001
        return False


def _after_cancel(sid, estado, turno_dt, updated, emr_selected):
    """What a cancellation sets in motion once it is persisted, the same for
    the patient and for the desk: the slot hold's release, the EMR cancel and
    the waitlist re-offer. Returns the row as it stands afterwards.
    `emr_selected` is the connector choice the cancellation itself was
    written with."""
    # The request's own slot hold (a pending request's chosen time, or the one
    # a reschedule linked to an approved one) would otherwise keep that time
    # hidden from everyone until its hour. Best-effort like the rest: the
    # cancellation already persisted.
    try:
        store.holds_release_booking_request(sid)
    except Exception:  # noqa: BLE001
        pass
    # Decide the EMR cancel from the row AS WRITTEN, not from the pre-write
    # snapshot: an approval's create replay may have linked it in between.
    if updated.get("hsi_appointment_id") and emr_selected and bkr._emr_sync_enabled():
        try:
            # The cancellation transaction already made the linked row
            # pending; backfill can recover an interrupted enqueue.
            from app.modules.turnos import hsi_journal
            hsi_journal.enqueue_cancel(updated)
            hsi_journal.first_attempt()  # connected path uses the same journal contract
            updated = store.get_booking_request(sid) or updated
        except Exception:  # noqa: BLE001 — local cancellation remains durable/visible
            pass
    # Without a connector, cancel() chose skip or retained an unsettled
    # journal status in the cancellation transaction. No journal work is added.

    # The request's own «Avisame si se libera un turno antes» ends with it, a
    # pending request's too: the patient's confirmation says so (usability
    # round 53, J4; before, only an approved turno's was turned off).
    # Best-effort like the rest.
    from app.modules.turnos import waitlist
    try:
        waitlist.opt_out(sid)
    except Exception:  # noqa: BLE001
        pass
    # If we freed up a future appointment, kick off the re-offer to that
    # service+center's waitlist. ALWAYS best-effort: the cancellation
    # ALREADY persisted above, this must never make it fail (same contract
    # as HSI/email).
    if estado == "aprobada" and turno_dt:
        try:
            waitlist.release_slot(
                updated.get("servicio_id"), updated.get("centro_slug"), turno_dt)
        except Exception:  # noqa: BLE001
            pass
    return updated


# ---- POST /api/requests/<id>/reprogramar (patient picks a new time) -----------
#
# The "Reschedule" link on /my-requests used to lead to the service's FULL
# wizard — referral upload and all — as if it were a new request (the product owner,
# 2026-07-17: "should lead to the only new time, not the whole wizard
# uploading the order again"). This is only the time-picking step: the
# referral, the account, and the patient are already loaded from the
# existing request.

def _kept_doctor(servicio_id, elegido, previo):
    """The professional a moved pending request keeps when no block of the new minute names
    one: the one picked on the new grid, else the one the request already had — each only
    when it passes the check a new request's doctor passes (`_check_catalog_refs`)."""
    from app.modules.turnos import booking_create
    for medico_id in (elegido, previo):
        if not medico_id:
            continue
        try:
            if booking_create._check_catalog_refs(servicio_id, None, str(medico_id)) is None:
                return str(medico_id)
        except Exception:  # noqa: BLE001 — no catalog reading: keep nobody rather than guess
            return None
    return None


def _moved_to_doctor(row, body, dia, hora):
    """`(name, id)` of the other professional an approved turno moves to, or None to keep its own.
    Only when the patient picked a block of another doctor (`slot_medico_id`) AND that doctor really
    holds the new minute of the service (`_resolve_slot_doctor`: a client-sent id only chooses among
    real holders, never adds one). No pick: the turno keeps its own doctor while that doctor holds
    the minute, else it moves to the minute's holder (code review of round 21)."""
    elegido = str(body.get("slot_medico_id") or "").strip()[:120] or None
    actual = str(row.get("medico_asignado_id") or "").strip() or None
    if elegido and elegido == actual:
        return None
    # No pick (a time of the unnamed grid, «Ver con cualquiera»): the minute's real holder,
    # the turno's own doctor first — so it moves only when its doctor does not hold the minute.
    try:
        dueno = bkr._resolve_slot_doctor(row.get("servicio_id"), dia, hora, prefer=elegido or actual)
    except Exception:  # noqa: BLE001 — no catalog reading: the turno keeps its own doctor
        return None
    dueno = str(dueno or "").strip()
    if not dueno and elegido:
        # A service with its own posted schedule owns its minutes, so no block names a doctor:
        # the professional picked moves the turno, checked as a new request checks it (the
        # pending move does the same through `_kept_doctor`).
        dueno = _kept_doctor(row.get("servicio_id"), elegido, None) or ""
    if not dueno or dueno == actual or (elegido and dueno != elegido):
        return None
    from app.modules.turnos import doctor_appointments
    nombre, medico_id = doctor_appointments.resolve_pair(None, dueno)
    if not (nombre and medico_id):
        return None
    # A turno whose doctor is stored by name only: the same person picked again is no move.
    if not actual and format.person_name(row.get("medico_asignado")) == format.person_name(nombre):
        return None
    return nombre, medico_id


def _reschedule_core(request, dni, sid, read_body, usuario=None):
    """POST /api/requests/<id>/reprogramar — patient picks a new time. Typed
    `dni`/`sid` in, plus `read_body` (a zero-arg callable that parses the
    JSON body — kept as a callable, not a pre-parsed dict, so parsing keeps
    happening at the EXACT point the original code reached it: after the
    owner/state checks, never before). `(status, payload)` out. `usuario` is the
    session's account (its hold token is the one the wizard held the minute under). The request
    is forwarded ONLY to `notifications.notify_rescheduled()`/
    `waitlist.release_slot()` (best-effort side notifications, owned by
    notifications/send.py and modules/turnos/waitlist.py) — never
    read/written here directly."""
    if dni is None:
        return 401, {"error": "auth_requerida"}
    row = store.get_booking_request(sid)
    if not row or dni not in (row.get("dni"), row.get("solicitante_dni")):
        return 404, {"error": "no_encontrado"}

    estado = row.get("estado")
    if estado not in ("pendiente", "aprobada"):
        return 400, {"error": "no_reprogramable"}
    turno_actual = row.get("turno_dt")
    if estado == "aprobada":
        ahora = datetime.now(timezone.utc)
        if not turno_actual or turno_actual <= ahora:
            return 400, {"error": "turno_pasado"}

    try:
        body = read_body()
    except Exception as e:  # noqa: BLE001
        return 400, {"error": f"JSON inválido: {e}"}

    dia = str(body.get("dia") or "").strip()
    hora = str(body.get("hora") or "").strip()
    if not (bkr._SLOT_DAY_RE.match(dia) and bkr._SLOT_TIME_RE.match(hora)):
        return 400, {"error": "dia/hora inválidos"}
    slot_dt = bkr._slot_dt_art(dia, hora)
    if slot_dt is None:
        return 400, {"error": "dia/hora inválidos"}
    preferencia = ((body.get("preferencia") or "").strip()[:120]) or None

    from app.modules.turnos import booking_horizon
    medico_actual = row.get("medico_asignado") if estado == "aprobada" else None
    medico_actual_id = row.get("medico_asignado_id") if estado == "aprobada" else None
    # «Ver con cualquiera» on «Cambiar día» offers the other professionals' times too: an approved
    # turno moved to a minute another doctor of the service holds goes to THAT doctor, checked as
    # his own (usability round 21, J1: the old doctor's agenda answered «ya no está libre»).
    otro_medico = _moved_to_doctor(row, body, dia, hora) if estado == "aprobada" else None
    if otro_medico:
        if row.get("hsi_appointment_id"):
            # A turno already in HSI keeps its agenda there: only its own doctor's times.
            return 409, {"error": "mismo_profesional"}
        medico_actual, medico_actual_id = otro_medico
    # Moving inside the day the appointment already holds never changes that day's count.
    _held = turno_actual if estado == "aprobada" else row.get("requested_at")
    _same_day = bool(_held) and hasattr(_held, "date") and _held.date() == slot_dt.date()
    horizon_error = booking_horizon.check_slot(row.get("servicio_id"), dia, hora,
        doctor_id=medico_actual_id, offer_next=False, cap=not _same_day)
    if horizon_error:
        return 409, horizon_error
    if medico_actual:
        _, motivo_horario = booking_capacity._doctor_appointment_in_schedule(
            medico_actual, slot_dt, row, medico_actual_id if otro_medico else None)
        if motivo_horario:
            return 409, {"error": motivo_horario}
        if booking_capacity._doctor_appointment_busy(medico_actual, slot_dt, sid,
                                    medico_id=medico_actual_id):
            return 409, {"error": "turno_medico_tomado"}

    # Same soft-lock as a new request (slot_holds.py): the chosen time is
    # taken BEFORE touching the request — if someone else just grabbed it,
    # 409 and nothing changes.
    servicio_id = row.get("servicio_id")
    # Same minute: nothing moves, nobody is told, no event is written (as the desk's move).
    if slot_dt == (turno_actual if estado == "aprobada" else row.get("requested_at")):
        return 409, {"error": "mismo_horario"}
    # The wizard already holds the minute the patient picked («Cambiar día»): under the account's
    # token when logged in (as `_step_slot_hold`), else under the browser's `hold_token`. The same
    # token renews its own hold; a fresh one would collide with it.
    token = (str(body.get("hold_token") or "").strip()[:80]) or None
    actor = bkr._patient_actor(row.get("dni"), dni)
    try:
        from app.modules.turnos import slot_holds
        cuenta = slot_holds.owner_token(bkr._user_dict(usuario)) if usuario else None
        token = cuenta or token or secrets.token_urlsafe(16)
        tomado = slot_holds.try_take(servicio_id, dia, hora, token,
                                     doctor_id=str(body.get("slot_medico_id") or "").strip()[:120] or None)
    except Exception:  # noqa: BLE001 — fail CLOSED, same as `_create`'s take
        # (2026-08-05 data-integrity guards, plan item 7): treat a hiccup as
        # NOT acquired, never as silent success.
        token = token or secrets.token_urlsafe(16)
        tomado = False
    if not tomado:
        return 409, {"error": "turno_tomado"}
    nuevo = (servicio_id, dia, hora)

    # The old minute stays the request's own until the new one is written: its hold (a pending
    # request) or its turno_dt (an approved one) is released only after the move succeeded.
    if estado == "pendiente":
        # There's no hospital-confirmed turno_dt yet: the minute asked for, the doctor of that
        # block and the PREFERENCE text the desk reviews move together.
        # The block she picked it in decides between two doctors at the same minute.
        elegido = str(body.get("slot_medico_id") or "").strip()[:120] or None
        try:
            medico_slot = bkr._resolve_slot_doctor(servicio_id, dia, hora,
                                                   prefer=elegido or row.get("slot_medico_id"))
        except Exception:  # noqa: BLE001 — no catalog reading: the block's doctor is unknown
            medico_slot = None
        if medico_slot is None:
            # A service with its own posted schedule owns its minutes, so no block names a
            # doctor; the professional the patient chose moves with the request, checked as
            # a new request checks it (usability round 8, J103: the moved card said «lo
            # asigna el centro» beside «Pediste: <the doctor>»).
            medico_slot = _kept_doctor(servicio_id, elegido, row.get("slot_medico_id"))
        updated = store.reschedule_preference(sid, preferencia, turno_pedido=slot_dt,
                                              slot_medico_id=medico_slot, actor=actor)
        if updated is None:
            # The desk decided it between the read and the write: nothing moved.
            store.hold_release(token, slot=nuevo)
            return 409, {"error": "no_reprogramable"}
        store.holds_release_booking_request(sid)
        store.hold_link_booking_request(token, sid, slot_dt)
    else:
        # Approved: the appointment was ALREADY confirmed — moving the date
        # is the same as accepting a waitlist offer (reassign_appointment),
        # with the same best-effort push to HSI and the same email notice as
        # an approval (the patient needs to know the new date/time).
        emr = bkr._emr_sync_enabled(row.get("centro_slug"))
        otra_agenda = ({"destino": {"servicio_id": servicio_id, "centro_slug": row.get("centro_slug"),
                                    "medico": medico_actual, "medico_id": medico_actual_id}}
                       if otro_medico else {})
        from app.modules.turnos import slot_holds
        try:
            updated = store.reassign_appointment(
                sid, slot_dt, {"estado": "pendiente" if emr else "skip"}, actor=actor,
                slot_capacity=slot_holds.capacity_at(servicio_id, slot_dt), **otra_agenda)
        except store.NotMovable:
            # Linked to HSI between the read and the write: it keeps its own doctor's agenda.
            store.hold_release(token, slot=nuevo)
            return 409, {"error": "mismo_profesional"}
        except store.SlotConflict:
            # Another approval won this slot after the hold was taken (the capacity check / doctor
            # index is the real guard), or the desk cancelled the turno meanwhile: nothing moved.
            store.hold_release(token, slot=nuevo)
            return 409, {"error": "turno_tomado"}
        if updated is None:
            store.hold_release(token, slot=nuevo)
            return 404, {"error": "no_encontrado"}
        # The new minute is now blocked by the turno itself: the wizard's hold on it and any hold
        # an earlier move linked to the request go. Best-effort, the move already persisted.
        try:
            store.holds_release_booking_request(sid)
            store.hold_release(token, slot=nuevo)
        except Exception:  # noqa: BLE001
            pass
        if emr:
            try:
                from app.modules.turnos import hsi_journal
                if row.get("hsi_appointment_id"):
                    # Linked HSI turnos reassign through their own remote record;
                    # creating a second appointment here was the old outage bug.
                    hsi_journal.enqueue_reassign(row, slot_dt)
                    hsi_journal.first_attempt()
                else:
                    # Not linked yet: the approval's create may already be in the EMR
                    # with its response lost, so a direct create here opened a second
                    # clinical appointment (hsi.md, formal sweep 2026-09-24). Only the
                    # local time moves; the journal lands that one create on it.
                    hsi_journal.first_attempt(move_row=updated)
                updated = store.get_booking_request(sid) or updated
            except Exception:  # noqa: BLE001 — the journal persists the intent and retries
                pass
        try:
            # The same notice as the desk's move: the email with the new time and the WhatsApp
            # that says it MOVED.
            from app.notifications import send as notifications
            notifications.notify_rescheduled(updated, handler=request, by_patient=True)
        except Exception:  # noqa: BLE001
            pass
        # The time that's freed up might help someone on that
        # service+center's waitlist — best-effort, never breaks the above.
        try:
            from app.modules.turnos import waitlist
            waitlist.release_slot(servicio_id, row.get("centro_slug"),
                                      turno_actual, handler=request)
        except Exception:  # noqa: BLE001
            pass

    return 200, {"ok": True, "solicitud": _public_detail(updated, viewer_dni=dni)}


# ---- POST /api/requests/<id>/waitlist (opt-in/out) -----------------------------

def _waitlist_toggle_core(dni, sid, read_body):
    """POST /api/requests/<id>/waitlist — opt-in/out of "notify me if an
    earlier slot opens up". Typed `dni`/`sid` in, plus `read_body` (a
    zero-arg callable — same reasoning as `_reschedule_core`'s: parsing
    keeps happening after the owner check, never before). `(status,
    payload)` out. No handler forwarded — this route never needs one
    downstream."""
    if dni is None:
        return 401, {"error": "auth_requerida"}
    row = store.get_booking_request(sid)
    if not row or dni not in (row.get("dni"), row.get("solicitante_dni")):
        return 404, {"error": "no_encontrado"}
    try:
        body = read_body()
    except Exception as e:  # noqa: BLE001
        return 400, {"error": f"JSON inválido: {e}"}

    from app.modules.turnos import waitlist
    activo = bool(body.get("activo"))
    if not activo:
        waitlist.opt_out(sid)
        return 200, {"ok": True, "activo": False}

    turno_dt = row.get("turno_dt")
    if row.get("estado") == "pendiente" and not turno_dt:
        # A request still under review waits too, from the time it picked in
        # the wizard (round 21 J5: «no encontré cómo activar un aviso» on the
        # receipt). The offer itself goes out only once it is approved
        # (waitlist_store.queue_for_slot), against its approved time.
        from app.modules.turnos import calendar_feed
        turno_dt = calendar_feed._dt_from_hold(store.hold_of_booking_request(sid))
    if (row.get("estado") not in ("aprobada", "pendiente") or not turno_dt
            or turno_dt <= datetime.now(timezone.utc)):
        return 400, {"error": "no_aplica"}

    # The email is ALWAYS the requesting account's (solicitante_dni: a
    # dependent has no account of their own) — same criterion as
    # notifications._email_destino.
    cuenta_dni = re.sub(r"\D", "", str(row.get("solicitante_dni") or row.get("dni") or ""))
    cuenta = store.get_user(cuenta_dni) if cuenta_dni else None
    email = (cuenta or {}).get("email")
    if not email:
        return 400, {"error": "falta_email"}

    waitlist.opt_in(sid, row.get("dni"), email, row.get("servicio_id"),
                       row.get("centro_slug"), turno_dt)
    return 200, {"ok": True, "activo": True}
