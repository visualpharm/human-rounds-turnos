/* usability-round37-walkin.test.mjs — usability round 37, the walk-in sign in
   the browser (twin of site_listing_render.walkin_state, held server-side by
   tests/test_usability_round37_walkin.py).

   J1 (c3, c4): the 24-hour Guardia said «Vení en el día». A sign whose hours
   are «Las 24 horas, todos los días» (Search.todoElDia, the reader the
   search's ranking uses) reads as open now, `siempre`, and the one open
   label (Listing.abiertaTexto) says «Abierta las 24 horas».

   J8 (c3): the children's next dental window skipped Monday, a site
   closure, silently. The reading of the sign keeps the first closed day that
   held a window of its weekday (`salta`, hours.mjs) and the window names it
   first: «Lun 7 cerrado; Mié 9 de 8 a 11:30 (odontopediatría)».

   Run:  node --test tests/usability-round37-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as Hours from "../static/platform/hours.mjs";
import * as L from "../static/platform/listing.mjs";

const H24 = "Las 24 horas, todos los días";
const DENTAL = "Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); " +
  "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h";

// the Friday of next week at 02:36 in Buenos Aires (05:36 UTC)
function viernes() {
  const d = new Date();
  const dias = ((5 - d.getUTCDay() + 7) % 7) + 7;
  return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + dias, 5, 36));
}
function iso(base, dias) {
  const d = new Date(base.getTime() + dias * 86400000);
  return d.toISOString().slice(0, 10);
}

test("J1: a sign open round the clock reads as open now, always", () => {
  const r = L.walkinLectura(H24, viernes(), [], null, null);
  assert.ok(r && r.e.abierto && r.e.siempre, JSON.stringify(r));
  assert.equal(L.abiertaTexto(r.e), "Abierta las 24 horas");
  // its own source shut today: no reading
  assert.equal(L.walkinLectura(H24, viernes(), [], [iso(viernes(), 0)], null), null);
});

test("J1: the open label keeps its closing hour for every other sign", () => {
  assert.equal(L.abiertaTexto({ hasta: "13:00" }), "Atiende ahora hasta las 13:00");
  assert.equal(L.abiertaTexto({}), "Atiende ahora");
});

test("J8: the children's next window names the closed Monday", () => {
  const now = viernes();
  const e = Hours.estado(DENTAL, now, [iso(now, 3), iso(now, 4)], undefined, "odontopediatría");
  assert.deepEqual([e.off, e.salta], [5, 3]);
  const dow = L.walkinAbre(e, now).dow;
  // (a week or more ahead of the real today the short date carries its month)
  assert.match(dow, /^Lun \d+( \p{L}+)? cerrado; Mié \d+( \p{L}+)? de 8 a 11:30 \(odontopediatría\)$/u);
});

test("J8 guard: no closed day, or one with no hours of its own, names none", () => {
  const now = viernes();
  assert.equal(Hours.estado(DENTAL, now, [], undefined, "odontopediatría").salta, undefined);
  assert.equal(Hours.estado("Lunes de 8 a 12 h", now, [iso(now, 1)]).salta, undefined);
});
