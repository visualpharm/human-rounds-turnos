/* listing-group-heads.test.mjs — a table cut by headings (`groupHeads`): the
   center is said once, as a linked heading over its rows, and the page's
   order is kept — no sort, no re-rank (the product owner, 2026-11-29).
   Twin: tests/test_estudios_tabla.py (TestStudiesByCenter).

   Run:  node --test tests/listing-group-heads.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const SRC = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
const PY = readFileSync(new URL("../app/patient_web/site_listing_render.py", import.meta.url), "utf8");
const CSS = readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");
const HOME = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
const DIR = readFileSync(new URL("../static/platform/directory.mjs", import.meta.url), "utf8");

test("a heading with a link is a head row whose name is that link", () => {
  const html = L.grupoRow({ id: "/center/dx", primary: "Diagnostic Center", href: "/center/dx", secondary: "Con orden" }, 2);
  assert.match(html, /^<tr class="lst-grp lst-grp--head"><th colspan="2">/);
  assert.match(html, /<a [^>]*href="\/center\/dx"[^>]*>Diagnostic Center<\/a>/);
  assert.match(html, /<span class="lst-grp-l"> Con orden<\/span>/);
});

test("a heading without a link keeps the plain group row", () => {
  assert.match(L.grupoRow({ id: "x", primary: "P" }, 2), /^<tr class="lst-grp"><th/);
});

test("a center with no page is still a head row, its name plain", () => {
  const html = L.grupoRow({ id: "x", primary: "P", head: true }, 2);
  assert.match(html, /^<tr class="lst-grp lst-grp--head"><th colspan="2"><span class="lst-grp-d">P<\/span>/);
  assert.match(PY, /g\.get\("head"\) or g\.get\("href"\)/);
});

test("the examples line is pulled up only while no result sits above it", () => {
  assert.match(HOME, /\.ejemplos\{margin:0 2px /);
  assert.match(HOME, /#resultados\[style\*="display:none"\]\+\.ejemplos/);
});

test("groupHeads keeps the given order: no sort header, no re-rank", () => {
  assert.match(SRC, /HEADS = opts\.groupHeads === true/);
  assert.match(SRC, /&& !SECTION && !HEADS/);
  assert.match(SRC, /if \(SECTION \|\| HEADS\) return rows;/);
});

test("the server twin draws the same head row", () => {
  assert.match(PY, /lst-grp--head/);
  assert.match(PY, /self\.heads/);
});

test("the head row is a heading, not a table line", () => {
  assert.match(CSS, /\.lst-grp--head th\{[^}]*font-size:var\(--fs-block\)/);
});

test("the examples line sits under its box and its label steps back", () => {
  assert.match(CSS, /\.lst-examples>span\{color:var\(--text-2\);\}/);
  assert.match(HOME, /\.ejemplos>span\{color:var\(--text-2\);\}/);
  assert.match(HOME, /<p class="ejemplos" id="ejemplos"><span>/);
});

test("a study's glyph sits in a chip before its name, in both twins", () => {
  assert.match(SRC, /estudio: +\{[^}]*ico: "icono"/);
  assert.match(SRC, /<a class="lst-glyph" href="/);
  assert.match(PY, /<a class="lst-glyph" href="/);
  assert.match(CSS, /\.lst-glyph\{[^}]*border-radius:50%/);
  // the center heading is a grey band over its studies
  assert.match(CSS, /tr\.lst-grp--head th\{background:var\(--bg-2\)/);
});

test("a specialty's icon stays on the first line of a wrapped name", () => {
  assert.match(DIR, /\.dir-row\{[^}]*align-items:flex-start/);
});
