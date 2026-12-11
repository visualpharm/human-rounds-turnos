/* usability-round42-search.test.mjs — usability round 42, home search.

   F1 (c3): «nos peleamos todo el día con mi nieto adolescente y queremos
   ayuda para la familia sin turno» listed the teen and children's rows and
   never «Fortalecimiento familiar». Two causes: «adolescente» shared no row
   with the family service, whose words say «adolescencia» (no stem joined
   -ente and -encia), so the largest group the words make together was «ayuda
   familia» — Trabajo Social alone; and, once found, porEdad put the family
   service (an adults' row, from 18) after the children's rows its cluster
   brought only because the sentence names a teenager. Rule: the age words
   narrow the age, they never push the service the words found behind rows
   the words did not find — unless the row brought is the children's version
   of it (a word of its name in common).

   F2 (c4): «necesito un médico de cabecera para que me pida análisis de
   rutina y me controle la presión» showed the Telemedicina link alone. The
   word «médico» says no service, so the cue «necesito un médico de
   cabecera» pointed at nothing and the pair of words with the fewest rows
   («análisis presión»: the link) stood for the sentence. Rule: after a
   referral cue, the doctor word followed by «de» and a word that names a
   service asks for that word («médico de cabecera» → «cabecera»).

   Rows: Pinamar's own catalog (the pack, 2026-12-04), the rows the sentences
   touch, their words as served.

   Run:  node --test tests/usability-round42-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const CENT = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  { slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  { slug: "caps-integral-ostende", name: "Centro de Salud Integral de Ostende", address: "Esparza y Pueyrredón, Ostende" },
  { slug: "caps-valeria", name: "CAPS Valeria del Mar", address: "Espora 1450" },
  { slug: "caps-pinamar", name: "CAPS Pinamar", address: "Del Tuyú 600" },
];
const fila = (id, nombre, centro, modo, cluster, edad, horario, palabras, categoria) =>
  ({ id, nombre, categoria: categoria || "consultorios", centro, modo, cluster, edad, horario, palabras });
const MG = ["apto físico", "certificado", "chequeo", "clínica", "clínica médica", "clínico", "control",
  "control de salud", "diabetes", "dolor", "generalista", "hipertensión", "medicina familiar", "médica", "médico",
  "médico de cabecera", "presión", "presión alta", "receta", "renovación de receta", "resfrío", "sin turno", "tos",
  "vacunas", "médico clínico", "colesterol", "colesterol alto"];
const LAB = ["análisis", "análisis clínicos", "análisis de sangre", "colesterol", "estudios", "extracciones de laboratorio",
  "extracción", "glucosa", "hemograma", "laboratorio", "orina", "rutina de laboratorio", "sangre", "tsh"];
const SERV = [
  fila("fortalecimiento-familiar-ostende", "Fortalecimiento familiar", "caps-integral-ostende", "walkin", "salud-mental",
    { min: 18, max: null }, "Viernes de 8 a 10:30 h",
    ["acompañamiento familiar", "adolescencia", "apoyo a familias", "bienestar familiar", "comunicación familiar",
      "convivencia", "crianza", "familia", "fortalecimiento familiar", "habilidades parentales", "infancia",
      "parentalidad", "resolución de conflictos", "taller familiar", "vínculos familiares"], "grupos"),
  fila("adolescentes-ostende", "Grupo Adolescentes", "caps-ostende", "walkin", "salud-mental", { min: 14, max: 19 },
    "Martes de 15:30 a 17 h",
    ["adolescencia", "adolescentes", "autoestima", "cambios en la adolescencia", "consejería adolescente",
      "espacio para adolescentes", "jóvenes", "pubertad", "salud adolescente", "salud mental adolescente", "vínculos"],
    "grupos"),
  fila("trabajo-social-ostende", "Trabajo Social", "caps-ostende", "walkin", "clinica", { min: null, max: null },
    "Martes y viernes por la mañana",
    ["acompañamiento social", "apoyo comunitario", "asistente social", "ayuda social", "intervención familiar",
      "orientación social", "redes de cuidado", "trabajador social", "trabajo social"]),
  fila("admision-psicologia-infantil-valeria", "Admisión Psicología Infantil / Desarrollo Infantil", "caps-valeria",
    "walkin_con_orden", "salud-mental", { min: null, max: 14 }, "",
    ["admisión", "conducta infantil", "desarrollo infantil", "niños", "orientación a familias", "psicología infantil",
      "psicólogo infantil", "salud mental infantil"], "especialidades"),
  fila("psicologia-infantil-ostende", "Psicología Infantil (Admisión)", "caps-ostende", "walkin_con_orden",
    "salud-mental", { min: null, max: 14 }, "",
    ["conducta infantil", "orientación a familias", "problemas de conducta", "psicología infantil", "terapia para niños"],
    "especialidades"),
  fila("psiquiatria-infantil-valeria", "Psiquiatría infantil", "caps-valeria", "solicitud_con_orden", "salud-mental",
    { min: null, max: 15 }, "", ["adolescentes", "psiquiatra infantil", "psiquiatría infantil"], "especialidades"),
  fila("medicina-general-ostende", "Medicina general", "caps-ostende", "solicitud", "clinica", { min: null, max: null },
    "Jueves de 16 a 20 h; Lunes de 16 a 18 h", MG),
  fila("medicina-general-pinamar", "Medicina general", "caps-pinamar", "solicitud", "clinica", { min: null, max: null },
    "Lunes de 8 a 12 h; Martes de 8 a 12 h", MG),
  fila("medicina-general-valeria", "Medicina general", "caps-valeria", "solicitud", "clinica", { min: null, max: null },
    "Miércoles de 8 a 12 h", MG),
  fila("extracciones-ostende", "Extracciones de laboratorio", "caps-ostende", "walkin_con_orden", "diagnostico",
    { min: null, max: null }, "Martes a las 7 h", LAB, "estudios"),
  fila("laboratorio-hospital", "Laboratorio y extracciones", "hospital-pinamar", "walkin_con_orden", "diagnostico",
    { min: null, max: null }, "Lunes a viernes a las 6:15 h", LAB.concat(["resultados de laboratorio"]), "estudios"),
];
const LINKS = [{ id: "telemedicina", nombre: "Telemedicina", href: "/telemedicine", slug_centro: "",
  palabras: ["telemedicina", "videoconsulta", "consulta virtual", "médico online", "fiebre", "tos", "receta",
    "dolor de cabeza", "control de presión", "presión alta sin síntomas", "resultados de análisis"] }];
const CAT = { lang: "es", SERV, LINKS, CENT };
const C3 = "nos peleamos todo el día con mi nieto adolescente y queremos ayuda para la familia sin turno";
const C4 = "necesito un médico de cabecera para que me pida análisis de rutina y me controle la presión";
const servicios = (filas) => filas.filter((x) => x.startsWith("svc:")).map((x) => x.slice(4));

test("F1: the c3 sentence lists the family service among the first rows", () => {
  const svs = servicios(inicio(CAT, C3));
  const i = svs.indexOf("fortalecimiento-familiar-ostende");
  assert.ok(i !== -1 && i <= 1, svs.join(" | "));
});

test("F1: «adolescente» and «adolescencia» are one word", () => {
  const a = S.variantes("adolescente", "es"), b = S.variantes("adolescencia", "es");
  assert.ok(a.some((v) => "adolescencia".startsWith(v) && v.length >= 8), a.join(","));
  assert.ok(b.some((v) => "adolescente".startsWith(v) && v.length >= 8), b.join(","));
  // a short root keeps its own words: «diente», «gente», «urgente»
  for (const w of ["diente", "gente", "urgente"]) {
    assert.ok(!S.variantes(w, "es").some((v) => /enc$/.test(v)), w);
  }
});

test("F1: an adults' row the words found stays before the children's rows only the age brought", () => {
  const name = (r) => r.nombre;
  const familia = { nombre: "Fortalecimiento familiar", edad: { min: 18 } };
  const psico = { nombre: "Psicología Infantil", edad: { max: 14 } };
  const pedago = { nombre: "Psicopedagogía", edad: { max: 14 } };
  const q = "problemas en la familia con mi hijo de 12 años";
  assert.deepEqual(S.porEdad([familia, psico, pedago], q, name, "es", [familia]).map(name),
    ["Fortalecimiento familiar", "Psicología Infantil", "Psicopedagogía"]);
  // the children's version of the row found still goes first
  const adultos = { nombre: "Psiquiatría adultos", edad: { min: 16 } };
  const infantil = { nombre: "Psiquiatría infantil", edad: { max: 15 } };
  assert.deepEqual(S.porEdad([adultos, infantil], "psiquiatra para mi hijo", name, "es", [adultos]).map(name),
    ["Psiquiatría infantil", "Psiquiatría adultos"]);
  // a found row that is not an adults' one: the children's row first, as always
  const odonto = { nombre: "Odontología general" };
  const pedia = { nombre: "Odontopediatría", edad: { max: 14 } };
  assert.deepEqual(S.porEdad([odonto, pedia], "me duele la muela a mi hijo", name, "es", [odonto]).map(name),
    ["Odontopediatría", "Odontología general"]);
  // without the rows found: the order of always
  assert.deepEqual(S.porEdad([familia, psico], q, name, "es").map(name), ["Psicología Infantil", "Fortalecimiento familiar"]);
});

test("F2: the c4 sentence lists Medicina general first, not the Telemedicina link alone", () => {
  const filas = inicio(CAT, C4);
  const svs = servicios(filas);
  assert.ok(svs.length >= 1, filas.join(" | "));
  assert.ok(svs[0].startsWith("medicina-general-"), filas.join(" | "));
});

test("F2: «médico de X» after a cue asks for X; «médico» alone or «médico de mi hijo» asks for nothing", () => {
  assert.deepEqual(S.derivacionDe(S.norm(C4), "es").destino, ["cabecera"]);
  assert.deepEqual(S.derivacionDe(S.norm("necesito un médico de familia para mi papá"), "es").destino, ["familia"]);
  assert.deepEqual(S.derivacionDe(S.norm("necesito un médico urgente"), "es").destino, []);
  assert.deepEqual(S.derivacionDe(S.norm("quiero turno con el médico de mi hijo"), "es").destino, []);
});
