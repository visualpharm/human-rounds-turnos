/* usability-round39-review-search.test.mjs — code review of round 39,
   finding 3: the signed-in account's age (round 39, D3) replaced round 38's
   rule for a sentence about someone else. «odontología para mi hijo» typed
   by a 40-year-old put the adults' variant first, and so did any sentence in
   a language where no word of a child can be read (ja, zh). The account's
   age is the reader's own: it counts only when the sentence can be read and
   names no child (deUnChico, DE_CHICOS); otherwise round 38's order stays.

   Run:  node --test tests/usability-round39-review-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const campo = (s) => ({ principal: [s.nombre], resto: [s.horario || ""], enteras: [], excluidas: [] });
const ODO_CHICOS = { id: "odo-chicos", nombre: "Odontología", horario: "para mi hijo", edad: { min: null, max: 15 } };
const ODO_ADULTOS = { id: "odo-adultos", nombre: "Odontología", horario: "para mi hijo", edad: { min: 15, max: null } };

const ids = (rows, q, lang, edad) =>
  S.buscar(rows, S.norm(q), campo, lang, edad == null ? null : { edad }).map((r) => r.id);

test("a sentence about a child does not take the account's age", () => {
  const rows = [ODO_CHICOS, ODO_ADULTOS];
  const sinEdad = ids(rows, "odontologia para mi hijo", "es");
  assert.deepEqual(ids(rows, "odontologia para mi hijo", "es", 40), sinEdad);
  assert.equal(ids(rows, "odontologia para mi hijo", "es", 40)[0], "odo-chicos");
});

test("a language with no child words read keeps the plain order with an account age", () => {
  for (const lang of ["ja", "zh"]) {
    const rows = [ODO_CHICOS, ODO_ADULTOS];
    const sinEdad = ids(rows, "odontologia", lang);
    assert.deepEqual(ids(rows, "odontologia", lang, 40), sinEdad, lang);
    assert.deepEqual(sinEdad, ["odo-chicos", "odo-adultos"], lang);
  }
});

test("a sentence with no one else in it still takes the account's age", () => {
  const rows = [ODO_CHICOS, ODO_ADULTOS];
  assert.deepEqual(ids(rows, "odontologia", "es", 40), ["odo-adultos", "odo-chicos"]);
});
