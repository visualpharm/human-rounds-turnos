"""patient_web/site_page_service.py — The service pages of the public site.

The appointment page and the service page, the booking wizard steps and the information request.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import re
import urllib.parse

from app.core import format
from app.core import i18n
from app.core import site_identity
from app.core import static_fingerprint
from app.core import theme
from app.modules.turnos import schedule_policy

from app.patient_web import site_availability
from app.patient_web import site_doctor_schedule
from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_doctors
from app.patient_web import site_listing
from app.patient_web import site_preparation
from app.patient_web import site_schedule
from app.patient_web import site_shell
from app.patient_web import site_studies


def _is_change(query_string=""):
    """The page was opened to move an existing turno: `?change=<request id>` («Cambiar día»)."""
    return (urllib.parse.parse_qs(query_string or "").get("change") or [""])[0].isdigit()


def _estimated_steps(modo, query_string="", current_user=None):
    """Steps this visitor is expected to actually see, in interaction order.

    Query params resolve order/time before JavaScript starts and the already
    resolved session user controls the account step. The client can still
    reinsert a step if that optimistic estimate becomes stale.
    """
    qs = urllib.parse.parse_qs(query_string or "")
    if _is_change(query_string):
        # «Cambiar día»: the referral and the account are the appointment's own.
        return ["horario", "confirm"]
    tiene_slot = bool((qs.get("slot") or [""])[0])
    tiene_orden = bool((qs.get("order") or [""])[0])
    elegir_primero = modo == "solicitud_con_orden" and (
        (qs.get("slots") or [""])[0] == "1")
    tiene_cuenta = bool(current_user)

    pasos = []
    if modo == "solicitud_con_orden":
        if elegir_primero:
            if not tiene_slot:
                pasos.append("horario")
            if not tiene_orden:
                pasos.append("orden")
        else:
            if not tiene_orden:
                pasos.append("orden")
            if not tiene_slot:
                pasos.append("horario")
    elif modo == "solicitud" and not tiene_slot:
        pasos.append("horario")
    if not tiene_cuenta:
        pasos.append("cuenta")
    pasos.append("confirm")
    return pasos


def _wizard_doctor(s, query_string=""):
    """The doctor a booking link names (`?slot=…&medico=<id>`, the listing's
    time button and «Hay turno con <médico> …»): {id, nombre, avatar…} for the
    wizard's doctor card, or None. Only with a chosen time — without one the
    person is still choosing among the agenda's doctors — and only a doctor
    who sees patients in THIS service (its windows here, or its specialty), so
    a stale or edited link never titles the page with someone else. The
    photo is the one `/api/service-slots` gives (`_doctor_meta`); without a
    photo the card shows no face at all, never an initials circle."""
    qs = urllib.parse.parse_qs(query_string or "")
    mid = (qs.get("medico") or [""])[0]
    if not mid or not (qs.get("slot") or [""])[0]:
        return None
    m = site_doctors._doctor_by_id(mid)
    if not m or not m.get("nombre") or m.get("rol"):
        return None
    s = s or {}
    if not ((m.get("cluster") and m.get("cluster") == s.get("cluster"))
            or site_availability._doctor_service_agendas(s, m)):
        return None
    out = {"id": mid, "nombre": format.person_name(m["nombre"])}
    foto = site_availability._doctor_meta(m).get("avatar")
    if foto:
        out["avatar"] = foto
    return out


def _wizard_booking_limit(s):
    """How many open appointments of this service one patient may hold, for
    the early notice over the time grid (usability round 5, J73) — or None
    when a doctor of the service sets a number of its own: then the limit
    depends on the doctor picked and the notice would state a wrong fact, so
    only the server's answer on Confirmar speaks."""
    from app.modules.turnos import booking_limits
    s = s or {}
    try:
        # An animal's booking is limited per animal, not per person.
        if site_centers.sees_animals(s.get("centro")):
            return None
        from app.modules.turnos import schedule_policy
        # A service with its own schedule takes no doctor at booking: the
        # service's number is the one the server applies.
        if schedule_policy.has_schedule(s):
            return booking_limits.limit_for(s)
        from app.patient_web import catalog
        for m in catalog.doctors():
            if booking_limits.own_limit(m) and site_availability._doctor_service_agendas(s, m):
                return None
    except Exception:  # noqa: BLE001 — no notice beats a broken page
        return None
    return booking_limits.limit_for(s)


def _turno_con(nombre):
    """«Turno con <médico>»: the wizard's title once the time with that person
    is chosen (product owner, 2026-11-19) — one whole phrase per language."""
    return i18n.t_or("page.wizard.turno_con", "Turno con {nombre}", i18n.active(), nombre=nombre)


def _slot_chosen(modo, query_string=""):
    """The link arrives with its time chosen (`?slot=`) and nothing left before
    the account: with a referral needed, it is preloaded too (`?order=`) —
    otherwise step 1 is still uploading it."""
    qs = urllib.parse.parse_qs(query_string or "")
    if not (qs.get("slot") or [""])[0]:
        return False
    return modo == "solicitud" or bool((qs.get("order") or [""])[0])


def _h1_wizard(modo, query_string="", current_user=None, medico=None):
    """Wizard title on the FIRST paint.

    Arriving with the appointment already chosen (?slot=, the button from
    the listings and the band) means the "When" step is already resolved:
    the wizard only has to confirm who you are and lands on Confirmá — or on
    Autorizá if there's no session. We know that HERE, so the h1 comes out
    already written for that step and doesn't need correcting once the
    first fetch answers (the product owner, 2026-07-27: two screens used to show for a
    fraction of a second before the right one). The rare case — that it was
    just taken — is fixed by service.js along with the notice explaining why."""
    # «Cambiar día» (?change=<id>): the title says it from the first paint.
    if _is_change(query_string):
        # A move with its time already chosen (the limit's «Mover tu turno
        # al …») goes straight to the confirmation (usability round 12 J34).
        qs = urllib.parse.parse_qs(query_string or "")
        if (qs.get("slot") or [""])[0]:
            return i18n.t_or("page.wizard.confirm_change", "Confirmá el cambio", i18n.active())
        return i18n.t_or("page.wizard.change_pick", "Elegí el nuevo día y horario", i18n.active())
    base = (i18n.t_or("page.wizard.pick_slot", "Elegí un turno", i18n.active())
            if modo == "solicitud"
            else i18n.t_or("page.wizard.upload_order", "Subí tu orden", i18n.active()))
    if not _slot_chosen(modo, query_string):
        # «Más horarios» (?slots=1) or a referral already read: the first
        # step is the time, so the title says it from the first paint
        # instead of «Subí tu orden» over an empty page (no-flash, 2026-11-19).
        if modo != "solicitud" and _estimated_steps(modo, query_string, current_user)[:1] == ["horario"]:
            return i18n.t_or("service.step.pick_time", "Elegí un horario", i18n.active())
        return base
    if medico and medico.get("nombre"):
        return _turno_con(medico["nombre"])
    return (i18n.t_or("page.wizard.confirm", "Confirmá tu solicitud", i18n.active())
            if current_user else i18n.t_or("page.wizard.authorize", "Creá tu cuenta o ingresá", i18n.active()))


_WZ_CHEVRON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
               'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
               'stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>')


# Days the wizard's first screen offers per schedule block (service.mjs DIAS_VISIBLES).
_SKELETON_DAYS = 2


def _skeleton_place(m, c):
    """Twin of service.mjs quienDonde(): the line under a block's name, as text."""
    partes = [m["especialidad"]] if m.get("especialidad") else []
    sede = m.get("sede")
    aqui = (m.get("centro") == (c.get("slug") or "")) if m.get("centro") else (
        bool(m.get("centro_nombre")) and m.get("centro_nombre") == c.get("name"))
    if aqui:
        if sede:
            partes.append(sede)
    elif m.get("centro_nombre"):
        partes.append(m["centro_nombre"] + (", " + sede if sede else ""))
    elif sede:
        partes.append(sede)
    elif not partes and m.get("lugar"):
        partes.append(m["lugar"])
    return ", ".join(partes)


