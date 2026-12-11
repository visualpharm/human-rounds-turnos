"""The kinds of `job_results` gain `settings.probe`.

Revision ID: 0076_job_kind_settings_probe
Revises: 0075_job_kinds_staff
Create Date: 2026-12-01

«Probar» in the settings dials out (the AI, the mail provider, the EMR bridge, S3): where the heavy-queue
worker runs it is a staff job (core/admin_jobs.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0076_job_kind_settings_probe"
down_revision = "0075_job_kinds_staff"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
