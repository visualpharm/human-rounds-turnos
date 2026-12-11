"""procrastinate 3.11/3.12 pre-migrations (the schema the 3.12 code needs).

Revision ID: 0064_procrastinate_312_pre
Revises: 0063_procrastinate_schema
Create Date: 2026-11-30

procrastinate splits a schema change into "pre" migrations, applied BEFORE the new code runs and
still working with the old one, and "post" migrations, applied once no old code is left
(https://procrastinate.readthedocs.io/en/stable/howto/production/migrations.html). This revision
is the pre half of 3.11 and 3.12 — procrastinate's revisions 0038..0041: the lock-skipping
`procrastinate_fetch_job_v2`, `lock_mode` with the v2 defer functions (the v1 ones stay), the
retry that fails a "doing" job whose queueing lock is taken, and the (lock) index. A 3.9
worker still running during a deploy, or a rollback to 3.9 code, keeps working on this schema.

One deliberate difference from procrastinate's files: the (lock) index of 0041 is built with a
plain CREATE INDEX inside the migration, not CONCURRENTLY. A concurrent build waits for every
open transaction to end, and a second process booting at the same time holds one while it waits
for the migrations lock this boot holds (web and worker against a fresh database): the two never
finish (tests/test_integrity_races.py, TestConcurrentBootstrap). `procrastinate_jobs` is small —
the worker deletes finished jobs after 72 h — so the short write lock of a plain build is the
cheaper side. Same index name and definition, so procrastinate's later revisions find it.

The post half (0042, 0043: drops `procrastinate_defer_jobs_v1` and `defer_periodic_job_v2`, which
3.9 code calls) is NOT here: it is its own later revision, once every installation runs 3.12.

Already applied (`procrastinate_lock_mode` exists): nothing is run again. Forward-only.
"""
import importlib
import pkgutil

import sqlalchemy as sa
from alembic import op

revision = "0064_procrastinate_312_pre"
down_revision = "0063_procrastinate_schema"
branch_labels = None
depends_on = None


def _procrastinate_revisions(first, last):
    """procrastinate's own Alembic revision modules numbered first..last, in order (as in 0063)."""
    from procrastinate.contrib.alembic import versions
    names = sorted(m.name for m in pkgutil.iter_modules(versions.__path__)
                   if m.name.startswith("procrastinate_"))
    picked = [n for n in names if first <= int(n.split("_")[1]) <= last]
    return [importlib.import_module(f"{versions.__name__}.{n}") for n in picked]


# procrastinate's 03.12.00_03_pre_add_todo_doing_lock_index.sql without CONCURRENTLY (see above).
_LOCK_INDEX = ("CREATE INDEX IF NOT EXISTS procrastinate_jobs_todo_doing_lock_idx_v1 ON procrastinate_jobs (lock)"
               " WHERE status = ANY (ARRAY['todo'::procrastinate_job_status, 'doing'::procrastinate_job_status])")


def upgrade():
    done = op.get_bind().execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'procrastinate_lock_mode')")).scalar()
    if done:
        return
    for module in _procrastinate_revisions(38, 40):
        module.upgrade()
    op.execute(_LOCK_INDEX)


def downgrade():
    raise NotImplementedError("forward-only: procrastinate's migrations are irreversible")
