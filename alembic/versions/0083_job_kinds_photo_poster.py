"""The kinds of `job_results` gain `door.pdf`, `photo.normalize` and `gravatar.fetch`.

Revision ID: 0083_job_kinds_photo_poster
Revises: 0082_job_kind_export_zip
Create Date: 2026-12-01

The door poster's PDF is drawn by a staff job, the patient's photo upload is decoded and the account email's
Gravatar fetched by jobs, where the heavy-queue worker runs (modules/intake/intake_admin.py,
cuentas/account_photo.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0083_job_kinds_photo_poster"
down_revision = "0082_job_kind_export_zip"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve', 'export.zip', 'door.pdf',
         'photo.normalize', 'gravatar.fetch')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
