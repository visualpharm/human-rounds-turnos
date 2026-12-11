/* search-whole-entry.test.mjs — the row that IS what was typed leads the rows
   that only say it (usability study 2026-12-02, round 26, J4 and J5).

   J4 (Portuguese on the demo): «urgência corte na mão» listed two dental
   urgency rows and two walk-in rows above the emergency room, and «cortei a
   mão e não para de sangrar» found nothing. J5 (Spanish): a sports
   certificate for a son listed the adults' rows among the children's.

   Run:  node --test tests/search-whole-entry.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as B from "../static/platform/search.mjs";

// the home's own shape (templates/index.html, campoServicio)
const campos = (r) => ({ principal: [r.nombre],
                         resto: [r.categoria, r.horario].concat(r.palabras || []),
                         enteras: r.palabras || [] });
const nombres = (rows, q, lang) => B.buscar(rows, q, campos, lang).map((r) => r.nombre);

// One emergency room, a walk-in clinic, a dental and a children's urgency —
// as each generated language of the demo names them. The words of each row
// are the translated `palabras`; the emergency room has no hours of its own
// (open round the clock), so popularity alone never puts it first.
const CASOS = [
  { lang: "pt", q: ["urgência", "urgencia", "emergência"], guardia: "Pronto-Socorro",
    rows: [
      { nombre: "Urgências odontológicas", horas: 40, palabras: ["urgência odontológica", "dor de dente"] },
      { nombre: "Demanda espontânea", horas: 40, palabras: ["demanda espontânea", "urgência leve", "pronto-socorro"] },
      { nombre: "Consulta espontânea de pronto-socorro pediátrico", horas: 0, palabras: ["urgência pediátrica", "emergência pediátrica"] },
      { nombre: "Pronto-Socorro", horas: 0, palabras: ["pronto-socorro do hospital", "urgência", "urgências", "emergência", "emergências"] },
    ] },
  { lang: "fr", q: ["urgence", "urgences"], guardia: "Urgences",
    rows: [
      { nombre: "Urgences odontologiques", horas: 40, palabras: ["urgence odontologique", "mal de dent"] },
      { nombre: "Consultation sans rendez-vous", horas: 40, palabras: ["urgence légère", "garde"] },
      { nombre: "Urgences", horas: 0, palabras: ["urgences de l'hôpital", "urgence", "accident"] },
    ] },
  { lang: "it", q: ["urgenza", "emergenza"], guardia: "Pronto Soccorso",
    rows: [
      { nombre: "Urgenze odontoiatriche", horas: 40, palabras: ["urgenza odontoiatrica", "emergenza odontoiatrica"] },
      { nombre: "Accesso diretto", horas: 40, palabras: ["urgenza lieve", "guardia medica"] },
      { nombre: "Pronto Soccorso", horas: 0, palabras: ["urgenza", "urgenze", "emergenza", "emergenze"] },
    ] },
  { lang: "de", q: ["Notfall"], guardia: "Notaufnahme",
    rows: [
      { nombre: "Notfall Zahnmedizin", horas: 40, palabras: ["Zahnärztlicher Notfall", "Zahnschmerzen"] },
      { nombre: "Akutsprechstunde ohne Termin", horas: 40, palabras: ["leichter Notfall"] },
      { nombre: "Notaufnahme", horas: 0, palabras: ["Notfall", "Notfälle", "Unfall"] },
    ] },
];

// A name that says the word still outranks a search word (the tiers of
// 2026-07-16): «Urgências odontológicas» stays above. Among the rows that
// have the word only in their search words, the one whose word is the whole
// query — the emergency room — leads the walk-in clinic and the children's
// urgency, whatever their hours.
for (const c of CASOS) {
  test("the word for an emergency lists the emergency room above the rows that only mention it (" + c.lang + ")", () => {
    for (const q of c.q) {
      const out = nombres(c.rows, q, c.lang === "pt" ? "pt" : "es");
      const g = out.indexOf(c.guardia);
      assert.notEqual(g, -1, c.lang + " «" + q + "»: " + out.join(" | "));
      c.rows.forEach((r) => {
        const i = out.indexOf(r.nombre);
        if (r.nombre === c.guardia || i === -1) return;
        const enNombre = B.buscar([{ nombre: r.nombre }], q, campos, c.lang === "pt" ? "pt" : "es").length > 0;
        if (!enNombre) assert.ok(g < i, c.lang + " «" + q + "»: " + out.join(" | "));
      });
    }
  });
}

test("a name that is the word leads the names that start with it: «urgence» → «Urgences»", () => {
  const fr = CASOS.find((c) => c.lang === "fr");
  for (const q of fr.q) assert.equal(nombres(fr.rows, q, "es")[0], "Urgences", q);
});

test("a search word that is the whole query never outranks a name that says it", () => {
  const rows = [
    { nombre: "Geriatría", horas: 60, palabras: ["caídas"] },
    { nombre: "Prevención de caídas", horas: 1, palabras: ["riesgo de caídas"] },
    { nombre: "Dermatología", horas: 90, palabras: ["caída del cabello"] },
  ];
  assert.deepEqual(nombres(rows, "caídas", "es"), ["Prevención de caídas", "Geriatría", "Dermatología"]);
});

test("the name that is the whole query leads a name that only starts with it", () => {
  const rows = [
    { nombre: "Cardiología infantil", horas: 60 },
    { nombre: "Cardiología", horas: 10 },
    { nombre: "Guardia pediátrica", horas: 30 },
    { nombre: "Guardia", horas: 0, palabras: ["urgencias"] },
  ];
  assert.deepEqual(nombres(rows, "cardiologo", "es"), ["Cardiología", "Cardiología infantil"]);
  assert.deepEqual(nombres(rows, "guardia", "es"), ["Guardia", "Guardia pediátrica"]);
  // «urgencia» is the emergency room in Spanish (IRREGULARES_ES)
  assert.equal(nombres(rows, "urgencia", "es")[0], "Guardia");
});

test("a curated word that is the whole query leads; a category or a timetable never does", () => {
  const rows = [
    { nombre: "Odontología general", categoria: "Odontología", horas: 40 },
    { nombre: "Odontopediatría", categoria: "Odontología", horas: 5 },
    { nombre: "Prótesis", categoria: "Odontología", horas: 1, palabras: ["dentadura"] },
  ];
  // the category is every row's: the order of always (name first, then hours)
  assert.deepEqual(nombres(rows, "odontología", "es"), ["Odontología general", "Odontopediatría", "Prótesis"]);
  const dos = [
    { nombre: "Dolor crónico", horas: 40, palabras: ["dolor"] },
    { nombre: "Urgencias odontológicas", horas: 1, palabras: ["dolor de muela"] },
  ];
  // several words, in any order, the filler apart
  assert.equal(nombres(dos, "dolor de muela", "es")[0], "Urgencias odontológicas");
  assert.equal(nombres(dos, "muela dolor", "es")[0], "Urgencias odontológicas");
  // a caller that names no curated words keeps the order of always
  const sin = (r) => ({ principal: [r.nombre], resto: r.palabras || [] });
  assert.deepEqual(B.buscar(dos, "dolor de muela", sin, "es").map((r) => r.nombre), ["Urgencias odontológicas"]);
  assert.deepEqual(B.buscar(dos, "dolor", sin, "es").map((r) => r.nombre), ["Dolor crónico", "Urgencias odontológicas"]);
});

test("a name typed with its hyphen, or without it, is the whole name", () => {
  const rows = [
    { nombre: "Consulta de pronto-socorro pediátrico", horas: 50 },
    { nombre: "Pronto-Socorro", horas: 0 },
  ];
  for (const q of ["pronto-socorro", "pronto socorro"]) {
    assert.equal(nombres(rows, q, "pt")[0], "Pronto-Socorro", q);
  }
});

test("the short name a name carries in parentheses is the whole name too", () => {
  const rows = [
    { nombre: "Ginecología y Obstetricia", horas: 60, palabras: ["ginecología", "obstetricia"] },
    { nombre: "Papanicolaou (PAP)", horas: 5, palabras: ["papanicolaou", "pap"] },
    { nombre: "Electrocardiograma (ECG)", horas: 1 },
    { nombre: "Cardiología", horas: 50, palabras: ["ecg", "electro"] },
  ];
  // «pap» reaches Ginecología through IRREGULARES_ES; the study named PAP is first
  assert.equal(nombres(rows, "pap", "es")[0], "Papanicolaou (PAP)");
  assert.equal(nombres(rows, "papanicolaou", "es")[0], "Papanicolaou (PAP)");
  assert.equal(nombres(rows, "ecg", "es")[0], "Electrocardiograma (ECG)");
});

// ---- the word of whoever asks is not the visitor's whole query --------------
// «en la cocina de un geriátrico me piden la libreta» keeps «libreta». The
// children's row has that word whole (the child's health booklet); the adults'
// row says «libreta sanitaria», the food handler's one, and attends more hours.
const LIBRETA = [
  { nombre: "Pediatría", horas: 10, palabras: ["libreta", "control del niño sano"] },
  { nombre: "Medicina general", horas: 60, palabras: ["libreta sanitaria", "certificado"] },
  { nombre: "Libreta", horas: 1, palabras: [] },
];
// what the home does with a sentence that finds nothing whole (index.html)
function frase(rows, q) {
  let out = B.buscar(rows, q, campos, "es");
  if (out.length) return out.map((r) => r.nombre);
  const contar = (x) => {
    const r = B.buscarConPuntaje(rows, x, campos, "es");
    return { n: r.length, tier: r.length ? r[0].score : null };
  };
  const corta = B.reducirQuery(q, contar, "es");
  const opts = B.pedidoDeOtro(q, "es") ? { ajena: true } : null;
  return corta ? B.buscar(rows, corta, campos, "es", opts).map((r) => r.nombre) : [];
}

test("a word kept of a sentence in which someone else asks leads no row by being its search word", () => {
  const dos = LIBRETA.slice(0, 2);
  // typed alone, it is the visitor's word: the row whose word it is leads
  assert.deepEqual(nombres(dos, "libreta", "es"), ["Pediatría", "Medicina general"]);
  assert.equal(B.pedidoDeOtro("libreta", "es"), false);
  // asked by a workplace: the order of always (hours of attention)
  for (const q of ["en la cocina de un geriatrico me piden la libreta",
                   "en el trabajo me piden la libreta", "me piden la libreta"]) {
    assert.equal(B.pedidoDeOtro(q, "es"), true, q);
    assert.deepEqual(frase(dos, q), ["Medicina general", "Pediatría"], q);
  }
  // the row whose NAME is the word still leads every other
  assert.equal(frase(LIBRETA, "en el trabajo me piden la libreta")[0], "Libreta");
});

test("a sentence that names no one else keeps the lead of the row whose search word it is", () => {
  const rows = [
    { nombre: "Pediatría", horas: 60, palabras: ["fiebre alta", "control"] },
    { nombre: "Consultorio niño enfermo", horas: 5, palabras: ["fiebre", "tos"] },
  ];
  assert.equal(B.pedidoDeOtro("los chicos tienen fiebre", "es"), false);
  assert.deepEqual(frase(rows, "los chicos tienen fiebre"), ["Consultorio niño enfermo", "Pediatría"]);
});

// ---- the example pack: the emergency room in a patient's own words ---------
const PACK = new URL("../packs/example-town/", import.meta.url);
const SERV = JSON.parse(readFileSync(new URL("servicios.json", PACK), "utf8")).servicios;
// what the home does with a sentence: whole, else its words that name something
function home(q) {
  let out = B.buscar(SERV, q, campos, "es");
  if (out.length) return out;
  const contar = (x) => {
    const r = B.buscarConPuntaje(SERV, x, campos, "es");
    return { n: r.length, tier: r.length ? r[0].score : null };
  };
  const corta = B.reducirQuery(q, contar, "es");
  return corta ? B.buscar(SERV, corta, campos, "es") : [];
}

test("example pack: a cut that keeps bleeding reaches the emergency room first", () => {
  for (const q of ["me corté la mano y no para de sangrar", "me corte el dedo y sangra mucho",
                   "corte profundo", "hemorragia", "no para de sangrar"]) {
    const out = home(q);
    assert.ok(out.length, "«" + q + "» finds something");
    assert.equal(out[0].id, "guardia-sampleton-hospital", "«" + q + "»: " + out.map((r) => r.id).join(", "));
  }
});

test("example pack: «urgencia» and «emergencia» list the emergency room above the dental and children's ones", () => {
  for (const q of ["urgencia", "urgencias", "emergencia", "urgencia corte en la mano"]) {
    const out = home(q);
    assert.equal(out[0] && out[0].id, "guardia-sampleton-hospital", "«" + q + "»: " + out.map((r) => r.id).join(", "));
  }
  // the words the translations are made from: the emergency room carries the
  // singular too, so a language with no Spanish plural still finds it whole
  const g = SERV.find((s) => s.id === "guardia-sampleton-hospital");
  for (const p of ["urgencia", "urgencias", "emergencia", "emergencias"]) assert.ok(g.palabras.includes(p), p);
  // blood tests and wound care keep their own words
  assert.notEqual(home("análisis de sangre")[0].id, "guardia-sampleton-hospital");
  assert.notEqual(home("curar una herida")[0].id, "guardia-sampleton-hospital");
});

// ---- J5: a child's sentence and the ages the rows carry ---------------------
test("a child's sentence puts a row that starts at 15 or later last", () => {
  const rows = [
    { nombre: "Clínica", edad: { min: 15 } },
    { nombre: "Medicina general" },
    { nombre: "Pediatría", edad: { max: 14 } },
    { nombre: "Anticoncepción", edad: { min: 13 } },
  ];
  const name = (r) => r.nombre;
  assert.deepEqual(B.porEdad(rows, "apto físico para mi hijo", name, "es").map(name),
    ["Pediatría", "Medicina general", "Anticoncepción", "Clínica"]);
  // an age said in the sentence: what ends before it goes last too
  const neo = rows.concat([{ nombre: "Neonatología", edad: { max: 1 } }]);
  assert.deepEqual(B.porEdad(neo, "apto físico para mi hijo de 9 años", name, "es").map(name),
    ["Pediatría", "Medicina general", "Anticoncepción", "Clínica", "Neonatología"]);
  // not about a child: the order of always
  assert.equal(B.porEdad(rows, "apto físico para el trabajo", name, "es"), rows);
});

test("the age that ranks the rows is the one that made the sentence a child's", () => {
  // the review: «8 meses» said it is a baby, then the first «N años» of the
  // sentence (the parent's) put every children's row last
  const rows = [
    { nombre: "Clínica", edad: { min: 15 } },
    { nombre: "Medicina general" },
    { nombre: "Pediatría", edad: { max: 14 } },
    { nombre: "Neonatología", edad: { max: 1 } },
  ];
  const name = (r) => r.nombre;
  // since usability round 27 a row that ends at 15 or before is a children's
  // row by its ages, so «Neonatología» stands with «Pediatría», not after
  // the rows for everybody
  assert.deepEqual(B.porEdad(rows, "mi bebé de 8 meses tiene fiebre, yo tengo 30 años", name, "es").map(name),
    ["Pediatría", "Neonatología", "Medicina general", "Clínica"]);
  // months are an age of 0 years: nothing that takes babies ends before it
  assert.deepEqual(B.porEdad(rows, "mi bebé de 8 meses tiene fiebre", name, "es").map(name),
    ["Pediatría", "Neonatología", "Medicina general", "Clínica"]);
  // how long is not how old, in either reading
  assert.deepEqual(B.porEdad(rows, "mi hijo de 9 años tose hace 2 meses", name, "es").map(name),
    ["Pediatría", "Medicina general", "Clínica", "Neonatología"]);
});

