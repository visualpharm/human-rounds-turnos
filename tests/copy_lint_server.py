"""copy_lint_server.py — the server listing engine's side of tests/copy-lint.test.mjs.

Reads one JSON object on stdin and writes one on stdout; no database (the site
holidays are an empty set and the clock is the one the caller names).

  in:  {"now": "2026-11-23T07:00", "langs": ["es", "en"], "cols": [...], "rows": [...],
        "horarios": ["Lunes a viernes de 8 a 13 h", ...], "closed": [{"ap": {...}, "row": {...}}, ...]}
  out: {lang: {"html": slot_html(cols, rows), "walkin": {horario: sentence or null},
               "closed": [habilita_cell(ap, row) ...]}}

Not a test: the node test spawns it (python3 tests/copy_lint_server.py).
"""
import datetime
import json
import os
import sys
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "tests")):
    if path not in sys.path:
        sys.path.insert(0, path)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n  # noqa: E402
from app.modules.turnos import site_holidays  # noqa: E402
from app.patient_web import site_base  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402


def main():
    ask = json.load(sys.stdin)
    now = datetime.datetime.fromisoformat(ask["now"])
    out = {}
    with mock.patch.object(site_holidays, "by_date", return_value={}), \
            mock.patch.object(site_base, "_now_art", return_value=now):
        for lang in ask["langs"]:
            _, token = i18n.bind_lang(lang)
            try:
                walkin = {}
                for horario in ask["horarios"]:
                    state = R.walkin_state(horario, now, [])
                    walkin[horario] = None if not state or state["open"] else state["texto"]
                out[lang] = {
                    "html": R.slot_html(ask["cols"], ask["rows"], {"search": False}),
                    "walkin": walkin,
                    "closed": [R.habilita_cell(c["ap"], c["row"], "") for c in ask["closed"]],
                }
            finally:
                i18n.unbind(token)
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