def _schedule_skeleton(s, c, query_string="", current_user=None):
    """The first slot grid as a skeleton, before service.mjs and its API answer.

    The same source as /api/service-slots (`?medico=` is the wizard's
    `prefer_medico`), the same blocks, days and number of hours that
    service.mjs renderSlots() shows on its first screen, in boxes of the same
    size (site_shell `.wzk-*`). The text is there but transparent, so names
    and dates wrap exactly as the real grid's. '' when there is nothing to
    show: the spinner and its fixed reservation stay for an empty schedule.
    `s` is the catalog service as the API reads it (a same-day walk-in keeps
    its one-day horizon); the account's own holds stay in, as in the API."""
    qs = urllib.parse.parse_qs(query_string or "")
    preferido = (qs.get("medico") or [""])[0]
    try:
        propios = site_availability.account_hold_tokens(current_user) or None
        d = (site_availability._appointments_for_service_preferred(s, preferido, exclude_token=propios)
             if preferido else site_availability._appointments_for_service(s, exclude_token=propios))
    except Exception:  # noqa: BLE001 — the client asks again and owns the error
        return ""
    medicos = list((d or {}).get("medicos") or [])
    if preferido and any(m.get("medico_id") == preferido for m in medicos):
        medicos = [m for m in medicos if m.get("medico_id") == preferido]
    medicos.sort(key=lambda m: 0 if preferido and m.get("medico_id") == preferido else 1)
    esc = site_base._esc
    lang = i18n.active()
    otras = esc(i18n.t_or("service.slots.other_dates", "Otras fechas", lang))
    bloques = []
    for m in medicos:
        por_dia = {}
        for t in m.get("turnos") or []:
            por_dia.setdefault(t.get("dia"), []).append(t)
        dias = sorted(x for x in por_dia if x)[:_SKELETON_DAYS]
        if not dias:
            continue
        nombre = m.get("medico") or ""
        lugar = _skeleton_place(m, c)
        head = ((f'<div class="wzk-n"><span class="wzk-txt">{esc(nombre)}</span></div>' if nombre else "")
                + (f'<div class="wzk-lugar"><span class="wzk-txt">{esc(lugar)}</span></div>' if lugar else ""))
        days = "".join(
            f'<div class="wzk-day"><div class="wzk-day-head"><div class="wzk-day-h"><span class="wzk-txt">'
            f'{esc(site_schedule._friendly_date(dia, week=True))}</span></div></div><div class="wzk-seg">'
            + '<span class="wzk-chip">&nbsp;</span>' * len(por_dia[dia]) + "</div></div>"
            for dia in dias)
        # The same column count as the ready grid (service.mjs): the fullest
        # of these first days, from 3 hours.
        cols = max(len(por_dia[dia]) for dia in dias)
        cols_style = f' style="--wz-cols:{cols}"' if cols >= 3 else ""
        bloques.append(f'<div class="wzk-blk"{cols_style}><div class="wzk-head">{head}</div>{days}'
                       f'<div class="wzk-otras-row"><span class="wzk-otras"><span class="wzk-txt">{otras}</span></span></div></div>')
    if not bloques:
        return ""
    loading = esc(i18n.t_or("service.slots.loading", "Buscando turnos disponibles…", lang))
    return (f'<div class="sec svc-first-schedule" aria-live="polite" data-skel="1">'
            f'<span class="wzk-sr">{loading}</span>'
            f'<div class="wzk-card" aria-hidden="true">{"".join(bloques)}</div></div>')


def _first_wizard_step(modo, pasos=None, skeleton="", auto=False, change=False, slot=False):
    """Server-owned first screen for a user-visible booking step.

    Availability stays client/API-owned. The server only paints the known
    first task and shared progress structure, avoiding a blank host while
    deferred canonical modules load; with free hours, the first grid as a
    skeleton of its real size (`_schedule_skeleton`). `change`: the page moves
    an existing turno («Cambiar día»); `slot`: its link carries the time.
    """
    pasos = pasos or _estimated_steps(modo)
    if not pasos:
        return "", "", "", ""
    # A link with its time chosen lands past the grid — on the account or the
    # confirmation — after fetches nobody has to watch: the wait service.mjs
    # pantallaEspera() keeps, painted here, never a blank host (round 25, J7).
    # The wait carries no step counter, as in the client: the counter is
    # stepHeader()'s, written when a step needs the person. Which step that is
    # — the confirmation, or the grid again when the time is gone — is not
    # known here, so none is marked.
    lang = i18n.active()
    if pasos[0] in ("cuenta", "confirm") or (change and slot):
        espera = i18n.t_or("service.wait.preparing", "Preparando tu solicitud…", lang)
        return "", "", ('<div class="sec"><div class="wz-card wz-boot"><div class="wz-spin"><i></i> '
                        + site_base._esc(espera) + "</div></div></div>"), ""
    items = "".join(
        f'<li class="wz-st{" on" if i == 1 else ""}"><span class="wz-st-n">{i}</span></li>'
        for i in range(1, len(pasos) + 1)
    )
    stepper = (
        f'<ol class="wz-stepper" aria-label="{site_base._esc(i18n.t_or("service.step.aria", "Paso {n} de {total}", lang, n=1, total=len(pasos)))}">{items}</ol>'
        if len(pasos) > 1 else ""
    )
    if modo in ("solicitud", "solicitud_con_orden") and pasos[0] == "horario":
        # The same line service.mjs slotIntro() writes for each mode; a move
        # names the turno being moved once the client has it, not a new request.
        sub = ("" if change
               else i18n.t_or("service.slots.pick_note_auto", "Lo pedís con tu cuenta y queda confirmado.", lang)
               if auto
               else i18n.t_or("service.slots.pick_note_account", "Lo pedís con tu cuenta y te lo confirmamos.", lang)
               if modo == "solicitud"
               else i18n.t_or("service.slots.pick_note_order", "Te lo confirmamos con tu orden.", lang))
        if skeleton:
            return stepper, sub, skeleton, "svc-form-host--schedule-boot"
        loading = i18n.t_or("service.slots.loading", "Buscando turnos disponibles…", lang)
        return stepper, sub, (
            '<div class="sec svc-first-schedule" aria-live="polite">'
            '<div class="wz-card"><div class="wz-spin"><i></i> '
            + site_base._esc(loading) + "</div></div></div>"
        ), "svc-form-host--schedule-boot"
    if modo != "solicitud_con_orden" or pasos[0] != "orden":
        return "", "", "", ""
    return stepper, i18n.t("wizard.upload.sub", i18n.active()), f'''<div class="sec">{site_listing._upload_zone_html(notice=True)}
    <div id="wz-ts" style="margin-top:16px;display:none;"></div>
    {_phone_pair_shell(lang)}
    <a class="wz-altcard" id="wz-noorden" href="#" role="button">
      <span class="wz-altcard-txt"><span class="wz-altcard-t">No tengo la orden todavía</span><span class="wz-altcard-s">Te explico cómo conseguirla</span></span>{_WZ_CHEVRON}
    </a><div id="wz-result"></div></div>''', ""


def _phone_pair_shell(lang):
    """The computer's «sacale una foto con el celular» block, without its code yet.

    Painted with the step so the «no order» link does not move when service.mjs
    (`pairShellHtml`, the same markup) fills the QR and the link; the CSS shows it
    only on a fine pointer (order_pairing.py, usability finding 19)."""
    lead = i18n.t_or("service.pair.desk_lead",
                     "Si la tenés en papel, sacale una foto con el celular: apuntá la cámara a este código.", lang)
    link = i18n.t_or("service.pair.desk_link", "O abrí este enlace en el celular:", lang)
    return ('<div class="wz-pair" id="wz-pair"><div class="wz-pair-qr" aria-hidden="true"></div>'
            f'<div class="wz-pair-txt"><p>{site_base._esc(lead)}</p><p>{site_base._esc(link)}</p>'
            '<p class="wz-pair-url"><a class="wz-pair-link"></a></p></div></div>')


def _wizard_hours_line(s):
    """The service's hours as the slot step prints them: the weekly text its
    page prints under «Cuándo se atiende» (`shown_hours` — the agendas' hours
    when they say something else than the pack's `horario`) with an hour in
    it, worded as the block's lines (`week_phrases`, the shared hour
    formatter); "" for «según agenda» prose. The change screen said the
    pack's «Martes de 8 a 12 h» while it offered a Wednesday (usability round
    35, F5)."""
    horario = str(shown_hours(s) if isinstance(s, dict) else "").strip()
    if not re.search(r"\d", horario) or "según agenda" in horario.lower():
        return ""
    return ". ".join(site_schedule.week_phrases(horario)) or site_schedule._horario_display(horario)


def _service_short_name(s):
    """The service as its center lists it: a group's sub-type by the sub-type alone.

    «Medicina general - Salud de la mujer» is «Salud de la mujer» in the center's list
    (`format.service_short_names`); the booking steps name it the same way, under a
    breadcrumb that already says the area (usability study 2026-11-26)."""
    svs = [x for x in site_catalog._services() if x.get("centro") == s.get("centro")]
    return format.service_short_names(svs).get(s.get("id")) or s.get("nombre") or ""


def _service_breadcrumb(s, c, include_service=False, short_name=None):
    """Canonical service hierarchy: center › area [› service].

    The information page omits the service because its H1 already names it.
    Wizard steps include the linked service because their H1 names the current
    action instead, by `short_name` (`_service_short_name`) when given.
    """
    cl = site_catalog._cluster_by_id(s.get("cluster")) or {}
    bits = []
    if c.get("name"):
        bits.append(
            f'<a href="/center/{site_base._esc(c["slug"])}">{site_base._esc(c["name"])}</a>'
            if c.get("slug") else site_base._esc(c["name"])
        )
    # On the information page the H1 names the service: an area whose name
    # contains it, or is contained in it («Clínica y medicina general» over
    # «Medicina general»), says it twice (hr-patient review #22, 15.11).
    srv_n = site_base._norm_name(s.get("nombre"))
    cl_n = site_base._norm_name(cl.get("nombre"))
    repite_h1 = (not include_service and srv_n and cl_n
                 and (srv_n in cl_n or cl_n in srv_n))
    # An area named like its center («Zoonosis › Zoonosis», round 25 J8) is the
    # same link twice in a row.
    repite_centro = bool(cl_n.strip()) and cl_n.strip() == site_base._norm_name(c.get("name")).strip()
    if cl.get("nombre") and s.get("cluster") and not repite_h1 and not repite_centro:
        bits.append(f'<a href="/d/{site_base._esc(s["cluster"])}">{site_base._esc(cl["nombre"])}</a>')
    # A cluster and its only service often share the same visible name
    # ("Pediatría › Pediatría"). The hierarchy is still real in data, but
    # repeating it in the breadcrumb adds no orientation.
    nombre = short_name or s.get("nombre")
    if (include_service and nombre
            and srv_n != cl_n
            and site_base._norm_name(nombre) != cl_n):
        bits.append(f'<a href="/service/{site_base._esc(s["id"])}">{site_base._esc(nombre)}</a>')
    sep = ' <span class="svc-crumb-sep">›</span> '
    return ('<nav class="svc-crumb" aria-label="'
            + site_base._esc(i18n.t_or("page.breadcrumb", "Ubicación", i18n.active()))
            + '">' + sep.join(bits) + "</nav>")


