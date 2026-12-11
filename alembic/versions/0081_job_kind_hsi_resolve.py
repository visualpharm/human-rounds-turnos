"""The kinds of `job_results` gain `hsi.resolve`.

Revision ID: 0081_job_kind_hsi_resolve
Revises: 0080_job_kind_doctors_import
Create Date: 2026-12-01

The HSI conflict resolver's pass and the resolution applied to flagged conflicts (tens of HSI calls) are a
staff job where the heavy-queue worker runs (core/admin_jobs.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0081_job_kind_hsi_resolve"
down_revision = "0080_job_kind_doctors_import"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
