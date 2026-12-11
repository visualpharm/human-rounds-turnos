#!/usr/bin/env python3
"""Run the reference-pack tests against the private Pinamar pack, when this machine has it.

The public checkout carries only the fictional ``example-town``; the tests that name the
reference deployment's real centers, services and doctors (``tests/_packtest.py``) skip
unless ``TURNOS_PRIVATE_PACKS_DIR`` points at the private pack. The managed executor
scrubs the environment, so those tests used to skip in every gate (TASK-83, 2026-11-16).

This runner is the gate for them. It looks for the private data repository's ``packs/``
in fixed places next to the checkout (a clone of the private data repository beside the
main checkout, ``docs/roadmap/tier6-delivery-design.md``), never in caller input:

* found -> every test file that uses the reference pack runs once, each on a database of
  its own (``run_backend_focused.py``), with ``TURNOS_PRIVATE_PACKS_DIR`` set; a red file
  is a red run. ``_packtest`` fails instead of skipping when the configured pack is
  unusable, so a configured run can never pass by skipping.
* not found -> one line saying so and exit 0: the public tree stays self-contained.

Nothing here reads, copies or prints the private data; the tests read it in place.
"""
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PRIVATE_REPO_NAME = "humanrounds-pinamar-data"
REFERENCE_PACK = "ar-b-pinamar"
# A file belongs here when it selects the reference pack through tests/_packtest.py or
# reads the private pack directly.
_MARKER = re.compile(
    r"^from _packtest import|^import _packtest|private_pack_dir\(\"" + REFERENCE_PACK + r"\"\)",
    re.MULTILINE,
)


def _main_checkout():
    """The main checkout of this repository (a worktree's common git dir's parent)."""
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=REPO, capture_output=True, text=True, timeout=30, check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(common).parent if common else None


def candidates():
    roots = [REPO.parent]
    main = _main_checkout()
    if main is not None:
        roots.append(main.parent)
    # Not resolved: `private_packs_root` must still see a symlinked root to refuse it.
    seen, out = set(), []
    for root in roots:
        path = Path(os.path.abspath(root / PRIVATE_REPO_NAME / "packs"))
        key = path.resolve()
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def private_packs_root():
    """The first candidate that holds the reference pack's manifest, or None."""
    for path in candidates():
        manifest = path / REFERENCE_PACK / "pack.json"
        if path.is_dir() and not path.is_symlink() and manifest.is_file():
            return path
    return None


def reference_files():
    files = []
    for path in sorted((REPO / "tests").iterdir()):
        if not (path.name.startswith("test_") and path.suffix == ".py"):
            continue
        if _MARKER.search(path.read_text(encoding="utf-8")):
            files.append(path.name)
    return files


def _run_file(name):
    """One test file on a database of its own; imported late, after the pack variable
    is set, which the per-file runner forwards to its child."""
    sys.path.insert(0, str(REPO / "scripts"))
    import run_backend_focused  # noqa: E402

    try:
        return run_backend_focused.main([name])
    finally:
        # The per-file runner leaves a SIGTERM handler aimed at its finished child;
        # between files a SIGTERM must stop this runner itself.
        signal.signal(signal.SIGTERM, signal.SIG_DFL)


def _interrupted(code):
    """The file's child died of SIGTERM/SIGINT: the whole run was asked to stop."""
    return code in (-signal.SIGTERM, -signal.SIGINT, 128 + signal.SIGTERM, 128 + signal.SIGINT)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    files = reference_files()
    if len(args) > 1 or (args and args[0] not in files):
        print("usage: run_reference_pack.py [test_x.py, one of the files that use the "
              "reference pack]", file=sys.stderr)
        return 2
    if args:
        files = list(args)
    root = private_packs_root()
    if root is None:
        print(f"reference pack: not on this machine, {len(files)} files skipped")
        return 0
    os.environ["TURNOS_PRIVATE_PACKS_DIR"] = str(root)
    failed = []
    started = time.monotonic()
    for name in files:
        print(f"==> {name}", flush=True)
        code = _run_file(name)
        if _interrupted(code):
            print(f"reference pack: interrupted in {name}, the remaining files not run")
            return 1
        if code != 0:
            failed.append(name)
    seconds = round(time.monotonic() - started)
    if failed:
        print(f"reference pack: RED, {len(failed)} of {len(files)} files failed "
              f"({', '.join(failed)}) ({seconds}s)")
        return 1
    print(f"reference pack: {len(files)} files passed ({seconds}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
