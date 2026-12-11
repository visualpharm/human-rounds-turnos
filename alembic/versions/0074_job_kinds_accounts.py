"""The kinds of `job_results` gain `otp.send` and `account.recover`.

Revision ID: 0074_job_kinds_accounts
Revises: 0073_notice_outbox
Create Date: 2026-12-01

The verification code on WhatsApp and the password recovery leave the web process where the heavy-queue
worker runs (core/jobs.py, cuentas/accounts.py): two more kinds in the closed list. Idempotent.
Forward-only.
"""
from alembic import op

revision = "0074_job_kinds_accounts"
down_revision = "0073_notice_outbox"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
