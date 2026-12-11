"""The kinds of `job_results` gain `resched.apply`.

Revision ID: 0078_job_kind_resched_apply
Revises: 0077_job_kinds_hsi
Create Date: 2026-12-01

The desk's group reschedule (a closure: each affected turno moved, cancelled or kept, with its notices and
its EMR intent) is a staff job where the heavy-queue worker runs (core/admin_jobs.py). Idempotent.
Forward-only.
"""
from alembic import op

revision = "0078_job_kind_resched_apply"
down_revision = "0077_job_kinds_hsi"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
