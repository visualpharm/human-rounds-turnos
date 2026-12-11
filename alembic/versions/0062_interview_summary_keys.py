"""A pre-consult summary names the phrases the day list marks.

Revision ID: 0062_interview_summary_keys
Revises: 0061_feedback_screenshot
Create Date: 2026-11-29

«Pacientes de hoy» marks, over the triage colour, the clinically most important part of the summary
(the key symptom or suspicion), wherever it stands in the sentence — not its first words. The
analysis returns up to two phrases copied verbatim from the summary; `interviews.summary_keys` holds
them, NULL = none marked: every existing row. Idempotent. Forward-only.
"""
from alembic import op

revision = "0062_interview_summary_keys"
down_revision = "0061_feedback_screenshot"
branch_labels = None
depends_on = None


def upgrade():
    # IF EXISTS: an install stamped mid-chain without the table (the revision tests) is left alone.
    op.execute("ALTER TABLE IF EXISTS interviews ADD COLUMN IF NOT EXISTS summary_keys jsonb")


def downgrade():
    raise NotImplementedError("forward-only: the column holds what the analyses marked since")
