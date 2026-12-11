"""The patient's notices waiting to leave: notice_outbox; the background job `notice.send`.

Revision ID: 0073_notice_outbox
Revises: 0072_whatsapp_seen
Create Date: 2026-12-01

A notice (an email, a WhatsApp) was sent inside the request that changed the request's state, with one
attempt: a provider that did not answer cost the request its timeouts and the patient the notice. Where
the heavy-queue worker runs, the notice is built in the request and written here, and the job
`notice.send` sends it, trying again later after a failure. One row per notice: the request it is about,
its order among that request's notices (`seq`), the channel, what to send (`payload`: the address or
phone and the text — personal data, blanked once it ended), its state and when to try again. The kinds
of `job_results` gain `notice.send`. Idempotent. Forward-only.
"""
from alembic import op

revision = "0073_notice_outbox"
down_revision = "0072_whatsapp_seen"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish',
         'voice.transcribe', 'whatsapp.message', 'summary.generate', 'notice.send')


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS notice_outbox (
            id bigserial,
            request_id bigint,
            seq integer NOT NULL DEFAULT 1,
            channel text NOT NULL,
            payload jsonb NOT NULL DEFAULT '{}'::jsonb,
            state text NOT NULL DEFAULT 'queued'::text,
            attempts integer NOT NULL DEFAULT 0,
            error_code text,
            next_at timestamp with time zone NOT NULL DEFAULT now(),
            created_at timestamp with time zone NOT NULL DEFAULT now(),
            sent_at timestamp with time zone,
            CONSTRAINT notice_outbox_pkey PRIMARY KEY (id),
            CONSTRAINT notice_outbox_channel_check CHECK ((channel = ANY (ARRAY['email'::text, 'whatsapp'::text]))),
            CONSTRAINT notice_outbox_state_check CHECK ((state = ANY (ARRAY['queued'::text, 'sent'::text, 'skipped'::text, 'failed'::text])))
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS notice_outbox_request_idx ON notice_outbox (request_id, seq)")
    op.execute("CREATE INDEX IF NOT EXISTS notice_outbox_due_idx ON notice_outbox (next_at) WHERE (state = 'queued'::text)")
    op.execute("CREATE INDEX IF NOT EXISTS notice_outbox_created_idx ON notice_outbox (created_at)")
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute("ALTER TABLE job_results DROP CONSTRAINT IF EXISTS job_results_kind_check")
    op.execute(f"ALTER TABLE job_results ADD CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))")


def downgrade():
    raise NotImplementedError("forward-only")
