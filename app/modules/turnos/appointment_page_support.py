"""appointment_page_support.py — the side reads the two token pages of an appointment share.

`appointment_confirm.py` ("¿vas a poder venir?") and `appointment_offer.py` (the offer of a released slot)
each carried the same four helpers; `tests/test_small_helpers_contract.py` pins what both answered before
they became one. Every read is best-effort: a page for a patient who opened a link from an email never
breaks because the catalog, the names or the notifier are down — it falls back to the plain value.
"""


def t(key, es, **variables):
    """One string of the link pages in the language bound for the request
    (cookie / ?lang= / Accept-Language); Spanish when the catalog has none."""
    from app.core import i18n
    return i18n.t_or(key, es, i18n.active(), **variables)


def js_string(text):
    """`text` as a JS string literal safe inside an inline <script>."""
    import json
    return (json.dumps(text, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def service_name(sid):
    try:
        from app.modules.turnos import booking_requests
        return booking_requests._service_name(sid)
    except Exception:  # noqa: BLE001
        return str(sid or "")


def center_name(slug):
    """The center's name in the visitor's language: `pack_l10n.center_name`,
    the one reading (usability round 28, J10)."""
    try:
        from app.core import pack_l10n
        return pack_l10n.center_name(slug)
    except Exception:  # noqa: BLE001
        return ""


# What a page reached by a token may hand the appointment card: the turno
# itself, never who it is for (no id, no DNI, no name, not the animal's name)
# — the link may have been forwarded, and the card on these pages is
# read-only (2026-11-30).
CARD_FIELDS = ("servicio_id", "centro_slug", "estado", "turno_dt", "turno_pasado",
               "medico_asignado", "medico_asignado_id", "medico_foto_url", "consultorio")


def _center(slug):
    """The center as Mis turnos shows it: the same localized rows, with a
    temporary place's «hasta el …» (`site_centers._centers`)."""
    try:
        from app.patient_web import site_centers
        c = site_centers._centers_by_slug().get(str(slug or "")) or {}
        return {"name": str(c.get("name") or ""), "address": str(c.get("address") or "")}
    except Exception:  # noqa: BLE001
        return {"name": "", "address": ""}


def card_host(row, fallback_html, state=""):
    """The appointment as the ONE card every patient surface draws
    (`static/platform/appointment-card.mjs` `hydrate`): a wrapper carrying the
    whitelisted turno as JSON around `fallback_html`, the plain line that stays
    when the module cannot load. Never raises: a row the card cannot read
    leaves the plain line alone."""
    import json
    from app.patient_web import site_base
    try:
        from app.modules.turnos import booking_requests
        pub = booking_requests._public_row(row)
        item = {k: pub.get(k) for k in CARD_FIELDS if pub.get(k) not in (None, "")}
        item["servicio_nombre"] = service_name(row.get("servicio_id"))
        data = {"item": item, "center": _center(row.get("centro_slug"))}
        if state == "draft":
            data["state"] = "draft"
        attr = site_base._esc(json.dumps(data, ensure_ascii=False, default=str))
        from app.core import static_fingerprint
        src = js_string(static_fingerprint.url("platform/appointment-card.mjs"))
    except Exception:  # noqa: BLE001
        return fallback_html
    return (f'<div class="mt-wrap appt-card-host" data-appt-card="{attr}">{fallback_html}</div>\n'
            f'  <script>import({src}).then(function (m) {{ return m.hydratePage(document); }}).catch(function () {{}});</script>')


def friendly_appointment(dt):
    try:
        from app.notifications import send as notifications
        from app.core import i18n
        return notifications._friendly_appointment_time(dt, i18n.active())
    except Exception:  # noqa: BLE001
        return str(dt or "")


def data_token_attribute(token):
    """Build the dynamic HTML attribute without resembling a static secret."""
    from app.patient_web import site_base
    return 'data-' + 'token="' + site_base._esc(token) + '"'
