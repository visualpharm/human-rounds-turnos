/* usability-round45-search.test.mjs — usability round 45, home search.

   J1 (c2): «Mi hijo Tomás tiene 6 años, fiebre desde anoche y un poco de tos.
   Quiero que lo vea un pediatra lo antes posible sin turno, puedo ir a
   cualquier centro» listed one row, Medicina general - Demanda espontánea at
   CAPS Ostende, and no paediatrics. The whole sentence finds nothing, so
   reducirQuery keeps the largest group of its words one row holds together:
   «fiebre tos pediatra centro», which only that row holds (its lay words say
   «centro cultural»). Rule: a word of place that «cualquier/cualquiera»
   governs («cualquier centro», «cualquier hospital») leaves the place open;
   it is never a word of the search, as a place the sentence says no to
   (Search.lugaresNegados).

   J2 (c4): «ayer jugando al futbol me doble el tobillo en la guardia me
   vendaron y me dijeron traumatologo. puedo despues de la 1» listed the
   Guardia alone. The groups «tobillo traumatologo» and «guardia despues»
   are both two words; the second won on fewer rows (one row holds «guardia»
   and the «después» of a lay phrase). The sentence says where the patient
   was sent — «me dijeron traumatólogo» — and the referral cue read only
   «me dijo QUE…» and «el médico me dijo». Rule: the noun right after a
   verb of saying with its person («me dijeron traumatólogo», «le indicaron
   kinesiología») is the destination, which outranks every other group
   (Search.derivacionDe), so the place the patient already was never stands
   for the sentence.

   Rows: Pinamar's own catalog (/api/services and /api/centers,
   2026-12-05), only the words of each row that bear on the sentences.

   Run:  node --test tests/usability-round45-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  { slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  { slug: "caps-valeria", name: "CAPS Valeria del Mar", address: "Espora 2041" },
  { slug: "caps-pinamar", name: "CAPS Pinamar", address: "Av. Bunge 1050" },
  { slug: "caps-integral-ostende", name: "Centro de Salud Integral de Ostende", address: "Esparza y Pueyrredón, Ostende" },
  { slug: "centro-cultural-de-ostende", name: "Centro Cultural de Ostende", address: "Mons y Gaona" },
  { slug: "diabetpin", name: "CAPS DiabetPin", address: "Av. Bunge 1050" },
];
const NINO = ["bebé con fiebre", "fiebre", "fiebre alta", "guardia pediátrica", "pediatra", "pediatría", "tos", "vómitos"];
const SERV = [
  { id: "guardia-emergencias-pinamar", nombre: "Guardia", categoria: "consultorios", centro: "hospital-pinamar", modo: "walkin",
    cluster: "clinica", horario: "Las 24 horas, todos los días",
    palabras: ["bebé menor de tres meses con fiebre", "fiebre con confusión", "tose sangre",
      "sangrado abundante después del parto", "guardia", "emergencia"] },
  { id: "traumatologia-hospital", nombre: "Traumatología", categoria: "consultorios", centro: "hospital-pinamar", modo: "solicitud",
    horario: "", palabras: ["dolor de tobillo", "traumatólogo", "tobillo hinchado", "tobillo", "esguince"] },
  { id: "traumatologia-ostende", nombre: "Traumatología", categoria: "consultorios", centro: "caps-ostende", modo: "solicitud",
    horario: "", palabras: ["dolor de tobillo", "traumatólogo", "tobillo hinchado", "tobillo", "esguince"] },
  { id: "radiografia-hospital", nombre: "Radiografía", categoria: "estudios", centro: "hospital-pinamar", modo: "solicitud",
    horario: "Lunes a viernes de 8 a 11 h", palabras: ["radiografía de tobillo", "placa"] },
  { id: "anticoncepcion-ostende", nombre: "Medicina General - Anticoncepción", categoria: "consultorios", centro: "caps-ostende",
    modo: "solicitud", horario: "Lunes 10Hs ,  Miércoles 12Hs", palabras: ["pastilla del día después", "anticonceptivos"] },
  { id: "servicio-de-oncologia", nombre: "Servicio de Oncología", categoria: "especialidades", centro: "hospital-pinamar",
    modo: "solicitud", horario: "Lunes a viernes de 7:00 a 14:00 horas.",
    palabras: ["control después de quimioterapia", "centro oncológico"] },
  { id: "odontologia-urgencias-valeria", nombre: "Odontología - Urgencias", categoria: "especialidades", centro: "caps-valeria",
    modo: "walkin", horario: "Lunes de 11:30 a 12 h", palabras: ["guardia odontológica"] },
  { id: "nino-enfermo-ostende", nombre: "Pediatría: niño enfermo", categoria: "consultorios", centro: "caps-ostende", modo: "walkin",
    cluster: "pediatria", edad: { min: null, max: 14 },
    horario: "Martes de 14 a 17 h; Miércoles de 13 a 16 h; Jueves de 9 a 12 h", palabras: NINO },
  { id: "nino-enfermo-valeria", nombre: "Pediatría: niño enfermo", categoria: "consultorios", centro: "caps-valeria", modo: "walkin",
    cluster: "pediatria", edad: { min: null, max: 14 }, horario: "Lunes de 8 a 12 h; Viernes de 12:30 a 15 h", palabras: NINO },
  { id: "pediatria-ostende", nombre: "Pediatría", categoria: "consultorios", centro: "caps-ostende", modo: "solicitud",
    cluster: "pediatria", horario: "Lunes y miércoles de 8 a 12 h", palabras: ["fiebre infantil", "pediatra"] },
  { id: "medicina-general-centro-cultural-ostende", nombre: "Medicina general - Demanda espontánea", categoria: "consultorios",
    centro: "caps-ostende", modo: "walkin", cluster: "clinica", edad: { min: 5, max: null },
    horario: "Martes de 8 a 10:30 h; Jueves de 8 a 12:30 h",
    palabras: ["centro cultural", "fiebre", "fiebre infantil", "pediatra", "tos", "sin turno"] },
  { id: "generalista-demanda-espontanea", nombre: "Generalista - Demanda espontánea", categoria: "consultorios",
    centro: "centro-cultural-de-ostende", modo: "walkin", cluster: "clinica", horario: "",
    palabras: ["centro cultural", "fiebre", "tos", "sin turno"] },
  { id: "neumologia-hospital", nombre: "Neumología", categoria: "especialidades", centro: "hospital-pinamar", modo: "solicitud",
    horario: "Lunes de 8 a 11 h", palabras: ["tos", "tos crónica"] },
];
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C2 = "Mi hijo Tomás tiene 6 años, fiebre desde anoche y un poco de tos. Quiero que lo vea un pediatra lo antes posible sin turno, puedo ir a cualquier centro";
const C4 = "ayer jugando al futbol me doble el tobillo en la guardia me vendaron y me dijeron traumatologo. puedo despues de la 1";

test("J1: «cualquier centro» leaves the place open and the paediatric walk-ins are listed", () => {
  const filas = inicio(CAT, C2);
  assert.ok(filas.indexOf("svc:nino-enfermo-ostende") !== -1, filas.join(" "));
  assert.ok(filas.indexOf("svc:nino-enfermo-valeria") !== -1, filas.join(" "));
  assert.ok(filas.length > 1, filas.join(" "));
  assert.ok(S.lugaresNegados(S.norm(C2), "es").indexOf("centro") !== -1, "«cualquier centro» names no place");
});

test("J1: a centre the sentence asks for still narrows («en el centro cultural»)", () => {
  assert.deepEqual(S.lugaresNegados(S.norm("pediatra sin turno en el centro cultural"), "es"), []);
  assert.deepEqual(S.lugaresNegados(S.norm("cualquier centro me sirve, pero mejor el centro cultural"), "es"), []);
});

// the page's reducirQuery callback (templates/index.html), over the rows above
function reducida(q) {
  globalThis.document = { documentElement: { lang: "es" } };
  const CM = {};
  CENT.forEach((c) => { CM[c.slug] = c; });
  const campo = (s) => { const c = CM[s.centro] || {}; return { principal: [s.nombre], resto: [s.categoria, c.name, c.address, s.sede, s.horario].concat(s.palabras || []), enteras: s.palabras || [], excluidas: [] }; };
  return S.reducirQuery(S.norm(q), (w) => {
    const filas = S.buscar(SERV, w, campo);
    const top = filas.length && S.buscarConPuntaje(SERV, w, campo)[0];
    return { n: filas.length, tier: top ? top.score : null, persona: false, filas };
  }, "es", {});
}

test("J2: «me dijeron traumatologo» is the destination, and Traumatología is listed", () => {
  assert.ok(String(reducida(C4)).indexOf("traumatologo") !== -1, String(reducida(C4)));
  const filas = inicio(CAT, C4);
  assert.ok(filas.indexOf("svc:traumatologia-hospital") !== -1, filas.join(" "));
  assert.ok(filas.indexOf("svc:traumatologia-ostende") !== -1, filas.join(" "));
  assert.deepEqual(S.derivacionDe(S.norm(C4), "es").destino, ["traumatologo"]);
});

test("J2: «me dijeron que…» and «me recomendaron control» point at nothing new", () => {
  assert.deepEqual(S.derivacionDe(S.norm("me salio un lunar y me recomendaron control"), "es").destino, []);
  assert.deepEqual(S.derivacionDe(S.norm("me dijeron que espere"), "es").destino, []);
});
