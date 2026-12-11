/* usability-round47-search.test.mjs — usability round 47, home search.

   J1 (pinamar, c1 + c2): an adult GP sentence listed the family's qualified
   rows — «Medicina general - Anticoncepción», «- Salud de la mujer»,
   «- IVE-ILE» — next to the GP, in c2 above it. Pinamar's rows of one family
   (`grupo` «Medicina general») hold the same lay words, so every row tied and
   popularity ordered them. Rule: a row of a family whose qualifier
   (`variante`) the sentence never says — by a word of the qualifier or a
   word the row holds and its plain siblings do not — is dropped when a row
   of the same family the sentence does reach is listed. The walk-in mode
   (`variante` «Demanda espontánea», the words of page.group.walkin) is a
   way to be seen, not a subject: it is never dropped.

   J2 (pinamar, c3): «control del corazón» listed Ecocardiograma and
   Ergometría (Con orden) above Cardiología. Round 46 (porVisita) read the
   visit and its object in ONE lay phrase; pinamar's Cardiología holds
   «control cardiológico» and «corazón» as two phrases. Rule: a row also
   names the visit's object when a whole lay phrase of it is that word.

   Rows: Pinamar's catalog (/api/services and /api/centers, 2026-12-05) in
   fixtures/round47-pinamar.json.

   Run:  node --test tests/usability-round47-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const DATA = JSON.parse(readFileSync(new URL("./fixtures/round47-pinamar.json", import.meta.url), "utf8"));
const CAT = { lang: "es", SERV: DATA.servicios, LINKS: [], CENT: DATA.centros };

const C1 = "quiero que me vea un medico de adultos para un chequeo general por insistencia de mi señora me queda comodo valeria";
const C2 = "necesito un medico de adultos sin turno para renovar la receta de las pastillas de la presion, puedo ir por la tarde despues de las 14 porque a la mañana trabajo en el super";
const C3 = "Quiero hacerme un control del corazón porque me agito al subir la escalera.";
const AJENAS = ["svc:medicina-general-anticoncepcion-valeria", "svc:medicina-general-anticoncepcion-pinamar",
  "svc:medicina-general-salud-de-la-mujer", "svc:medicina-general-salud-de-la-mujer-ostende",
  "svc:medicina-general-ive-ile-ostende"];

test("J1: c1 lists the GP at Valeria first and none of the family's women's-health rows", () => {
  const filas = inicio(CAT, C1);
  assert.equal(filas[0], "svc:medicina-general-valeria", filas.join(" "));
  AJENAS.forEach((id) => assert.equal(filas.indexOf(id), -1, id + " — " + filas.join(" ")));
});

test("J1: c2 lists the GP walk-in first and no contraception or women's-health row", () => {
  const filas = inicio(CAT, C2);
  assert.equal(filas[0], "svc:medicina-general-centro-cultural-ostende", filas.join(" "));
  AJENAS.forEach((id) => assert.equal(filas.indexOf(id), -1, id + " — " + filas.join(" ")));
  ["svc:medicina-general-valeria", "svc:medicina-general-ostende", "svc:medicina-general-pinamar"].forEach((id) =>
    assert.ok(filas.indexOf(id) !== -1, id + " — " + filas.join(" ")));
});

test("J1: a sentence that says the qualifier keeps its row", () => {
  ["necesito pastillas anticonceptivas", "anticoncepcion", "control de salud de la mujer", "quiero hacerme un aborto"].forEach((q) => {
    const filas = inicio(CAT, q);
    assert.ok(filas.some((id) => AJENAS.indexOf(id) !== -1), q + " — " + filas.join(" "));
  });
});

test("J1: the walk-in mode is no subject — «medico clinico» keeps the GP walk-ins", () => {
  const filas = inicio(CAT, "medico clinico");
  ["svc:medicina-general-centro-cultural-ostende", "svc:medicina-general-demanda-espontanea"].forEach((id) =>
    assert.ok(filas.indexOf(id) !== -1, id + " — " + filas.join(" ")));
});

test("J2: c3 lists Cardiología (no order) above Ecocardiograma and Ergometría", () => {
  const filas = inicio(CAT, C3);
  const cardio = filas.indexOf("svc:cardiologia-hospital");
  assert.ok(cardio !== -1, filas.join(" "));
  ["svc:ecocardiograma-hospital", "svc:ergometria-hospital"].forEach((id) => {
    const i = filas.indexOf(id);
    assert.ok(i === -1 || i > cardio, id + " above Cardiología — " + filas.join(" "));
  });
});

test("J2: a sentence that names an order keeps the studies where they were", () => {
  const filas = inicio(CAT, "tengo la orden para un control del corazón");
  assert.ok(filas.indexOf("svc:ecocardiograma-hospital") !== -1, filas.join(" "));
});