def _page_service_appointment(
        sid, *, query_string="", current_user=None, auth_mode="password"):
    """Booking wizard (/service/<id>/book) — a focused flow (mobile-first,
    designed for older patients); service.js builds the wizard: with a
    referral it starts on the upload, without one (scheduled appointment) it
    starts choosing a time. Listings link STRAIGHT here (the product owner 2026-07-12: no
    middle page); the service's reference page lives at /service/<id>."""
    s = site_catalog._service_by_id(sid)
    if not s or not site_availability._offers_appointments(s):
        return None
    s_catalogo = s  # what /api/service-slots reads, before the walk-in rewrite below
    c = site_centers._centers_by_slug().get(s.get("centro")) or {}
    modo = s.get("modo")
    if modo in site_catalog._NO_APPOINTMENT_MODES:
        # Same-day opening: for the wizard it's an appointment like any
        # other (with or without referral depending on the original walk-in
        # mode). Translated here and not in service.js so the client
        # doesn't need to know about this.
        modo = "solicitud_con_orden" if modo == "walkin_con_orden" else "solicitud"
        s = dict(s, modo=modo)

    # wizard-design (2026-07-10): the upload step does NOT show the next
    # appointment or a center reference — just the process context and that
    # step's task. The "when" only shows up on the choose-time step.

    # Link to the clinician who issues the referral: the LIST of Clínica /
    # general medicine (every option and center), not one specific
    # professional — the patient chooses where to book (the product owner 2026-07-17:
    # "instead of transferring to some particular one, transfer to all physicians").
    clinico_href = referral_doctors_href(s, c)
    # the service of the same need at this centre that asks for no order,
    # offered before Medicina General on «No tengo la orden» (round 46, J4)
    sib = no_order_sibling(s_catalogo)
    sin_orden = {"nombre": sib.get("nombre") or "", "href": f'/service/{sib["id"]}/book'} if sib else None

    # Escape-hatch contact for the minimal footer (help_contact_html):
    # the installation's help line, else ONE WhatsApp for the center or its
    # phone — never a made-up number. Replaces the old "How to get there and
    # contact" dropdown (the reference page lives at /center/…).
    contacto = site_centers.help_contact_html(
        c, i18n.t_or("wizard.contact.center_fallback", "el centro", i18n.active()))

    pasos_estimados = _estimated_steps(modo, query_string, current_user)
    cl = site_catalog._cluster_by_id(s.get("cluster")) or {}
    medico = _wizard_doctor(s, query_string)
    titulo = i18n.t("wizard.title.solicitud", i18n.active()) if modo == "solicitud" else i18n.t("wizard.title.orden", i18n.active())
    tab_tail = f' · {s["nombre"]} | {theme.brand_name()}'
    corto = _service_short_name(s)
    data = site_base._json_inline({
        "servicio": s,
        # what the steps call it: the sub-type alone when the pack files it under a group
        "servicio_corto": corto,
        # the declared days and hours, one line over the slot grid (round 4
        # J48), in the visitor's language; "" for «según agenda» or no hour
        "horario_linea": _wizard_hours_line(s),
        # the most open appointments of this service one patient may hold;
        # null when a doctor sets its own (round 5 J73)
        "limite_turnos": _wizard_booking_limit(s),
        "centro": c,
        # the service's room, read once («Consultorio 5»), for the card under
        # the center's address (usability round 20, J6); "" when none is posted
        "consultorio": site_centers._room_text(s["consultorio"]) if s.get("consultorio") else "",
        "cluster": cl,
        "clinico_href": clinico_href,
        "sin_orden": sin_orden,
        # Confirmá says "the account you verified with RENAPER" and shows the
        # "Verified account" stamp: both are true ONLY in federated mode.
        # Travels server-side so the screen doesn't change after the first paint.
        "auth_mode": auth_mode,
        "puede_cambiar_centro": site_catalog._can_change_center(s),
        "pasos_estimados": pasos_estimados,
        # the doctor the link names, for the card and «Turno con <médico>»;
        # `titulo` is the tab's general first part, back when the time
        # changes; `tab_tail` the part after it, never cut out of the title
        "medico": medico,
        "titulo": titulo,
        "tab_tail": tab_tail,
    })
    h1 = _h1_wizard(modo, query_string, current_user, medico=medico)
    # the tab says what the title says: «Turno con <médico> · <servicio>»
    pestana = h1 if medico and _slot_chosen(modo, query_string) else titulo
    # If the open account is outside the age range, we don't show the
    # referral upload even for an instant. The client checks the
    # dependents and paints the selector/sign-up before accepting any document.
    try:
        from app.cuentas import accounts
        edad_actual = accounts._age_years((current_user or {}).get("nacimiento"))
    except Exception:
        edad_actual = None
    limites_edad = s.get("edad") or {}
    # «Cambiar día» moves a turno that already passed this gate (it may be a dependent's).
    fuera_edad = not _is_change(query_string) and (
        edad_actual is not None and
        ((limites_edad.get("min") is not None and edad_actual < int(limites_edad["min"])) or
         (limites_edad.get("max") is not None and edad_actual > int(limites_edad["max"])))
    )
    es_cambio = _is_change(query_string)
    con_slot = bool((urllib.parse.parse_qs(query_string or "").get("slot") or [""])[0])
    skeleton = (_schedule_skeleton(s_catalogo, c, query_string, current_user)
                if modo in ("solicitud", "solicitud_con_orden")
                and pasos_estimados[:1] == ["horario"] and not fuera_edad
                and not (es_cambio and con_slot)
                else "")
    initial_steps, initial_sub, initial_form, initial_host_class = _first_wizard_step(
        modo, pasos_estimados, skeleton,
        auto=site_availability.confirms_itself(s_catalogo),
        change=es_cambio, slot=con_slot)
    if initial_form and fuera_edad:
        initial_steps = ""
        # The age gate replaces the schedule boot shell altogether. Keeping
        # its reservation class here would leave an empty 600px region below
        # the real, short age-check message.
        initial_host_class = ""
        initial_form = (f'<div class="sec"><p class="svc-sub">'
                         f'{i18n.t("wizard.age_check.checking", i18n.active())}</p></div>')
        initial_sub = ""
        h1 = i18n.t("wizard.age_check.h1", i18n.active())
        pestana = titulo
    context = _service_breadcrumb(s, c, include_service=True, short_name=corto)
    initial_host_attr = (f' class="{initial_host_class}"' if initial_host_class else "") + (
        ' data-skel="1"' if skeleton and initial_host_class else "")
    body = f"""
  <div class="svc-head">
    {context}
    <h1 class="h1 h1--focus" id="svc-title">{h1}</h1>
    <div id="svc-steps">{initial_steps}</div>
  </div>
  <p id="svc-sub" class="svc-sub">{initial_sub}</p>
  <div id="svc-form-host"{initial_host_attr}>{initial_form}</div>
  {site_shell._booking_launcher_anchor()}
  <script id="svc-data" type="application/json">{data}</script>
  <script type="module" src="{static_fingerprint.url('platform/photo-zoom.mjs')}"></script>
  {site_listing._turnos_controller_scripts("service.mjs", host_id="svc-form-host", capture_upload=(modo == "solicitud_con_orden"))}
"""
    desc = (f'{titulo} para {s["nombre"]} en '
            f'{c.get("name") or site_identity.get("city")}. Completá el trámite online.')
    # No menu item is lit on a wizard page (it is a task, not the Centros
    # section): an empty section also keeps nav.mjs's path fallback empty.
    return site_shell._shell(pestana + tab_tail, "", body,
                  desc, chrome="focus", contacto=contacto, index=False)


def _service_info_page_link_html(s):
    """Link from a service page to the information page whose
    `page.related_clusters` lists the service's cluster (info_pages.py) --
    e.g. the vacunatorio service -> /vacunacion. Empty when there is none."""
    try:
        from app.patient_web import info_pages
        found = info_pages.related_page_for_service(s)
    except Exception:  # noqa: BLE001 -- a broken pack never breaks the service page
        return ""
    if not found:
        return ""
    slug, h1 = found
    lead = i18n.t_or("service.info_page_lead", "Más información:", i18n.active())
    return (f'<p class="svc-lede">{site_base._esc(lead)} '
            f'<a class="stz-link" href="/{site_base._esc(slug)}">{site_base._esc(h1)}</a></p>')


