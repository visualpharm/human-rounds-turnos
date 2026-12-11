/* usability-round40-review-search.test.mjs — code review of round 40, home search.

   4. Search.tiempoDe read the word between a word of the NINO_DE `hace` list
      and a word of time as an amount of time; that list holds prepositions
      too («en», «por», «hasta», «cada»), so «dentista en valeria mañana»
      lost «valeria» — the place. Rule: only a word that says how long
      («hace», «desde», «durante», «llevo»…) leads, and the unit is a counted
      one (a unit whose plural the lists hold: «día/días», «semana/semanas»,
      «mes/meses», «año/años»), never «mañana», «hoy» or a weekday.
   6. Search.sinTurnoAntes split the sentence on spaces only: «¿Atención sin
      turno?» and «médico sin turno.» kept their punctuation and moved
      nothing. The one tokenisation of a query (tokensDe) reads both.
   7. Any refusal word + word of a walk-in row reordered («ecografía sin
      orden» opened on a walk-in lab): only a pair whose second word is the
      appointment word counts — the word the page's own catalog writes after
      a refusal in its walk-in note («sin turno, por llegada», «ohne Termin,
      nach Ankunft», «No appointment, first come first served»).

   Run:  node --test tests/usability-round40-review-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as I18n from "../static/platform/i18n.mjs";

const ROOT = new URL("..", import.meta.url).pathname;

function catalogo(lang) {
  const out = {};
  const dir = ROOT + "locales/" + lang + "/";
  for (const f of readdirSync(dir).filter((x) => x.endsWith(".json") && !x.startsWith("_"))) {
    Object.assign(out, JSON.parse(readFileSync(dir + f, "utf8")));
  }
  return out;
}

function enIdioma(lang, run) {
  I18n.setCatalog(catalogo(lang), lang);
  try {
    return run();
  } finally {
    I18n.setCatalog({}, "es");
  }
}

// ---- 4 -------------------------------------------------------------------------------

test("4: a place after «en» is no amount of time", () => {
  for (const [q, lugar] of [["dentista en valeria mañana", "valeria"], ["ecografia en hospital hoy", "hospital"],
                            ["pediatra por ostende el martes", "ostende"]]) {
    const rest = S.sinTiempo(S.norm(q), "es") || S.norm(q);
    assert.ok(rest.split(" ").includes(lugar), q + " -> " + rest);
  }
});

test("4: how long something lasts is still a word of time", () => {
  for (const [q, cuanto] of [["tos hace tres dias", "tres"], ["fiebre desde dos semanas", "dos"],
                             ["llevo dos meses con dolor", "dos"], ["dolor de rodilla hace dos años", "dos"]]) {
    const rest = S.sinTiempo(S.norm(q), "es");
    assert.ok(rest && !rest.split(" ").includes(cuanto), q + " -> " + rest);
  }
});

// ---- 6 -------------------------------------------------------------------------------

const ROWS = [
  { id: "a", nombre: "Medicina general", modo: "solicitud", palabras: [] },
  { id: "b", nombre: "Medicina general - Demanda espontánea", modo: "walkin", palabras: ["medicina general sin turno"] },
];

test("6: punctuation around «sin turno» still says it", () => {
  for (const q of ["¿Atención sin turno?", "médico sin turno.", "médico, sin turno"]) {
    assert.deepEqual(S.sinTurnoAntes(ROWS, q, ROWS).map((r) => r.id), ["b", "a"], q);
  }
});

// ---- 7 -------------------------------------------------------------------------------

test("7: a refusal of something else than the appointment moves nothing", () => {
  const rows = [
    { id: "eco", nombre: "Ecografía", modo: "solicitud", palabras: [] },
    { id: "lab", nombre: "Laboratorio", modo: "walkin", palabras: ["extracción sin orden", "análisis sin cargo"] },
  ];
  for (const q of ["ecografía sin orden", "análisis sin cargo"]) {
    assert.equal(S.sinTurnoAntes(rows, q, rows), rows, q);
  }
});

test("7: the appointment word is the catalog's, in the page's language", () => {
  const de = [
    { id: "a", nombre: "Allgemeinmedizin", modo: "solicitud", palabras: [] },
    { id: "b", nombre: "Akutsprechstunde ohne Termin", modo: "walkin", palabras: ["Behandlung ohne Termin"] },
  ];
  enIdioma("de", () => assert.deepEqual(S.sinTurnoAntes(de, "Arzt ohne Termin", de).map((r) => r.id), ["b", "a"]));
  const en = [
    { id: "a", nombre: "General practice", modo: "solicitud", palabras: [] },
    { id: "b", nombre: "Walk-in clinic", modo: "walkin", palabras: ["doctor no appointment"] },
  ];
  enIdioma("en", () => assert.deepEqual(S.sinTurnoAntes(en, "doctor, no appointment", en).map((r) => r.id), ["b", "a"]));
});
