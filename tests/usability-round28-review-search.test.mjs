/* usability-round28-review-search.test.mjs — code review of usability round 28
   (2026-12-02), the search.
     The general guard that conVariantes() lists next to the children's guard
     of its center passes what every other added row passes: the visitor's
     own eligibility (`apto`), and a row whose notice closes the service
     (`proximo.kind` "cerrado", site_availability._closed_cell) is never
     brought as the place to go.
   Run: node --test tests/usability-round28-review-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const H24 = "Las 24 horas, todos los días";
const PED = { id: "ped", nombre: "Guardia pediátrica", centro: "hospital", modo: "walkin", horario: H24,
              edad: { min: null, max: 15 }, cluster: "pediatria" };
const GEN = { id: "gen", nombre: "Guardia", centro: "hospital", modo: "walkin", horario: H24,
              edad: { min: null, max: null }, cluster: "clinica" };
const ids = (rows) => rows.map((r) => r.id);
const ADULTO = "me duele el brazo";

test("the general guard next to a children's guard comes when nothing excludes it", () => {
  assert.deepEqual(ids(S.conVariantes([PED], [PED, GEN], () => true, ADULTO, "es")), ["ped", "gen"]);
  assert.deepEqual(ids(S.conVariantes([PED], [PED, GEN], null, ADULTO, "es")), ["ped", "gen"]);
});

test("the general guard the visitor's age excludes is not added", () => {
  const sinGeneral = (r) => r.id !== "gen";
  assert.deepEqual(ids(S.conVariantes([PED], [PED, GEN], sinGeneral, ADULTO, "es")), ["ped"]);
  // in a child's sentence the age that counts is the child's, as for the
  // children's rows: the visitor's own age excludes nothing
  assert.deepEqual(ids(S.conVariantes([PED], [PED, GEN], sinGeneral, "mi hijo de 4 años tiene fiebre", "es")),
                   ["ped", "gen"]);
});

test("a guard whose notice closes it is not brought as the place to go", () => {
  const cerrada = Object.assign({}, GEN, { proximo: { v: "No atiende", kind: "cerrado", sort: "3" } });
  assert.deepEqual(ids(S.conVariantes([PED], [PED, cerrada], () => true, ADULTO, "es")), ["ped"]);
  // the same for the children's guard a child's sentence would bring next to the general one
  const pedCerrada = Object.assign({}, PED, { proximo: { v: "No atiende", kind: "cerrado", sort: "3" } });
  assert.deepEqual(ids(S.conVariantes([GEN], [GEN, pedCerrada], () => true, "mi hijo de 4 años se cortó", "es")),
                   ["gen"]);
  assert.deepEqual(ids(S.conVariantes([GEN], [GEN, PED], () => true, "mi hijo de 4 años se cortó", "es")),
                   ["gen", "ped"]);
});