def _service_request_band(s, turno_href):
    """The next-appointment band of a request-based service's page, with its ONE action (the wizard)."""
    # Next-appointment band. The usability study found people read the
    # band's appointment as the ONLY one available (the product owner, 2026-07-12). Now
    # the first free appointment IS the button, and next to it there's a
    # second, deliberately quieter, explicit way out ("Choose other times"):
    # two buttons make it visible there's more than one option and which is
    # the fastest. The time is said ONCE — in the button; the band's text
    # doesn't repeat it.
    px = site_availability._service_next(s)
    if px.get("kind") == "cerrado":
        return ""  # the notice above is the whole answer: no band, no button
    hay_turno = px.get("kind") == "turno"
    band_off = "" if hay_turno else " mp-band--off"
    # No "Con orden" label on the band (responsable del producto, 2026-07-29): the "Cómo
    # funciona" card right below already explains the full referral — here
    # it would be the same word for the fourth time on one screen. The
    # DOCTOR's band keeps it: that page has no sign, so there it's the only mention.
    if hay_turno:
        # The button carries the preselected appointment to the wizard
        # (?slot=…): one click and it's already chosen — the wizard skips
        # the "When" step. The button speaks the SAME language as the
        # listing cell (the product owner, 2026-07-14, "make the interface consistent in
        # general"): verb + date ("Sacar el viernes 17 de julio, 13:00"),
        # color by proximity, and the secondary one is called "Más
        # horarios" everywhere — one action, one name.
        slot = f'{px.get("dia", "")}T{px.get("hora", "")}'
        # ONE action button, and it is the time — for a service that needs a
        # referral too (the product owner, 2026-11-16; replaces 19/10's
        # «Subí tu orden» button): the time is chosen first, uploading the
        # referral is the wizard's next step.
        band_k = i18n.t_or("service.band.next_label", "Primer turno libre", i18n.active())
        return (
            f'<div class="mp-band mp-band--turno">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
            f'<div class="mp-band-txt">'
            f'<div class="mp-band-k">{band_k}</div>'
            f'</div>'
            f'<div class="mp-band-actions">'
            f'<a class="mp-cta mp-cta--{site_studies._cta_bucket(px.get("dia"))}" '
            f'href="{turno_href}?slot={site_base._esc(slot)}">{site_studies._book_label_html(px)}</a>'
            f'<a class="mp-more mp-more--btn" href="{turno_href}?slots=1">{i18n.t_or("listing.more_times", "Más horarios", i18n.active())}</a>'
            f'</div></div>')
    elif px.get("habilita"):
        # ?slots=1: «Contanos tu caso» opens the case first, the referral
        # after it and optional (usability round 14, J5)
        # and where the same care has a turno sooner (round 21, J3)
        return site_studies._habilita_band(px["habilita"], turno_href + "?slots=1",
                                           otros=site_listing._same_care_sooner(s),
                                           nombre_propio=s.get("nombre") or "")
    else:
        # With no online schedule there's no appointment to offer.
        # Consistent with the listings' cell (the product owner, 2026-07-14: "same
        # layout, colors, texts"): INK-colored "Sacar turno" button + the
        # SAME plain-text note "La fecha la confirma el centro". No "Turnos"
        # eyebrow (ui-rules) and no sub that repeats what the note already says.
        return (
            f'<div class="mp-band{band_off}">'
            f'<span class="mp-band-ico" aria-hidden="true">{site_shell._CAL_ICON}</span>'
            f'<div class="mp-band-txt">'
            f'<div class="mp-band-note">{i18n.t_or("listing.date_confirmed", "La fecha la confirma el centro", i18n.active())}</div></div>'
            f'<div class="mp-band-actions">'
            f'<a class="mp-cta mp-cta--ink" href="{turno_href}">'
            f'{i18n.t_or("listing.book", "Sacar turno", i18n.active())}</a></div>'
            f'</div>')


def _pami_applies(current_user):
    """Whether the PAMI note speaks to this visitor (hr-patient review #5,
    15.11): an anonymous visitor, or one whose coverage is unknown, may be a
    PAMI member; a signed-in patient whose stored coverage names insurers,
    none of them PAMI, gets no note addressed to someone else."""
    if not current_user:
        return True
    cob = current_user.get("cobertura")
    cob = cob if isinstance(cob, dict) else {}
    # Both stored shapes: the list `obras_sociales` and the old single one.
    os_ = cob.get("obras_sociales")
    os_ = os_ if isinstance(os_, list) else [cob.get("obra_social")]
    nombres = [str(x.get("nombre") or "") if isinstance(x, dict) else str(x or "") for x in os_]
    prepaga = cob.get("prepaga")
    if isinstance(prepaga, dict):
        nombres.append(str(prepaga.get("nombre") or ""))
    elif prepaga:
        nombres.append(str(prepaga))
    nombres = [n for n in nombres if n.strip()]
    if not nombres:
        return True
    # The registry also writes it «INSSJP» or «...JUBILADOS Y PENSIONADOS».
    from app.cuentas import health_coverage
    for n in nombres:
        t = " " + health_coverage._normalize(n) + " "
        if " pami " in t or "inssjp" in t.replace(" ", "") or "jubilados y pensionados" in t:
            return True
    return False


def referral_doctors_href(s, c=None):
    """Where a person without the referral books the doctor who gives it:
    the LIST of Clínica / general medicine (every option and center), not one
    professional (the product owner 2026-07-17: "transfer to all physicians");
    the service's center when the catalog has no such list. The ONE source of
    the wizard's «Sacar turno con Medicina General» and of the service page's
    no-order line (usability round 39, D5)."""
    gen = next((x for x in site_catalog._services() if site_availability._is_clinical(x)), None)
    if gen and gen.get("cluster"):
        return f'/d/{site_base._esc(gen["cluster"])}'
    if c is None:
        c = site_centers._centers_by_slug().get((s or {}).get("centro")) or {}
    return f'/center/{c["slug"]}' if c.get("slug") else ""


def no_order_sibling(s, services=None):
    """The service of the same centre that serves the same need and asks for
    no order, or None (usability round 46, J4: «No tengo la orden» of
    Ginecología y Obstetricia sent a pregnant patient to Medicina General for
    a referral while Control prenatal, at the same Maternity Center, needs
    none). Same centre, the same area (`cluster`, never the catch-all: one
    lay word such as «presión» is shared across areas — Cardiología and
    Enfermería — and is no common need, code review of round 46, R2), the
    same age range, bookable
    right now (a walk-in is no «turno», a closed service would end on its
    closure notice, R1), never general medicine (it already has its own
    line), and at least one lay phrase in common — the more phrases, the
    nearer the need."""
    if not s or not site_catalog.requires_referral(s.get("modo")) or not s.get("cluster"):
        return None
    # the catch-all area («Otras especialidades») gathers unrelated services
    if (site_catalog._cluster_by_id(s.get("cluster")) or {}).get("catch_all"):
        return None
    propias = {site_base._norm_name(p).strip() for p in (s.get("palabras") or []) if str(p).strip()}
    if not propias:
        return None
    edad = _age_band(s)
    mejor, comunes_mejor = None, 0
    for x in (site_catalog._services() if services is None else services):
        if x is s or x.get("id") == s.get("id") or x.get("centro") != s.get("centro"):
            continue
        if x.get("cluster") != s.get("cluster"):
            continue
        if site_catalog.requires_referral(x.get("modo")) or x.get("modo") in site_catalog._NO_APPOINTMENT_MODES:
            continue
        if not site_availability._offers_appointments(x) or site_availability._is_clinical(x):
            continue
        if _age_band(x) != edad:
            continue
        comunes = len(propias & {site_base._norm_name(p).strip() for p in (x.get("palabras") or [])})
        if comunes > comunes_mejor:
            mejor, comunes_mejor = x, comunes
    return mejor


def _age_band(s):
    """`(min, max)` of a service's age range as numbers, None for an open end:
    `{}`, a missing key, null, 0 as the lower bound and "15" vs 15 are the same
    range (code review of round 46, N2)."""
    e = s.get("edad") or {}
    out = []
    for k in ("min", "max"):
        try:
            v = int(e.get(k)) if e.get(k) not in (None, "") else None
        except (TypeError, ValueError):
            v = None
        out.append(None if k == "min" and v == 0 else v)
    return tuple(out)


def _no_order_html(s):
    """The way without the referral, on the page of a service booked with one
    (usability round 39, D5): it lived only in the wizard, behind «No tengo
    la orden todavía». One phrase and the wizard's own link; nothing for a
    service with no order, for the clinic that gives it, or where a center
    sees animals (no medical order exists there). A service of the same need
    at the same centre that asks for no order comes first (round 46, J4)."""
    if s.get("modo") != "solicitud_con_orden" or site_availability._is_clinical(s):
        return ""
    if site_centers.sees_animals(s.get("centro")):
        return ""
    lang = i18n.active()
    # the sibling is named before the general-medicine link is looked up, so
    # the page says it wherever the wizard does (code review of round 46, N1)
    hermano = ""
    sib = no_order_sibling(s)
    if sib:
        linea = site_base._esc(i18n.t_or("service.order.sibling_line",
                                         "{service}, en este mismo centro, no pide orden.", lang))
        enlace_sib = (f'<a href="/service/{site_base._esc(sib["id"])}">'
                      f'{site_base._esc(sib.get("nombre"))}</a>')
        hermano = f'<p>{linea.replace("{service}", enlace_sib)}</p>'
    href = referral_doctors_href(s)
    if not href:
        return hermano
    # the destination's name in the sentence is the link, never an action
    # label after it (code review of round 39, finding 9)
    texto = site_base._esc(i18n.t_or("service.order.no_order_line",
                                     "¿Todavía no tenés la orden? Te la da un médico de {service}.", lang))
    nombre = i18n.t_or("service.order.general_medicine", "Medicina General", lang)
    enlace = f'<a href="{href}">{site_base._esc(nombre)}</a>'
    return f'{hermano}<p>{texto.replace("{service}", enlace)}</p>'


