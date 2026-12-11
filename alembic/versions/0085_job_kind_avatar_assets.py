"""The kinds of `job_results` gain `avatar.assets`.

Revision ID: 0085_job_kind_avatar_assets
Revises: 0084_job_kind_photo_portrait
Create Date: 2026-12-01

The avatar atlas and the doctor-page thumbnails are built by a job where the heavy-queue worker runs
(patient_web/avatar_sprite.py, patient_web/avatar_thumb.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0085_job_kind_avatar_assets"
down_revision = "0084_job_kind_photo_portrait"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve', 'export.zip', 'door.pdf',
         'photo.normalize', 'gravatar.fetch', 'photo.portrait', 'avatar.assets')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
