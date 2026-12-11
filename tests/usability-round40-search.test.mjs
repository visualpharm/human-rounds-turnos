/* usability-round40-search.test.mjs — usability round 40, home search.

   J2 (c3): «Tengo tos y algo de fiebre hace tres días, quiero que me vea un
   médico sin turno en Ostende lo antes posible» listed only the Telemedicina
   link and the hospital's Guardia: no general care at Ostende, walk-in or
   booked. The whole sentence finds nothing, so reducirQuery keeps the
   largest group of its words that finds something together, and «tres» (how
   long the cough lasts) joined «tos fiebre» through the one phrase that holds
   it, «bebé menor de tres meses con fiebre». Rule: an amount of time after a
   word of duration («hace tres días», «desde dos semanas») is a word of time
   like «días» itself (Search.tiempoDe), so it never steers the search.

   J5 (c3): «médico sin turno en Ostende» listed the booked «Medicina general»
   above the three walk-ins. Rule: a sentence that says it wants no
   appointment — a word of refusal (the NIEGA list) followed by the word
   that follows one in a walk-in row's own name or words of the catalog
   («sin turno», «ohne Termin») — lists the walk-ins first; the order inside
   each part stays (Search.sinTurnoAntes, templates/index.html).

   Rows: Pinamar's own catalog (/api/services, /api/links and /api/centers,
   2026-12-04), only the words of each row that bear on the sentence.

   Run:  node --test tests/usability-round40-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as I18n from "../static/platform/i18n.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  { slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  { slug: "caps-integral-ostende", name: "Centro de Salud Integral de Ostende", address: "Esparza y Pueyrredón, Ostende" },
  { slug: "centro-cultural-de-ostende", name: "Centro Cultural de Ostende", address: "Mons y Gaona" },
];
const WALKIN = { v: "Vení en el día", kind: "walkin", sort: "1a" };
const GENERAL = ["fiebre", "medicación", "medicina familiar", "medicina general sin turno", "sin turno", "tos"];
const SERV = [
  { id: "guardia-emergencias-pinamar", nombre: "Guardia", categoria: "consultorios", centro: "hospital-pinamar", modo: "walkin",
    cluster: "clinica", horario: "Las 24 horas, todos los días", proximo: WALKIN,
    palabras: ["bebé menor de tres meses con fiebre", "fiebre con confusión", "fiebre con rigidez de nuca", "tose sangre"] },
  { id: "medicina-general-ostende", nombre: "Medicina general", categoria: "consultorios", centro: "caps-ostende", modo: "solicitud",
    cluster: "clinica", horario: "Jueves de 16 a 20 h; Lunes de 16 a 18 h",
    palabras: ["demanda espontánea medicina general", "fiebre infantil"].concat(GENERAL) },
  { id: "medicina-general-familiar-demanda-espontanea", nombre: "Medicina general/familiar - Demanda espontánea", categoria: "consultorios",
    centro: "caps-integral-ostende", modo: "walkin", cluster: "clinica", horario: "", proximo: WALKIN, palabras: GENERAL },
  { id: "medicina-general-demanda-espontanea", nombre: "Medicina general - Demanda espontánea", categoria: "consultorios",
    centro: "caps-ostende", modo: "walkin", cluster: "clinica", edad: { min: 5, max: null }, proximo: WALKIN,
    horario: "Martes de 8 a 10:30 h; Martes de 16 a 20 h; Jueves de 8 a 12:30 h; Jueves de 14 a 16 h",
    palabras: ["fiebre infantil"].concat(GENERAL) },
  { id: "generalista-demanda-espontanea", nombre: "Generalista - Demanda espontánea", categoria: "consultorios",
    centro: "centro-cultural-de-ostende", modo: "walkin", cluster: "clinica", horario: "", proximo: WALKIN, palabras: GENERAL },
];
const LINKS = [{ id: "telemedicina", nombre: "Telemedicina", href: "/telemedicine", slug_centro: "",
  palabras: ["telemedicina", "fiebre", "tos", "tos leve", "fiebre sin signos de alarma", "medicación habitual"] }];
const CAT = { lang: "es", SERV, LINKS, CENT };
const C3 = "Tengo tos y algo de fiebre hace tres días, quiero que me vea un médico sin turno en Ostende lo antes posible";

test("J2: the long c3 sentence finds general care at Ostende, walk-ins included", () => {
  const filas = inicio(CAT, C3);
  const msg = filas.join(" | ");
  assert.ok(filas.includes("svc:medicina-general-familiar-demanda-espontanea"), msg);
  assert.ok(filas.includes("svc:generalista-demanda-espontanea"), msg);
  assert.ok(filas.includes("svc:medicina-general-ostende"), msg);
});

test("J2: an amount after a word of duration is a word of time, like the unit", () => {
  assert.equal(S.sinTiempo(S.norm("tos hace tres dias en ostende"), "es"), "tos ostende");
  assert.equal(S.sinTiempo(S.norm("fiebre desde dos semanas"), "es"), "fiebre");
});

test("J2 guard: a number that is not how long something lasts stays a word", () => {
  for (const q of ["vacunas de los tres años", "tres dias de guardia", "control hace tres"]) {
    const rest = S.sinTiempo(S.norm(q), "es") || S.norm(q);
    assert.ok(rest.split(" ").includes("tres"), q + " -> " + rest);
  }
});

const MODO = Object.fromEntries(SERV.map((s) => [s.id, s.modo]));
const servicios = (filas) => filas.filter((x) => x.startsWith("svc:")).map((x) => x.slice(4));

test("J5: «médico sin turno en Ostende» lists the walk-ins before the booked row", () => {
  const svs = servicios(inicio(CAT, "médico sin turno en Ostende"));
  const msg = svs.join(" | ");
  assert.ok(svs.includes("medicina-general-ostende"), msg);
  const primera = svs.findIndex((id) => MODO[id] !== "walkin");
  assert.ok(primera > 0 && svs.slice(primera).every((id) => MODO[id] !== "walkin"), msg);
});

test("J5: the long c3 sentence opens on a walk-in", () => {
  const svs = servicios(inicio(CAT, C3));
  assert.equal(MODO[svs[0]], "walkin", svs.join(" | "));
});

test("J5: the pair comes from the catalog's walk-ins, in any language", () => {
  const rows = [
    { id: "a", nombre: "Allgemeinmedizin", modo: "solicitud", palabras: [] },
    { id: "b", nombre: "Akutsprechstunde ohne Termin", modo: "walkin", palabras: ["Behandlung ohne Termin"] },
    { id: "c", nombre: "Wundversorgung", modo: "walkin_con_orden", palabras: [] },
  ];
  // the appointment word is the German page's own (code review of round 40, 7)
  I18n.setCatalog({ "listing.walkin.order_note": "ohne Termin, nach Ankunft" }, "de");
  try {
    assert.deepEqual(S.sinTurnoAntes(rows, S.norm("Arzt ohne Termin"), rows).map((r) => r.id), ["b", "c", "a"]);
  } finally {
    I18n.setCatalog({}, "es");
  }
});

test("J5 guard: a sentence that refuses something else moves nothing", () => {
  const rows = SERV.slice(1);
  for (const q of ["médico en Ostende", "médico sin fiebre", "turno sin demora"]) {
    assert.equal(S.sinTurnoAntes(rows, S.norm(q), SERV), rows, q);
  }
});

test("J5: the home page orders its services with Search.sinTurnoAntes over the whole catalog", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(html, /Search\.abiertaAntes\(svs[^\n]*\n(?:\s*\/\/[^\n]*\n)*\s*if \(Search\.sinTurnoAntes\) svs = Search\.sinTurnoAntes\(svs, q, SERV\);/);
});
