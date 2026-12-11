/* usability-round46-order.test.mjs — usability round 46, J3 (demo, c6).

   «estoy embarazada de 14 semanas, me dijo la partera q me vea un obstetra
   para el control del embarazo, puedo ir a cualquier centro» listed
   Ginecología y Obstetricia (Con orden) above Control prenatal, which needs
   no order. «obstetra» starts the name «Obstetricia» and only a lay word of
   Control prenatal, so the name won; the sentence's own purpose — «control
   del embarazo», which Control prenatal holds («primer control de embarazo»)
   — moved nothing, and the patient met the order wall first.

   Rule: when the sentence names a visit (VISITA_ES: «control», «consulta»)
   that a row asked for without an order holds together with another word of
   the sentence, and the sentence says nothing of an order, that row goes
   ahead of the rows that need one. Rows that do not hold the visit stay where
   they were; a sentence that speaks of an order («con orden», «tengo la
   orden») moves nothing here (round 44 H reads «sin orden»).

   Rows: the demo's catalog (/api/services on demo.humanrounds.org,
   2026-12-05), the rows that bear on the sentence.

   Run:  node --test tests/usability-round46-order.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "maternity-center", name: "Maternity Center", address: "Garden Ave. 500" },
  { slug: "riverside-clinic", name: "Riverside Clinic", address: "River St. 10" },
  { slug: "lakeview-clinic", name: "Lakeview Clinic", address: "Lake Rd. 20" },
];
const SERV = [
  { id: "ginecologia-obstetricia-maternity", nombre: "Ginecología y Obstetricia", categoria: "especialidades",
    centro: "maternity-center", modo: "solicitud_con_orden", cluster: "gineco",
    horario: "Lunes a viernes de 8 a 12 h y domingos de 9 a 12 h",
    palabras: ["ginecología", "obstetricia", "embarazo", "embarazada", "estoy embarazada"] },
  { id: "control-prenatal-maternity", nombre: "Control prenatal", categoria: "especialidades",
    centro: "maternity-center", modo: "solicitud", cluster: "gineco", horario: "Lunes a viernes de 14 a 18 h",
    palabras: ["control prenatal", "embarazo", "obstetricia", "embarazada", "estoy embarazada", "quedé embarazada",
      "primer control de embarazo"] },
  { id: "ecografia-obstetrica-maternity", nombre: "Ecografía obstétrica", categoria: "estudios",
    centro: "maternity-center", modo: "solicitud_con_orden", cluster: "diagnostico",
    horario: "Martes, jueves y sábado de 8.30 a 11.30 h", palabras: ["ecografía obstétrica", "eco del embarazo"] },
  { id: "curso-embarazo-maternity", nombre: "Curso de acompañamiento del embarazo", categoria: "consultorios",
    centro: "maternity-center", modo: "walkin", cluster: "grupos", horario: "Miércoles de 8 a 10 h",
    palabras: ["curso de embarazo", "preparto", "acompañamiento del embarazo", "parto"] },
  { id: "medicina-general-riverside-clinic", nombre: "Medicina general", categoria: "especialidades",
    centro: "riverside-clinic", modo: "solicitud", cluster: "clinica", horario: "Lunes a domingo de 8 a 20 h",
    palabras: ["médico clínico", "medicina general", "clínica médica"] },
  { id: "diabetes-lakeview-clinic", nombre: "Control de diabetes (glucemia capilar)", categoria: "especialidades",
    centro: "lakeview-clinic", modo: "walkin", cluster: "endocrino", horario: "Lunes a viernes de 8 a 14 h",
    palabras: ["glucemia", "diabetes", "control de azúcar"] },
];
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C6 = "estoy embarazada de 14 semanas, me dijo la partera q me vea un obstetra para el control del embarazo, puedo ir a cualquier centro";
const ids = (rows) => rows.map((r) => r.id);
const byId = (id) => SERV.find((s) => s.id === id);

test("J3: the c6 sentence lists Control prenatal (no order) above Ginecología y Obstetricia (Con orden)", () => {
  const filas = inicio(CAT, C6);
  const prenatal = filas.indexOf("svc:control-prenatal-maternity");
  const gine = filas.indexOf("svc:ginecologia-obstetricia-maternity");
  assert.ok(prenatal !== -1 && gine !== -1, filas.join(" "));
  assert.ok(prenatal < gine, filas.join(" "));
});

test("J3: only the row holding the visit moves; the others keep their order", () => {
  globalThis.document = { documentElement: { lang: "es" } };
  const rows = ["ginecologia-obstetricia-maternity", "ecografia-obstetrica-maternity", "control-prenatal-maternity",
    "curso-embarazo-maternity"].map(byId);
  assert.deepEqual(ids(S.sinOrdenAntes(rows, S.norm(C6))),
    ["control-prenatal-maternity", "ginecologia-obstetricia-maternity", "ecografia-obstetrica-maternity",
      "curso-embarazo-maternity"]);
});

test("J3: a sentence that speaks of an order, or names no visit, moves nothing", () => {
  globalThis.document = { documentElement: { lang: "es" } };
  const rows = ["ginecologia-obstetricia-maternity", "control-prenatal-maternity"].map(byId);
  assert.equal(S.sinOrdenAntes(rows, S.norm("tengo la orden del obstetra para el control del embarazo")), rows);
  assert.equal(S.sinOrdenAntes(rows, S.norm("control del embarazo con orden")), rows);
  assert.equal(S.sinOrdenAntes(rows, S.norm("estoy embarazada y quiero un obstetra")), rows);
  // the visit alone, with nothing of what it is for, is no purpose
  assert.equal(S.sinOrdenAntes(rows, S.norm("necesito un control con el obstetra")), rows);
});
