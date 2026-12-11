/* usability-round49-review.test.mjs — code review of usability round 49, R3.

   A walk-in sign open now named the other groups' windows one phrase per
   group, each with its own «X cerrado;»: «Atiende ahora hasta las 12; Mañana,
   martes 8 cerrado; Jue 10 … (embarazadas); Mañana, martes 8 cerrado; Mié 9 …
   (odontopediatría)». Rule: open now first, then the others as ONE line in
   date order, each closed day once (L.walkinVentanas), twin of
   site_listing_render.walkin_state (tests/test_usability_round49_review.py).

   Run:  node --test tests/usability-round49-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const HORARIO = "Lunes de 8 a 12 h; Martes de 8 a 11 h (embarazadas); Jueves de 8 a 11 h (embarazadas); " +
  "Martes de 14 a 16 h (odontopediatría); Miércoles de 14 a 16 h (odontopediatría)";
const FERIADO = ["2026-12-08"];                       // Tuesday 8, a holiday
const LUNES_9 = new Date("2026-12-07T12:00:00Z");     // Monday 7, 9:00 in Buenos Aires

test("R3: open now, then the other groups by date, each closed day once", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: LUNES_9.getTime() });
  const lect = L.walkinLectura(HORARIO, LUNES_9, FERIADO, null, null);
  assert.ok(lect.e.abierto);
  const texto = L.walkinVentanas(lect, new Date(2026, 11, 7));
  assert.match(texto, /^Atiende ahora hasta las 12(:00)?; /);
  assert.equal(texto.replace(/^Atiende ahora hasta las 12(:00)?; /, ""),
    "Mañana, martes 8 cerrado; Mié 9 de 14 a 16 (odontopediatría); Jue 10 de 8 a 11 (embarazadas)");
});
