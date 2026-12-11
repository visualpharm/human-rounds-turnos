/* usability-round36-review-walkin.test.mjs — code review of usability round
   36, finding 8: two groups of a walk-in sign BOTH open now compared equal
   (open, no day offset, no opening minute) and the second window was dropped
   from the row. A window is the same one only when it is open or closed
   alike, on the same day, from the same start to the same end; twin of
   site_listing_render._same_window (tests/test_usability_round36_review.py).

   Run:  node --test tests/usability-round36-review-walkin.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const HORARIO = "Viernes de 8 a 12 h; Viernes de 9 a 11 h (odontopediatría)";
const TEN = new Date("2026-12-04T13:00:00Z");          // Friday 10:00 in Buenos Aires: both open

test("finding 8: a second group open now is no copy of the first", () => {
  const r = L.walkinLectura(HORARIO, TEN, [], null, null);
  assert.ok(r && r.e.abierto, "the sign's own window is open");
  assert.equal(r.otros.length, 1, "the children's window, open too, stays in the row");
  assert.equal(r.otros[0].nota, "odontopediatría");
});

test("finding 8: the same window is still said once", () => {
  const r = L.walkinLectura("Viernes de 8 a 12 h; Viernes de 8 a 12 h (odontopediatría)", TEN, [], null, null);
  assert.equal(r.otros.length, 0);
});
