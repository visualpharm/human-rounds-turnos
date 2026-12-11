"""A service's stored «Cartel» whose stock opening contradicts its mode takes the opening of its mode.

Revision ID: 0058_cartel_follows_mode
Revises: 0057_zoonosis_roles_animales
Create Date: 2026-11-27

`cartel` is a stored public text; the panel regenerates it only through «Regenerar del modo y
horario» (and, since 2026-11-27, when the mode changes in the form). Rows saved before that, and rows
written by scripts that set the mode alone, say «Pedí tu turno acá…» on a service that asks for an
order, or «No necesitás turno…» on one that takes appointments: the public page contradicts the
booking flow. This revision swaps the stock opening sentence of such a row for the stock opening of
the row's own mode and keeps the rest of the text, the hours among it.

What a row must be to be touched: a `servicios` overlay row that is not deleted, whose stored
document (a panel row holds the whole document, `catalog.merge_with_overlay`) has a known `modo` and
a non-empty `cartel` that OPENS with one of the stock openings (the panel template's or the reference
catalog's wording) of a different mode. A hand-written text, an empty one, one that agrees with its
mode and a row without `modo` (its mode would come from elsewhere: not guessed) stay as they are.
Only the `cartel` key of the document moves; `updated` is refreshed like any data revision's edit
(0056). A row the rules cannot read is logged and skipped, never fails the upgrade; an empty catalog
matches nothing. Idempotent: a repaired row opens with its own mode's sentence. The logic is copied
here, frozen, on purpose (`scripts/mirror_availability.py` holds the living copy). Data only, the
schema does not move. Forward-only.
"""
import logging
import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0058_cartel_follows_mode"
down_revision = "0057_zoonosis_roles_animales"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

_WALKIN = ("walkin", "walkin_con_orden")
_BOOKED = ("solicitud", "solicitud_con_orden")
_WHO = r"(?P<who>[^.;]+?)"
# the hours run to a full stop; a dot right before a digit («8.30 h») belongs to them
_HOURS = r"(?P<hours>[^.]+(?:\.\d[^.]*)*)"
_OPENINGS = (
    ("solicitud", re.compile(r"Pedí tu turno acá y " + _WHO + r" te lo confirma\.")),
    ("solicitud_con_orden", re.compile(
        r"Necesitás una orden de derivación\. Subí la orden acá y te confirmamos el turno;"
        r" también podés llevarla a la mesa de admisión del [^.]+\.")),
    ("solicitud_con_orden", re.compile(
        r"Necesitás una orden de derivación\. Subí la orden acá y " + _WHO
        + r" te confirma (?:la fecha d)?el turno\.")),
    ("walkin", re.compile(r"No necesitás turno\.")),
    ("walkin_con_orden", re.compile(r"Vení con tu orden médica\.")),
)
_BOOKED_HOURS = re.compile(r"Se atiende(?::\s*|\s+)(?!por (?:orden de )?llegada)" + _HOURS + r"\.(?=\s|$)")
_WALKIN_HOURS = re.compile(r"Se atiende por (?:orden de )?llegada(?::\s*" + _HOURS + r")?\.(?=\s|$)")


def cartel_for_mode(text, modo):
    """`text` with its stock opening made the one of `modo`, or None to leave it as it is."""
    if modo not in _WALKIN + _BOOKED or not isinstance(text, str):
        return None
    texto = text.strip()
    for kind, rx in _OPENINGS:
        m = rx.match(texto)
        if m:
            break
    else:
        return None
    if kind == modo:
        return None
    who = (m.groupdict().get("who") or "").strip() or "el centro"
    rest = texto[m.end():].lstrip()
    if (kind in _WALKIN) != (modo in _WALKIN):
        # across walk-in and appointments the hours sentence states the mode too
        if modo in _WALKIN and not _WALKIN_HOURS.match(rest):
            h = _BOOKED_HOURS.match(rest)
            hours = h.group("hours").strip() if h else ""
            rest = rest[h.end():].lstrip() if h else rest
            when = "Se atiende por orden de llegada" + (": " + hours if hours else "") + "."
            rest = when + (" " + rest if rest else "")
        elif modo in _BOOKED:
            h = _WALKIN_HOURS.match(rest)
            if h:
                hours = (h.group("hours") or "").strip()
                rest = rest[h.end():].lstrip()
                when = "Se atiende: " + hours + "." if hours else ""
                rest = " ".join(p for p in (when, rest) if p)
    opening = {
        "walkin": "No necesitás turno.",
        "walkin_con_orden": "Vení con tu orden médica.",
        "solicitud": "Pedí tu turno acá y " + who + " te lo confirma.",
        "solicitud_con_orden": ("Necesitás una orden de derivación. Subí la orden acá y " + who
                                + " te confirma el turno."),
    }[modo]
    nuevo = opening + (" " + rest if rest else "")
    return nuevo if nuevo != text else None


_catalog = sa.table(
    "catalog",
    sa.column("type", sa.Text),
    sa.column("id", sa.Text),
    sa.column("doc", JSONB),
    sa.column("deleted", sa.Boolean),
    sa.column("updated", sa.DateTime(timezone=True)),
)


def upgrade():
    bind = op.get_bind()
    t = _catalog
    rows = bind.execute(sa.select(t.c.id, t.c.doc).where(
        t.c.type == "servicios", t.c.deleted.is_not(True))).fetchall()
    for id_, doc in rows:
        try:
            if not isinstance(doc, dict):
                continue
            cartel = doc.get("cartel")
            nuevo = cartel_for_mode(cartel, doc.get("modo"))
        except Exception:  # noqa: BLE001 - one odd row never fails the upgrade
            log.warning("catalog servicios %s: cartel not readable, left as it is", id_)
            continue
        if nuevo is None:
            continue
        bind.execute(sa.update(t).where(
            t.c.type == "servicios", t.c.id == id_, t.c.doc["cartel"].astext == cartel,
        ).values(doc=t.c.doc.concat(sa.func.jsonb_build_object(
            sa.literal_column("'cartel'"), sa.cast(nuevo, sa.Text))), updated=sa.func.now()))


def downgrade():
    raise NotImplementedError(
        "forward-only: the repaired «Cartel» texts are data the staff may have edited since")
