"""The kinds of `job_results` gain `doctors.import`.

Revision ID: 0080_job_kind_doctors_import
Revises: 0079_job_kind_invites_send
Create Date: 2026-12-01

«Cargar lista» in Médicos — up to 500 doctors created, each with its access email — is a staff job where the
heavy-queue worker runs (core/admin_jobs.py); the preview stays in the request. Idempotent. Forward-only.
"""
from alembic import op

revision = "0080_job_kind_doctors_import"
down_revision = "0079_job_kind_invites_send"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
