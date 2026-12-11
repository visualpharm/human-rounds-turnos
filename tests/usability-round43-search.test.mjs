/* usability-round43-search.test.mjs — usability round 43, home search.

   J2 (demo, c6): «tengo que vacunar a mi perro contra la rabia» listed the
   Zoonosis link alone. The whole sentence finds no service, the link's words
   («perro», «rabia») find the link, and the shorter retry ran only when
   NOTHING was found — a link included — so the services the words name were
   never searched. Rule: a matching link never suppresses the service rows;
   the shorter retry runs when no service was found, and the link stays.

   J4 (pinamar, c4): «busco un medico de la familia en Valeria del Mar para un
   control general, a la tarde» listed «Medicina General - Anticoncepción»
   first. The weekday/time word «tarde» is searched without (sinTiempo), but
   its one-letter preposition «a» stayed and became the LAST word, which the
   matcher reads as a word still being typed: «a» started «Anticoncepción».
   Rule: the time word goes with the one letter that introduces it.

   J5 (demo, c5): «mi hija adolescente de 15 años … quiero un psicologo para
   ella» listed two adults' psychology rows before «Psicología infantil» (to
   15). deUnChico read a stated 15 as no child (`< 15`) while a children's
   row is one that ends at 15 (filaDeChicos, `<= 15`), so porEdad never ran.
   Rule: one boundary — an age a children's row still includes is a child's.

   Run:  node --test tests/usability-round43-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";

const servicios = (f) => f.filter((x) => x.startsWith("svc:"));

test("J2: a matching link does not hide the services the sentence's words name", () => {
  // the vaccine row with only its own words (before J3 gave it the patient's):
  // the rule is the search's, not the data's
  const cat = catalogo("es", (SERV) => {
    const v = SERV.find((s) => s.id === "antirrabica-zoonosis");
    v.palabras = ["antirrábica", "rabia", "vacuna"];
  });
  const f = inicio(cat, "tengo que vacunar a mi perro contra la rabia");
  const zoo = new Set(cat.SERV.filter((s) => s.centro === "sampleton-zoonosis").map((s) => "svc:" + s.id));
  assert.ok(servicios(f).length && servicios(f).every((x) => zoo.has(x)), f.join(","));
  // the link stays alongside
  assert.ok(f.includes("lnk:Zoonosis"), f.join(","));
});

test("J2+J3: on the demo the rabies vaccine is the first service for the sentence", () => {
  const f = inicio(catalogo("es"), "tengo que vacunar a mi perro contra la rabia");
  assert.equal(f[0], "svc:antirrabica-zoonosis", f.join(","));
});

test("J2: a link a sentence names alone still comes alone", () => {
  const f = inicio(catalogo("es"), "quiero donar sangre");
  assert.deepEqual(f.slice(0, 1), ["lnk:Donar sangre"], f.join(","));
});

// Pinamar's own rows the sentence touches (the pack, 2026-12-05), as served
const CENT = [{ slug: "caps-valeria", name: "CAPS Valeria del Mar", address: "Espora 1450" }];
const fila = (id, nombre, modo, categoria, edad, palabras) =>
  ({ id, nombre, categoria, centro: "caps-valeria", modo, cluster: "clinica", edad, horario: "", palabras });
const SERV = [
  fila("medicina-general-anticoncepcion-valeria", "Medicina General - Anticoncepción", "walkin", "especialidades",
    { min: 13, max: null },
    ["anticoncepción", "anticoncepción de emergencia", "anticonceptivos", "apto físico", "bebé", "certificado", "chequeo",
      "chip anticonceptivo", "clínica", "clínico", "colocación de diu", "condones", "consultorio anticoncepción", "control",
      "control niño sano", "crecimiento", "derivación", "desarrollo", "diabetes", "diu", "dolor", "dolor de garganta", "eco",
      "ecografía", "ecografía infantil", "embarazo", "fiebre", "fiebre infantil", "generalista", "gripe", "hipertensión", "ile",
      "implante", "implante subdérmico", "interrupción del embarazo", "inyectable", "ive", "ligadura de trompas", "medicación",
      "medicina general sin turno", "menstruación", "médica", "médico", "médico de cabecera", "métodos anticonceptivos", "niña",
      "niño", "orden de derivación", "pap", "papanicolaou", "papanicolau", "pastillas anticonceptivas", "pediatra",
      "planificación familiar", "presión alta", "receta", "renovación de receta", "resfrío", "salud sexual", "test de embarazo",
      "tos", "ultrasonido", "vacunas", "vasectomía"]),
  fila("medicina-general-valeria", "Medicina general", "solicitud", "consultorios", { min: null, max: null },
    ["anticoncepción", "anticonceptivos", "apto físico", "bebé", "certificado", "certificado de salud", "chequeo", "clínica",
      "clínica médica", "clínico", "consultorio anticoncepción", "control", "control de salud", "control niño sano",
      "crecimiento", "derivación", "desarrollo", "diabetes", "diu", "dolor", "dolor de garganta", "eco", "ecografía",
      "ecografía infantil", "embarazo", "fiebre", "fiebre infantil", "generalista", "ginecología", "gripe", "hipertensión", "ile",
      "implante", "interrupción del embarazo", "inyectable", "ive", "libreta sanitaria", "medicación", "medicina familiar",
      "medicina general sin turno", "menstruación", "médica", "médico", "médico de cabecera", "métodos anticonceptivos", "niña",
      "niño", "orden de derivación", "pap", "papanicolaou", "papanicolau", "pastillas anticonceptivas", "pediatra", "presión",
      "presión alta", "receta", "renovación de receta", "resfrío", "salud sexual", "tos", "ultrasonido", "vacunas",
      "médico clínico", "colesterol", "colesterol alto", "control del colesterol"]),
  fila("medicina-general-salud-de-la-mujer", "Medicina general - Salud de la mujer", "solicitud", "especialidades",
    { min: null, max: null },
    ["aborto", "aborto legal", "anticoncepción", "anticonceptivos", "apto físico", "certificado médico", "control de presión",
      "derivación", "diu", "dolor de garganta", "embarazo", "ginecología", "ile", "implante", "interrupción del embarazo",
      "interrupción voluntaria del embarazo", "inyectable", "ive", "medicina familiar", "menstruación", "misoprostol",
      "médico de cabecera", "orden de derivación", "pap", "papanicolaou", "papanicolau", "pastillas anticonceptivas",
      "preservativos", "renovación de receta", "salud sexual"]),
];
const PINAMAR = { lang: "es", SERV, LINKS: [], CENT };

test("J4: «médico de la familia … a la tarde» lists Medicina general first", () => {
  const q = "busco un medico de la familia en Valeria del Mar para un control general, a la tarde";
  const f = inicio(PINAMAR, q);
  assert.equal(f[0], "svc:medicina-general-valeria", f.join(","));
  // the time word goes with the letter that introduces it
  assert.equal(S.sinTiempo(S.norm(q), "es").split(" ").pop(), "general");
});

test("J4: the one letter before a time word goes with it, the other words stay", () => {
  assert.equal(S.sinTiempo(S.norm("pediatra a la tarde"), "es"), "pediatra");
  assert.equal(S.sinTiempo(S.norm("control de vitamina d a la mañana"), "es"), "control vitamina d");
  // a one-digit number is not a letter: it says how long
  assert.equal(S.sinTiempo(S.norm("fiebre hace 3 dias"), "es"), "fiebre 3");
});

test("J5: a girl of 15 gets the children's psychology before the adults'", () => {
  const q = "mi hija adolescente de 15 años esta muy angustiada hace un mes, llora seguido y no quiere ir al colegio, quiero un psicologo para ella";
  const f = servicios(inicio(catalogo("es"), q));
  const infantil = f.indexOf("svc:psicologia-infantil-maternity");
  assert.ok(infantil !== -1, f.join(","));
  for (const adulto of ["svc:psicologia-riverside-clinic", "svc:psicologia-lakeview-clinic"]) {
    if (f.includes(adulto)) assert.ok(infantil < f.indexOf(adulto), f.join(","));
  }
});

test("J5: the age a children's row still includes is a child's; one more is not", () => {
  assert.equal(S.deUnChico("mi hija de 15 años necesita un psicologo", "es"), true);
  assert.equal(S.deUnChico("mi hija de 16 años necesita un psicologo", "es"), false);
  assert.equal(S.deUnChico("my daughter is 15 years old", "en"), true);
});
