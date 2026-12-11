/* usability-round29-search.test.mjs — usability round 29 (2026-12-02), the search.
     J4:  on the German demo, «Mein Sohn Emil ist 3 Jahre alt, hat seit gestern
          Abend Fieber und atmet seit einer Stunde sehr schwer mit einem
          Pfeifen.» showed the Telemedizin link alone («stunde» is a piece of
          «Videosprechstunde», and «fieber stunde» found that link and no
          service), and «mein Kind bekommt kaum Luft» put the paediatric guard
          9th and the general guard 13th, under Kinderlogopädie. A sentence
          about a young child that says an emergency (breathing, a high fever,
          a convulsion, «urgent») lists the paediatric guard first and the
          general guard of its center second, above every other row — the
          links too — in every shipped language, and never comes back empty.
     J10: «tengo el colesterol alto y quiero una nutricionista en la salita de
          Valeria» listed three Medicina general rows (by the phrase «colesterol
          alto») above Nutrición: the service the sentence asks for by its
          profession word goes first.
     J13: after the row at the named center, the same service's other rows go
          soonest first (Lakeview tomorrow above Maternity on 12 December).
   The rows are what demo.humanrounds.org served for the example-town pack on
   2026-12-02 (names and words per language; ages, hours and centers from
   packs/example-town/servicios.json), run through the steps of
   templates/index.html renderResultados in the page's language
   (tests/fixtures/round29-home.mjs) — the round 28 tests ran a hand-made
   catalog of four rows with no links and an explicit language, which is why
   they never met the German compound or the link.
   Run: node --test tests/usability-round29-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import { CENTROS_ES, PEDIATRICA, GUARDIA, catalogo, inicio } from "./fixtures/round29-home.mjs";

const PAR = ["svc:" + PEDIATRICA, "svc:" + GUARDIA];
const urgente = (lang, q) => {
  const filas = inicio(catalogo(lang), q);
  assert.deepEqual(filas.slice(0, 2), PAR, lang + ": " + q + "\n  got " + filas.slice(0, 6).join(" ; "));
};

// --- J4: the runner's two sentences, as the German demo runs them ---------

test("J4: the German three-year-old breathing with a whistle lists both guards first, not the link alone", () => {
  urgente("de", "Mein Sohn Emil ist 3 Jahre alt, hat seit gestern Abend Fieber und atmet seit einer Stunde sehr schwer mit einem Pfeifen.");
});

test("J4: «mein Kind bekommt kaum Luft» lists the paediatric guard first and the general guard second", () => {
  urgente("de", "mein Kind bekommt kaum Luft");
});

// --- J4: the same kind of sentence, other words, every shipped language ---

const URGENTES = {
  de: ["Unsere Tochter ist 2 Jahre alt und atmet ganz schnell, sie hat hohes Fieber",
       "Mein Baby hat einen Krampfanfall gehabt und reagiert kaum",
       "unser Enkel ist 4 und hustet so stark, dass er keine Luft mehr bekommt"],
  fr: ["mon fils de 4 ans respire très mal depuis ce matin et il siffle",
       "ma fille de 2 ans a 40 de fièvre et ne se réveille presque plus",
       "mon bébé a du mal à respirer, c'est urgent"],
  it: ["mia figlia di 2 anni ha la febbre alta e respira a fatica",
       "il mio bambino ha avuto una convulsione con la febbre",
       "mio figlio di 5 anni non riesce a respirare bene, fischia quando respira"],
  pt: ["meu filho de 3 anos está com febre alta e respirando com dificuldade",
       "minha filha de 1 ano teve uma convulsão agora",
       "meu bebê está com falta de ar e chiado no peito"],
  en: ["my 18 month old daughter has a high fever and is struggling to breathe",
       "my toddler is wheezing and can't catch his breath",
       "my son is 6 and had a seizure, it's an emergency"],
};
for (const [lang, frases] of Object.entries(URGENTES)) {
  for (const q of frases) {
    test("J4 " + lang + ": " + q, () => urgente(lang, q));
  }
}

test("J4 es: a Spanish emergency of a small child lists both guards first", () => {
  urgente("es", "mi nene de 2 años tiene fiebre muy alta y le cuesta respirar");
});

test("J4: a child's sentence that says no emergency keeps its clinics first", () => {
  const casos = [["es", "necesito un pediatra el martes para mi hijo"],
                 ["de", "ich suche einen Kinderarzt für meinen Sohn"],
                 ["en", "my son needs a dentist"]];
  for (const [lang, q] of casos) {
    const filas = inicio(catalogo(lang), q);
    assert.notEqual(filas[0], "svc:" + PEDIATRICA, lang + ": " + q + "\n  got " + filas.slice(0, 4).join(" ; "));
  }
});

test("J4: an adult's emergency does not bring the children's guard first", () => {
  const filas = inicio(catalogo("de"), "ich bekomme kaum Luft und habe hohes Fieber");
  assert.notEqual(filas[0], "svc:" + PEDIATRICA, filas.slice(0, 4).join(" ; "));
});

test("J4: a closed paediatric guard is never brought as the place to go", () => {
  const cat = catalogo("de", (SERV) => {
    SERV.forEach((s) => { if (s.id === PEDIATRICA) s.proximo = { v: "", kind: "cerrado", sort: "9" }; });
  });
  const filas = inicio(cat, "mein Kind bekommt kaum Luft");
  assert.notEqual(filas[0], "svc:" + PEDIATRICA, filas.slice(0, 4).join(" ; "));
});

// --- J10: the profession word beats a phrase of another service -----------

// The pinamar pack holds «colesterol» in Nutrición and the phrase «colesterol
// alto» in Medicina general; the example-town rows get the same two words.
const conColesterol = (SERV) => SERV.forEach((s) => {
  if (s.id.startsWith("nutricion-") && !s.id.includes("infantil")) s.palabras.push("colesterol");
  if (s.id.startsWith("medicina-general-")) s.palabras.push("colesterol alto");
});

test("J10: «quiero una nutricionista» at the named center goes above the clinician's phrase rows", () => {
  const filas = inicio(catalogo("es", conColesterol),
    "tengo el colesterol alto y quiero una nutricionista en la clínica Lakeview");
  assert.equal(filas[0], "svc:nutricion-lakeview-clinic", filas.slice(0, 6).join(" ; "));
  // the clinician's rows stay listed, after it
  assert.ok(filas.includes("svc:medicina-general-lakeview-clinic"), filas.join(" ; "));
});

test("J10: the profession word alone, with no verb of asking, names its service too", () => {
  const filas = inicio(catalogo("es", conColesterol), "colesterol alto, nutricionista en Lakeview");
  assert.equal(filas[0], "svc:nutricion-lakeview-clinic", filas.slice(0, 6).join(" ; "));
});

// --- J13: after the named center, soonest first ---------------------------

const PROXIMO = { "pediatria-lakeview-clinic": "02026-12-0307:15",
                  "pediatria-riverside-clinic": "02026-12-0308:30",
                  "pediatria-maternity": "02026-12-1210:00" };
const conProximo = (SERV) => SERV.forEach((s) => {
  if (PROXIMO[s.id]) s.proximo = { v: "x", kind: "turno", sort: PROXIMO[s.id] };
});

test("J13: the same service at the other centers comes soonest first after the named one", () => {
  const filas = inicio(catalogo("es", conProximo),
    "necesito un pediatra para mi nieta de 5 años en la clínica Riverside")
    .filter((f) => f.startsWith("svc:pediatria-"));
  assert.deepEqual(filas, ["svc:pediatria-riverside-clinic", "svc:pediatria-lakeview-clinic", "svc:pediatria-maternity"]);
});

test("J13: porCentroNombrado orders the rest by `proximo.sort`, rows without one last", () => {
  const fila = (id, centro, sort) => ({ id, nombre: "Pediatría", centro, proximo: sort ? { sort } : null });
  const rows = [fila("m", "maternity-center", "02026-12-1210:00"), fila("x", "sampleton-hospital", null),
                fila("l", "lakeview-clinic", "02026-12-0307:15"), fila("r", "riverside-clinic", "02026-12-0308:30")];
  const out = S.porCentroNombrado(rows, "pediatra en la clínica Riverside", CENTROS_ES).map((r) => r.id);
  assert.deepEqual(out, ["r", "l", "m", "x"]);
});

test("the home page renders an emergency's guards above the links, as this test does", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(html, /Search\.guardiasPrimero\(svs, q\)/);
});