def _service_request_cartel_html(s, current_user=None):
    """The referral that's needed (the sign), the way without it and the PAMI
    note, in the same card; '' without any."""
    # The referral that's needed (sign) + PAMI note, in the same card. The
    # heading is "Cómo funciona" (not "Necesitás una orden médica"): the
    # authored sign almost always starts with "Necesitás una orden…" and
    # would end up repeated word for word.
    pami_txt = s.get("pami") if _pami_applies(current_user) else ""
    cartel = cartel_text(s)
    sin_orden = _no_order_html(s)
    if not (cartel or pami_txt or sin_orden):
        return ""
    cartel = f'<p>{site_base._esc(cartel)}</p>' if cartel else ""
    pami = f'<p>{site_base._esc(pami_txt)}</p>' if pami_txt else ""
    return (f'<div class="cartel">{site_availability._BANNER_ICON}<div><p class="ct-h">'
            f'{i18n.t_or("service.how_it_works", "Cómo funciona", i18n.active())}</p>'
            f'{cartel}{sin_orden}{pami}</div></div>')


_SENTENCES = re.compile(r"(?<=[.!])\s+|\n+")
# The stock opening the panel writes for a request the centre reviews — the
# same pattern as admin-content.mjs CARTEL_PIDE, which swaps it when the mode
# changes; read on the pack's own (Spanish) text.
_STOCK_REQUEST = re.compile(r"^Pedí tu turno acá y [^.]+? te lo confirma\.")


def _confirmation_of_the_mode(s, texto):
    """The sign with its confirmation sentence from the service's mode: a
    service that confirms itself (`site_availability.confirms_itself`, the
    booking's one rule: `auto_confirmar`, or a same-day opening) whose pack
    sign opens with the stock «Pedí tu turno acá y el hospital te lo
    confirma.» gets the code's sentence in its place; the rest of the sign
    stays. The sign said the hospital confirms over a turno confirmed on the
    spot (usability round 36, J8); every mode reads the rule, a referral
    request that confirms itself too (code review of round 36, finding 5).
    The pack's Spanish source decides, so a translated sign is read the
    same; a hand-written opening stays."""
    if not texto or not site_availability.confirms_itself(s):
        return texto
    fuente = texto
    try:
        crudo = next((r for r in site_catalog._services(localize=False) if r.get("id") == s.get("id")), None)
        fuente = str((crudo or {}).get("cartel") or texto)
    except Exception:  # noqa: BLE001 — the shown text decides
        pass
    if not _STOCK_REQUEST.match(fuente.strip()):
        return texto
    frases = [f for f in _SENTENCES.split(texto) if f.strip()]
    propia = i18n.t_or("service.sign.confirms_itself", "Pedí tu turno acá y queda confirmado en el momento.",
                       i18n.active())
    return " ".join([propia, *(f.strip() for f in frases[1:])])


def cartel_text(s, semanal=None):
    """The service's sign («Cómo funciona») without its own copy of the
    hours when the page prints «Cuándo se atiende»: a sentence of the sign
    that reads as days and hours overlapping the service's posted `horario`
    or the hours the block prints is the hand-kept hours line, and the block
    is the one place that says them. The sign said «Se atiende: martes de 8
    a 12 h» over a block, read from the agendas, of Tuesday 8–10 and 12–13:30,
    Wednesday and Friday (usability round 35, F5). Hours of something else
    («las indicaciones, de 10 a 13») stay; with no block the sign is whole.
    `semanal`: the service's `shown_hours` when the caller has them.

    Only a sentence that STATES the hours goes (code review of round 35,
    finding 9): besides its days and hours it holds no word but the page's
    own names for them («Cuándo se atiende», «Horarios», «Atención») and the
    words of the posted `horario`. «Los turnos se dan por teléfono de lunes
    a viernes de 8 a 12» says something else with those hours and stays."""
    from app.core import hours_parse
    from app.patient_web import catalog
    texto = _confirmation_of_the_mode(s, str(s.get("cartel") or "").strip())
    if semanal is None:
        semanal = shown_hours(s) if texto else ""
    if not texto or not semanal:
        return texto
    semanas = [w for w in (hours_parse.parse(t) for t in (s.get("horario"), semanal)
                           if isinstance(t, str)) if w]

    def palabras(frase):
        return {p for p in re.findall(r"[^\W\d_]{4,}", hours_parse._RE.sub(" ", hours_parse._norm(frase)))}

    # the sign is the pack's text: its own language and the page's
    rotulos = [i18n.t_or(k, d, lang) for lang in dict.fromkeys(("es", i18n.active())) for k, d in (
        ("page.service.when", "Cuándo se atiende"), ("service.hours_title", "Horarios"),
        ("page.hours.time", "Horario"), ("service.success.row_service", "Atención"))]
    propias = set().union(*(palabras(t) for t in [*rotulos, str(s.get("horario") or "")]))

    def es_propia(p):
        return p in propias or p.rstrip("s") in propias or p + "s" in propias

    def es_el_horario(frase):
        dicho = hours_parse.parse(frase) or {}
        solapa = any(catalog._overlaps(o, p) for w in semanas
                     for dia, ops in dicho.items() for o in ops for p in w.get(dia) or [])
        return solapa and all(es_propia(p) for p in palabras(frase))

    return " ".join(f.strip() for f in _SENTENCES.split(texto) if f.strip() and not es_el_horario(f))


def _service_request_prep_html(s):
    """How to prepare: the catalog's preparation and the entry point to the assistant that reads the referral."""
    # The catalog's preparation + the entry point to the assistant that
    # reads the referral. Until 2026-07-29 only the assistant lived here,
    # because on a generic page like "Ecografía" an approximate instruction
    # is worse than none (the abdominal and the breast ones ask for
    # different things). With attendance preparations — vaccination,
    # consult, dentistry, mental health — that rule left mute exactly the
    # ones that DON'T depend on any referral. Now both show: the catalog's
    # says what's already known (and when it truly depends on the
    # procedure, its own summary says so), and the assistant is still the
    # path to the exact one.
    prep_cuerpo, prep_teaser = site_preparation._prep_section_html(s), site_preparation._prep_teaser_html(s)
    if not (prep_cuerpo or prep_teaser):
        return ""   # a title alone isn't a section
    return (
        '<section class="prep prep--pagina" aria-labelledby="svc-prep-title">'
        f'<h2 class="prep-h" id="svc-prep-title">{i18n.t_or("service.prep_heading", "Cómo prepararte", i18n.active())}</h2>'
        f'{prep_cuerpo}{prep_teaser}'
        "</section>"
    )


_EXTRA_HORIZON_DAYS = 60


def _service_extra_dates(s, now=None, fuentes=None):
    """`[{fecha, desde, hasta}]` of the one-off `extra` days its professionals
    open for THIS service in the coming weeks: the weekly «Cuándo se atiende»
    said «Miércoles, viernes y sábado» while «Quién atiende» offered a Friday
    08:00 outside it (usability round 13, J3). The doctor's page already names
    such a day by its date (`site_doctor_schedule._schedule_lines`).
    `fuentes`: the agendas to read when the caller already has them."""
    import datetime as _dt
    from app.modules.turnos import doctor_windows
    hoy = (now or site_base._now_art()).date()
    tope = hoy + _dt.timedelta(days=_EXTRA_HORIZON_DAYS)
    if fuentes is None:
        fuentes = [src for m in service_doctors(s)[0] for src in doctor_windows.for_service(m, s)]
    fuentes, dias = [src for src in fuentes if isinstance(src, dict)], set()
    for src in fuentes:
        for e in (src.get("excepciones") or []):
            if e.get("tipo") != "extra":
                continue
            try:
                d = _dt.date.fromisoformat(str(e.get("fecha") or ""))
            except ValueError:
                continue
            if hoy <= d <= tope:
                dias.add(d)
    # the site's own rule for a one-off window (`_extra_windows`): not on a
    # closed day, not a copy of that weekday's regular band — and, said of the
    # SERVICE, not wholly inside the hours a colleague keeps that weekday
    out = set()
    for d in dias:
        habitual = _joined_spans(_regular_spans(fuentes, d))
        for _c, _s, desde, hasta in site_doctor_schedule._extra_windows(fuentes, d):
            if desde < hasta and _spans_outside([(desde, hasta)], habitual):
                out.add((d.isoformat(), desde, hasta))
    return [{"fecha": f, "desde": a, "hasta": b} for f, a, b in sorted(out)][:6]


