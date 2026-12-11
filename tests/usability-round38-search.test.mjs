/* usability-round38-search.test.mjs — usability round 38, home search order.

   J9 (c6, demo): «algo abierto las 24 horas», with nothing saying the patient
   is a child, listed «Consulta espontánea de guardia pediátrica» above the
   all-ages «Guardia». Both rows matched the sentence equally (the words sit
   in the hours of both), and inside one score the order was popularity and
   catalog order alone. Rule: inside one score, when the sentence says no age
   and no child, the rows for every age lead the rows the catalog bounds by
   age (`edad.min` / `edad.max`); a sentence about a child keeps porEdad()'s
   order (Search.buscar).

   Rows: the demo through the example-town pack fixture.

   Run:  node --test tests/usability-round38-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";

test("J9: «algo abierto las 24 horas» opens on the all-ages Guardia", () => {
  const filas = inicio(catalogo("es"), "algo abierto las 24 horas");
  assert.equal(filas[0], "svc:guardia-sampleton-hospital", filas.join(" | "));
  assert.ok(filas.includes("svc:guardia-pediatrica-hospital"), filas.join(" | "));
});

const campo = (s) => ({ principal: [s.nombre], resto: [s.horario], enteras: [], excluidas: [] });
const NINOS = { id: "ninos", nombre: "Guardia de niños", horario: "Las 24 horas", edad: { min: null, max: 15 } };
const ADULTOS = { id: "adultos", nombre: "Guardia de adultos", horario: "Las 24 horas", edad: { min: 15, max: null } };
const TODOS = { id: "todos", nombre: "Guardia", horario: "Las 24 horas", edad: { min: null, max: null } };

test("J9: inside one score, every age leads a bounded age, whichever bound", () => {
  const out = S.buscar([NINOS, ADULTOS, TODOS], S.norm("las 24 horas"), campo, "es").map((r) => r.id);
  assert.equal(out[0], "todos", out.join(" | "));
});

test("J9 guard: a sentence about a child keeps the children's row first", () => {
  const filas = inicio(catalogo("es"), "algo abierto las 24 horas para mi hijo de 4 años");
  assert.equal(filas[0], "svc:guardia-pediatrica-hospital", filas.join(" | "));
});

test("J9 guard: a better match bounded by age keeps its place", () => {
  const out = S.buscar([TODOS, NINOS], S.norm("guardia de niños"), campo, "es").map((r) => r.id);
  assert.equal(out[0], "ninos", out.join(" | "));
});
