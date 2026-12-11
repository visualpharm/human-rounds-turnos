// Usability round 6 (2026-11-27), #39: a specialty opened from a center page
// (/d/<area>?center=<slug>) marks that center's rows `lead`; the listing engine
// keeps them on top under any sort, the rest below in the sort's order. The SSR
// copy (site_listing_render.Listing.visible) is pinned by tests/test_cluster_from_center.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as L from "../static/platform/listing.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const JS = readFileSync(join(ROOT, "static/platform/listing.mjs"), "utf8");

test("lead rows first, each part keeps its order", () => {
  const rows = [{ c: "Hospital" }, { c: "Valeria", lead: true }, { c: "Ostende" }, { c: "Valeria 2", lead: true }];
  assert.deepEqual(L.leadFirst(rows).map((r) => r.c), ["Valeria", "Valeria 2", "Hospital", "Ostende"]);
});

test("no lead rows: the same order", () => {
  const rows = [{ c: "Hospital" }, { c: "Ostende" }];
  assert.deepEqual(L.leadFirst(rows).map((r) => r.c), ["Hospital", "Ostende"]);
});

test("the table's sort ends with leadFirst, so a header tap keeps the center on top", () => {
  assert.match(JS, /return \(av < bv \? -1 : av > bv \? 1 : 0\) \* state\.sortDir;\n\s+\}\);\n(\s+\/\/.*\n)*\s+return leadFirst\(rows\);/);
});
