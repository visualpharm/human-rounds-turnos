"""A request says the patient took any doctor of the service (`booking_requests.any_doctor`).

Revision ID: 0086_booking_any_doctor
Revises: 0085_job_kind_avatar_assets
Create Date: 2026-12-05

A time picked from the «Cualquiera» grid sends the minute's one holder as
`slot_doctor_id`, and an approved request names its assigned doctor — the
same two fields a time picked from a named doctor leaves. «Cambiar día»
therefore locked the change on the assigned doctor (usability round 44, A).
The patient's own choice is now kept here.

Additive: one boolean column with a constant default (no table rewrite), no
backfill — older rows cannot be told apart and keep opening on their doctor
as before. Forward-only.
"""
from alembic import op

revision = "0086_booking_any_doctor"
down_revision = "0085_job_kind_avatar_assets"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE booking_requests ADD COLUMN IF NOT EXISTS any_doctor boolean NOT NULL DEFAULT false")


def downgrade():
    raise NotImplementedError("any_doctor is forward-only")
