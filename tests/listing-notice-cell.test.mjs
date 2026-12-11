/* listing-notice-cell.test.mjs — a walk-in service whose page opens with a
   notice keeps its cell (hours, «Horarios», «sin turno, por llegada») and
   carries the notice's title beside it in `aviso` (usability round 26, J2 and
   its review: a notice has no field that says «not being given», so it never
   takes the hours away). Both table engines print it the same way. Twin:
   tests/test_usability_round26.py (ElAvisoEnLasListas).

   Run:  node --test tests/listing-notice-cell.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const JS = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
const PY = readFileSync(new URL("../app/patient_web/site_listing_render.py", import.meta.url), "utf8");
const CSS = readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");

function kinds(src, opener) {
  const body = src.slice(src.indexOf(opener) + opener.length);
  const out = {};
  for (const m of body.slice(0, body.indexOf("}")).matchAll(/"?([a-z]+)"?: "([a-z]+)"/g)) out[m[1]] = m[2];
  return out;
}

const TITLE = "Vacuna antirrábica temporalmente no disponible";

test("both engines hold the same states; a notice is not one of them", () => {
  const js = kinds(JS, "var KIND = {");
  const py = kinds(PY, "_KIND = {");
  assert.equal(js.aviso, undefined);
  assert.deepEqual(js, py);
});

test("a cell with a notice is still the walk-in cell it was", () => {
  const pcol = { key: "prox", t: "proximo" };
  const cell = { v: "Lunes a viernes de 9 a 13 h", kind: "walkin", sort: "1b", horario: "Lunes a viernes de 9 a 13 h", aviso: TITLE };
  assert.deepEqual(L.gruposWalkin([{ grupo: { id: "z" }, prox: cell }], pcol), { z: true });
  assert.match(L.horasLink(cell, "/service/rabia"), /href="\/service\/rabia#horarios"/);
});

test("the notice is one more line of the cell, escaped, in the row's ink", () => {
  assert.equal(L.noticeHtml({ aviso: TITLE }), '<span class="lst-notice">' + TITLE + "</span>");
  assert.equal(L.noticeHtml({ aviso: "<b>" }), '<span class="lst-notice">&lt;b&gt;</span>');
  assert.equal(L.noticeHtml({ horario: "x" }), "");
  assert.equal(L.noticeHtml(null), "");
  assert.match(CSS, /\.lst-notice\{display:block;[^}]*color:var\(--text\);[^}]*white-space:normal;\}/);
});

test("both engines add it to the cell of a «proximo» column, whatever the cell says", () => {
  // before the cell since usability round 27 (tests/usability-round27-rows.test.mjs)
  assert.match(JS, /return noticeHtml\(r\[col\.key\]\) \+ proximoCell\(col, r\);/);
  assert.match(PY, /return notice_html\(r\.get\(col\["key"\]\)\) \+ self\._proximo_cell\(col, r\)/);
  assert.match(PY, /def notice_html\(p\):[\s\S]{0,400}<span class="lst-notice">/);
});
