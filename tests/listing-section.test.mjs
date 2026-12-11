// tests/listing-section.test.mjs — `options.section` of the listing engine (2026-11-19): one section
// of a grouped area page (/d/<area>: «Medicina general», its centers, its kinds as sub-headings, then
// «Otros servicios»). No header row, its title inside .lst-body (the page's one search hides an empty
// section with its title), the same column widths in every section so the times line up.
//
// The table itself needs a <document>; as in listing-groups.test.mjs the pure part (L.colapso) is
// tested here and the rest by source guards. The SSR copy (site_listing_render.py) is pinned by
// tests/test_cluster_groups.py, and the two draw the same bytes on /d/clinica in
// tests/e2e/catalog-listing-layout-shift.spec.mjs (`data-ssr-match="1"`).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as L from "../static/platform/listing.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const JS = readFileSync(join(ROOT, "static/platform/listing.mjs"), "utf8");
const PY = readFileSync(join(ROOT, "app/patient_web/site_listing_render.py"), "utf8");
const CSS = readFileSync(join(ROOT, "static/platform/listing.css"), "utf8");

const COLS = L.expandCols(["centro", "orden", "proximo"]);
const fila = (sort) => ({
  centro: "Ostende", centro_href: "/center/ostende", orden: false,
  proximo: { v: sort, kind: "turno", sort: "0" + sort },
});

test("colapso: a plain table folds a center shared by every row and a «sin orden» everywhere", () => {
  const rows = [fila("2026-11-20"), fila("2026-11-21")];
  const u = L.colapso(COLS, rows, rows);
  assert.deepEqual(COLS.filter((c, i) => u.skip[i]).map((c) => c.t === "orden" ? "orden" : c.key),
    ["centro", "orden"]);
  assert.ok(u.tipos.includes("sin_orden"));
});

test("colapso: a section keeps the center (the row's identity) and the blank referral column", () => {
  const rows = [fila("2026-11-20"), fila("2026-11-21")];
  const u = L.colapso(COLS, rows, rows, true);
  assert.deepEqual(Object.keys(u.skip), []);
  assert.ok(!u.tipos.includes("sin_orden"));
});

test("a section draws no header row, a colgroup and its title inside .lst-body — in both copies", () => {
  for (const [name, src] of [["listing.mjs", JS], ["site_listing_render.py", PY]]) {
    assert.match(src, /<div class="lst-body">' \+\s*\(?(opts\.title|f'<h2)/, name + ": title inside the body");
    assert.ok(src.includes('<h2 class="lst-h lst-h--sec">'), name + ": section title");
    assert.ok(src.includes('<table class="lst-table lst-table--sec'), name + ": section table");
    assert.ok(src.includes("<colgroup>"), name + ": colgroup");
  }
  // no sort header to click, no lab-report field labels under a sub-heading
  assert.match(JS, /var WANT_SORT = opts\.sort !== false && !SECTION && !HEADS;/);
  assert.match(JS, /if \(SECTION \|\| HEADS\) hasGrupos = false;/);
  assert.match(PY, /self\.want_sort = o\.get\("sort"\) is not False and not self\.section/);
});

test("colapso: a section all walk-in keeps its time column", () => {
  const rows = [fila("x"), fila("y")].map((r) => ({ ...r, proximo: { v: "Por llegada", kind: "walkin", sort: "1" } }));
  assert.deepEqual(Object.keys(L.colapso(COLS, rows, rows, true).skip), []);
});

test("a section keeps the page's order and never measures one-line places — in both copies", () => {
  // re-sorting by time would pull a sub-heading's rows away from it
  assert.match(JS, /if \(SECTION \|\| HEADS\) return rows;/);
  assert.match(PY, /if self\.section or self\.heads:\n\s+return list\(self\.rows\)/);
  // fixed column widths: a one-line place would run over its neighbour
  assert.match(JS, /if \(tbl\.classList\.contains\("lst-table--sec"\)\) return;/);
  assert.ok(PY.includes('<table class="lst-table lst-table--sec"><colgroup>'), "no lst-nw- class on a section");
});

test("the sections share their column widths, so every time starts at the same x", () => {
  assert.match(CSS, /\.lst-table--sec\{[^}]*table-layout:fixed/);
  assert.match(CSS, /\.lst-table--sec col\.lst-c-nombre\{width:22%;\}/);
});

test("on a phone a sub-heading has one line under it: the row's, not also the cell's", () => {
  assert.match(CSS, /\.lst-table:has\(tr\.lst-grp\) tr\.lst-grp th\{[^}]*border-bottom:0;/);
});
