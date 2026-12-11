/* usability-round35-walkin.test.mjs — usability round 35, F8 (c3): the next
   walk-in window said «Mañana de 8 a 13» in the search row and on the centre
   page; a bare «Mañana» over morning hours reads as «in the morning».
   Tomorrow carries its weekday and number: «Mañana, viernes 4, de 8 a 13».
   listing.mjs walkinAbre is the browser's half of the one formatter (twin of
   site_listing_render.walkin_state; copy-lint compares the two).

   Run:  node --test tests/usability-round35-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];

// relative to the real today: the dates module reads the clock itself
function manana() {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate() + 1);
}

test("tomorrow's walk-in window names its weekday and number", () => {
  const hoy = new Date(), m = manana();
  const dow = L.walkinAbre({ off: 1, dia: m.getDay(), min: 8 * 60, fin: 13 * 60 }, hoy).dow;
  assert.equal(dow, "Mañana, " + DIAS[m.getDay()] + " " + m.getDate() + ", de 8 a 13");
});

test("a sign with no closing hour too: «Mañana, viernes 4, desde las 16»", () => {
  const hoy = new Date(), m = manana();
  const dow = L.walkinAbre({ off: 1, dia: m.getDay(), min: 16 * 60 }, hoy).dow;
  assert.equal(dow, "Mañana, " + DIAS[m.getDay()] + " " + m.getDate() + ", desde las 16");
});

test("today stays «Hoy de 8 a 13»", () => {
  const hoy = new Date();
  const dow = L.walkinAbre({ off: 0, dia: hoy.getDay(), min: 8 * 60, fin: 13 * 60 }, hoy).dow;
  assert.equal(dow, "Hoy de 8 a 13");
});
