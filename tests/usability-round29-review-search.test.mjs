/* usability-round29-review-search.test.mjs — code review of usability round 29,
   the search's child emergency (findings 7 and 9).
     7: Russian and Ukrainian pages read a child's emergency too: they had the
        words of a child (NINO_DE) and no words of an emergency.
     9: the guards lead only for an emergency the sentence says — breathing
        with a difficulty, a convulsion, fainting, bleeding, a high fever —
        never for the bare word «urgente» nor for «respira» alone; a service
        the sentence asks for by its profession word stays first; a guard the
        urgency adds passes the visitor's eligibility or fits the child.
   Same snapshot and the same steps of the home page as the round 29 tests
   (tests/fixtures/round29-home.mjs). Russian and Ukrainian are not in the
   snapshot: their pages run on the pack's own rows, which their words do not
   find, so the guards are all that answers.
   Run: node --test tests/usability-round29-review-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { PEDIATRICA, GUARDIA, catalogo, inicio } from "./fixtures/round29-home.mjs";

const PAR = ["svc:" + PEDIATRICA, "svc:" + GUARDIA];
const ver = (filas) => filas.slice(0, 6).join(" ; ");

// --- finding 7: ru and uk ---------------------------------------------------

// «my son is 2, he breathes hard and wheezes» (escapes: no Cyrillic outside locales/)
const RU = "\u041c\u043e\u0435\u043c\u0443 \u0441\u044b\u043d\u0443 2 \u0433\u043e\u0434\u0430, \u043e\u043d " +
  "\u0442\u044f\u0436\u0435\u043b\u043e \u0434\u044b\u0448\u0438\u0442 \u0438 \u0445\u0440\u0438\u043f\u0438\u0442";
// «my son is 3, he suffocates and has a high temperature»
const UK = "\u041c\u0456\u0439 \u0441\u0438\u043d 3 \u0440\u043e\u043a\u0438, \u0432\u0456\u043d " +
  "\u0437\u0430\u0434\u0438\u0445\u0430\u0454\u0442\u044c\u0441\u044f \u0456 \u0432 \u043d\u044c\u043e\u0433\u043e " +
  "\u0432\u0438\u0441\u043e\u043a\u0430 \u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0430";
// «my son is 4, a runny nose, breathes normally»
const RU_CALMO = "\u0443 \u043c\u043e\u0435\u0433\u043e \u0441\u044b\u043d\u0430 4 \u0433\u043e\u0434\u0430 " +
  "\u043d\u0430\u0441\u043c\u043e\u0440\u043a, \u0434\u044b\u0448\u0438\u0442 \u043d\u043e\u0440\u043c\u0430\u043b\u044c\u043d\u043e";

test("7 ru: a two-year-old who breathes with difficulty lists both guards first", () => {
  const filas = inicio(catalogo("ru"), RU);
  assert.deepEqual(filas.slice(0, 2), PAR, ver(filas));
  assert.equal(S.urgenciaDeChico(RU, "ru"), true);
});

test("7 uk: a three-year-old who suffocates with a high fever lists both guards first", () => {
  const filas = inicio(catalogo("uk"), UK);
  assert.deepEqual(filas.slice(0, 2), PAR, ver(filas));
  assert.equal(S.urgenciaDeChico(UK, "uk"), true);
});

test("7 ru: breathing «normally» is no emergency", () => {
  assert.equal(S.urgenciaDeChico(RU_CALMO, "ru"), false);
});

// --- finding 9 (c): what says an emergency ----------------------------------

test("9c: the bare word «urgente» with a dentist keeps the dentist first", () => {
  const filas = inicio(catalogo("es"), "turno urgente para mi hijo con el dentista");
  assert.equal(S.urgenciaDeChico("turno urgente para mi hijo con el dentista", "es"), false);
  assert.match(filas[0], /^svc:odonto/, ver(filas));
});

test("9c: «respira bien» is no emergency", () => {
  const q = "mi nene respira bien pero tiene tos";
  assert.equal(S.urgenciaDeChico(q, "es"), false);
  const filas = inicio(catalogo("es"), q);
  assert.notEqual(filas[0], "svc:" + PEDIATRICA, ver(filas));
});

test("9c: an emergency word with a dentist asked for keeps the dentist first", () => {
  const q = "mi hijo de 6 años sangra de la encía, necesito un dentista";
  assert.equal(S.urgenciaDeChico(q, "es"), true);
  const filas = inicio(catalogo("es"), q);
  assert.match(filas[0], /^svc:odonto/, ver(filas));
});

test("9c: «pediatra» in an emergency names the paediatric guard too: the guards still lead", () => {
  const filas = inicio(catalogo("es"), "mi hijo de 3 años no puede respirar, necesito un pediatra");
  assert.deepEqual(filas.slice(0, 2), PAR, ver(filas));
});

test("9c: «pediatra» in an emergency with the general guard alone open: the guard still leads", () => {
  const cat = catalogo("es", (SERV) => {
    SERV.forEach((s) => { if (s.id === PEDIATRICA) s.proximo = { v: "", kind: "cerrado", sort: "9" }; });
  });
  const filas = inicio(cat, "mi hijo de 3 años no puede respirar, necesito un pediatra");
  assert.equal(filas[0], "svc:" + GUARDIA, ver(filas));
});

test("9c: the words that say an emergency still do, in every shipped language", () => {
  const casos = [
    ["es", "mi hijo de 3 años no puede respirar"],
    ["es", "mi hija de 2 años se desmayó y está inconsciente"],
    ["es", "mi bebé se puso morado"],
    ["en", "my son is 4 and can't breathe"],
    ["en", "my daughter is not breathing"],
    ["fr", "mon fils de 3 ans a du mal à respirer"],
    ["it", "mio figlio di 4 anni non respira"],
    ["pt", "meu filho de 2 anos não consegue respirar"],
    ["de", "mein Sohn ist 3 und atmet nicht"],
  ];
  for (const [lang, q] of casos) assert.equal(S.urgenciaDeChico(q, lang), true, lang + ": " + q);
});

test("9c: words of breathing or urgency alone do not", () => {
  const casos = [
    ["es", "es urgente, mi hijo necesita un certificado"],
    ["es", "mi nena de 5 años respira por la boca cuando duerme"],
    ["es", "mi hijo tiene un moretón morado en la pierna"],
    ["en", "urgent: my son needs his vaccines"],
    ["fr", "mon fils a le souffle au coeur, contrôle"],
    ["de", "mein Kind braucht dringend einen Termin"],
  ];
  for (const [lang, q] of casos) assert.equal(S.urgenciaDeChico(q, lang), false, lang + ": " + q);
});

// --- finding 9 (b): the added rows pass what the visitor may book -----------

test("9b: a guard the urgency adds that fits neither the visitor nor the child stays out", () => {
  // the paediatric guard from 5 years; a child of 2; a visitor's age that no row fits
  const cat = catalogo("es", (SERV) => {
    SERV.forEach((s) => { if (s.id === PEDIATRICA) s.edad = { min: 5, max: 15 }; });
  });
  const filas = inicio(cat, "mi nene de 2 años no puede respirar", () => false);
  assert.ok(!filas.includes("svc:" + PEDIATRICA), ver(filas));
  assert.equal(filas[0], "svc:" + GUARDIA, ver(filas));
});

test("9b: a closed general guard is not added either", () => {
  const cat = catalogo("de", (SERV) => {
    SERV.forEach((s) => { if (s.id === GUARDIA) s.proximo = { v: "", kind: "cerrado", sort: "9" }; });
  });
  const filas = inicio(cat, "mein Kind bekommt kaum Luft");
  assert.equal(filas[0], "svc:" + PEDIATRICA, ver(filas));
  assert.notEqual(filas[1], "svc:" + GUARDIA, ver(filas));
});
