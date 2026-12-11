/* usability-round46-search.test.mjs — usability round 46, home search.

   J1 (pinamar, c2): «Me duele mucho la garganta y tengo fiebre hace dos días,
   quiero que me vea un médico de adultos lo antes posible sin turno y puedo
   ir a cualquier centro porque tengo moto» listed one row, Grupo Cesación
   tabáquica. The referral cue «que me vea un médico de …» took the word after
   the doctor's «de» as the destination (round 42, «médico de cabecera»), so
   «adultos» stood for the sentence, and only the smoking group holds a lay
   word that starts so («adulto»). Rule: an age group after «médico de» says
   whom the doctor sees, never which service — it is no destination and no
   word of the search, as «hijo» or «mamá» (QUIEN_ES).

   J2 (pinamar, c2 retry): «Médico de adultos sin turno lo antes posible en
   cualquier centro por dolor de garganta y fiebre» listed Telemedicina, the
   Guardia and four paediatric walk-ins, and no adults' general medicine.
   «por» was a word of the search (it is a stop word in Portuguese, not in
   Spanish), and the paediatric lay phrase «control por enfermedad» held it:
   «por dolor garganta fiebre» was read as a children's sentence. Rule:
   «por» is a preposition (STOP_ES), as «para» and «con» already are.

   Rows: Pinamar's catalog (/api/services and /api/centers, 2026-12-05), the
   words of each row that bear on the sentences.

   Run:  node --test tests/usability-round46-search.test.mjs   (from the root) */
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
const NINO = ["anginas", "bebé con fiebre", "consulta pediátrica", "control por enfermedad", "dolor abdominal",
  "dolor de cabeza", "dolor de garganta", "dolor de oído", "fiebre", "fiebre alta", "gripe", "pediatra",
  "pediatría", "tos", "vómitos"];
const CLINICA = ["chequeo", "clínica", "clínica médica", "clínico", "control", "control de salud",
  "demanda espontánea", "dolor", "dolor de garganta", "fiebre", "generalista", "gripe", "médica", "médico",
  "médico de cabecera", "medicina general sin turno", "resfrío", "sin turno", "tos", "médico clínico"];
const SERV = [
  { id: "guardia-emergencias-pinamar", nombre: "Guardia", categoria: "consultorios", centro: "hospital-pinamar",
    modo: "walkin", cluster: "clinica", horario: "Las 24 horas, todos los días",
    palabras: ["algo trabado en la garganta", "fiebre con confusión", "garganta cerrada", "dolor de pecho persistente",
      "no puede hablar por falta de aire", "tomé pastillas para matarme"] },
  { id: "cesacion-tabaquica-ostende", nombre: "Grupo Cesación tabáquica", categoria: "grupos",
    centro: "caps-integral-ostende", modo: "walkin", cluster: "clinica", horario: "Martes de 12:30 a 13:30 h",
    palabras: ["adulto", "cesación tabáquica", "chequeo", "clínica médica", "clínico", "consulta médica",
      "dolor abdominal", "dolor de pecho", "dejar de fumar", "médico clínico", "tabaco", "tabaquismo"] },
  { id: "geriatria-hospital", nombre: "Geriatría", categoria: "especialidades", centro: "hospital-pinamar",
    modo: "solicitud_con_orden", edad: { min: 60, max: null }, horario: "Con turno, según agenda",
    palabras: ["adultos mayores", "tercera edad", "caídas", "memoria", "personas mayores"] },
  { id: "otorrino-hospital", nombre: "Otorrinolaringología", categoria: "especialidades", centro: "hospital-pinamar",
    modo: "solicitud_con_orden", horario: "Jueves de 7 a 8:30 h", palabras: ["anginas", "dolor de oído", "garganta", "otorrino"] },
  { id: "radiografia-hospital", nombre: "Radiografía", categoria: "estudios", centro: "hospital-pinamar",
    modo: "solicitud", horario: "Lunes a viernes de 8 a 11 h",
    palabras: ["diagnóstico por imágenes", "estudio por imágenes", "placa", "rayos x"] },
  { id: "medicina-general-valeria", nombre: "Medicina general", categoria: "consultorios", centro: "caps-valeria",
    modo: "solicitud", cluster: "clinica", horario: "Martes de 8 a 12 h; Jueves de 8 a 12 h",
    palabras: CLINICA.concat(["pediatra", "fiebre infantil", "niño", "embarazo"]) },
  { id: "generalista-demanda-espontanea", nombre: "Generalista - Demanda espontánea", categoria: "consultorios",
    centro: "centro-cultural-de-ostende", modo: "walkin", cluster: "clinica", horario: "",
    palabras: CLINICA.concat(["centro cultural"]) },
  { id: "medicina-general-demanda-espontanea", nombre: "Medicina general - Demanda espontánea", categoria: "consultorios",
    centro: "diabetpin", modo: "walkin", cluster: "clinica", horario: "", palabras: CLINICA },
  { id: "nino-enfermo-valeria", nombre: "Pediatría: niño enfermo", categoria: "consultorios", centro: "caps-valeria",
    modo: "walkin", cluster: "pediatria", edad: { min: null, max: 14 }, horario: "Lunes de 8 a 12 h; Viernes de 12:30 a 15 h",
    palabras: NINO },
  { id: "nino-enfermo-ostende", nombre: "Pediatría: niño enfermo", categoria: "consultorios", centro: "caps-ostende",
    modo: "walkin", cluster: "pediatria", edad: { min: null, max: 14 }, horario: "Martes de 14 a 17 h; Jueves de 9 a 12 h",
    palabras: NINO },
  { id: "consultorio-nino-enfermo-pinamar", nombre: "Consultorio niño enfermo", categoria: "especialidades",
    centro: "caps-pinamar", modo: "walkin", cluster: "pediatria", edad: { min: null, max: 14 }, horario: "Lunes de 8 a 11 h",
    palabras: NINO },
];
const CAT = { lang: "es", SERV, LINKS: [], CENT };
const C2 = "Me duele mucho la garganta y tengo fiebre hace dos días, quiero que me vea un médico de adultos lo antes posible sin turno y puedo ir a cualquier centro porque tengo moto";
const C2B = "Médico de adultos sin turno lo antes posible en cualquier centro por dolor de garganta y fiebre";
const ADULTOS = ["svc:generalista-demanda-espontanea", "svc:medicina-general-demanda-espontanea"];
const CHICOS = ["svc:nino-enfermo-valeria", "svc:nino-enfermo-ostende", "svc:consultorio-nino-enfermo-pinamar"];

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

