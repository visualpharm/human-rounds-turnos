"""run_app_at.py - start the real app with its clock (`app/core/clock.py`) starting at a given instant.

    python3 tests/e2e/lib/run_app_at.py <ISO instant with offset>

The e2e harness spawns this instead of `asgi_main.py` when a spec passes `clockAt`. The application's
clock then starts at that instant and ticks at the wall clock's pace (a hold still expires, a token
still ages), so what the page offers does not depend on the hour the suite happens to run. It replaces
only `clock._source`, the seam the application itself leaves for tests; nothing in the app changes.
What reads Postgres' `now()` or `datetime.now()` directly keeps the machine's clock.
"""
import os
import runpy
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from app.core import clock  # noqa: E402


def main(argv):
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] != "frozen"):
        print("usage: run_app_at.py <ISO instant with offset> [frozen]", file=sys.stderr)
        return 2
    start = datetime.fromisoformat(argv[1])
    if start.tzinfo is None:
        print("run_app_at.py: the instant needs an offset, e.g. 2026-11-17T06:00:00-03:00", file=sys.stderr)
        return 2
    began = datetime.now(timezone.utc)
    if len(argv) == 3:
        # frozen: the first free hour of "today" must not depend on how long the run has been up.
        clock._source = lambda: start
    else:
        clock._source = lambda: start + (datetime.now(timezone.utc) - began)
    runpy.run_module("app.asgi_main", run_name="__main__", alter_sys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
