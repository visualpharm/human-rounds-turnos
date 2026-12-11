/* usability-round53-search.test.mjs — usability round 53, home search.

   J1 (pinamar, c1): «control ginecologico y papanicolaou en la salita de
   Valeria del Mar con turno» listed one row, Ginecología at CAPS Valeria,
   whose turnos open only on a later date. Ginecología holds every word of the
   sentence, so the search never read it shorter, and the bookable «Medicina
   general - Salud de la mujer» at the same centre, one of whose own words is
   «papanicolaou», was hidden. Rule: a first row with no turno to offer now
   never hides the other rows a key word of the sentence names (one of their
   own curated words, or their name); the bookable ones at its centre come
   right after it.

   J2 (pinamar, c3): «hepatitis B» listed the rapid-test and vaccine rows and
   dropped Infectología and Gastroenterología, which «hepatitis» alone lists.
   The last word was a single letter, read as a word still being typed, so it
   had to match. Rule: a longer query never returns fewer rows than its main
   word alone; a single Latin letter beside a longer word ranks a row when it
   matches and never drops one, last word or not.

   Rows: the live pinamar /api/services of build 6dd4925 (2026-12-07), in
   fixtures/round53-pinamar.json — the fields the home reads, and of `proximo`
   only its kind and whether the turnos open later.

   Run:  node --test tests/usability-round53-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const DATA = JSON.parse(readFileSync(new URL("./fixtures/round53-pinamar.json", import.meta.url), "utf8"));
const NAMES = {
  "caps-valeria": "CAPS Valeria del Mar",
  "hospital-pinamar": "Hospital de Pinamar",
  "caps-ostende": "CAPS Ostende",
  "caps-pinamar": "CAPS Pinamar",
  "caps-integral-ostende": "Centro de Salud Integral de Ostende",
};
const SERV = DATA.servicios;
const CENT = [...new Set(SERV.map((s) => s.centro))]
  .map((slug) => ({ slug, name: NAMES[slug] || slug.replace(/-/g, " "), animales: false }));
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C1 = "control ginecologico y papanicolaou en la salita de Valeria del Mar con turno";
const BY = Object.fromEntries(SERV.map((s) => [s.id, s]));
const pos = (out, id) => out.indexOf("svc:" + id);

test("J1: the fixture is the c1 shape (Ginecología at Valeria has no turno now, Salud de la mujer does)", () => {
  assert.equal(BY["ginecologia"].centro, "caps-valeria");
  assert.ok(BY["ginecologia"].proximo.habilita);
  assert.equal(BY["medicina-general-salud-de-la-mujer"].centro, "caps-valeria");
  assert.equal(BY["medicina-general-salud-de-la-mujer"].proximo.kind, "turno");
  assert.ok(BY["medicina-general-salud-de-la-mujer"].palabras.includes("papanicolaou"));
});

test("J1: an empty Ginecología never hides the bookable Salud de la mujer at the same centre", () => {
  const out = inicio(CAT, C1);
  assert.equal(out[0], "svc:ginecologia", out.join(" | "));
  const mujer = pos(out, "medicina-general-salud-de-la-mujer");
  assert.ok(mujer > 0, out.join(" | "));
  // the bookable rows at Valeria come right after it, before any other centre
  const otroCentro = out.findIndex((x) => x.startsWith("svc:") && BY[x.slice(4)].centro !== "caps-valeria");
  assert.ok(otroCentro === -1 || mujer < otroCentro, out.join(" | "));
  out.slice(1, mujer).forEach((x) => {
    const r = BY[x.slice(4)];
    assert.equal(r.centro, "caps-valeria", x);
    assert.ok(r.proximo && !r.proximo.habilita && r.proximo.kind !== "cerrado", x);
  });
});

test("J1: a first row that HAS turnos keeps the result as it was", () => {
  // the same sentence about the hospital: Ginecología there has turnos
  const cat = { ...CAT, SERV: SERV.map((s) => (s.id === "ginecologia" ? { ...s, proximo: { kind: "turno" } } : s)) };
  assert.deepEqual([...inicio(cat, C1)], ["svc:ginecologia"]);
});

test("J2: «hepatitis B» lists every clinical row «hepatitis» lists, Infectología among them", () => {
  const solo = inicio(CAT, "hepatitis");
  const conB = inicio(CAT, "hepatitis B");
  assert.ok(solo.includes("svc:infectologia-hospital"), solo.join(" | "));
  assert.ok(conB.includes("svc:infectologia-hospital"), conB.join(" | "));
  solo.forEach((x) => assert.ok(conB.includes(x), x + " missing from " + conB.join(" | ")));
  // the rows that say «hepatitis b» lead
  assert.ok(pos(conB, "vacunatorio-pinamar") < pos(conB, "infectologia-hospital"), conB.join(" | "));
});

test("J2: the same for «hepatitis C» and a letter typed last in a raw buscar", () => {
  const solo = inicio(CAT, "hepatitis");
  const conC = inicio(CAT, "hepatitis c");
  solo.forEach((x) => assert.ok(conC.includes(x), x + " missing from " + conC.join(" | ")));
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras || [] });
  const n = S.buscar(SERV, "hepatitis", campos, "es").length;
  assert.equal(S.buscar(SERV, "hepatitis b", campos, "es").length, n);
  // a letter alone is still no search of everything
  assert.equal(S.buscar(SERV, "b", campos, "es").length < SERV.length, true);
});
