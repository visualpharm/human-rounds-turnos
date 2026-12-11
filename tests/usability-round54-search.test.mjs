/* usability-round54-search.test.mjs — usability round 54, home search.

   J1 (pinamar, c1): «tengo flujo y un poco de picazon hace unos dias y hace
   dos años no me hago el papanicolau, quiero turno en la salita de valeria»
   listed Ginecología at CAPS Valeria (no turno now) first, then Medicina
   general Valeria (first turno Wed 16 Dec), the walk-in Anticoncepción, and
   only then Medicina general - Salud de la mujer at the same CAPS (first
   turno Thu 10 Dec). The patient booked the 16th.

   Why they were in that order: the rows that join after the empty first row
   (round 53 J1) were ranked by how many words of the WHOLE sentence they
   hold. «dias» of «hace unos dias» — a word that says when, not what — met
   «diabetes» among Medicina general's and Anticoncepción's own words, so
   both held one word more than Salud de la mujer. Rule: the joined rows are
   ranked by the words that say what the sentence asks for; among the
   bookable rows at the first row's centre that score the same, the sooner
   first date leads (the tables' `proximo.sort`). The round 53 rule stays: no
   joined row goes above a row the query found, nor past a curated exclusion.

   Rows: fixtures/round53-pinamar.json (live pinamar, build 6dd4925); the
   Valeria rows' `proximo` as the live /api/services of build 6684a51 gave
   them on 2026-12-07. The dates are only compared with each other, never
   with today, so nothing here expires.

   Run:  node --test tests/usability-round54-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { inicio } from "./fixtures/round29-home.mjs";

const DATA = JSON.parse(readFileSync(new URL("./fixtures/round53-pinamar.json", import.meta.url), "utf8"));
const NAMES = {
  "caps-valeria": "CAPS Valeria del Mar",
  "hospital-pinamar": "Hospital de Pinamar",
  "caps-ostende": "CAPS Ostende",
  "caps-pinamar": "CAPS Pinamar",
  "caps-integral-ostende": "Centro de Salud Integral de Ostende",
};
const PROXIMO = {
  "ginecologia": { kind: "solicitud", sort: "2", habilita: { estado: "fecha" } },
  "medicina-general-valeria": { kind: "turno", sort: "0" + "2026-12-16" + "16:00" },
  "medicina-general-anticoncepcion-valeria": { kind: "walkin", sort: "1a" },
  "medicina-general-salud-de-la-mujer": { kind: "turno", sort: "0" + "2026-12-10" + "08:40" },
};
const catalogo = (cambiar) => {
  const SERV = DATA.servicios.map((s) => (PROXIMO[s.id] ? { ...s, proximo: PROXIMO[s.id] } : s)).map(cambiar || ((s) => s));
  const CENT = [...new Set(SERV.map((s) => s.centro))]
    .map((slug) => ({ slug, name: NAMES[slug] || slug.replace(/-/g, " "), animales: false }));
  return { lang: "es", SERV, LINKS: [], CENT };
};
const C1 = "tengo flujo y un poco de picazon hace unos dias y hace dos años no me hago el papanicolau, quiero turno en la salita de valeria";
const pos = (out, id) => out.indexOf("svc:" + id);

test("J1: the fixture is the c1 shape (both Pap rows at Valeria bookable, Salud de la mujer sooner)", () => {
  const BY = Object.fromEntries(catalogo().SERV.map((s) => [s.id, s]));
  ["medicina-general-valeria", "medicina-general-salud-de-la-mujer"].forEach((id) => {
    assert.equal(BY[id].centro, "caps-valeria");
    assert.ok(BY[id].palabras.includes("papanicolau"), id);
  });
  // the word «dias» meets in Medicina general and not in Salud de la mujer
  assert.ok(BY["medicina-general-valeria"].palabras.includes("diabetes"));
  assert.ok(!BY["medicina-general-salud-de-la-mujer"].palabras.includes("diabetes"));
});

test("J1: the sooner Salud de la mujer comes before the later Medicina general at the same CAPS", () => {
  const out = inicio(catalogo(), C1);
  assert.equal(out[0], "svc:ginecologia", out.join(" | "));
  const mujer = pos(out, "medicina-general-salud-de-la-mujer");
  const general = pos(out, "medicina-general-valeria");
  assert.ok(mujer > 0 && general > 0, out.join(" | "));
  assert.equal(mujer, 1, out.join(" | "));
  assert.ok(mujer < general, out.join(" | "));
});

test("J1: with the dates the other way round, Medicina general leads — the date decides, not the name", () => {
  const out = inicio(catalogo((s) => {
    if (s.id === "medicina-general-valeria") return { ...s, proximo: { kind: "turno", sort: "0" + "2026-12-09" + "08:00" } };
    return s;
  }), C1);
  assert.ok(pos(out, "medicina-general-valeria") < pos(out, "medicina-general-salud-de-la-mujer"), out.join(" | "));
  assert.equal(out[0], "svc:ginecologia", out.join(" | "));
});

test("J1 (c2 stays): Consultorio niño sano with no turnos first, Pediatría Valeria bookable right below", () => {
  const cat = catalogo((s) => {
    if (s.id === "consultorio-nino-sano-valeria") return { ...s, proximo: { kind: "solicitud", sort: "2", habilita: { estado: "sin_fechas" } } };
    if (s.id === "pediatria-valeria") return { ...s, proximo: { kind: "turno", sort: "0" + "2026-12-09" + "08:00" } };
    return s;
  });
  const out = inicio(cat, "Necesito control anual con pediatra para mi hija de 3 años y certificado de salud para el jardín en Valeria del Mar");
  assert.equal(out[0], "svc:consultorio-nino-sano-valeria", out.join(" | "));
  assert.equal(out[1], "svc:pediatria-valeria", out.join(" | "));
});

test("J1: a row the query found still leads every joined row, whatever its date", () => {
  // the round 53 rule: the joined rows come after every found row
  const out = inicio(catalogo(), C1);
  assert.equal(out[0], "svc:ginecologia");
  // a sooner row at another centre does not pass the bookable rows at Valeria
  const pinamar = pos(out, "ginecologia-pre-y-postoperatorio-pinamar");
  assert.ok(pinamar === -1 || pinamar > pos(out, "medicina-general-valeria"), out.join(" | "));
});