test("J1: «un médico de adultos» names no destination", () => {
  globalThis.document = { documentElement: { lang: "es" } };
  assert.deepEqual(S.derivacionDe(S.norm(C2), "es").destino, []);
  assert.deepEqual(S.derivacionDe(S.norm("quiero que me vea un medico de adultos"), "es").destino, []);
  // the age group is not a word of the shortened search either
  assert.doesNotMatch(String(reducida(C2)), /adult/, String(reducida(C2)));
});

test("J1: the c2 sentence lists the adults' general-medicine walk-ins, not the smoking group alone", () => {
  const filas = inicio(CAT, C2);
  ADULTOS.forEach((id) => assert.ok(filas.indexOf(id) !== -1, id + " — " + filas.join(" ")));
  assert.notEqual(filas[0], "svc:cesacion-tabaquica-ostende", filas.join(" "));
});

test("J1: a doctor's «de» still names what it names («médico de cabecera», «médico de los pulmones»)", () => {
  globalThis.document = { documentElement: { lang: "es" } };
  assert.deepEqual(S.derivacionDe(S.norm("necesito que me vea un medico de cabecera"), "es").destino, ["cabecera"]);
  assert.deepEqual(S.derivacionDe(S.norm("quiero que me vea un medico de los pulmones"), "es").destino, ["pulmones"]);
});

test("J2: «por» is no word of the search, and the retry lists adults' general medicine before the children's rows", () => {
  const red = String(reducida(C2B));
  assert.doesNotMatch(" " + red + " ", / por /, red);
  const filas = inicio(CAT, C2B);
  ADULTOS.forEach((id) => assert.ok(filas.indexOf(id) !== -1, id + " — " + filas.join(" ")));
  const primerAdulto = Math.min(...ADULTOS.map((id) => filas.indexOf(id)));
  CHICOS.filter((id) => filas.indexOf(id) !== -1).forEach((id) =>
    assert.ok(filas.indexOf(id) > primerAdulto, id + " before the adults — " + filas.join(" ")));
});

test("J2: a phrase with «por» still finds its row («estudio por imágenes»)", () => {
  globalThis.document = { documentElement: { lang: "es" } };
  const campo = (s) => ({ principal: [s.nombre], resto: s.palabras || [], enteras: s.palabras || [] });
  assert.ok(S.buscar(SERV, S.norm("estudio por imágenes"), campo).some((s) => s.id === "radiografia-hospital"));
});
