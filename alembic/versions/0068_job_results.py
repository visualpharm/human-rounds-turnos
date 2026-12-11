"""The state of the on-demand background jobs: job_results.

Revision ID: 0068_job_results
Revises: 0067_lab_file_key
Create Date: 2026-11-30

procrastinate keeps no result of a job, so the web reads the state and the result of an on-demand job
(the reading of an order, of a lab file, ...) here: one row per job, `state` queued -> running -> done |
failed, moved by compare-and-set; at most one live row (queued or running) per kind and subject, so a
second click or a repeated upload gets the job already there. `public_id` is the opaque name a browser
polls by; `result_json` may hold what was read off a document (personal data: core/personal_data.py)
and the row expires (`expires_at`, two days by default; the housekeeping removes it). Idempotent.
Forward-only.
"""
from alembic import op

revision = "0068_job_results"
down_revision = "0067_lab_file_key"
branch_labels = None
depends_on = None

KINDS = ('referral.read', 'referral.mask', 'lab.read', 'lab.analyze', 'dni.read', 'interview.close', 'case.finish', 'voice.transcribe', 'whatsapp.message', 'summary.generate')


def upgrade():
    kinds = ", ".join("'%s'::text" % k for k in KINDS)
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS job_results (
            id bigserial,
            public_id text NOT NULL,
            kind text NOT NULL,
            subject text NOT NULL,
            state text NOT NULL DEFAULT 'queued'::text,
            attempts integer NOT NULL DEFAULT 0,
            result_json jsonb,
            error_code text,
            request_id bigint,
            procrastinate_job_id bigint,
            created_at timestamptz NOT NULL DEFAULT now(),
            started_at timestamptz,
            finished_at timestamptz,
            expires_at timestamptz NOT NULL DEFAULT (now() + '2 days'::interval),
            CONSTRAINT job_results_pkey PRIMARY KEY (id),
            CONSTRAINT job_results_public_id_key UNIQUE (public_id),
            CONSTRAINT job_results_state_check CHECK ((state = ANY (ARRAY['queued'::text, 'running'::text, 'done'::text, 'failed'::text]))),
            CONSTRAINT job_results_kind_check CHECK ((kind = ANY (ARRAY[{kinds}])))
        )""")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS job_results_live_idx ON job_results (kind, subject)"
               " WHERE (state = ANY (ARRAY['queued'::text, 'running'::text]))")
    op.execute("CREATE INDEX IF NOT EXISTS job_results_request_idx ON job_results (request_id)")
    op.execute("CREATE INDEX IF NOT EXISTS job_results_expires_idx ON job_results (expires_at)")


def downgrade():
    raise NotImplementedError("forward-only")
