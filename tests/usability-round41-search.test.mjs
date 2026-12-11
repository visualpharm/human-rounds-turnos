/* usability-round41-search.test.mjs — usability round 41, home search.

   J5 (c2): «hace dos semanas que me duele la rodilla cuando bajo las
   escaleras, trabajo en un corralon cargando bolsas todo el dia y quiero que
   me vea un traumatologo de la salita de ostende, no el del hospital» listed
   the hospital's Traumatología alone. The whole sentence finds nothing, so
   reducirQuery keeps the words that find something together, and
   «hospital» — a word of place, after «no» — stood for the sentence with
   «traumatologo» over «ostende». Rule: a place the sentence refuses (a word
   of refusal, NIEGA, governing a word of place in its own clause, with only
   articles and prepositions between) is never a word the search reads; a
   place also named with no refusal stays (Search.lugaresNegados).

   Rows: Pinamar's own catalog (the pack, 2026-12-04), the rows the sentence
   touches, their words as served.

   Run:  node --test tests/usability-round41-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  { slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  { slug: "caps-integral-ostende", name: "Centro de Salud Integral de Ostende", address: "Esparza y Pueyrredón, Ostende" },
];
const TRAUMA = ["articulaciones", "artrosis", "columna", "dolor de cadera", "dolor de espalda", "dolor de rodilla",
  "esguince", "fractura", "huesos", "menisco", "rodilla", "tendinitis", "traumatismo", "traumatólogo", "yeso",
  "golpe", "tobillo", "torcedura"];
const SERV = [
  { id: "traumatologia-hospital", nombre: "Traumatología", categoria: "consultorios", centro: "hospital-pinamar",
    modo: "solicitud", cluster: "trauma-kine", horario: "", palabras: TRAUMA },
  { id: "kinesiologia-ostende", nombre: "Kinesiología", categoria: "consultorios", centro: "caps-ostende",
    modo: "solicitud_con_orden", cluster: "trauma-kine",
    horario: "Lunes de 18 a 21 h; Martes de 18 a 21 h; Miércoles de 18 a 21 h; Jueves de 18 a 21 h",
    palabras: ["articulación", "dolor de espalda", "dolor de rodilla", "esguince", "fractura", "hueso",
      "kinesiología", "kinesiólogo", "rehabilitación", "tendinitis", "traumatología"] },
  { id: "traumatologia-ostende", nombre: "Traumatología", categoria: "consultorios", centro: "caps-ostende",
    modo: "solicitud", cluster: "trauma-kine", horario: "", palabras: TRAUMA.concat(["traumatología"]) },
];
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C2 = "hace dos semanas que me duele la rodilla cuando bajo las escaleras, trabajo en un corralon " +
  "cargando bolsas todo el dia y quiero que me vea un traumatologo de la salita de ostende, no el del hospital";
const CENTRO = Object.fromEntries(SERV.map((s) => [s.id, s.centro]));
const servicios = (filas) => filas.filter((x) => x.startsWith("svc:")).map((x) => x.slice(4));

test("J5: the c2 sentence keeps Ostende and the hospital is not first", () => {
  const svs = servicios(inicio(CAT, C2));
  const msg = svs.join(" | ");
  assert.ok(svs.includes("traumatologia-ostende"), msg);
  assert.notEqual(CENTRO[svs[0]], "hospital-pinamar", msg);
});

test("J5: a place after a refusal is a place refused", () => {
  assert.deepEqual(S.lugaresNegados(S.norm("la salita de ostende, no el del hospital"), "es"), ["hospital"]);
  assert.deepEqual(S.lugaresNegados(S.norm("traumatólogo, pero ni en la salita ni en el hospital"), "es").sort(),
    ["hospital", "salita"]);
});

test("J5 guard: a refusal of something else, or a place also asked for, refuses nothing", () => {
  for (const q of ["médico sin turno en el hospital", "no el del hospital viejo, el del hospital nuevo",
    "no puedo ir al centro, en el hospital", "me duele la rodilla y no puedo bajar la escalera"]) {
    assert.deepEqual(S.lugaresNegados(S.norm(q), "es"), [], q);
  }
});

test("J5 guard: a sentence that asks for the hospital still finds it", () => {
  const svs = servicios(inicio(CAT, "hace dos semanas que me duele la rodilla, quiero un traumatologo del hospital"));
  assert.equal(svs[0], "traumatologia-hospital", svs.join(" | "));
});
