/* usability-round49-walkin.test.mjs — usability round 49, J2 (pinamar, c2).

   A CAPS dental sign whose hours are partly for children read «Mañana, lunes
   7 cerrado; Mié 9 de 8 a 11:30; Mar 8 cerrado; Mar 15 dic de 8 a 11:30
   (odontopediatría)»: closed days out of date order and Tuesday 15's adult
   afternoon unnamed. Rule: ONE line in date order, each closed day once, every
   window of each day it names, the group's ones with their note
   (L.walkinVentanas / L.walkinCelda), twin of the server's
   site_listing_render.walkin_state (tests/test_usability_round49_walkin.py).

   Run:  node --test tests/usability-round49-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const HORARIO = "Lunes de 8 a 11:30 h; Lunes de 13 a 16:30 h; Martes de 8 a 11:30 h (odontopediatría); " +
  "Martes de 13 a 16:30 h; Miércoles de 8 a 11:30 h; Jueves de 8 a 11:30 h; Viernes de 13 a 17 h";
const FERIADO = ["2026-12-08"];          // Tuesday 8, a national holiday
const LUNES_CERRADO = ["2026-12-07"];    // the service shut on Monday 7
const C2 = "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a 11:30; " +
  "Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30";
const DOMINGO = new Date("2026-12-06T13:00:00Z");   // Sunday 6, 10:00 in Buenos Aires

// `now` in Buenos Aires (UTC-3); `hoy` its day, as enrichWalkins passes it.
// The day words («Mañana, lunes 7») read the clock: frozen at `now`, the test
// reads the same on any day it runs.
function leer(t, now, hoy, cerrado = null, pide = null) {
  t.mock.timers.enable({ apis: ["Date"], now: now.getTime() });
  const lect = L.walkinLectura(HORARIO, now, FERIADO, cerrado, pide);
  return { lect, ventanas: L.walkinVentanas(lect, hoy), celda: L.walkinCelda(lect, hoy, HORARIO, FERIADO) };
}

test("J2: c2 reads one line by date with every window of the day", (t) => {
  const r = leer(t, DOMINGO, new Date(2026, 11, 6), LUNES_CERRADO);
  assert.equal(r.ventanas, C2);
  assert.equal(r.celda, C2);
});

test("J2: a closed day both groups skip is said once", (t) => {
  const r = leer(t, new Date("2026-12-07T21:00:00Z"), new Date(2026, 11, 7));
  assert.equal(r.celda, "Mañana, martes 8 cerrado; Mié 9 de 8 a 11:30; " +
    "Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30");
});

test("J2: a group open now stays first", (t) => {
  const r = leer(t, new Date("2026-12-15T12:00:00Z"), new Date(2026, 11, 15));
  assert.equal(r.ventanas, "Atiende ahora hasta las 11:30 (odontopediatría); Hoy de 13 a 16:30");
});

test("J2: a child asking still reads the children's window alone", (t) => {
  const r = leer(t, DOMINGO, new Date(2026, 11, 6), LUNES_CERRADO, (n) => n === "odontopediatría");
  assert.equal(r.ventanas, "Mar 8 cerrado; Mar 15 dic de 8 a 11:30 (odontopediatría)");
});
