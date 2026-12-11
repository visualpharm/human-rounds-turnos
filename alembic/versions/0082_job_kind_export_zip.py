"""The kinds of `job_results` gain `export.zip`.

Revision ID: 0082_job_kind_export_zip
Revises: 0081_job_kind_hsi_resolve
Create Date: 2026-12-01

The zip with all of one person's data (Ley 25.326 art. 14) is built by a staff job where the heavy-queue
worker runs (core/admin_jobs.py, core/subject_export.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0082_job_kind_export_zip"
down_revision = "0081_job_kind_hsi_resolve"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve', 'export.zip')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
