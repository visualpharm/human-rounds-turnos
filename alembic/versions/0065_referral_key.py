"""An order file is named by its key in the file store.

Revision ID: 0065_referral_key
Revises: 0064_procrastinate_312_pre
Create Date: 2026-11-30

`booking_requests.referral_key` holds the key of the order file in `core/file_store`
(`ordenes/<id>.<ext>`): with the S3 store the file is no longer at a path of this server, and the
web and a separate worker service both reach it by key. NULL on every existing row — those keep
naming their file by `referral_path` until the migration of existing files moves them. Idempotent.
Forward-only.
"""
from alembic import op

revision = "0065_referral_key"
down_revision = "0064_procrastinate_312_pre"
branch_labels = None
depends_on = None


def upgrade():
    # IF EXISTS: an install stamped mid-chain without the table (the revision tests) is left alone.
    op.execute("ALTER TABLE IF EXISTS booking_requests ADD COLUMN IF NOT EXISTS referral_key text")


def downgrade():
    raise NotImplementedError("forward-only: the column names where the files are")