def _walkin_next_html(s):
    """Under a walk-in's week, when to come next: the window its search row
    and its centre's list name, each group's with its day — «Próxima
    atención: Hoy de 8 a 11:30; Mié 9 de 8 a 11:30 (odontopediatría)».
    The page listed weekdays only, and a parent never learnt the date of the
    next children's morning (usability round 36, J4). The walk-in page's own
    body prints it, from the listing cell's reading
    (`site_availability.walkin_reading`: its closures and the doctors' leave,
    none for a desk-handed appointment), with the week block's note class
    (code review of round 36, findings 1, 2 and 10). '' for a service booked
    by appointment or a sign that is no schedule."""
    if s.get("modo") not in ("walkin", "walkin_con_orden"):
        return ""
    w = site_availability.walkin_reading(s)
    if not w:
        return ""
    texto = w["texto"] if w["open"] else i18n.t_or(
        "service.walkin.next", "Próxima atención: " + w["texto"], i18n.active(), when=w["texto"])
    return f'<p class="svc-hours-note svc-hours-next">{site_base._esc(texto)}</p>'


def _service_extra_dates_html(s):
    """The one-off days under the weekly grid, one line each, as on the doctor's page."""
    filas = _service_extra_dates(s)
    if not filas:
        return ""
    return f'<div class="mp-ag">{site_schedule._week_lines_html(filas, None, under_week=True)}</div>'


def agenda_reading(s):
    """`(ventanas, fuentes)` from ONE walk of the roster: the windows its
    professionals keep for THIS service (what `_service_extra_dates` reads) and
    the agendas it books from — those windows, else its own agenda. Whoever
    needs both for one service reads them here once and hands them on (a chat
    result walked the whole roster three times)."""
    from app.modules.turnos import doctor_windows
    ventanas = [src for m in service_doctors(s)[0] for src in doctor_windows.for_service(m, s)]
    fuentes = ventanas
    if not fuentes and doctor_windows._bands(s.get("agenda")):
        fuentes = [s["agenda"]]
    return ventanas, fuentes


def _agenda_sources(s):
    """The agendas THIS service books from: its professionals' windows for it, else its own."""
    return agenda_reading(s)[1]


def _regular_spans(fuentes, d):
    """`{(desde, hasta)}` of the weekly bands open on the date `d`."""
    from app.modules.turnos import doctor_windows
    tramos = set()
    for src in fuentes:
        # `_bands` also reads the older flat agenda (top-level dias/desde/hasta)
        for v in schedule_policy.bands_for_day(doctor_windows._bands(src), d) or []:
            a, b = doctor_windows.hhmm(v.get("desde")), doctor_windows.hhmm(v.get("hasta"))
            if a and b and a < b:
                tramos.add((a, b))
    return tramos


def _joined_spans(tramos):
    """Overlapping windows of two professionals read as one span."""
    unidos = []
    for a, b in sorted(tramos):
        if unidos and a <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(b, unidos[-1][1]))
        else:
            unidos.append((a, b))
    return unidos


def _spans_outside(tramos, base):
    """The parts of `tramos` that no span of `base` (joined, sorted) covers."""
    fuera = []
    for a, b in _joined_spans(tramos):
        for x, y in base:
            if y <= a or x >= b:
                continue
            if x > a:
                fuera.append((a, x))
            a = max(a, y)
            if a >= b:
                break
        if a < b:
            fuera.append((a, b))
    return fuera


def service_day_hours(s, dia, fuentes=None):
    """`{"tramos": [(desde, hasta)], "extra": [(desde, hasta)]}`: the hours THIS
    service books on one date — the weekly bands of that weekday plus the
    day's one-off openings — and, apart, the hours of that date outside what
    the service usually books that weekday. «Usually» is said of the service,
    whoever attends: a dated opening of one professional inside a colleague's
    weekly band is not outside anything (a colleague closed that one day still
    counts). The chat says them next to the slot it offers: «los martes desde
    las 13» over a Tuesday 08:00 of a dated opening was a wrong fact (usability
    round 25, J1). `fuentes`: the service's agendas when the caller already
    has them (`_agenda_sources`)."""
    import datetime as _dt
    try:
        d = _dt.date.fromisoformat(str(dia or ""))
    except ValueError:
        return {"tramos": [], "extra": []}
    fuentes = [src for src in (_agenda_sources(s) if fuentes is None else fuentes) if isinstance(src, dict)]
    abiertas = [src for src in fuentes if not any(
        e.get("tipo") == "cerrado"
        for e in site_availability._day_exceptions(src.get("excepciones") or [], d.isoformat()))]
    abre = {(a, b) for _c, _s, a, b in site_doctor_schedule._extra_windows(abiertas, d) if a < b}
    habitual = _joined_spans(_regular_spans(fuentes, d))
    return {"tramos": _joined_spans(_regular_spans(abiertas, d) | abre),
            "extra": _spans_outside(abre, habitual)}


def shown_hours(s, fuentes=None):
    """The weekly hours a service page prints under «Cuándo se atiende»: the
    pack's `horario`, or the hours the booking offers when they say something
    else (round 15, J4); '' for the «según agenda» placeholder. `fuentes`: the
    service's agendas when the caller already has them (`agenda_reading`)."""
    horario_svc = (s.get("horario") or "").strip()
    if "según agenda" in horario_svc.lower():
        horario_svc = ""
    # the pack's own wording stays when it says the same («domingos»)
    agenda_txt = _horario_de_agenda(s, fuentes=fuentes)
    if (agenda_txt and _solo_horario(horario_svc)
            and _mismo_horario(agenda_txt) != _mismo_horario(horario_svc)):
        horario_svc = agenda_txt
    return horario_svc


def service_hours_text(s, semanal=None, ventanas=None):
    """The hours of a service in one sentence, as its page prints them: the
    weekly text under «Cuándo se atiende» (`shown_hours`, in the visitor's
    language) and then each dated opening listed under it («Además, el martes
    22 de diciembre, 08:00 – 12:00»). '' when the page prints no hours of the
    service. Whoever tells the hours outside the page says this (the chat
    printed the pack's raw «Martes de 13Hs» beside a page that said until
    15:30 and one more date — usability round 26, J1). `semanal`: the
    `shown_hours` of the service when the caller already read them;
    `ventanas`: its professionals' windows for it, the same way
    (`agenda_reading`)."""
    if semanal is None:
        semanal = shown_hours(s)
    if not semanal:
        return ""
    # hours with no closing time are said as the weekly card prints them
    # («Martes, a las 13:00», round 27 J9), never the pack's «Martes de 13Hs»
    partes = [site_schedule.week_card_text(semanal)
              or site_schedule._horario_display(semanal).strip().rstrip(".")]
    partes.extend(_extra_date_phrases(s, ventanas))
    return ". ".join(p for p in partes if p)


def _extra_date_phrases(s, ventanas=None):
    """The dated openings the page lists under the week, one phrase each —
    the same lines `_service_extra_dates_html` prints, label and hours."""
    return [site_schedule._line_phrase(li) for li in site_schedule._week_lines(
        _service_extra_dates(s, fuentes=ventanas), None, under_week=True)]


def service_hours_lines(s, semanal=None, ventanas=None):
    """The hours of a service as the lines of its page's weekly card, every
    day of it, then each dated opening — the structure the chat prints under
    an answer about when the service attends (usability round 30, J1/J11), in
    the visitor's language. A text the card does not draw (a note) is one
    line as the page prints it. [] when the page prints no hours."""
    if semanal is None:
        semanal = shown_hours(s)
    if not semanal:
        return []
    lineas = (site_schedule.week_phrases(semanal)
              or [site_schedule._horario_display(semanal).strip().rstrip(".")])
    lineas.extend(_extra_date_phrases(s, ventanas))
    return [li for li in lineas if li]


def weekday_hours_lines(s, weekday, semanal=None, ventanas=None):
    """The lines of `service_hours_lines` for ONE weekday (0 = Monday): that
    day's weekly hours first, then the dated openings that fall on it. «el
    lunes que me dijiste» got only the one-off Monday and lost the weekly
    Monday hours (usability round 31, J9). [] when the page prints no hours
    on that day."""
    import datetime as _dt
    if semanal is None:
        semanal = shown_hours(s)
    dia = (int(weekday) + 1) % 7  # the week rows count from Sunday
    filas = [{**f, "dias": [dia]} for f in site_schedule._week_card_rows(semanal or "")
             if dia in f["dias"]]
    lineas = [site_schedule._line_phrase(li) for li in site_schedule._week_lines(filas, None)]
    extras = []
    for e in _service_extra_dates(s, fuentes=ventanas):
        try:
            if _dt.date.fromisoformat(str(e.get("fecha"))[:10]).weekday() == int(weekday):
                extras.append(e)
        except ValueError:
            continue
    lineas.extend(site_schedule._line_phrase(li)
                  for li in site_schedule._week_lines(extras, None, under_week=True))
    return [li for li in lineas if li]


