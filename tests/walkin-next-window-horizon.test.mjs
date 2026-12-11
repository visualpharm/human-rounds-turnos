/* walkin-next-window-horizon.test.mjs — usability round 38, J5: the next
   walk-in window is searched until it is found, at most 60 days ahead (twin
   of hours_parse._estado_pass, held server-side and for parity by
   tests/test_walkin_next_window_horizon.py).

   On Friday 2026-12-04 with Monday 7 and Tuesday 8 closed, a Tuesday-only
   sign had no next window (7 days plus one per closed day ended on Wednesday
   9), so the row kept «Vení en el día».

   Run:  node --test tests/walkin-next-window-horizon.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as Hours from "../static/platform/hours.mjs";
import * as L from "../static/platform/listing.mjs";

const TUESDAYS = "Martes de 8 a 12 h";
const FRIDAYS = "Viernes de 8 a 12 h";
const MON_TUE_CLOSED = ["2026-12-07", "2026-12-08"];
const CHRISTMAS_NEW_YEAR = ["2026-12-25", "2027-01-01"];
// Friday 2026-12-04, 10:00 and 13:12 in Buenos Aires
const FRIDAY_10 = new Date("2026-12-04T13:00:00Z");
const FRIDAY_1312 = new Date("2026-12-04T16:12:00Z");

function tuesdaysClosed(count) {
  const out = [];
  for (let k = 0; k < count; k++) out.push(new Date(Date.UTC(2026, 11, 8 + 7 * k)).toISOString().slice(0, 10));
  return out;
}

test("J5: a Tuesday-only sign behind a closed Monday and Tuesday reads Tuesday 15", () => {
  for (const now of [FRIDAY_10, FRIDAY_1312]) {
    const e = Hours.estado(TUESDAYS, now, MON_TUE_CLOSED);
    assert.equal(e.abierto, false);
    assert.deepEqual([e.dia, e.off, e.min, e.fecha], [2, 11, 480, "2026-12-15"], JSON.stringify(e));
    assert.ok(e.proxima, JSON.stringify(e));
  }
});

test("J5: a Friday-only sign across Christmas and New Year reads Friday 8 January", () => {
  const cases = [["2026-12-24T13:00:00Z", 15], ["2026-12-25T12:00:00Z", 14], ["2026-12-26T12:00:00Z", 13]];
  for (const [at, off] of cases) {
    const e = Hours.estado(FRIDAYS, new Date(at), CHRISTMAS_NEW_YEAR);
    assert.deepEqual([e.dia, e.off, e.fecha], [5, off, "2027-01-08"], at + " " + JSON.stringify(e));
  }
});

test("J5: the search stops at sixty days", () => {
  const e = Hours.estado(TUESDAYS, FRIDAY_10, tuesdaysClosed(8));
  assert.deepEqual([e.off, e.fecha], [60, "2027-02-02"], JSON.stringify(e));
  assert.deepEqual(Hours.estado(TUESDAYS, FRIDAY_10, tuesdaysClosed(9)), { abierto: false, proxima: null });
});

test("J5: without closures nothing changes", () => {
  const e = Hours.estado(TUESDAYS, FRIDAY_10, []);
  assert.deepEqual([e.dia, e.off, e.fecha], [2, 4, undefined]);
});

test("J5: the listing reading of the row has a dated window", { skip: !L.walkinLectura && "no walkinLectura on this base" }, () => {
  const r = L.walkinLectura(TUESDAYS, FRIDAY_10, MON_TUE_CLOSED, null, null);
  assert.ok(r && r.e && !r.e.abierto && r.e.fecha === "2026-12-15", JSON.stringify(r));
});
