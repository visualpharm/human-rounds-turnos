/* usability-round38-walkin.test.mjs — usability round 38, J5 (c4, live), the
   browser twin of tests/test_usability_round38_walkin.py.

   On a Friday, «Pediatría: Demanda espontánea» («Martes de 8 a 12 h») said
   «Vení en el día» in the search while its sibling row named its closed day
   and next window: the coming Monday and Tuesday were closed, and the reading
   (hours.mjs estado) looked seven days ahead plus one per closed day, short of
   the next open Tuesday eleven days away. The fix landed on main in 7933beb69
   (searched until found, at most 60 days; tests/walkin-next-window-horizon.test.mjs).
   These tests add what that file does not hold: the closed Tuesday is named
   (`salta`), the row text through walkinLectura / walkinAbre, and every
   walk-in sign of the example pack.

   Run:  node --test tests/usability-round38-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as Hours from "../static/platform/hours.mjs";
import * as L from "../static/platform/listing.mjs";

const TUESDAY = "Martes de 8 a 12 h";

// the Friday of next week at 10:00 in Buenos Aires (13:00 UTC)
function viernes() {
  const d = new Date();
  const dias = ((5 - d.getUTCDay() + 7) % 7) + 7;
  return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + dias, 13, 0));
}
function iso(base, dias) {
  const d = new Date(base.getTime() + dias * 86400000);
  return d.toISOString().slice(0, 10);
}

test("J5: a Tuesday-only sign with its Tuesday closed reads the next Tuesday", () => {
  const now = viernes();
  const e = Hours.estado(TUESDAY, now, [iso(now, 3), iso(now, 4)]);
  assert.equal(e.dia, 2, JSON.stringify(e));
  assert.equal(e.off, 11);
  assert.equal(e.fecha, iso(now, 11));
  assert.equal(e.salta, 4);
});

test("J5: the row names the closed Tuesday and the dated window, never «Vení en el día»", () => {
  const now = viernes();
  const r = L.walkinLectura(TUESDAY, now, [iso(now, 3), iso(now, 4)], null, null);
  assert.ok(r && r.e && r.e.dia === 2, JSON.stringify(r));
  const dow = L.walkinAbre(r.e, now).dow;
  assert.match(dow, /^Mar \d+( \p{L}+)? cerrado; Mar \d+( \p{L}+)? de 8 a 12$/u);
});

test("J5: every walk-in sign of the example pack names a window with its days of next week closed", () => {
  const data = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8"));
  const filas = Array.isArray(data) ? data : (data.servicios || []);
  const now = viernes();
  let vistos = 0;
  for (const s of filas) {
    const h = (s && s.horario) || "";
    if (!h || (s.modo !== "walkin" && s.modo !== "walkin_con_orden")) continue;
    const semana = Hours.parse(h);
    if (!semana || /24 horas|de cada mes|del mes/i.test(h)) continue;
    const propios = new Set(Object.keys(semana).filter((d) => (semana[d] || []).length).map(Number));
    if (!propios.size) continue;
    const cerrados = [];
    for (let k = 1; k <= 7; k++) {
      const d = new Date(now.getTime() + k * 86400000);
      if (propios.has(d.getUTCDay())) cerrados.push(iso(now, k));
    }
    const e = Hours.estado(h, now, cerrados);
    assert.ok(e && (e.abierto || e.dia != null), s.id + " «" + h + "» " + JSON.stringify(e));
    vistos++;
  }
  assert.ok(vistos > 3, String(vistos));
});
