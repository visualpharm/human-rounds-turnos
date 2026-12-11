/* usability-round36-search.test.mjs — usability round 36, J9 (c4): a woman
   seven weeks pregnant, with no paper and no order, typed «estoy embarazada,
   primer control con obstetra en el hospital» and the home search listed only
   «Ecografía obstétrica», an exam that needs an order. Obstetricia at the
   hospital, which needs none and is what she asked for, was not there: its
   words hold everything she typed but «primer», which the ultrasound holds in
   its «primer trimestre». And «estoy embarazada» ranked both ultrasounds above
   Obstetricia on their hours of attention alone.

   Two rules, no word of any list (the catalog's own words, names and modes):
     - in a sentence, a word that sits only in the description of the rows
       found never hides a row whose NAME another word of the sentence starts
       (Search.sinPalabraSuelta, called by templates/index.html);
     - among rows of one score, the one asked for without an order leads the
       one that needs it (Search.buscar).
   Rows: the Pinamar catalog's own (/api/services, 2026-12-04), search fields.

   Run:  node --test tests/usability-round36-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const SERV = [
  {"id": "ecografia-obstetrica-hospital", "nombre": "Ecografía obstétrica", "categoria": "estudios", "centro": "hospital-pinamar", "modo": "solicitud_con_orden", "horas": 201.2, "palabras": ["bienestar fetal", "control del embarazo", "control prenatal", "crecimiento fetal", "ecografía de embarazo", "ecografía gestacional", "ecografía morfológica", "embarazada", "embarazo", "primer trimestre", "segundo trimestre", "tercer trimestre", "translucencia nucal"]},
  {"id": "ecografia-obstetrica-valeria", "nombre": "Ecografía obstétrica", "categoria": "estudios", "centro": "caps-valeria", "modo": "walkin_con_orden", "horas": 44.0, "palabras": ["bienestar fetal", "control del embarazo", "control prenatal", "crecimiento fetal", "ecografía del bebé", "ecografía embarazo", "ecografía gestacional", "ecografía morfológica", "ecografía obstétrica", "ecografía prenatal", "embarazada", "embarazo", "primer trimestre", "segundo trimestre", "tercer trimestre", "translucencia nucal"]},
  {"id": "obstetricia-hospital", "nombre": "Obstetricia", "categoria": "consultorios", "centro": "hospital-pinamar", "modo": "solicitud", "horas": 46.2, "palabras": ["carnet perinatal", "control prenatal", "embarazada", "embarazo", "lactancia", "monitoreo fetal", "obstetra", "partera", "parto", "preparto", "puerperio"]},
  {"id": "obstetricia-ostende", "nombre": "Obstetricia", "categoria": "consultorios", "centro": "caps-ostende", "modo": "solicitud_con_orden", "horas": 26.5, "palabras": ["carnet perinatal", "control prenatal", "embarazada", "embarazo", "lactancia", "monitoreo fetal", "obstetra", "obstetricia", "partera", "parto", "preparto", "puerperio"]},
  {"id": "obstetricia-valeria", "nombre": "Obstetricia", "categoria": "consultorios", "centro": "caps-valeria", "modo": "solicitud_con_orden", "horas": 44.0, "palabras": ["carnet perinatal", "control prenatal", "embarazada", "embarazo", "lactancia", "monitoreo fetal", "obstetra", "obstetricia", "partera", "parto", "preparto", "puerperio"]},
  {"id": "curso-acompanamiento-embarazo-valeria", "nombre": "Curso acompañamiento embarazo", "categoria": "grupos", "centro": "caps-valeria", "modo": "walkin", "horas": 33.3, "palabras": ["clases de parto", "control prenatal", "curso de parto", "embarazada", "embarazo", "lactancia", "maternidad", "monitoreo fetal", "obstetricia", "parto", "preparación para el parto", "prepararse para el parto", "preparto", "puerperio"]},
  {"id": "ginecologia-pinamar", "nombre": "Ginecología", "categoria": "especialidades", "centro": "hospital-pinamar", "modo": "solicitud", "horas": 46.2, "palabras": ["anticoncepción", "anticonceptivos", "citología cervical", "climaterio", "colocación de diu", "control ginecológico", "diu", "dolor pélvico", "embarazo", "extracción de diu", "flujo vaginal", "ginecología", "hpv", "ile", "implante", "interrupción del embarazo", "inyectable", "ive", "menopausia", "menstruación", "miomas", "pap", "papanicolaou", "papanicolau", "pastillas anticonceptivas", "preservativos", "quiste de ovario", "salud sexual", "sangrado vaginal", "vph"]},
];
const CENT = {
  "hospital-pinamar": { name: "Hospital de Pinamar", address: "Av. Shaw 255" },
  "caps-ostende": { name: "CAPS Ostende", address: "Misiones y Av. del Parque" },
  "caps-valeria": { name: "CAPS Valeria del Mar", address: "Espora 1351" },
};
// templates/index.html: campoServicio
const campoServicio = (s) => {
  const c = CENT[s.centro] || {};
  return { principal: [s.nombre], resto: [s.categoria, c.name, c.address, s.sede, s.horario].concat(s.palabras || []),
           enteras: s.palabras || [], excluidas: s.palabras_excluidas || [] };
};
// templates/index.html: renderResultados' direct search, then the word that hides a named row
function home(q) {
  q = S.norm(q);
  let rows = S.buscar(SERV, q, campoServicio, "es");
  const sin = rows.length && S.sinPalabraSuelta ? S.sinPalabraSuelta(SERV, q, campoServicio, "es") : null;
  if (sin) rows = S.buscar(SERV, sin, campoServicio, "es");
  return rows.map((r) => r.id);
}

test("J9: the pregnant woman's sentence finds Obstetricia at the hospital first", () => {
  const out = home("estoy embarazada, primer control con obstetra en el hospital");
  assert.equal(out[0], "obstetricia-hospital", out.join(" | "));
  // the ultrasound stays, after it
  assert.ok(out.includes("ecografia-obstetrica-hospital"), out.join(" | "));
});

test("J9: «estoy embarazada» lists the consult asked for without an order before the exams that need one", () => {
  const out = home("estoy embarazada");
  assert.equal(out[0], "obstetricia-hospital", out.join(" | "));
  assert.ok(out.indexOf("obstetricia-hospital") < out.indexOf("ecografia-obstetrica-hospital"), out.join(" | "));
});

test("J9 guard: the exam named whole is never dropped for the consult", () => {
  assert.equal(home("ecografía obstétrica en el hospital")[0], "ecografia-obstetrica-hospital");
  assert.equal(home("ecografía obstétrica")[0], "ecografia-obstetrica-hospital");
});

test("J9 guard: a word in the name of what was found is never the one dropped", () => {
  // «ecografía» names the ultrasound: Obstetricia, which lacks it, does not come back
  assert.equal(S.sinPalabraSuelta(SERV, "ecografia obstetrica hospital", campoServicio, "es"), null);
  // two words or fewer read as typed
  assert.equal(S.sinPalabraSuelta(SERV, "primer obstetra", campoServicio, "es"), null);
});

test("J9: the home page runs the same rule", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(html, /Search\.sinPalabraSuelta\(SERV,/);
});

/* J12 (c3): a father whose son's face swelled typed «guardia odontológica» and
   got only «Odontología - Urgencias», open half an hour on some mornings; the
   hospital's «Guardia», open 24 hours, came only when he typed «guardia»
   alone. A word of the sentence whose own first row is a walk-in open round
   the clock (the catalog's `horario`, read by todoElDia) brings that service
   after the rows the sentence found (Search.conGuardia). Rows: the Pinamar
   catalog's own (/api/services, 2026-12-04), the Guardia's keywords cut to a
   few. */
