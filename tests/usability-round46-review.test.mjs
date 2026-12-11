/* usability-round46-review.test.mjs — code review of usability round 46, home search.

   R3: «órdenes», «ordenes» — any form of the order word — say the sentence
   speaks of an order, so the visit's no-order row does not move ahead of
   the row the patient already holds the order for.
   R4: a word that names a row asked for WITH an order («obstetra» →
   Obstetricia) is no purpose of the visit: «un control con el obstetra»
   moves nothing even where a no-order row says «control de obstetricia»;
   the c6 sentence (J3) still moves Control prenatal by «control del embarazo».
   N3: the reordering by the visit reads Spanish words, so it runs only on a
   Castellano page, as the rest of the Spanish-only matcher.
   R5: an age group is no destination, but where a row's NAME tells adults
   from children by it («Psicología adultos» / «Psicología infantil»), the
   word still keeps the adults' row first.

   Run:  node --test tests/usability-round46-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio, catalogo } from "./fixtures/round29-home.mjs";

const GINE = { id: "ginecologia-obstetricia-maternity", nombre: "Ginecología y Obstetricia", categoria: "especialidades",
  centro: "maternity-center", modo: "solicitud_con_orden", cluster: "gineco",
  palabras: ["ginecología", "obstetricia", "embarazo", "embarazada", "estoy embarazada"] };
const PRENATAL = { id: "control-prenatal-maternity", nombre: "Control prenatal", categoria: "especialidades",
  centro: "maternity-center", modo: "solicitud", cluster: "gineco",
  palabras: ["control prenatal", "embarazo", "obstetricia", "embarazada", "estoy embarazada", "quedé embarazada",
    "primer control de embarazo"] };
const C6 = "estoy embarazada de 14 semanas, me dijo la partera q me vea un obstetra para el control del embarazo, puedo ir a cualquier centro";
const ids = (rows) => rows.map((r) => r.id);
const es = () => { globalThis.document = { documentElement: { lang: "es" } }; };

test("R3: a plural order word speaks of an order: nothing moves", () => {
  es();
  const rows = [GINE, PRENATAL];
  assert.equal(S.sinOrdenAntes(rows, S.norm("ya tengo las órdenes del obstetra para el control del embarazo")), rows);
  assert.equal(S.sinOrdenAntes(rows, S.norm("traigo ordenes para el control del embarazo")), rows);
  // the c6 sentence, with no order word, still moves Control prenatal (J3)
  assert.deepEqual(ids(S.sinOrdenAntes(rows, S.norm(C6))), [PRENATAL.id, GINE.id]);
});

test("R4: the word naming the row with an order is no purpose of the visit", () => {
  es();
  const prenatal = { ...PRENATAL, palabras: PRENATAL.palabras.concat(["control de obstetricia"]) };
  const rows = [GINE, prenatal];
  assert.equal(S.sinOrdenAntes(rows, S.norm("necesito un control con el obstetra")), rows);
  // just the profession, no visit: the old order
  assert.equal(S.sinOrdenAntes(rows, S.norm("quiero un obstetra")), rows);
  // the purpose «control del embarazo» still moves it (J3)
  assert.deepEqual(ids(S.sinOrdenAntes(rows, S.norm(C6))), [prenatal.id, GINE.id]);
});

test("R5: «psicólogo de adultos» lists the adults' psychology, never the children's (example-town)", () => {
  const filas = inicio(catalogo("es"), "quiero un psicólogo de adultos para mi marido");
  assert.ok(filas.includes("svc:psicologia-riverside-clinic"), filas.join(" "));
  assert.ok(!filas.includes("svc:psicologia-infantil-maternity"), filas.join(" "));
  const mayores = inicio(catalogo("es"), "un taller para adultos mayores");
  assert.ok(mayores.length && mayores.every((f) => /taller-(gimnasia|memoria)/.test(f)), mayores.join(" "));
});

test("N3: on a page in another language the Spanish visit words move nothing", () => {
  const rows = [GINE, PRENATAL];
  for (const lang of ["pt", "it", "fr"]) {
    globalThis.document = { documentElement: { lang } };
    assert.equal(S.sinOrdenAntes(rows, S.norm(C6)), rows, lang);
  }
  es();
});
