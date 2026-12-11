"""session_user.py - the signed-in patient of a request, or None: never raises.

`account_photo` and `calendar_feed` each carried the same read, and `booking_requests._get_user` has a
third. `cuentas.accounts` is imported INSIDE the function on purpose: these callers are loaded before the
accounts store and must not fail, or pull it in, at import time. Each caller keeps its own name for it
(`_user`, `_current_user`), which the suite monkeypatches; `tests/test_repeated_tails_contract.py` pins what
each answered.
"""


def current_or_none(request):
    try:
        from app.cuentas import accounts
    except Exception:  # noqa: BLE001
        return None
    try:
        return accounts.current_user(request)
    except Exception:  # noqa: BLE001
        return None


def limit_dni(request):
    """The DNI (digits) the anti-abuse windows count a signed-in patient under
    (`abuse_guard.identity(..., patient=)`), or None. A request the MCP
    transport already authenticated carries its user, as in
    `booking_requests._get_user`. Behind a portal the person is the one the
    gateway's verified assertion names — read from the request, no database:
    a slow or down Postgres must not drop every patient of salud into the
    gateway IP's one bucket. Without an assertion (elsewhere, or the in-process
    test portal) the cookie session (reads Postgres; DB down = None, the
    limiter keys on the browser and the IP). Blocking: call it off the event
    loop. Lives here, not in `ai.abuse_guard`: the AI package never reaches
    into accounts (tests/test_domain_dependency_direction.py)."""
    from app.core import ids
    mcp = getattr(request, "_usuario_mcp", None)
    if mcp:
        return _dni_of(mcp)
    try:
        from app.cuentas import portal_identity
        if portal_identity.enabled():
            person = portal_identity.authenticate(request)
            if person and ids.dni(person.dni):
                return ids.dni(person.dni)
    except Exception:  # noqa: BLE001
        return None
    return _dni_of(current_or_none(request))


def _dni_of(user):
    from app.ai import abuse_guard
    return abuse_guard.patient_of(user)
