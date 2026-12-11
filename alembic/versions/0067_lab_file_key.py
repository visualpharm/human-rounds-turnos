"""A patient's lab file is named by its key in the file store, not kept in the database.

Revision ID: 0067_lab_file_key
Revises: 0066_day_queue_referral_key
Create Date: 2026-11-30

`patient_lab_uploads.archivo_key` holds the key of the uploaded file in `core/file_store`
(`lab/<id>.<ext>`). New uploads keep their bytes there, never in `archivo` (owner, 2026-11-30: no files
in the database); the rows from before keep theirs in `archivo` until the migration of existing files
moves them. NULL on every existing row. Idempotent. Forward-only.
"""
from alembic import op

revision = "0067_lab_file_key"
down_revision = "0066_day_queue_referral_key"
branch_labels = None
depends_on = None


def upgrade():
    # IF EXISTS: an install stamped mid-chain without the table (the revision tests) is left alone.
    op.execute("ALTER TABLE IF EXISTS patient_lab_uploads ADD COLUMN IF NOT EXISTS archivo_key text")


def downgrade():
    raise NotImplementedError("forward-only: the column names where the files are")
