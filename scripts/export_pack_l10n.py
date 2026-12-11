#!/usr/bin/env python3
"""export_pack_l10n.py — writes the demo pack's STATIC translation set.

`translate._static_rows` reads `l10n.<lang>.json` from the pack chain, so an
installation whose pack ships one reads in that language from the very first
request, before the cache sweep reached the database. This script builds the
file from what `scripts/translate_pack.py --lang <lang>` already put in the
database: for every entry the sweep would translate, it keeps `[source_hash,
content]` when the stored row is current.

Usage:
    python3 scripts/translate_pack.py --lang en      # fills the database
    python3 scripts/export_pack_l10n.py --lang en    # packs/example-town/l10n.en.json

Runs against DATABASE_URL, like translate_pack.py. Re-run after the pack's
Spanish text changes.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import pack_l10n, site_identity, translate  # noqa: E402
from app.core import db_catalog  # noqa: E402
from app.patient_web import catalog, site_catalog, site_centers, site_news  # noqa: E402


def collect(lang=None):
    """[(source_key, spanish_text, source_language)] — the sweep's entries for `lang`."""
    pack_lang = translate.pack_language()
    out = []
    for kind in pack_l10n.FIELDS:
        out += [(k, t, pack_lang) for k, t in
                pack_l10n.entries(kind, site_catalog.canonical_rows(kind))]
    for item in catalog.specialties() or []:
        nombre = str((item or {}).get("nombre") or "").strip()
        if nombre:
            out.append((pack_l10n.key("especialidades", nombre, "nombre"), nombre, pack_lang))
    out += [(k, t, pack_lang) for k, t in site_identity.sitio_entries(lang)]
    out += [(k, t, pack_lang) for k, t in site_catalog.room_entries()]
    out += [(k, t, pack_lang) for k, t in site_centers.review_entries()]
    out += [(k, t, site_news.NEWS_SOURCE_LANG) for k, t in site_news.news_translation_entries()]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", required=True)
    parser.add_argument("--pack", default="example-town")
    args = parser.parse_args()
    lang = args.lang.strip().lower()
    rows = db_catalog.translations_all(lang)
    path = os.path.join(ROOT, "packs", args.pack, f"l10n.{lang}.json")
    # The file already shipped is the floor: a database that has not swept every key must not
    # shrink it, so a key without a current database row keeps its shipped row when that row
    # still matches the current text.
    try:
        with open(path, encoding="utf-8") as f:
            shipped = json.load(f)
    except (OSError, ValueError):
        shipped = {}
    result, missing = {}, 0
    for key, text, _src in collect(lang):
        row = rows.get(key)
        h = translate._hash(text)
        old = shipped.get(key)
        if row and row.get("source_hash") == h and (row.get("content") or "").strip():
            result[key] = [row["source_hash"], row["content"]]
        elif isinstance(old, list) and len(old) == 2 and old[0] == h and str(old[1]).strip():
            result[key] = old
        else:
            missing += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(result.items())), f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write("\n")
    print(f"{len(result)} entries written to {path}; {missing} without a current translation")


if __name__ == "__main__":
    main()
