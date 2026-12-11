/* usability-round38-review-search.test.mjs — code review of usability round
   38, finding 9: in a language with no word for a child in the search
   (`idiomaDelChico` gives "", ja and zh), the round's «every age first» order
   must not apply, since nothing can tell that the sentence spoke of a child:
   inside one score the plain popularity order stays.

   Run:  node --test tests/usability-round38-review-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const campo = (s) => ({ principal: [s.nombre], resto: [s.horario], enteras: [], excluidas: [] });
const NINOS = { id: "ninos", nombre: "Guardia de niños", horario: "Las 24 horas", edad: { min: null, max: 15 } };
const TODOS = { id: "todos", nombre: "Guardia", horario: "Las 24 horas", edad: { min: null, max: null } };

test("review 9: in Japanese the catalog order stays inside one score", () => {
  const out = S.buscar([NINOS, TODOS], S.norm("las 24 horas"), campo, "ja").map((r) => r.id);
  assert.equal(out[0], "ninos", out.join(" | "));
});

test("review 9 guard: in Spanish every age still leads", () => {
  const out = S.buscar([NINOS, TODOS], S.norm("las 24 horas"), campo, "es").map((r) => r.id);
  assert.equal(out[0], "todos", out.join(" | "));
});
