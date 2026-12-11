/* usability-round28-search.test.mjs — usability round 28 (2026-12-02), the search.
     J8:  a French sentence about a child's burn («mon fils Léo de 4 ans s'est
          brûlé le bras avec de l'eau bouillante…») showed «Monitoring fœtal»
          alone: «mon» opens «Monitoring», and the words of a French sentence
          that say nothing («mon», «s'est», «est», «avec») were read as words
          of a service. The filler of the visitor's own language gives way to
          any word that says what; and the demo's two guards know a burn.
     J9:  a child's sentence that finds the paediatric guard lists the general
          guard of the same center right after it.
     J21: the row at the center a sentence names goes before the same service
          at another center; a center the sentence refuses moves nothing.
   Run: node --test tests/usability-round28-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const pack = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8")).servicios;
const GUARDIA = "guardia-sampleton-hospital";
const PEDIATRICA = "guardia-pediatrica-hospital";
const nombre = (s) => s.nombre;
const todos = () => true;
const campos = (s) => ({ principal: [s.nombre], resto: [s.categoria, s.horario].concat(s.palabras || []),
                         enteras: s.palabras || [], excluidas: s.palabras_excluidas || [] });

// The home's own steps (templates/index.html, renderResultados) over `rows`:
// the whole sentence, else its words (reducirQuery), then the rows that come
// with what was found and the order a child's sentence gives them.
function hallar(rows, q0, lang) {
  const q = S.norm(q0);
  const b = (w) => S.buscar(rows, w, campos, lang);
  let svs = b(q);
  if (!svs.length) {
    const mas = {};
    const q3 = S.reducirQuery(q, (w) => {
      const x = b(w);
      const top = x.length ? S.buscarConPuntaje(rows, w, campos, lang)[0] : null;
      return { n: x.length, tier: top ? top.score : null, filas: x };
    }, lang, mas);
    svs = q3 ? b(q3) : [];
    if (q3 && mas.tambien) svs = svs.concat(b(mas.tambien).filter((x) => !svs.includes(x)));
  }
  svs = S.conVariantes(svs, rows, todos, q, lang);
  return S.porEdad(svs, q, nombre, lang).map((s) => s.id);
}

// The demo's rows as a translated catalog serves them, one small catalog per
// language: both guards with the words of a burn, the row whose name the
// filler of that language opens, and a children's clinic.
const H24 = "Las 24 horas, todos los días";
const catalogo = (ped, guardia, trampa, pediatria) => [
  { id: "trampa", nombre: trampa[0], centro: "maternity-center", modo: "solicitud_con_orden",
    horario: "Miércoles de 9 a 12 h", edad: { min: null, max: null }, cluster: "diagnostico", palabras: trampa.slice(1) },
  { id: "pediatria", nombre: pediatria[0], centro: "riverside-clinic", modo: "solicitud",
    horario: "Lunes de 9 a 12 h", edad: { min: null, max: 15 }, cluster: "pediatria", palabras: pediatria.slice(1) },
  { id: GUARDIA, nombre: guardia[0], centro: "sampleton-hospital", modo: "walkin", horario: H24,
    edad: { min: null, max: null }, cluster: "clinica", palabras: guardia.slice(1) },
  { id: PEDIATRICA, nombre: ped[0], centro: "sampleton-hospital", modo: "walkin", horario: H24,
    edad: { min: null, max: 15 }, cluster: "pediatria", palabras: ped.slice(1) },
];
const CATALOGOS = {
  fr: catalogo(
    ["Consultation spontanée aux urgences pédiatriques", "urgences pédiatriques", "fièvre", "ne lève pas le bras",
     "lever le bras", "il/elle s'est blessé(e)", "brûlure", "il/elle s'est brûlé(e)", "brûlé"],
    ["Urgences", "urgences", "accident", "coupure", "hémorragie", "brûlure", "il/elle s'est brûlé(e)", "brûlé"],
    ["Monitoring fœtal", "monitoring fœtal", "monitoring du bébé", "c'est pour une femme enceinte"],
    ["Pédiatrie", "pédiatre", "enfants"]),
  it: catalogo(
    ["Visita spontanea al pronto soccorso pediatrico", "pronto soccorso pediatrico", "febbre", "non alza il braccio",
     "ustione", "si è bruciato", "bruciato"],
    ["Pronto soccorso", "urgenze", "incidente", "taglio", "emorragia", "ustione", "si è bruciato", "bruciato"],
    ["Miografia", "mio", "siero"],
    ["Pediatria", "pediatra", "bambini"]),
  pt: catalogo(
    ["Consulta espontânea de pronto-socorro pediátrico", "pronto-socorro pediátrico", "febre", "não levanta o braço",
     "queimadura", "se queimou", "queimado"],
    ["Pronto-socorro", "urgências", "acidente", "corte", "hemorragia", "queimadura", "se queimou", "queimado"],
    ["Meuroestimulação", "meu", "está"],
    ["Pediatria", "pediatra", "crianças"]),
  de: catalogo(
    ["Spontane Vorstellung in der Kindernotaufnahme", "Kindernotaufnahme", "Fieber", "hebt den Arm nicht",
     "Verbrennung", "hat sich verbrannt", "verbrannt"],
    ["Notaufnahme", "Notfall", "Unfall", "Schnitt", "Blutung", "Verbrennung", "hat sich verbrannt", "verbrannt"],
    ["Meinungsberatung", "ist", "der Sozialdienst"],
    ["Pädiatrie", "Kinderarzt", "Kinder"]),
  en: catalogo(
    ["Paediatric emergency walk-in", "paediatric emergency", "fever", "cannot lift the arm",
     "burn", "got burned", "burned"],
    ["Emergency room", "emergencies", "accident", "cut", "bleeding", "burn", "got burned", "burned"],
    ["Older adult care", "old age", "his and her health"],
    ["Pediatrics", "pediatrician", "children"]),
};
const QUEMADURA = {
  fr: ["mon fils Léo de 4 ans s'est brûlé le bras avec de l'eau bouillante, son bras est rouge et couvert de cloques",
       "enfant de 4 ans brûlé par de l'eau bouillante avec des cloques au bras"],
  it: ["mio figlio Leo di 4 anni si è bruciato il braccio con acqua bollente, il braccio è rosso e pieno di vesciche"],
  pt: ["meu filho Leo de 4 anos se queimou o braço com água fervendo, o braço está vermelho e cheio de bolhas"],
  de: ["mein Sohn Leo ist 4 Jahre alt und hat sich den Arm mit kochendem Wasser verbrannt, der Arm ist rot und voller Blasen"],
  en: ["my son Leo is 4 years old and burned his arm with boiling water, his arm is red and covered in blisters"],
};

test("J8: the filler of the visitor's language is no word of a service", () => {
  const sobran = {
    fr: ["mon", "s'est", "est", "son", "avec", "de"],
    it: ["mio", "si", "con", "il"],
    pt: ["meu", "se", "com", "esta"],
    de: ["mein", "ist", "und", "hat", "sich", "den", "mit", "der", "alt"],
    en: ["my", "is", "and", "his", "with", "old"],
  };
  for (const lang of Object.keys(sobran)) {
    const words = S.palabrasQuery(QUEMADURA[lang][0], lang);
    for (const w of sobran[lang]) assert.equal(words.includes(w), false, lang + ": " + w + " in " + words.join(" "));
    assert.ok(words.length >= 4, lang + ": " + words.join(" "));
  }
  // alone, or with nothing else to say, a filler word is still what was typed
  assert.deepEqual(S.palabrasQuery("mon", "fr"), ["mon"]);
  assert.deepEqual(S.palabrasQuery("est", "fr"), ["est"]);
  assert.deepEqual(S.palabrasQuery("old", "en"), ["old"]);
  // «old» after the unit of an age only: «old age» keeps both words
  assert.deepEqual(S.palabrasQuery("old age", "en"), ["old", "age"]);
  // Spanish reads as before: the lists are the page language's own
  assert.deepEqual(S.palabrasQuery("son las vacunas del mes", "es"), ["son", "vacunas", "mes"]);
});

test("J8, J9: a child's burn lists the paediatric guard first and the general guard next, in each language", () => {
  for (const lang of Object.keys(QUEMADURA)) {
    for (const q of QUEMADURA[lang]) {
      const ids = hallar(CATALOGOS[lang], q, lang);
      assert.deepEqual(ids.slice(0, 2), [PEDIATRICA, GUARDIA], lang + ": " + q + " => " + ids.join(" "));
      assert.equal(ids.includes("trampa"), false, lang + ": " + q + " => " + ids.join(" "));
    }
  }
});

test("J8: the demo's two guards know a burn, in the words a parent types", () => {
  for (const q of ["mi hijo Leo de 4 años se quemó el brazo con agua hirviendo, tiene el brazo rojo y con ampollas",
                   "nene de 4 años quemado con agua hirviendo", "mi hija se quemó la mano"]) {
    const ids = hallar(pack, q, "es");
    assert.deepEqual(ids.slice(0, 2), [PEDIATRICA, GUARDIA], q + " => " + ids.slice(0, 5).join(" "));
  }
  // «quemadura» names no child: both guards, the one for every age first
  // (usability round 38, J9)
  assert.deepEqual(hallar(pack, "quemadura", "es").slice(0, 2), [GUARDIA, PEDIATRICA]);
  // an adult's burn: the guard, and no children's row before it
  assert.equal(hallar(pack, "me quemé la mano con aceite", "es")[0], GUARDIA);
});

test("J9: the general guard comes right after the paediatric guard a child's sentence found", () => {
  const ped = pack.find((s) => s.id === PEDIATRICA);
  const otra = pack.find((s) => s.id === "pediatria-riverside-clinic") || pack.find((s) => s.cluster === "pediatria" && s.id !== PEDIATRICA);
  const q = "mi hijo de 4 años tiene fiebre";
  const con = S.conVariantes([ped, otra], pack, todos, q, "es");
  assert.ok(con.some((s) => s.id === GUARDIA), "the general guard of the same center is listed");
  const ids = S.porEdad(con, q, nombre, "es").map((s) => s.id);
  assert.equal(ids[0], PEDIATRICA);
  assert.equal(ids[1], GUARDIA);
  // an adult's sentence that found the paediatric guard alone by one of its
  // words does not end there: the general guard of the same center is listed
  assert.deepEqual(S.conVariantes([ped], pack, todos, "me duele el brazo", "es").map((s) => s.id), [PEDIATRICA, GUARDIA]);
  assert.ok(hallar(CATALOGOS.fr, "je me suis brûlé le bras", "fr").includes(GUARDIA));
  // …and never a guard that starts at 15 or later for a children's row
  const soloAdultos = pack.map((s) => (s.id === GUARDIA ? Object.assign({}, s, { edad: { min: 15, max: null } }) : s));
  assert.equal(S.conVariantes([ped], soloAdultos, todos, q, "es").some((s) => s.id === GUARDIA), false);
  // a center whose general guard was found already brings no second one
  const otraGuardia = Object.assign({}, pack.find((s) => s.id === GUARDIA), { id: "demanda" });
  const dos = [pack.find((s) => s.id === GUARDIA), ped];
  assert.equal(S.conVariantes(dos, pack.concat(otraGuardia), todos, "tengo fiebre", "es"), dos);
  // a daytime children's room brings no guard
  const sala = { id: "sala", nombre: "Consultorio de niño enfermo", centro: "sampleton-hospital", modo: "walkin",
                 horario: "Lunes a viernes de 8 a 14 h", edad: { min: null, max: 15 }, cluster: "x" };
  assert.deepEqual(S.conVariantes([sala], pack.concat(sala), todos, q, "es").map((s) => s.id), ["sala"]);
});

// J21. Two primary-care centers give the same service; the search lists the
// busier one first.
const CENTROS = [
  { slug: "hospital", name: "Hospital de Villa Norte" },
  { slug: "caps-ostende", name: "CAPS Ostende" },
  { slug: "caps-valeria", name: "CAPS Valeria del Mar" },
];
const FILAS = [
  { id: "ped-ostende", nombre: "Pediatría", centro: "caps-ostende" },
  { id: "nino-ostende", nombre: "Control de niño sano", centro: "caps-ostende" },
  { id: "ped-hospital", nombre: "Pediatría", centro: "hospital" },
  { id: "ped-valeria", nombre: "Pediatría", centro: "caps-valeria" },
  { id: "enf-valeria", nombre: "Enfermería", centro: "caps-valeria" },
];
const orden = (q) => S.porCentroNombrado(FILAS, q, CENTROS).map((s) => s.id);
const IGUAL = FILAS.map((s) => s.id);

test("J21: the row at the center the sentence names goes before the same service elsewhere", () => {
  const primero = ["ped-valeria", "nino-ostende", "ped-ostende", "ped-hospital", "enf-valeria"];
  assert.deepEqual(orden("control de niño sano para mi hijo de 9 años en la salita de Valeria"), primero);
  assert.deepEqual(orden("pediatra en caps valeria del mar"), primero);
  assert.deepEqual(orden("pediatra en el hospital"), ["ped-hospital", "nino-ostende", "ped-ostende", "ped-valeria", "enf-valeria"]);
  // the rows of other services keep their place: only the same service trades
  assert.equal(orden("pediatra en Valeria")[1], "nino-ostende");
});

test("J21: in doubt nothing moves", () => {
  // no center named, or a word every center has
  assert.deepEqual(orden("control de niño sano para mi hijo de 9 años"), IGUAL);
  assert.deepEqual(orden("pediatra en el caps"), IGUAL);
  // a center the sentence refuses
  assert.deepEqual(orden("pediatra que no sea en Valeria"), IGUAL);
  assert.deepEqual(orden("pediatra, menos en Valeria"), IGUAL);
  assert.deepEqual(orden("pediatrician but not in Valeria"), IGUAL);
  // every center of the rows named
  assert.deepEqual(orden("pediatra en Ostende, en Valeria o en el hospital"), IGUAL);
  // one center refused and another asked for: still in doubt
  assert.deepEqual(orden("no puedo ir a Ostende, pediatra en Valeria"), IGUAL);
  // nothing to order
  assert.deepEqual(S.porCentroNombrado([], "pediatra en Valeria", CENTROS), []);
  assert.deepEqual(S.porCentroNombrado(FILAS.slice(0, 1), "pediatra en Valeria", CENTROS).map((s) => s.id), ["ped-ostende"]);
});