def _horario_de_agenda(s, now=None, fuentes=None):
    """The weekly hours the booking really offers for THIS service, written as
    a pack's Spanish `horario` («Lunes a viernes de 7 a 11 h») so the week grid
    reads it: the regular windows of its professionals for it, else its own
    agenda. '' when it books from no window. Pinamar's Radiografía said «8 a
    11 h» over a 07:00 slot (usability round 15, J4): what is offered wins.
    A week of regular bands — closures and one-off days are the grid's and
    `_service_extra_dates`' business."""
    if s.get("modo") in ("walkin", "walkin_con_orden"):
        # by arrival: the same hours its listing cell reads (the windows of
        # the people tagged on it, when the posted text has no closing time)
        horas = site_availability._walkin_hours(s)
        return horas if horas != (s.get("horario") or "") else ""
    if not site_availability._offers_appointments(s):
        return ""
    if fuentes is None:
        fuentes = _agenda_sources(s)
    if not fuentes:
        return ""
    return site_schedule.weekly_hours_text(fuentes, (now or site_base._now_art()).date())


def _mismo_horario(texto):
    """A `horario` folded for comparison: case, plural weekdays, «8:30»/«8.30»
    and «08» written as «8» say the same hours."""
    t = re.sub(r"\s+", " ", str(texto or "").lower()).strip()
    t = re.sub(r"\b(lunes|martes|miércoles|jueves|viernes|sábado|domingo)s?\b", r"\1", t)
    t = re.sub(r"\b0?(\d{1,2})[.:](\d{2})\b", lambda m: m.group(1) + ("" if m.group(2) == "00" else "." + m.group(2)), t)
    return re.sub(r"\b0(\d)\b", r"\1", t)


_solo_horario = site_schedule.solo_horario


def _service_request_place_html(s, c):
    """Where it is and when (center, address, phone, office, age, schedule): the block and the weekly grid."""
    # Where it is: center + address + phone + office + schedule + age,
    # together and in plain sight (same block as the doctor's "Atiende en").
    # The address is plain text: the center's name in the heading already
    # opens its page, where the route is (the product owner, 2026-11-19: no
    # Google Maps links outside the center's own page).
    ref = []
    if c.get("address"):
        ref.append(f'<div class="ci"><span class="ci-ico">{site_shell._PIN_ICON}{site_base._esc(c["address"])}</span></div>')
    ref.extend(f'<div class="ci">{a}</div>' for a in site_centers._center_call_links(c, "stz-link ci-ico"))
    if s.get("consultorio"):
        ref.append(site_centers._room_line_html(s["consultorio"]))
    # The service's real schedule → weekly grid (platform/week.mjs, same as on the
    # doctor's page). "Con turno, según agenda" isn't a schedule (it's a
    # spreadsheet placeholder): in that case, the center's own schedule instead.
    # the hours the booking offers win over the posted text (round 15, J4)
    horario_svc = shown_hours(s)
    semana_html = ""
    if horario_svc:
        semana_html = (site_listing._week_markup(horario_svc, i18n.t_or("page.service.when", "Cuándo se atiende", i18n.active()))
                       + _service_extra_dates_html(s))
    elif c.get("horario"):
        ref.append(f'<div class="ci"><span class="ci-k">{i18n.t_or("page.hours.time", "Horario", i18n.active())}</span> {site_base._esc(c["horario"])}</div>')
    et = site_centers._age_text(s)
    if et:
        ref.append(f'<div class="ci"><span class="ci-k">{i18n.t_or("service.age_label", "Edad", i18n.active())}</span> {site_base._esc(et)}</div>')
    # the place, and under it the unit or venue inside it — a hierarchy, never
    # one long line with «·» (product owner, 2026-11-24)
    cell = site_centers.center_cell(c, s.get("sede"))
    if not cell["centro"]:
        return "", semana_html
    lugar = site_base._esc(cell["centro"])
    if cell["centro_href"]:
        lugar = f'<a href="{site_base._esc(cell["centro_href"])}">{lugar}</a>'
    return (
        f'<div class="mp-lugar">'
        f'<h2 class="mp-lugar-h">{i18n.t_or("service.seen_at", "Se atiende en", i18n.active())} '
        f'{lugar}</h2>{site_centers.center_sub_html(cell)}'
        f'{"".join(ref)}</div>'), semana_html


@site_catalog.notices_once
def _service_request_doctors_html(s):
    """Who sees you: the doctors of the service, with the scripts their listing needs; ('', '') without any."""
    meds, _tagged = service_doctors(s)
    if not meds:
        return "", ""
    canon = site_listing.canonical_doctors()
    # Every row reads THIS service at THIS centre: a doctor listed here because
    # untagged hours here book it (`service_doctors`' inferred ones) showed
    # their home service's earliest date and linked into another centre's
    # booking (usability round 49 J1: «mié 9» at the hospital, «sáb 26 dic» at
    # another CAPS, on CAPS Valeria's Cardiología). No slot here → no date.
    rows = [site_listing._doctor_listing_row(m, s, canon=canon) for m in meds]
    meds_html = site_listing._listing_block(
        "service-doctors", site_listing._cols("medico", "proximo"), rows,
        {"title": i18n.t_or("service.who_sees", "Quién atiende", i18n.active()), "rowHref": "href",
         # a wire value, never a translation (code review of round 40, 9)
         "rank": "popularidad"},
        in_column=True)
    return meds_html, site_listing._LISTING_SCRIPT


def service_doctors(s):
    """(doctors, tagged): who sees patients of this service, by name — the
    list «Quién atiende» shows on the service page and the wizard offers
    over a grid that names nobody (usability study 2026-11-28, J91)."""
    # Who sees you: only on specialty clusters (there the cluster+center
    # match IS the specialty); in "diagnostico" different studies coexist
    # and it would list professionals from another study — better nothing
    # than a doubtful fact.
    # A doctor whose schedule names THIS service is a stated fact on any
    # cluster, "diagnostico" included, even when it is not their main one
    # (probador en sitio, 2026-10-21: a doctor with Cardiología, Cirugía and
    # Electrocardiograma only showed under Cardiología).
    people = [m for m in site_catalog._doctors() if schedule_policy.person(m)]
    tagged = [m for m in people if any(t.get("id") == s.get("id") for t in site_doctors._doctor_tagged_services(m))]
    inferred = []
    if s.get("cluster") and s["cluster"] != "diagnostico":
        # A doctor from another home center whose untagged hours HERE book
        # this service sees its patients too (usability round 11 J15).
        inferred = [m for m in people
                    if s["cluster"] in site_catalog._doctor_clusters(m) and m not in tagged
                    and ((m.get("centro") == s.get("centro")
                          and (site_doctors._doctor_service(m) or {}).get("id") == s.get("id"))
                         or (m.get("centro") != s.get("centro")
                             and (site_doctors._doctor_service_at(m, s.get("centro")) or {}).get("id") == s.get("id")))]
    elif s.get("cluster") == "diagnostico":
        # A study's page still names the person whose OWN page books into it
        # («Ver el servicio: …», the same grid) at the same center, even with
        # no service tagged on their hours (usability round 8 J105: Greco
        # booked Ecografía general from her page and the center's, while the
        # service page named only Herrero). `_doctor_service` reads a tag
        # first, so a person tagged elsewhere stays where the tag says.
        inferred = [m for m in people
                    if m not in tagged and m.get("centro") == s.get("centro")
                    and (site_doctors._doctor_service(m) or {}).get("id") == s.get("id")]
    return sorted(tagged + inferred, key=lambda m: m.get("nombre", "")), tagged


def _service_info_request(s, c, current_user=None):
    """Info page for a request-based service (/service/<id>) — mirrors the
    doctor's page (the product owner 2026-07-12: "a page like the doctor's"): next-
    appointment band + ONE action (the wizard), what referral is needed,
    where it is and its schedule, and at the end how to prepare (the product owner,
    2026-07-29: preparation only matters once you already have the
    appointment). The ACTION lives at /service/<id>/book and the listings go
    STRAIGHT there; this page is the reference (wizard breadcrumb,
    my-requests, /upload-order, search)."""
    turno_href = f'/service/{site_base._esc(s["id"])}/book'

    # The current service is already the H1, so the breadcrumb carries only
    # its ancestors. The wizard adds the service as the final linked ancestor
    # because its H1 is the current step action.
    crumb = _service_breadcrumb(s, c, include_service=False)
    band = _service_request_band(s, turno_href)
    cartel_html = _service_request_cartel_html(s, current_user)
    prep_html = _service_request_prep_html(s)
    ref_html, semana_html = _service_request_place_html(s, c)
    meds_html, meds_scripts = _service_request_doctors_html(s)

    # Age warning (if the browser's account doesn't fit): service.js with no
    # #svc-form-host falls straight into renderGateOnly.
    data = site_base._json_inline({"servicio": s, "centro": c})
    semana_scripts = site_listing._WEEK_SCRIPT if semana_html else ""
    body = f"""
  {crumb}
  <h1 class="h1">{site_base._esc(s["nombre"])}</h1>
  {site_preparation._service_announcements_html(s)}
  {_service_info_page_link_html(s)}
  {band}
  {cartel_html}
  {ref_html}
  {semana_html}
  {meds_html}
  {prep_html}
  <div id="svc-gate-host"></div>
  <script id="svc-data" type="application/json">{data}</script>
  {site_listing._turnos_controller_scripts("service.mjs", host_id="svc-gate-host", capture_upload=False)}
  {semana_scripts}
  {meds_scripts}
"""
    desc = (s.get("descripcion") or cartel_text(s) or
            i18n.t_or("service.meta.desc_request",
                      "Cómo atenderte en {nombre}, dónde es, qué necesitás y cómo sacar turno.",
                      i18n.active(), nombre=s["nombre"]))
    return site_shell._shell(
        f'{i18n.t_or("service.title_at", "{nombre} en {lugar}", i18n.active(), nombre=s["nombre"], lugar=c.get("name") or site_identity.get("city"))} | {theme.brand_name()}',
        _service_section(s), body, desc, canonical=f'/service/{s["id"]}')


