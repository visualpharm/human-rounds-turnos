"""core/db_feedback.py — what hospital staff write in the panel's «Tu opinión» (`feedback_messages`,
alembic 0052 + 0053).

One row per message. The sender's words are personal data (the table is in `core/personal_data.REGISTRY`):
`author`, `role` and `center` are filled by the server from the signed-in account, `page` is the screen
they wrote from (path and query), `screenshot` the file name of the picture of that screen ('' = none).
`dni`/`contact` exist only on the rows of the retired patient form. `status` and `note`
are ours (the hub reads the mail copy; nothing in the panel lists the table). The module has no policy:
validation, the rate limit and the email forward live in `modules/turnos/feedback.py`.
"""
import sqlalchemy as sa

from app.core import db
from app.core import schema_model as sm
from app.core import sqlcore

t = sm.feedback_messages

STATUSES = ("nuevo", "hecho", "descartado")


def add(message, author="", role="", center="", lang="", page=""):
    """Store one message; returns its id."""
    with db._connect() as conn, conn.cursor() as cur:
        row = sqlcore.run(cur, sa.insert(t).values(
            message=message, author=author or "", role=role or "", center=center or "",
            lang=lang or "", page=page or "").returning(t.c.id)).fetchone()
    return row["id"]


def set_screenshot(message_id, name):
    """The file name of the picture of the screen (core/file_store, `feedback/<name>`)."""
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.update(t).where(t.c.id == message_id).values(screenshot=name or ""))


def screenshots_older_than(days):
    """(id, screenshot) of the rows whose picture is older than `days` days."""
    q = sa.select(t.c.id, t.c.screenshot).where(
        t.c.screenshot != "", t.c.created_at < sa.func.now() - sa.func.make_interval(0, 0, 0, int(days)))
    with db._connect() as conn, conn.cursor() as cur:
        return [(r["id"], r["screenshot"]) for r in sqlcore.run(cur, q).fetchall()]


def mark_forwarded(message_id):
    with db._connect() as conn, conn.cursor() as cur:
        sqlcore.run(cur, sa.update(t).where(t.c.id == message_id).values(forwarded=True))


def rows(limit=300):
    """Newest first."""
    q = sa.select(t).order_by(t.c.created_at.desc(), t.c.id.desc()).limit(limit)
    with db._connect() as conn, conn.cursor() as cur:
        return [dict(r) for r in sqlcore.run(cur, q).fetchall()]
