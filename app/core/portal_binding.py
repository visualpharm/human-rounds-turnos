"""core/portal_binding.py — the trail of portal bindings (`portal_binding_events`, Alembic 0046).

Behind the municipal portal an account is opened by the portal account id (`X-User-Id`, which never
changes), and the portal's validated CUIT says who that portal account is right now. A CUIT validated
by mistake and corrected later on the portal (someone used a colleague's Mi Argentina) used to stay
recorded here, so the real owner could not get in until the database was edited by hand. The binding
now follows the portal's current word, and every change of it appends one row here:

  staff    bound · cuit_changed · cuit_released    (core/db_operators.py)
  patient  bound · unbound · rebound              (core/db_accounts.py)

The row is written in the SAME transaction as the change, so a change without its row cannot exist.
Only HMACs are stored (the access log's key, a separate domain per kind of value): the portal account
id, the CUIT, the patient's DNI as `access_log.dni_hash` (so the data-subject tools find it), and the
staff account by its username. The table only grows (trigger + the application role's rights).
`previous_hash` is what the event replaced: the old CUIT's hash on `cuit_changed`, the stale portal
account's hash on `rebound`, '' otherwise (the hash domains differ, so the two never collide). The HMACs
are as strong as the access log's key (`TURNOS_ACCESS_LOG_KEY`).
"""
import hashlib
import hmac

from app.core import schema_model as sm
from app.core import sqlcore

STAFF = "staff"
PATIENT = "patient"


def _keyed(domain, value):
    from app.core import access_log
    value = str(value or "")
    if not value:
        return ""
    return hmac.new(access_log._key(), (domain + "$" + value).encode("utf-8"), hashlib.sha256).hexdigest()


def portal_hash(portal_user_id):
    return _keyed("portal", portal_user_id)


def cuit_hash(cuit):
    return _keyed("cuit", cuit)


def record(cur, side, event, *, username=None, dni="", portal_user_id="", cuit="", previous=""):
    """Append one event inside the caller's transaction. `previous` is already a hash (the CUIT or the
    portal account the event replaced) or ''."""
    from app.core import access_log
    t = sm.portal_binding_events
    sqlcore.run(cur, t.insert().values(
        side=side, event=event, username=username or None,
        subject_hash=access_log.dni_hash(dni) if dni else "",
        portal_hash=portal_hash(portal_user_id), cuit_hash=cuit_hash(cuit),
        previous_hash=previous or ""))


def events(*, username=None, dni=None):
    """The rows of one staff account or one patient (oldest first) — for the tests and an inspection
    from a shell on the server (`python3 -c` in the container); the panel shows none of it."""
    from app.core import access_log, db
    t = sm.portal_binding_events
    q = t.select().order_by(t.c.id)
    if username is not None:
        q = q.where(t.c.username == username)
    if dni is not None:
        q = q.where(t.c.subject_hash == access_log.dni_hash(dni))
    with db._connect() as conn, conn.cursor() as cur:
        return [dict(r) for r in sqlcore.run(cur, q).fetchall()]
