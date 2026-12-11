/* usability-round50-walkin.test.mjs — usability round 50, J1 (pinamar, c2).

   The CAPS dental emergencies read «Mañana, lunes 7 cerrado; Mié 9 de 11:30 a
   12» on Sunday 6: Tuesday 8, a holiday on a weekday the sign lists as open,
   was skipped silently; the hospital laboratory row read the same (c4). Rule:
   Hours.estado keeps EVERY closed day it skips that held a window of its own
   weekday (`saltas`, in date order; `salta` stays the first), and the row
   says each once, at its date. Twin of hours_parse.estado /
   site_listing_render.walkin_state (tests/test_usability_round50_walkin.py).

   Run:  node --test tests/usability-round50-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";
import * as H from "../static/platform/hours.mjs";

const URGENCIAS = "Lunes de 11:30 a 12 h; Lunes de 16:30 a 17 h; Martes de 11:30 a 12 h; " +
  "Martes de 16:30 a 17 h; Miércoles de 11:30 a 12 h; Jueves de 11:30 a 12 h";
const LABORATORIO = "Lunes a viernes a las 6:15 h";
const CERRADOS = ["2026-12-07", "2026-12-08"];        // Monday 7 and Tuesday 8 shut
const DOMINGO = new Date("2026-12-06T13:00:00Z");     // Sunday 6, 10:00 in Buenos Aires
const HOY = new Date(2026, 11, 6);
const C2 = "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 11:30 a 12";

function celda(t, horario, cerrados, cerrado = null) {
  t.mock.timers.enable({ apis: ["Date"], now: DOMINGO.getTime() });
  const lect = L.walkinLectura(horario, DOMINGO, cerrados, cerrado);
  return { ventanas: L.walkinVentanas(lect, HOY), celda: L.walkinCelda(lect, HOY, horario, cerrados) };
}

test("J1: estado keeps every skipped closed day", () => {
  const e = H.estado(URGENCIAS, DOMINGO, CERRADOS);
  assert.deepEqual(e.saltas, [1, 2]);
  assert.equal(e.salta, 1);
});

test("J1: c2 names Monday and Tuesday", (t) => {
  const r = celda(t, URGENCIAS, CERRADOS);
  assert.equal(r.ventanas, C2);
  assert.equal(r.celda, C2);
});

test("J1: a holiday and the service's own shut day are both named", (t) => {
  const r = celda(t, URGENCIAS, ["2026-12-08"], ["2026-12-07"]);
  assert.equal(r.celda, C2);
});

test("J1: the laboratory row names both", (t) => {
  const r = celda(t, LABORATORIO, CERRADOS);
  assert.equal(r.celda, "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 desde las 6:15");
});
