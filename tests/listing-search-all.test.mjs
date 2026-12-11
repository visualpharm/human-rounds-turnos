// tests/listing-search-all.test.mjs — a search with no match on a center's page
// ends in a next step, not in an empty box: a link that repeats the same query
// in the all-centers search (remedies rule: the patient gets the solution).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as L from "../static/platform/listing.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = readFileSync(join(ROOT, "static/platform/listing.mjs"), "utf8");

test("searchAllHtml: link a la búsqueda general con la misma consulta", () => {
  const html = L.searchAllHtml("pediatría", "/doctors");
  assert.match(html, /href="\/doctors\?q=pediatr%C3%ADa"/);
  assert.match(html, /Buscar «pediatría» en todos los centros/);
});

test("searchAllHtml: escapa HTML y codifica la URL", () => {
  const html = L.searchAllHtml('<b>"x" & y', "/doctors");
  assert.doesNotMatch(html, /<b>/);
  assert.match(html, /q=%3Cb%3E%22x%22%20%26%20y/);
});

test("searchAllHtml: sin consulta o sin destino no dibuja nada", () => {
  assert.equal(L.searchAllHtml("", "/doctors"), "");
  assert.equal(L.searchAllHtml("x", ""), "");
});

test("la tabla vacía y el driver de grupo vacío usan el link", () => {
  assert.match(SRC, /searchAllHtml\(state\.q, opts\.searchAllHref\)/);
  assert.match(SRC, /function groupAllEmpty/);
});

test("round 13: a center's empty search goes to the home and to the center's full list", () => {
  // the home searches services, doctors and pages; /doctors only doctors
  const centers = readFileSync(join(ROOT, "app/patient_web/site_page_centers.py"), "utf8");
  assert.doesNotMatch(centers, /"searchAllHref": "\/doctors"/);
  assert.match(centers, /"searchAllHref": "\/"/);
  assert.match(SRC, /centerAllHtml\(state\.q, opts\.searchAllHref\)/);
  assert.equal(L.centerAllHtml("", "/"), "");
  assert.equal(L.centerAllHtml("x", ""), "");
  // the same page without the query, its other parameters kept
  const prev = globalThis.location;
  globalThis.location = { pathname: "/c/ostende", search: "?q=x&lang=en" };
  try {
    const html = L.centerAllHtml("x", "/");
    assert.match(html, /href="\/c\/ostende\?lang=en"/);
    assert.match(html, /Borrar la búsqueda/);
  } finally {
    if (prev === undefined) delete globalThis.location; else globalThis.location = prev;
  }
  // a query with no filter set never says «Probá quitar un filtro»
  assert.match(SRC, /qv && !filtrosActivos\(\)/);
  const es = JSON.parse(readFileSync(join(ROOT, "locales/es/listing.json"), "utf8"));
  assert.ok(es["listing.center_all"] && es["listing.empty_query"]);
});

test("round 14: an area's empty search names the area and Borrar la búsqueda keeps the box", () => {
  const es = JSON.parse(readFileSync(join(ROOT, "locales/es/listing.json"), "utf8"));
  assert.match(es["listing.scope_empty"], /\{scope\}/);
  assert.match(es["listing.scope_empty"], /\{q\}/);
  assert.match(SRC, /function emptyQueryText\(qv\)/);
  assert.match(SRC, /opts\.scopeName/);
  // the table's empty state and the group driver say the same sentence
  assert.match(SRC, /esc\(emptyQueryText\(String\(state\.q/);
  assert.match(SRC, /\? emptyQueryText\(qv\)/);
  const doctors = readFileSync(join(ROOT, "app/patient_web/site_page_doctors.py"), "utf8");
  assert.match(doctors, /"searchAllHref": "\/", "scopeName": cl\["nombre"\]/);
  // clearing the query stays on the page with the box focused
  assert.match(SRC, /closest\("a\.lst-clear-q"\)/);
});

// Code review of round 25 (finding 4): the rows of the word a sentence left
// out come AFTER the rows of its group, as on the home — never re-sorted
// among them; a list in the page's own order keeps that order.
test("review of round 25 (4): the rows of the word left out stay after the group's", () => {
  const a = { n: "a" }, b = { n: "b" }, c = { n: "c" }, e = { n: "e" };
  const n = (rows) => rows.map((r) => r.n).join("");
  // a sorted list: the group's rows, then the others, each as sorted
  assert.equal(n(L.tambienDespues([c, a], [b, e])), "cabe");
  // nothing left out: the rows as they are (the same array)
  const solo = [c, a];
  assert.equal(L.tambienDespues(solo, []), solo);
  assert.equal(L.tambienDespues(solo, null), solo);
  // a list in the page's order (sections, sub-headings): that order holds
  assert.equal(n(L.tambienDespues([a, c], [b], [a, b, c, e])), "abc");
  assert.equal(n(L.tambienDespues([c], [a, e], [a, b, c, e])), "ace");
  // ranked rows (out of the page's order) are not undone
  assert.equal(n(L.tambienDespues([c, a], [b], [a, b, c, e])), "cab");
  const src = readFileSync(join(ROOT, "static/platform/listing.mjs"), "utf8");
  assert.match(src, /if \(luego\.length && \(SECTION \|\| HEADS\)\) return tambienDespues\(rows, luego, todas\);/);
  assert.match(src, /return tambienDespues\(ordenar\(rows\), luego\.length \? ordenar\(luego\) : luego\);/);
  // never appended and then sorted together
  assert.ok(!/rows = rows\.concat\(porConsulta\(todas, norm\(reduccion\.tambien\)\)/.test(src));
  // what a word finds is kept across keystrokes, with its rows (finding 10)
  assert.match(src, /if \(m\.has\(w\)\) return m\.get\(w\);/);
  assert.match(src, /filas: hits\.map\(function \(h\) \{ return h\.row; \}\)/);
});