def _service_section(s):
    """The nav section a service's page belongs to: «Estudios» for a study
    (the same rule as its cluster page, /d/diagnostico), none otherwise. A
    service is not a center: «Centros» lit up only because the breadcrumb
    starts there (the product owner 26.10)."""
    return "estudios" if s.get("cluster") == "diagnostico" else ""


def _page_service(sid, current_user=None):
    """Service page (/service/<id>): ALWAYS informational. Request-based →
    mirrors the doctor's page (band + CTA to the wizard); walk-in → the
    classic page with the sign. The wizard lives at /service/<id>/book.
    The band treats the patient's own hold the way the wizard's grid does
    (hr-patient r2 #1)."""
    with site_availability.own_holds_of(current_user):
        return _page_service_body(sid, current_user)


def _lede_holds_note(s):
    """True when the service's lede (`descripcion`) already says its group note (`nota`), read
    in the PACK's language: the visitor's copies of both are translated field by field, so they
    never match as text (round 52 review, R2)."""
    crudo = next((r for r in site_catalog.canonical_rows("servicios") if r.get("id") == s.get("id")), s)
    nota = site_centers.workshop_note(crudo).casefold()
    return bool(nota) and nota in str(crudo.get("descripcion") or "").casefold()


def _page_service_body(sid, current_user):
    s = site_catalog._service_by_id(sid)
    if not s:
        return None
    c = site_centers._centers_by_slug().get(s.get("centro")) or {}
    modo = s.get("modo")
    if modo in ("solicitud_con_orden", "solicitud"):
        return _service_info_request(s, c, current_user)

    # ---- walk-in / walk-in with referral: one single info hierarchy ----
    # We don't repeat mode or schedule across sign + metadata + live status.
    # The page says once what's needed, once where, and once when.
    # the appointment handed out at an admission desk replaces «No necesitás
    # turno»: here one is needed, and this line says where to get it
    # The admission line is already HTML: the desk's center is a link to its
    # page, where the patient finds the address (2026-11-16) — the desk is
    # often not the «Dónde se atiende» center.
    admision = site_catalog.admission_html(s, "page.req.admission", "El turno se pide en persona en la admisión de {centro}.")
    # a service under a closing notice (`site_catalog.service_closure`) is not
    # being given: no «No necesitás turno», no hours, only the notice above
    cerrado = bool(site_catalog.service_closure(s))
    requisitos = [] if cerrado else [admision or site_base._esc(
        i18n.t_or("page.req.no_appointment", "No necesitás turno.", i18n.active()))]
    # the group's own note (a first visit is a brief interview), the same line the groups
    # page shows (usability round 52, J3); said once: a lede that already carries it keeps it.
    # «Already carries» is asked of the PACK-language fields: pack_l10n translates `nota` and
    # `descripcion` one by one, so their translations never match as text (round 52 review, R2).
    nota = "" if cerrado else site_centers.workshop_note(s)
    if nota and not _lede_holds_note(s):
        requisitos.append(site_base._esc(nota))
    # A center that sees animals (Zoonosis) never speaks of a medical order: none exists there.
    if modo == "walkin_con_orden" or not site_centers.sees_animals(s.get("centro")):
        requisitos.append(site_base._esc(
            i18n.t_or("page.req.bring_order", "Traé una orden médica.", i18n.active())
            if modo == "walkin_con_orden"
            else i18n.t_or("page.req.no_order", "No necesitás orden médica.", i18n.active())
        ))
    et = site_centers._age_text(s)
    if et:
        requisitos.append(site_base._esc(et))
    if s.get("pami") and _pami_applies(current_user):
        requisitos.append(site_base._esc(s["pami"]))
    requisitos_html = "".join(f"<li>{x}</li>" for x in requisitos)
    requisitos_section = (
        f'<section class="svc-major" aria-labelledby="svc-req-title">'
        f'<h2 class="svc-section-h" id="svc-req-title">{i18n.t_or("service.requirements", "Requisitos", i18n.active())}</h2>'
        f'<ul class="svc-req">{requisitos_html}</ul></section>') if requisitos_html else ""

    cell = site_centers.center_cell(c, s.get("sede"))
    contacto = []
    if cell["centro"]:
        contacto.append(
            f'<a class="stz-link svc-contact-place" href="{site_base._esc(cell["centro_href"])}">'
            f'{site_base._esc(cell["centro"])}</a>' if cell["centro_href"]
            else f'<span class="svc-contact-place">{site_base._esc(cell["centro"])}</span>'
        )
        sub = site_centers.center_sub_html(cell)
        if sub:
            contacto.append(sub)
    if c.get("address"):
        # plain text under the center's link, which leads to the route
        contacto.append(f'<span class="ci-ico">{site_shell._PIN_ICON}{site_base._esc(c["address"])}</span>')
    contacto.extend(site_centers._center_call_links(c, "stz-link"))
    if s.get("consultorio"):
        contacto.append(f'<span>{site_base._esc(site_centers._room_text(s["consultorio"]))}</span>')
    contacto_html = "".join(f"<div>{x}</div>" for x in contacto)

    prep_content = site_preparation._prep_section_html(s) or (
        f'<p class="svc-hours-note">'
        f'{i18n.t_or("service.no_prep_note", "No hay indicaciones especiales publicadas para esta atención.", i18n.active())}'
        f'</p>')

    data = site_base._json_inline({"servicio": s, "centro": c})
    # without its own description, the line that says what the specialty is
    # for (front desk, 2026-12-01)
    lede = s.get("descripcion") or site_listing._service_hint(s)
    descripcion_html = f'<p class="svc-lede">{site_base._esc(lede)}</p>' if lede else ""
    horario_nota_html = (
        f'<p class="svc-hours-note">{site_base._esc(s["horario_nota"])}</p>'
        if s.get("horario_nota") else ""
    )
    # under the week, when to come next (usability round 36, J4; code review
    # of round 36, finding 1: it lived on the request page, never reached)
    # A walk-in with no posted hours reads its centre's (the same reading as
    # its listing cell); with none anywhere, one line saying whom to ask
    # (usability round 56, J1: the page never said when to go).
    semana = s.get("horario") or site_availability._walkin_hours(s)
    pregunta, pregunta_href = ("", "") if semana or cerrado else site_availability.walkin_ask(s)
    horas_html = (
        f'<div class="svc-hours">{site_listing._week_markup(semana, i18n.t_or("service.hours_title", "Horarios", i18n.active()), anchor=False)}</div>'
        f'{_walkin_next_html(s)}{horario_nota_html}'
        if semana and not cerrado else ""
    )
    if pregunta:
        horas_html = (
            f'<p class="svc-hours-note svc-hours-ask"><a class="stz-link" href="{site_base._esc(pregunta_href)}">'
            f'{site_base._esc(pregunta)}</a></p>{horario_nota_html}')
    horas_scripts = (
        site_listing._WEEK_SCRIPT if horas_html and not pregunta else ""
    )
    body = f"""
  <h1 class="h1">{site_base._esc(s["nombre"])}</h1>
  {descripcion_html}
  {site_preparation._service_announcements_html(s)}
  {_service_info_page_link_html(s)}
  <div class="svc-major-grid">
    <section class="svc-major" id="horarios" aria-labelledby="svc-place-title">
      <h2 class="svc-section-h" id="svc-place-title">{i18n.t_or("service.where_seen", "Dónde se atiende", i18n.active())}</h2>
      <div class="svc-contact">{contacto_html}</div>
      {horas_html}
    </section>
    {requisitos_section}
    <section class="svc-major svc-major--prep" aria-labelledby="svc-prep-title">
      <h2 class="svc-section-h" id="svc-prep-title">{i18n.t_or("service.prep_heading", "Cómo prepararte", i18n.active())}</h2>
      {prep_content}
    </section>
  </div>
  <div id="svc-gate-host"></div>
  <script id="svc-data" type="application/json">{data}</script>
  {site_listing._turnos_controller_scripts("service.mjs", host_id="svc-gate-host", capture_upload=False)}
  {horas_scripts}
"""
    desc = (s.get("descripcion") or s.get("cartel") or
            i18n.t_or("service.meta.desc_walkin",
                      "Cómo atenderte en {nombre}, dónde es, qué necesitás y en qué horarios.",
                      i18n.active(), nombre=s["nombre"]))
    return site_shell._shell(
        f'{i18n.t_or("service.title_at", "{nombre} en {lugar}", i18n.active(), nombre=s["nombre"], lugar=c.get("name") or site_identity.get("city"))} | {theme.brand_name()}',
        _service_section(s), body, desc, canonical=f'/service/{s["id"]}')
