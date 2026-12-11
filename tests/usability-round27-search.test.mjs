/* usability-round27-search.test.mjs — usability round 27 (2026-12-02), the search.
     J13: an emergency sentence about a child («mio figlio di 9 anni … un taglio
          profondo … sanguina molto») listed the adults' guard alone. The words of
          a child and of an age are read in the visitor's language, and a service
          found that is given without an appointment round the clock brings the
          children's one of the same center; a stated child's age puts that one
          first.
     J4:  a service whose name holds the whole typed phrase leads the rows of its
          center that match the same words through their search words only.
   Run: node --test tests/usability-round27-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const pack = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8")).servicios;
const GUARDIA = "guardia-sampleton-hospital";
const PEDIATRICA = "guardia-pediatrica-hospital";
const nombre = (s) => s.nombre;
const todos = () => true;

test("a child and its age are read in the visitor's language", () => {
  const chico = [
    ["es", "mi hijo de 9 años se cortó la rodilla"],
    ["it", "mio figlio matteo ha 9 anni è caduto dalla bici"],
    ["it", "la mia bambina ha la febbre"],
    ["pt", "meu filho de 9 anos caiu da bicicleta"],
    ["fr", "mon fils de 9 ans est tombé du vélo"],
    ["de", "mein Sohn ist 9 Jahre alt und blutet stark"],
    ["en", "my son is 9 years old and fell off his bike"],
    ["it", "il mio bimbo di 8 mesi non mangia"],
  ];
  for (const [lang, q] of chico) assert.equal(S.deUnChico(q, lang), true, lang + ": " + q);
  const adulto = [
    ["it", "mio padre ha 80 anni e un taglio profondo"],
    ["it", "ho un taglio profondo al ginocchio che sanguina molto"],
    ["it", "mi fa male il ginocchio da 3 mesi"],
    ["fr", "j'ai mal au genou depuis 2 ans"],
    ["de", "ich habe seit 3 Monaten Knieschmerzen"],
    ["pt", "tenho dor no joelho ha 3 meses"],
    ["en", "my knee has hurt for 3 months"],
    ["en", "i am 40 years old and my knee hurts"],
  ];
  for (const [lang, q] of adulto) assert.equal(S.deUnChico(q, lang), false, lang + ": " + q);
});

test("the demo's paediatric guard is a children's service: it ends at 15", () => {
  const p = pack.find((s) => s.id === PEDIATRICA);
  assert.ok(p);
  assert.equal(p.modo, "walkin");
  assert.equal(p.edad.max, 15);
  assert.equal(pack.find((s) => s.id === GUARDIA).edad.max, null);
});

test("a child's emergency that finds the guard lists the paediatric guard too, first with a child's age", () => {
  const guardia = pack.find((s) => s.id === GUARDIA);
  const frases = [
    ["es", "mi hijo de 9 años se cayó de la bici y tiene un corte profundo en la rodilla que sangra mucho"],
    ["it", "mio figlio matteo ha 9 anni è caduto dalla bici e ha un taglio profondo al ginocchio che sanguina molto"],
    ["fr", "mon fils de 9 ans a une coupure profonde au genou qui saigne beaucoup"],
  ];
  for (const [lang, q] of frases) {
    const con = S.conVariantes([guardia], pack, todos, q, lang);
    assert.deepEqual(con.map((s) => s.id), [GUARDIA, PEDIATRICA], lang);
    assert.deepEqual(S.porEdad(con, q, nombre, lang).map((s) => s.id), [PEDIATRICA, GUARDIA], lang);
  }
  // a child with no age given: both, the children's one first as every children's row
  const sinEdad = "mi hijo se cayó de la bici y tiene un corte profundo que sangra mucho";
  assert.deepEqual(S.conVariantes([guardia], pack, todos, sinEdad, "es").map((s) => s.id), [GUARDIA, PEDIATRICA]);
});

test("an adult's emergency keeps the guard alone", () => {
  const guardia = pack.find((s) => s.id === GUARDIA);
  for (const [lang, q] of [
    ["es", "tengo un corte profundo en la rodilla que sangra mucho"],
    ["es", "mi papá de 80 años tiene un corte profundo que sangra mucho"],
    ["it", "ho un taglio profondo al ginocchio che sanguina molto"],
    ["it", "mio padre ha 80 anni e un taglio profondo che sanguina molto"],
  ]) {
    assert.deepEqual(S.conVariantes([guardia], pack, todos, q, lang).map((s) => s.id), [GUARDIA], q);
  }
});

// Which children's row comes with a walk-in one (same center, both round the
// clock) is pinned in tests/usability-round27-review-search.test.mjs: the rule
// of this round (the same text of hours and one shared search word) was
// replaced in its code review.

test("a row that ends at 15 or before is a children's row whatever its name says", () => {
  const q = "mio figlio ha 9 anni e la febbre";
  const rows = [
    { id: "a", nombre: "Pronto soccorso", edad: { min: null, max: null } },
    { id: "b", nombre: "Visita spontanea", edad: { min: null, max: 14 } },
    { id: "c", nombre: "Controllo neonati", edad: { min: null, max: 2 } },
  ];
  // the one a 9-year-old fits goes first; the one he is too old for goes last
  assert.deepEqual(S.porEdad(rows, q, nombre, "it").map((s) => s.id), ["b", "a", "c"]);
});

// J4. The catalog shape of a primary-care center: every row matches «ostende»
// by the center and the typed words by its search words; one row's NAME holds
// the typed phrase.
test("the service whose name holds the whole typed phrase leads its center's rows", () => {
  const centro = "CAPS Ostende";
  const filas = [
    { id: "medicina-general", nombre: "Medicina general", palabras: ["pap", "control", "salud de la mujer", "control ginecológico"] },
    { id: "demanda", nombre: "Demanda espontánea", palabras: ["pap", "control", "salud de la mujer"] },
    { id: "ive", nombre: "Medicina general - IVE/ILE", palabras: ["pap", "salud de la mujer", "control de presión"] },
    { id: "mujer", nombre: "Medicina general - Salud de la mujer", palabras: ["pap", "control de presión"] },
  ];
  const campos = (s) => ({ principal: [s.nombre], resto: [centro].concat(s.palabras), enteras: s.palabras });
  for (const q of ["salud de la mujer", "salud de la mujer ostende", "salud de la mujer en ostende"]) {
    assert.equal(S.buscar(filas, q, campos, "es")[0].id, "mujer", q);
  }
});
