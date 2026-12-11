"""The queue library's schema joins the Alembic chain: procrastinate up to its 3.9 state.

Revision ID: 0063_procrastinate_schema
Revises: 0062_interview_summary_keys
Create Date: 2026-11-30

Until now `queue_infra.ensure_schema()` applied procrastinate's bundled `schema.sql` the first time
a queue worker started, outside Alembic, and nothing ever upgraded it. Every installation that has
the schema got it from procrastinate 3.9.0 (the only version ever pinned), so it is the state of
procrastinate's own Alembic revisions `procrastinate_0000`..`procrastinate_0037` (the last
migration before 3.9 is 03.04.00_50; 3.5-3.10 shipped none). Checked on the tables, types,
functions, triggers and indexes: a 3.9 `schema.sql` database and one built by that chain dump
the same schema, column order of `priority`/`queueing_lock` aside.

procrastinate's revisions are not added to `version_locations` as a second branch: this chain
keeps ONE head (tests/test_alembic_single_head.py, docs/solutions/alembic-multi-head-prevention.md)
and the boot upgrades to `head`. Instead this revision runs those revisions' own `upgrade()`
bodies — procrastinate's SQL files through its `migrations_utils` — in order.

- Fresh database (no `procrastinate_jobs`): runs procrastinate_0000..0037.
- Database that already has the schema: changes nothing; it must be the 3.9 schema
  (`procrastinate_retry_job_v2` exists), otherwise the upgrade stops rather than guess.

Forward-only, like procrastinate's own migrations.
"""
import importlib
import pkgutil

import sqlalchemy as sa
from alembic import op

revision = "0063_procrastinate_schema"
down_revision = "0062_interview_summary_keys"
branch_labels = None
depends_on = None

# procrastinate 3.9.0's schema = its revisions up to this number.
_LAST_39 = 37


def _procrastinate_revisions(first, last):
    """procrastinate's own Alembic revision modules numbered first..last, in order."""
    from procrastinate.contrib.alembic import versions
    names = sorted(m.name for m in pkgutil.iter_modules(versions.__path__)
                   if m.name.startswith("procrastinate_"))
    picked = [n for n in names if first <= int(n.split("_")[1]) <= last]
    return [importlib.import_module(f"{versions.__name__}.{n}") for n in picked]


def _exists(sql):
    return op.get_bind().execute(sa.text(sql)).scalar()


def upgrade():
    if _exists("SELECT to_regclass('public.procrastinate_jobs') IS NOT NULL"):
        if not _exists("SELECT EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'procrastinate_retry_job_v2')"):
            raise RuntimeError(
                "procrastinate_jobs exists but is not procrastinate 3.9's schema "
                "(no procrastinate_retry_job_v2): refusing to guess its migrations")
        return
    for module in _procrastinate_revisions(0, _LAST_39):
        module.upgrade()


def downgrade():
    raise NotImplementedError("forward-only: procrastinate's migrations are irreversible")
