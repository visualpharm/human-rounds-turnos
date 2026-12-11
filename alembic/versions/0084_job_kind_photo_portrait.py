"""The kinds of `job_results` gain `photo.portrait`.

Revision ID: 0084_job_kind_photo_portrait
Revises: 0083_job_kinds_photo_poster
Create Date: 2026-12-01

A doctor's or center's photo upload is decoded and written by a staff job where the heavy-queue worker runs
(patient_web/doctor_photos.py). Idempotent. Forward-only.
"""
from alembic import op

revision = "0084_job_kind_photo_portrait"
down_revision = "0083_job_kinds_photo_poster"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send', 'otp.send', 'account.recover',
         'prompt.translate', 'prompt.save', 'knowledge.properties', 'settings.probe', 'hsi.attempt', 'hsi.retry',
         'resched.apply', 'invites.send', 'doctors.import', 'hsi.resolve', 'export.zip', 'door.pdf',
         'photo.normalize', 'gravatar.fetch', 'photo.portrait')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
