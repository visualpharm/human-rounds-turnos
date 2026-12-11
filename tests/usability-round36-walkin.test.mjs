/* usability-round36-walkin.test.mjs — usability round 36, J4 (c3): Odontología
   at CAPS Ostende is by arrival, children only on Monday and Wednesday. On
   the night of Friday 4 December the search for «a mi hijo de 9 años le duele
   una muela … dentista para chicos en ostende» and the centre page said «Hoy
   de 8 a 11:30» — Friday is the adults' morning — and the parent never learnt
   that the next children's morning is Wednesday 9 (Monday 7 and Tuesday 8 are
   holidays).

   One reading of the sign (listing.mjs walkinLectura, twin of
   site_listing_render.walkin_state): the next window of the group asked for
   when the search asks for one, else the sign's window and the next window
   of each other group its hours are for. Which group a search asks for is the
   search's one reading of a child (Search.notaPedida: deUnChico and the
   children's names it already knows) or the note itself typed.

   Run:  node --test tests/usability-round36-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as Hours from "../static/platform/hours.mjs";
import * as L from "../static/platform/listing.mjs";
import * as S from "../static/platform/search.mjs";

const HORARIO = "Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); " +
  "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h";
const CLOSED = ["2026-12-07", "2026-12-08"];
const NOW = new Date("2026-12-04T05:36:00Z");          // 02:36 in Buenos Aires, the c3 run
const NINE = new Date("2026-12-04T12:00:00Z");         // 09:00, the adults' morning open
const QUERY = "a mi hijo de 9 años le duele una muela de abajo, dentista para chicos en ostende";
const INDEX = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");

test("J4: the sign knows the groups its hours are for", () => {
  assert.deepEqual(Hours.notas(HORARIO), ["odontopediatría"]);
  assert.deepEqual(Hours.notas("Lunes a viernes de 8 a 13"), []);
});

test("J4: the children's next window skips the holidays: Wednesday 9, 8 to 11:30", () => {
  const e = Hours.estado(HORARIO, NOW, CLOSED, undefined, "odontopediatría");
  assert.deepEqual([e.abierto, e.off, e.dia, e.min, e.fin, e.nota], [false, 5, 3, 480, 690, "odontopediatría"]);
});

test("J4: with no group asked, the sign's window and the children's next one", () => {
  const r = L.walkinLectura(HORARIO, NOW, CLOSED, null, null);
  assert.deepEqual([r.e.off, r.e.min, r.e.nota || null], [0, 480, null]);
  assert.equal(r.otros.length, 1);
  assert.deepEqual([r.otros[0].off, r.otros[0].nota], [5, "odontopediatría"]);
  // open now for the adults: the children's window still follows
  const o = L.walkinLectura(HORARIO, NINE, CLOSED, null, null);
  assert.equal(o.e.abierto, true);
  assert.deepEqual([o.otros.length, o.otros[0].off], [1, 5]);
});

test("J4: a child's search reads only the children's window", () => {
  const pide = S.notaPedida(QUERY, "es");
  assert.equal(typeof pide, "function");
  const r = L.walkinLectura(HORARIO, NOW, CLOSED, null, pide);
  assert.deepEqual([r.e.off, r.e.dia, r.e.nota, r.otros.length], [5, 3, "odontopediatría", 0]);
  // the note itself typed asks for it too
  assert.equal(S.notaPedida("odontopediatria", "es")("odontopediatría"), true);
  // an adult's search asks for no group
  const adulto = S.notaPedida("me duele una muela", "es");
  assert.ok(!adulto || !adulto("odontopediatría"));
});

test("J4: a sign with one group reads as before", () => {
  const r = L.walkinLectura("Lunes a viernes de 8 a 13", NOW, CLOSED, null, null);
  assert.deepEqual([r.e.off, r.otros.length], [0, 0]);
});

test("J4: the home search hands the listing the group it asks for", () => {
  const calls = INDEX.split("Listing.render(").slice(1, 3);
  assert.equal(calls.length, 2);
  for (const c of calls) assert.match(c.slice(0, 400), /walkinPide: /);
});
