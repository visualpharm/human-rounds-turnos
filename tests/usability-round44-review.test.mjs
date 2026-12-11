/* usability-round44-review.test.mjs — code review of usability round 44, home search.

   Review 1: sinOrdenAntes read a refusal up to three words before «orden» as
   «I have no order» even when the refusal belonged to another phrase:
   «atención sin turno con orden médica» (the patient HAS an order; «sin»
   refuses the appointment) and «no, por orden de llegada» (the order of
   arrival, not a medical order). Rule: the refusal binds to the order only
   in the same clause, with no «with» word (the listing's own «Con orden»)
   nor appointment word (the walk-in note's «turno») between them, and an
   order word followed by the walk-in note's arrival word («llegada») is the
   order of arrival.

   Run:  node --test tests/usability-round44-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const rows = () => [{ id: "a", modo: "solicitud_con_orden" }, { id: "b", modo: "solicitud" }];

test("review 1: «sin turno con orden médica» has an order — nothing moves", () => {
  const r = rows();
  assert.equal(S.sinOrdenAntes(r, "atención sin turno con orden médica"), r);
  assert.equal(S.sinOrdenAntes(r, "sin turno y con orden"), r);
});

test("review 1: «orden de llegada» is not a medical order — nothing moves", () => {
  const r = rows();
  assert.equal(S.sinOrdenAntes(r, "no, por orden de llegada"), r);
  assert.equal(S.sinOrdenAntes(r, "no por orden de llegada"), r);
});

test("review 1: a refusal of the order itself still moves order-free rows first", () => {
  for (const q of ["sin orden", "no tengo orden", "no tengo la orden", "no tengo orden médica",
                   "Solo puedo los miércoles y no tengo orden médica."]) {
    assert.deepEqual(S.sinOrdenAntes(rows(), q).map((x) => x.id), ["b", "a"], q);
  }
});
