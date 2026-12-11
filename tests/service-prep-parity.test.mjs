// The wizard's preparation matcher (service-logic.mjs) and its Python twin
// (site_preparation / prep_model) answer every case of the shared fixture the
// same way; tests/test_service_prep_parity.py reads the same file.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as L from "../app/modules/turnos/service-logic.mjs";

const data = JSON.parse(readFileSync(new URL("./fixtures/service-prep-parity.json", import.meta.url), "utf8"));

test("picksUpResults answers the fixture", () => {
  for (const c of data.pickup) assert.equal(L.picksUpResults(c.text), c.out, String(c.text));
});
test("keywordIn answers the fixture", () => {
  for (const c of data.keyword) assert.equal(L.keywordIn(c.k, c.t), c.out, c.k + " / " + c.t);
});
test("matchPrep answers the fixture", () => {
  for (const c of data.match) {
    const e = L.matchPrep(data.prep, c.text, c.animales);
    assert.equal(e ? e.id : null, c.out, c.text);
  }
  assert.equal(L.matchPrep(null, "ecografia", false), null);
});
test("prepTitle answers the fixture", () => {
  for (const c of data.title) assert.equal(L.prepTitle(c.nombre), c.out, String(c.nombre));
});
