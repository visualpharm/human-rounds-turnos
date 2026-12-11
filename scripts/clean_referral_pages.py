#!/usr/bin/env python3
"""clean_referral_pages.py — remove the page images that older versions left beside the stored referrals.

Until the fix, reading a PDF referral wrote `<order>.pdf.page1.png` and `<order>.pdf.hoja-N.jpg` next to
the order in `data/ordenes/` (and in `data/ordenes/pending/`). Nothing deleted them: not the retention
sweep, not the erasure under Ley 25.326, and the backup carried them to B2. They are copies of the
patient's document, so they go.

DRY-RUN BY DEFAULT: without --apply it only lists what it would remove.

    python3 scripts/clean_referral_pages.py                  # the list and the sizes
    python3 scripts/clean_referral_pages.py --apply          # remove them
    python3 scripts/clean_referral_pages.py --dir /data/ordenes [--no-journal]

It touches ONLY a file named `<name>.page1.png` or `<name>.hoja-<N>.jpg` whose `<name>` is a file that
exists in the same directory (the order itself); a lone file with such a name, the orders themselves
and every other file are left alone. Before a file is removed its data-relative path goes into
`purged_files` (the same journal the retention uses), so the next backup sweep deletes the B2 copies and
a restore refuses it; on the municipal installation the application never deletes remote backups, so
the B2 copies there stay a manual matter. No journal, no removal: if the database cannot be reached the
file stays and the run exits 1 (`--no-journal` removes the files without journaling, for a host without
the database). Idempotent: a second run finds nothing. The output is counts and file names, never a DNI
or a name. Exit code: 0 done (or nothing to do), 1 some file could not be journaled or removed.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_PAGE = re.compile(r"^(?P<order>.+)\.(?:page1\.png|hoja-\d+\.jpg)$")


def find_pages(directory):
    """[(path, size)] of the page images beside an existing order, under `directory` (recursive)."""
    found = []
    for folder, _dirs, files in os.walk(directory):
        names = set(files)
        for name in sorted(names):
            m = _PAGE.match(name)
            if not m or m.group("order") not in names or _PAGE.match(m.group("order")):
                continue
            path = os.path.join(folder, name)
            try:
                found.append((path, os.path.getsize(path)))
            except OSError:
                continue
    return found


def _data_path(directory, path):
    return "ordenes/" + os.path.relpath(path, directory).replace(os.sep, "/")


def _journal(directory, path):
    from app.core import db_backup
    db_backup.purged_file_record(_data_path(directory, path), "retention")


def run(directory, apply=False, journal=True, out=print):
    """(found, removed, failed) — counts."""
    pages = find_pages(directory)
    total = sum(size for _p, size in pages)
    out(f"{len(pages)} page file(s), {total} bytes, beside an existing order in {directory}")
    for path, size in pages:
        out(f"  {os.path.relpath(path, directory)}  {size}")
    if not apply or not pages:
        if pages:
            out("dry-run: nothing removed (--apply removes them)")
        return len(pages), 0, 0
    removed, failed = 0, 0
    for path, _size in pages:
        try:
            if journal:
                _journal(directory, path)
            os.remove(path)
            removed += 1
        except FileNotFoundError:
            pass
        except Exception as e:  # noqa: BLE001 — one file never stops the rest
            failed += 1
            out(f"  not removed: {os.path.relpath(path, directory)} ({type(e).__name__})")
    out(f"removed {removed}, failed {failed}")
    return len(pages), removed, failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", help="the orders directory (default: <project>/data/ordenes)")
    ap.add_argument("--apply", action="store_true", help="remove the files (the default is a dry-run)")
    ap.add_argument("--no-journal", action="store_true",
                    help="do not write the removed paths in purged_files (a host without the database)")
    args = ap.parse_args(argv)
    directory = args.dir
    if not directory:
        from app.core import paths
        directory = os.path.join(paths.PROJECT_ROOT, "data", "ordenes")
    if not os.path.isdir(directory):
        print(f"not a directory: {directory}", file=sys.stderr)
        return 1
    _found, _removed, failed = run(os.path.abspath(directory), apply=args.apply, journal=not args.no_journal)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
