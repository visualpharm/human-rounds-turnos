"""The kinds of `job_results` gain `hsi.attempt` and `hsi.retry`.

Revision ID: 0077_job_kinds_hsi
Revises: 0076_job_kind_settings_probe
Create Date: 2026-12-01

The first attempt to send a change of an appointment to the EMR (the journal's item, written «pendiente»
first) and the desk's «Reintentar HSI» leave the web process where the heavy-queue worker runs
(modules/turnos/hsi_journal.py `first_attempt`, core/admin_jobs.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0077_job_kinds_hsi"
down_revision = "0076_job_kind_settings_probe"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