const SERV12 = [
  {"id": "guardia-emergencias-pinamar", "nombre": "Guardia", "categoria": "consultorios", "centro": "hospital-pinamar", "modo": "walkin", "horas": 14.5, "horario": "Las 24 horas, todos los días", "palabras": ["ahogamiento", "dolor de pecho persistente", "fiebre con confusión", "herida profunda", "me corté", "no puede respirar", "quemadura extensa", "sangrado que no para"]},
  {"id": "odontologia-urgencias-valeria", "nombre": "Odontología - Urgencias", "categoria": "especialidades", "centro": "caps-valeria", "modo": "walkin", "horas": 0.0, "horario": "Lunes de 11:30 a 12 h; Lunes de 16:30 a 17 h; Martes de 11:30 a 12 h; Martes de 16:30 a 17 h; Miércoles de 11:30 a 12 h; Jueves de 11:30 a 12 h", "palabras": ["absceso dental", "caries", "dentista", "diente", "dolor dental", "extracción dental", "flemón", "guardia odontológica", "muela", "odontología", "odontología demanda espontánea"]},
  {"id": "odontologia-valeria", "nombre": "Odontología", "categoria": "consultorios", "centro": "caps-valeria", "modo": "walkin", "horas": 0.0, "horario": "Lunes de 8 a 11:30 h; Lunes de 13 a 16:30 h; Martes de 8 a 11:30 h (odontopediatría); Martes de 13 a 16:30 h; Miércoles de 8 a 11:30 h; Jueves de 8 a 11:30 h; Viernes de 13 a 17 h", "palabras": ["absceso dental", "arreglo de dientes", "caries", "dentista", "diente", "dolor de muelas", "dolor dental", "empaste", "encías", "muela", "odontología", "odontología demanda espontánea", "odontopediatría", "sin turno"]},
  {"id": "nino-enfermo-valeria", "nombre": "Pediatría: niño enfermo", "categoria": "consultorios", "centro": "caps-valeria", "modo": "walkin", "horas": 12.0, "edad": {"min": null, "max": 14}, "horario": "Lunes de 8 a 12 h; Viernes de 12:30 a 15 h", "palabras": ["bebé con fiebre", "dolor de garganta", "fiebre", "guardia pediátrica", "niño enfermo", "pediatra", "pediatría", "tos", "urgencia pediátrica"]},
];
const home12 = (q) => {
  q = S.norm(q);
  const rows = S.buscar(SERV12, q, campoServicio, "es");
  return (S.conGuardia ? S.conGuardia(rows, SERV12, q, campoServicio, "es") : rows).map((r) => r.id);
};

test("J12: «guardia odontológica» lists the dental urgencies, then the 24-hour Guardia", () => {
  assert.deepEqual(home12("guardia odontológica"), ["odontologia-urgencias-valeria", "guardia-emergencias-pinamar"]);
});

test("J12: «urgencia dental» and «emergencia con una muela» bring the Guardia too", () => {
  for (const q of ["urgencia dental", "emergencia con una muela"]) {
    const out = home12(q);
    assert.ok(out.length >= 2 && out[0] !== "guardia-emergencias-pinamar", q + " => " + out.join(" | "));
    assert.equal(out[out.length - 1], "guardia-emergencias-pinamar", q + " => " + out.join(" | "));
  }
});

test("J12 guard: a sentence with no word whose first row is the Guardia stays as found", () => {
  for (const q of ["dolor de muela", "odontología", "dentista para mi hijo", "guardia"]) {
    const rows = S.buscar(SERV12, S.norm(q), campoServicio, "es");
    assert.deepEqual(home12(q), rows.map((r) => r.id), q);
  }
});

test("J12: the home page runs the same rule", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(html, /Search\.conGuardia\(svs, SERV,/);
});
