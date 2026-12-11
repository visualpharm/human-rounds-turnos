/* usability-round35-review-walkin.test.mjs — code review of usability round 35,
   finding 7: tomorrow's walk-in window with no opening hour read «Mañana,
   martes 24,» — the separator the short date puts before an hour, with no
   hour after it. The separator goes only when an hour follows. listing.mjs
   walkinAbre is the browser's half (twin of site_listing_render.walkin_state).

   Run:  node --test tests/usability-round35-review-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];

function manana() {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate() + 1);
}

test("tomorrow with no opening hour ends at its number, never at a comma", () => {
  const hoy = new Date(), m = manana();
  const dow = L.walkinAbre({ off: 1, dia: m.getDay() }, hoy).dow;
  assert.equal(dow, "Mañana, " + DIAS[m.getDay()] + " " + m.getDate());
});

test("tomorrow with an hour keeps the separator before it", () => {
  const hoy = new Date(), m = manana();
  const dow = L.walkinAbre({ off: 1, dia: m.getDay(), min: 8 * 60, fin: 13 * 60 }, hoy).dow;
  assert.equal(dow, "Mañana, " + DIAS[m.getDay()] + " " + m.getDate() + ", de 8 a 13");
});
