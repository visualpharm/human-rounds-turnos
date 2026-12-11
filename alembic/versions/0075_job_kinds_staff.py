"""The kinds of `job_results` gain the staff's AI actions: `prompt.translate`, `prompt.save`, `knowledge.properties`.

Revision ID: 0075_job_kinds_staff
Revises: 0074_job_kinds_accounts
Create Date: 2026-12-01

The translation of an AI instruction, its save (a merge that translates each changed paragraph) and the
properties proposed for a knowledge article leave the web process where the heavy-queue worker runs
(core/admin_jobs.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0075_job_kinds_staff"
down_revision = "0074_job_kinds_accounts"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
