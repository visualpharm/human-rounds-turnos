/* usability-round48-walkin.test.mjs — usability round 48, J4 (pinamar, c2).

   The search results' walk-in row of the GP at CAPS Ostende read «Jue 10 de
   8 a 12:30» while its service page read «Jue 10 de 8 a 12:30 y de 14 a 16»
   (round 47, J5). Rule: the listing's cell names every window of the day it
   reads (L.walkinCelda over Hours.masTarde), twin of the server's
   site_listing_render.enrich_walkins + walkin_rest_of_day (held by
   tests/test_usability_round48_walkin.py). A one-window day, a sign with
   groups and a monthly rule read as before.

   Run:  node --test tests/usability-round48-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as Hours from "../static/platform/hours.mjs";
import * as L from "../static/platform/listing.mjs";

const HORARIO = "Martes de 8 a 10:30 h; Martes de 16 a 20 h; Jueves de 8 a 12:30 h; Jueves de 14 a 16 h";
const SABADO = new Date("2026-12-05T13:00:00Z");          // Saturday 5, 10:00 in Buenos Aires
const HOY = new Date(2026, 11, 5);

// `hoy`: the installation's day of `now`, as enrichWalkins passes it
function celda(horario, now = SABADO, hoy = HOY) {
  const lect = L.walkinLectura(horario, now, [], null, null);
  return L.walkinCelda(lect, hoy, horario, []);
}

test("J4: the cell names both windows of the next day", () => {
  assert.match(celda(HORARIO), /de 8 a 10:30 y de 16 a 20$/);
});

test("J4: a later window of the same day comes after the first one", () => {
  // Wednesday 9, 20:00: Thursday 10
  assert.match(celda(HORARIO, new Date("2026-12-09T23:00:00Z"), new Date(2026, 11, 9)), /de 8 a 12:30 y de 14 a 16$/);
  // Thursday 10, 13:00: between the two, the later one alone
  const entre = celda(HORARIO, new Date("2026-12-10T16:00:00Z"), new Date(2026, 11, 10));
  assert.match(entre, /de 14 a 16$/);
  assert.doesNotMatch(entre, / y de /);
});

test("J4: one window, groups or a monthly rule read as before", () => {
  assert.doesNotMatch(celda("Lunes a viernes de 8 a 12 h"), / y de /);
  const grupos = "Lunes de 8 a 11:30 h (odontopediatría); Jueves de 8 a 11:30 h; Jueves de 14 a 16 h";
  assert.equal(celda(grupos), L.walkinVentanas(L.walkinLectura(grupos, SABADO, [], null, null), HOY));
  assert.deepEqual(Hours.masTarde("El primer día hábil de cada mes de 8 a 10 h; Martes de 16 a 20 h", "2026-12-08", 480, []), []);
});

test("J4: a site holiday reads Sunday's hours, as the sign does", () => {
  const ops = Hours.masTarde("Martes de 8 a 10 h; Martes de 16 a 20 h; Domingo de 8 a 9 h; Domingo de 18 a 19 h",
    "2026-12-08", 480, ["2026-12-08"]);
  assert.deepEqual(ops.map((o) => o.start), [1080]);
});

test("J4: the listing's walk-in cell is drawn by walkinCelda", () => {
  const src = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
  assert.match(src, /dow: walkinCelda\(lect, hoy, p\.horario, cerrados\)/);
});
