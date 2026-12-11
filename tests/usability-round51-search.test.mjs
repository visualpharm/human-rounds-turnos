/* usability-round51-search.test.mjs — usability round 51, home search.

   J3 (pinamar, c1): «Control de tiroides, tengo hipotiroidismo, estoy muy
   cansada y se me cae el pelo. Me tienen que revisar la dosis de la pastilla.»
   listed one row, the Guardia. No row holds every word, so reducirQuery
   reads the LARGEST group of words one row holds together: «control cae
   dosis pastilla», four words the Guardia's long emergency phrases hold by
   chance («está fuera de control», «cara caída», «sobredosis», «tomó muchas
   pastillas»), beat «tiroides hipotiroidismo», two words that ARE two of
   Endocrinología's own curated words. Rule: a group whose every word is a
   whole curated word (or the name) of a row they share ranks before a
   larger group whose words only sit inside that row's phrases; the size
   still decides among groups of the same kind.

   Rows: Pinamar's catalog (packs/ar-b-pinamar, 2026-12-07), the words of each
   row that bear on the sentence.

   Run:  node --test tests/usability-round51-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  { slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  { slug: "diabetpin", name: "CAPS DiabetPin", address: "Av. Bunge 1050" },
];
const CLINICA = ["chequeo", "clínica médica", "clínico", "control", "control de salud", "médico",
  "pastillas anticonceptivas", "sin turno"];
const SERV = [
  { id: "guardia-emergencias-pinamar", nombre: "Guardia", categoria: "consultorios", centro: "hospital-pinamar",
    modo: "walkin", cluster: "clinica", horario: "Las 24 horas, todos los días",
    palabras: ["está fuera de control", "cara caída", "caída de altura", "sobredosis", "tomó muchas pastillas",
      "tomé pastillas para matarme", "dolor de pecho persistente"] },
  { id: "endocrinologia-diabetpin", nombre: "Endocrinología", categoria: "especialidades", centro: "diabetpin",
    modo: "solicitud_con_orden", horario: "Viernes de 8:30 a 11:20 h",
    palabras: ["diabetes", "endocrinólogo", "hipertiroidismo", "hipotiroidismo", "nódulo tiroideo", "tiroides"] },
  { id: "ecografia-hospital", nombre: "Ecografía", categoria: "estudios", centro: "hospital-pinamar",
    modo: "solicitud_con_orden", horario: "Lunes a viernes de 8 a 12 h",
    palabras: ["ecografía de tiroides", "ecografía abdominal"] },
  { id: "prevencion-de-caidas-ostende", nombre: "Prevención de caídas", categoria: "grupos", centro: "caps-ostende",
    modo: "walkin", horario: "Miércoles de 10 a 11 h", palabras: ["prevención de caídas", "riesgo de caídas"] },
  { id: "dermatologia-pinamar", nombre: "Dermatología", categoria: "especialidades", centro: "hospital-pinamar",
    modo: "solicitud_con_orden", horario: "Martes de 8 a 12 h", palabras: ["caída del cabello", "lunares"] },
  { id: "anticoncepcion-ostende", nombre: "Medicina General - Anticoncepción", categoria: "consultorios",
    centro: "caps-ostende", modo: "solicitud", horario: "Lunes de 8 a 12 h",
    palabras: ["pastillas", "pastilla del día después", "pastillas anticonceptivas"] },
  { id: "medicina-general-ostende", nombre: "Medicina general", categoria: "consultorios", centro: "caps-ostende",
    modo: "solicitud", cluster: "clinica", horario: "Martes de 8 a 12 h", palabras: CLINICA },
];
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C1 = "Control de tiroides, tengo hipotiroidismo, estoy muy cansada y se me cae el pelo. " +
  "Me tienen que revisar la dosis de la pastilla.";

test("J3: a thyroid check-up in the patient's words reaches Endocrinología, not the Guardia alone", () => {
  const out = inicio(CAT, C1);
  assert.equal(out[0], "svc:endocrinologia-diabetpin", out.join(" | "));
  // the Guardia's chance group never stands for the sentence
  const mas = {};
  const contar = (w) => {
    const r = S.buscar(SERV, w, campos, "es");
    return { n: r.length, tier: null, filas: r, enteras: S.filasEnteras(r, w, campos, "es") };
  };
  assert.notEqual(S.reducirQuery(S.norm(C1), contar, "es", mas), "control cae dosis pastilla");
});

test("J3: the group of a row's own curated words beats a larger group its phrases hold by chance", () => {
  const filas = (w) => S.buscar(SERV, w, campos, "es");
  const contar = (w) => {
    const r = filas(w);
    const top = S.buscarConPuntaje(SERV, w, campos, "es")[0];
    return { n: r.length, tier: top ? top.score : null, filas: r,
             enteras: S.filasEnteras(r, w, campos, "es") };
  };
  assert.equal(S.reducirQuery(S.norm(C1), contar, "es"), "tiroides hipotiroidismo");
  // without the whole words, the larger group wins as before
  const sinEnteras = (w) => { const c = contar(w); delete c.enteras; return c; };
  assert.equal(S.reducirQuery(S.norm(C1), sinEnteras, "es"), "control cae dosis pastilla");
});

test("J3: a row's whole word is the word itself, never a piece of a phrase", () => {
  assert.deepEqual(S.filasEnteras(SERV, "tiroides", campos, "es").map((s) => s.id), ["endocrinologia-diabetpin"]);
  assert.deepEqual(S.filasEnteras(SERV, "dosis", campos, "es"), []);
  assert.deepEqual(S.filasEnteras(SERV, "pastilla", campos, "es").map((s) => s.id), ["anticoncepcion-ostende"]);
  // the name counts as a whole word too
  assert.deepEqual(S.filasEnteras(SERV, "dermatologia", campos, "es").map((s) => s.id), ["dermatologia-pinamar"]);
});

function campos(s) {
  return { principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []), enteras: s.palabras || [],
           excluidas: s.palabras_excluidas || [] };
}
