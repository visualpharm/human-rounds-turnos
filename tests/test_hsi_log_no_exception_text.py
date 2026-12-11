"""A log line about an HSI call names the exception type, never its text.

The text of an exception raised by the HSI client or the database can hold a
DNI, a name or a SQL parameter. The HSI journal, the fallback, the queue and
the HSI database module log failures with `type(exc).__name__` or
`log_pii.exc(exc)` (which scrubs). This scans their logging calls and fails on
a bare exception variable, `str(exc)` or an f-string field of one.
"""

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
_FILES = sorted(ROOT.glob("app/modules/turnos/hsi_*.py")) + [ROOT / "app/core/db_hsi.py"]
_EXC_NAMES = {"e", "exc", "err", "ex", "error"}
_LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical"}


def _is_log_call(call):
    f = call.func
    if isinstance(f, ast.Name):
        return f.id in {"_log", "print"}
    return isinstance(f, ast.Attribute) and f.attr in _LOG_METHODS


def _safe_wrapper(parent):
    """`type(exc)` and `log_pii.exc(exc)` are the two accepted ways to name a failure."""
    if not isinstance(parent, ast.Call):
        return False
    f = parent.func
    if isinstance(f, ast.Name):
        return f.id == "type"
    return isinstance(f, ast.Attribute) and f.attr == "exc" and isinstance(f.value, ast.Name) and f.value.id == "log_pii"


def offenders(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    found = []
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and _is_log_call(n)):
        # `.exception(...)` writes the traceback with the message: never in these files.
        if isinstance(call.func, ast.Attribute) and call.func.attr == "exception":
            found.append((call.lineno, "exception()"))
            continue
        for arg in list(call.args) + [k.value for k in call.keywords]:
            for name in (n for n in ast.walk(arg) if isinstance(n, ast.Name) and n.id in _EXC_NAMES):
                if not _safe_wrapper(parent.get(name)):
                    found.append((call.lineno, name.id))
    return found


class TestHsiLogsNameTheExceptionTypeOnly(unittest.TestCase):
    def test_files_are_found(self):
        names = {p.name for p in _FILES}
        self.assertIn("hsi_journal.py", names)
        self.assertIn("db_hsi.py", names)

    def test_no_log_line_prints_an_exception_text(self):
        for path in _FILES:
            with self.subTest(file=path.name):
                self.assertEqual(offenders(path), [], f"{path.name}: use type(exc).__name__ or log_pii.exc(exc)")

    def test_the_scan_catches_what_it_means_to(self):
        import tempfile

        bad = "def f():\n    try:\n        pass\n    except Exception as exc:\n        _log(f'x {exc}')\n        print(str(exc))\n"
        good = "def f():\n    try:\n        pass\n    except Exception as exc:\n        _log(f'x {type(exc).__name__} {log_pii.exc(exc)}')\n"
        with tempfile.TemporaryDirectory() as d:
            b = Path(d) / "bad.py"
            g = Path(d) / "good.py"
            b.write_text(bad, encoding="utf-8")
            g.write_text(good, encoding="utf-8")
            self.assertEqual(len(offenders(b)), 2)
            self.assertEqual(offenders(g), [])


if __name__ == "__main__":
    unittest.main()
