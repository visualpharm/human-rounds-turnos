/* usability-round37-search.test.mjs — usability round 37, home search order.

   J1 (c3): «urgencia dental de noche para un chico» listed a dental walk-in
   open half an hour on weekday mornings above the hospital's 24-hour Guardia.
   Rule: when the sentence says a time («noche», «ahora», «hoy») or a word
   that names the 24-hour walk-in («urgencia» reaches «Guardia»), every walk-in
   open round the clock goes above the first walk-in with hours
   (Search.abiertaAntes, templates/index.html).

   J4 (c4): «médico clínico en el hospital por tos» listed eight «Medicina
   general» at the CAPS and the hospital's «Clínica» 9th. Rule: the services of
   one cluster are equal matches; the ones at the named center take the
   family's first places (Search.porCentroNombrado).

   J5 (c6, demo): «vacunas de los 5 años para mi hija» opened on the rabies
   vaccine at Zoonosis and the Zoonosis link. Rule: a sentence about a person
   lists the rows for people above the rows for animals (the center's
   `animales`, the row's `especie`), unless it names a species
   (Search.humanosAntes).

   Rows: Pinamar's own catalog (/api/services and /api/centers, 2026-12-04);
   the demo through the example-town pack fixture.

   Run:  node --test tests/usability-round37-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";

const CENT = {
  "hospital-pinamar": { name: "Hospital de Pinamar" },
  "caps-ostende": { name: "CAPS Ostende" },
  "caps-valeria": { name: "CAPS Valeria del Mar" },
  "caps-pinamar": { name: "CAPS Pinamar" },
};
const CENTROS = Object.keys(CENT).map((slug) => ({ slug, name: CENT[slug].name }));
const campoServicio = (s) => ({ principal: [s.nombre], resto: [s.categoria, (CENT[s.centro] || {}).name, s.horario].concat(s.palabras || []),
  enteras: s.palabras || [], excluidas: [] });

const DENTAL = { id: "odontologia-urgencias-valeria", nombre: "Odontología - Urgencias", categoria: "especialidades", centro: "caps-valeria",
  modo: "walkin", cluster: "odontologia",
  horario: "Lunes de 11:30 a 12 h; Lunes de 16:30 a 17 h; Martes de 11:30 a 12 h; Martes de 16:30 a 17 h; Miércoles de 11:30 a 12 h; Jueves de 11:30 a 12 h",
  proximo: { v: "Vení en el día", kind: "walkin", sort: "1a" } };
const GUARDIA = { id: "guardia-emergencias-pinamar", nombre: "Guardia", categoria: "consultorios", centro: "hospital-pinamar",
  modo: "walkin", cluster: "clinica", horario: "Las 24 horas, todos los días",
  proximo: { v: "Vení en el día", kind: "walkin", sort: "1a" } };
const ODONTO = { id: "odontologia-hospital", nombre: "Odontología", categoria: "especialidades", centro: "hospital-pinamar", modo: "solicitud" };

test("J1: a sentence that says when puts the 24-hour walk-in above a walk-in with hours", () => {
  const rows = [ODONTO, DENTAL, GUARDIA];
  const out = S.abiertaAntes(rows, S.norm("urgencia dental de noche para un chico"), campoServicio, "es").map((r) => r.id);
  assert.deepEqual(out, ["odontologia-hospital", "guardia-emergencias-pinamar", "odontologia-urgencias-valeria"]);
});

test("J1: a word that names the Guardia does the same", () => {
  const out = S.abiertaAntes([DENTAL, GUARDIA], S.norm("guardia odontológica"), campoServicio, "es").map((r) => r.id);
  assert.equal(out[0], "guardia-emergencias-pinamar");
});

test("J1 guard: no time and no name, nothing moves; a closed 24-hour row never moves", () => {
  const rows = [DENTAL, GUARDIA];
  assert.equal(S.abiertaAntes(rows, S.norm("dolor de muela"), campoServicio, "es"), rows);
  const cerrada = Object.assign({}, GUARDIA, { proximo: { kind: "cerrado" } });
  assert.deepEqual(S.abiertaAntes([DENTAL, cerrada], S.norm("dolor de muela de noche"), campoServicio, "es").map((r) => r.id),
    ["odontologia-urgencias-valeria", "guardia-emergencias-pinamar"]);
});

const MG = (c) => ({ id: "medicina-general-" + c, nombre: "Medicina general", centro: "caps-" + c, modo: "solicitud", cluster: "clinica" });
const CLINICA = { id: "clinica", nombre: "Clínica", centro: "hospital-pinamar", modo: "solicitud", cluster: "clinica" };

test("J4: Clínica at the named hospital leads its family of equal matches", () => {
  const rows = [MG("ostende"), MG("valeria"), MG("pinamar"), CLINICA];
  const out = S.porCentroNombrado(rows, "medico clinico en el hospital por tos", CENTROS).map((r) => r.id);
  assert.deepEqual(out, ["clinica", "medicina-general-ostende", "medicina-general-valeria", "medicina-general-pinamar"]);
});

test("J4 guard: another family keeps its place, and a center not named moves nothing", () => {
  const otra = { id: "kinesiologia-valeria", nombre: "Kinesiología", centro: "caps-valeria", cluster: "kinesio" };
  const rows = [otra, MG("ostende"), CLINICA];
  const out = S.porCentroNombrado(rows, "medico clinico en el hospital", CENTROS).map((r) => r.id);
  assert.deepEqual(out, ["kinesiologia-valeria", "clinica", "medicina-general-ostende"]);
  assert.equal(S.porCentroNombrado(rows, "medico clinico", CENTROS), rows);
});

test("J5: a sentence about a daughter lists the vaccines for people above the ones for animals", () => {
  const filas = inicio(catalogo("es"), "vacunas de los 5 años para mi hija");
  const primeraAnimal = filas.findIndex((f) => /zoonosis|antirrabica/i.test(f));
  assert.ok(primeraAnimal > 0, filas.join(" | "));
  assert.ok(filas.slice(0, primeraAnimal).length >= 1 && !/zoonosis|antirrabica/i.test(filas[0]), filas.join(" | "));
  assert.ok(filas.slice(primeraAnimal).every((f) => /zoonosis|antirrabica|castra/i.test(f)), filas.join(" | "));
});

test("J5 guard: a sentence about a pet moves nothing", () => {
  const rows = [{ id: "a", centro: "z" }, { id: "b", centro: "h" }];
  const centros = [{ slug: "z", animales: true }, { slug: "h" }];
  assert.deepEqual(S.humanosAntes(rows, "vacuna para mi perro de 5 años", centros, "es", [{ especie: "perro" }]).map((r) => r.id), ["a", "b"]);
  assert.equal(S.humanosAntes(rows, "vacuna antirrabica", centros, "es"), rows);
  assert.deepEqual(S.humanosAntes(rows, "vacuna para mi hija", centros, "es").map((r) => r.id), ["b", "a"]);
});

test("J1, J5: the home page runs both rules", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  // the row's own reading joins the call (code review of round 37, finding 9)
  assert.match(html, /Search\.abiertaAntes\(svs, q, campoServicio(, null, Listing\.abiertaSiempre)?\)/);
  assert.match(html, /Search\.humanosAntes\(filas, q, CENTLIST/);
});

/* P3 (c2): «primer control de embarazo» and «embarazada primer control»
   listed only the ultrasounds on pinamar. Catalog data, as the catalog maps
   needs: the words go into the pregnancy visit's `palabras` — on the demo
   through scripts/generate_example_town_catalog.py (its «Control prenatal»,
   the Maternity Center's visit with no order), on pinamar in the private
   pack's three «Obstetricia» rows. */
test("P3: the demo's pregnancy visit carries «primer control de embarazo» and comes first for both phrasings", () => {
  const cat = catalogo("es");
  const visita = cat.SERV.find((s) => s.id === "control-prenatal-maternity");
  assert.ok(visita.palabras.includes("primer control de embarazo"), visita.palabras.join(", "));
  for (const q of ["primer control de embarazo", "embarazada primer control"]) {
    assert.equal(inicio(cat, q)[0], "svc:control-prenatal-maternity", q);
  }
});
