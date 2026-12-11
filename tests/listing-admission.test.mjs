/* listing-admission.test.mjs — a walk-in row whose appointment is given at an
   admission desk (`proximo.admision`) keeps its own text: it never folds
   under the «sin turno, por llegada» sentence above the table.

   Run:  node --test tests/listing-admission.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const ES = JSON.parse(readFileSync(new URL("../locales/es/listing.json", import.meta.url), "utf8"));
const EN = JSON.parse(readFileSync(new URL("../locales/en/listing.json", import.meta.url), "utf8"));

const cols = L.expandCols(["servicio", "proximo"]);
const at = cols.findIndex((c) => c.t === "proximo");
const plano = (n) => ({ nombre: "S" + n, href: "/s" + n, proximo: { v: "Sin turno", kind: "walkin", sort: "1b" } });
const admision = (n) => ({
  nombre: "A" + n, href: "/a" + n,
  proximo: { v: "Pedí el turno en persona en Centro A", kind: "walkin", sort: "1c", admision: true },
});

test("plain walk-in rows still fold under one sentence", () => {
  const rows = [plano(1), plano(2)];
  const u = L.colapso(cols, rows, rows);
  assert.ok(u.skip[at]);
  assert.deepEqual(u.tipos, ["walkin"]);
});

test("admission rows keep their column, alone or mixed", () => {
  for (const rows of [[admision(1), admision(2)], [admision(1)], [plano(1), admision(2)]]) {
    const u = L.colapso(cols, rows, rows);
    assert.ok(!u.skip[at]);
    assert.deepEqual(u.tipos, []);
  }
});

test("the label exists in both hand-kept catalogs and names the center", () => {
  for (const cat of [ES, EN]) assert.match(cat["listing.next.admission"], /\{centro\}/);
  assert.equal(ES["listing.next.admission"], "Pedí el turno en persona en {centro}");
});
