/* usability-round27-review-search.test.mjs — code review of usability round 27
   (2026-12-02), the search's reading of a child.
     1. A number of months or years is an age only where the sentence says whose:
        it names a child, or says «tiene N años» / «N years old». How long
        something has lasted is never an age, whichever side of the number says so.
     7. A word of a child in one language that is an everyday word of another
        shipped language is read only next to the words that make it a child.
     8. One rule says what a children's row is. A child's sentence that found a
        round-the-clock service given without an appointment brings the children's
        one of the same center, however each of the two writes «24 hours».
   Run: node --test tests/usability-round27-review-search.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const pack = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8")).servicios;
const GUARDIA = "guardia-sampleton-hospital";
const PEDIATRICA = "guardia-pediatrica-hospital";
const nombre = (s) => s.nombre;
const todos = () => true;
const u = (s) => JSON.parse('"' + s + '"');

test("how long something has lasted is never a child's age", () => {
  const duraciones = [
    ["en", "my knee pain started 3 months ago"],
    ["en", "i am 5 months pregnant and feel dizzy"],
    ["en", "a cough for over 2 years"],
    ["fr", "j'ai mal au dos, il y a 3 mois que ça dure"],
    ["fr", "ça fait 2 ans que je tousse"],
    ["it", "ho iniziato a tossire 3 mesi fa"],
    ["it", "sono 2 anni che ho mal di schiena"],
    ["de", "vor 3 Monaten hat es angefangen"],
    ["de", "es ist 2 Jahre her"],
    ["pt", "comecou 3 meses atras"],
    ["es", "me operaron 3 meses atrás"],
    ["es", "llevo 2 meses con tos"],
    ["es", "estoy embarazada de 5 meses"],
    // «3 months ago», «for 2 years already», «it began 2 months ago»
    ["ru", u("\\u043a\\u043e\\u043b\\u0435\\u043d\\u043e \\u0431\\u043e\\u043b\\u0438\\u0442 3 \\u043c\\u0435\\u0441\\u044f\\u0446\\u0430 \\u043d\\u0430\\u0437\\u0430\\u0434")],
    ["ru", u("\\u043a\\u0430\\u0448\\u0435\\u043b\\u044c \\u0443\\u0436\\u0435 2 \\u0433\\u043e\\u0434\\u0430")],
    ["uk", u("\\u043a\\u043e\\u043b\\u0456\\u043d\\u043e \\u0431\\u043e\\u043b\\u0438\\u0442\\u044c 3 \\u043c\\u0456\\u0441\\u044f\\u0446\\u0456 \\u0442\\u043e\\u043c\\u0443")],
    ["uk", u("\\u043a\\u0430\\u0448\\u0435\\u043b\\u044c \\u0432\\u0436\\u0435 2 \\u0440\\u043e\\u043a\\u0438")],
  ];
  for (const [lang, q] of duraciones) assert.equal(S.deUnChico(q, lang), false, lang + ": " + q);
  // the child of the sentence is still a child, and the months of a cough are not its age
  const rows = [
    { id: "neo", nombre: "Neonatal", edad: { min: null, max: 1 } },
    { id: "ped", nombre: "Paediatrics", edad: { min: null, max: 14 } },
    { id: "gen", nombre: "General", edad: { min: null, max: null } },
  ];
  for (const [lang, q] of [
    ["en", "my son broke his arm 3 years ago"],
    ["it", "mio figlio si è rotto il braccio 3 anni fa"],
    ["fr", "mon fils tousse, ça fait 3 ans"],
    ["fr", "mon fils s'est cassé le bras il y a 3 ans"],
    ["de", "mein Sohn hat sich vor 3 Jahren den Arm gebrochen"],
    ["es", "mi hijo se quebró el brazo 3 años atrás"],
    // «my son broke his arm 3 years ago»
    ["ru", u("\\u043c\\u043e\\u0439 \\u0441\\u044b\\u043d \\u0441\\u043b\\u043e\\u043c\\u0430\\u043b \\u0440\\u0443\\u043a\\u0443 3 \\u0433\\u043e\\u0434\\u0430 \\u043d\\u0430\\u0437\\u0430\\u0434")],
  ]) {
    assert.equal(S.deUnChico(q, lang), true, q);
    // no age was read: «Neonatal» is not pushed last as too young for him, nor first as his age
    assert.deepEqual(S.porEdad(rows, q, nombre, lang).map((r) => r.id), ["neo", "ped", "gen"], q);
  }
});

test("a number of years or months is an age only where the sentence says whose", () => {
  // nobody is named: no age is read
  for (const [lang, q] of [
    ["en", "3 months of back pain"],
    ["en", "9 years with this knee"],
    ["es", "9 años con dolor de rodilla"],
    ["es", "3 meses de tos"],
    ["it", "3 mesi di tosse"],
    ["fr", "3 mois de toux"],
    ["de", "3 Monate Husten"],
  ]) assert.equal(S.deUnChico(q, lang), false, lang + ": " + q);
  // «tiene 9 años», «is 9 years old»: the sentence says an age of somebody
  for (const [lang, q] of [
    ["es", "tiene 9 años y le duele la panza"],
    ["pt", "tem 9 anos e esta com febre"],
    ["en", "he is 9 years old and has a fever"],
    ["en", "9 months old with a fever"],
    ["de", "er ist 9 Jahre alt und hat Fieber"],
  ]) assert.equal(S.deUnChico(q, lang), true, lang + ": " + q);
  // and an adult's stated age is an adult's
  for (const [lang, q] of [
    ["es", "tiene 40 años y le duele la panza"],
    ["en", "my son is 30 years old"],
    ["it", "mio figlio ha 30 anni"],
    ["fr", "il y a 9 ans que j'ai mal"],
  ]) assert.equal(S.deUnChico(q, lang), false, lang + ": " + q);
});

test("a Spanish sentence on an English page is not a child's because of «son»", () => {
  for (const q of [
    "cuáles son los horarios de clínica médica",
    "cuales son los requisitos",
    "donde son las vacunas",
  ]) assert.equal(S.deUnChico(q, "en"), false, q);
  for (const q of [
    "my son has a fever",
    "a psychologist for our son",
    "my 9 year old son fell off his bike",
    "my daughter has a rash",
  ]) assert.equal(S.deUnChico(q, "en"), true, q);
});

/* Every word of a child, and every word that says «has N years», of each
   language against the interface texts of the other nine: a word that is an
   word of those texts is read only with its own context (`con`). */
function corpus(lang) {
  const dir = new URL("../locales/" + lang + "/", import.meta.url);
  const veces = new Map();
  for (const f of readdirSync(dir)) {
    if (!f.endsWith(".json") || f.startsWith("_")) continue;
    const d = JSON.parse(readFileSync(new URL(f, dir), "utf8"));
    for (const v of Object.values(d)) {
      if (typeof v !== "string") continue;
      for (const w of S.norm(v.replace(/\{[^}]*\}/g, " ")).split(" ")) if (w) veces.set(w, (veces.get(w) || 0) + 1);
    }
  }
  return veces;
}
export function colisiones() {
  const LANGS = ["es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"];
  const textos = Object.fromEntries(LANGS.map((l) => [l, corpus(l)]));
  const out = [];
  for (const [lang, L] of Object.entries(S.ninoDe)) {
    for (const lista of ["nino", "tiene", "edad"]) {
      for (const w of L[lista] || []) {
        for (const otro of LANGS) {
          if (otro === lang) continue;
          const n = textos[otro].get(w) || 0;
          if (n < 1) continue;
          out.push({ lang, lista, w, otro, n, estado: L.con && L.con[w] ? "context" : "OPEN" });
        }
      }
    }
  }
  return out;
}

test("no word of a child is an everyday word of another shipped language, unless its context guards it", () => {
  assert.ok(S.ninoDe && S.ninoDe.en && S.ninoDe.es.nino.length, "search.mjs exports the lists it reads");
  const tabla = colisiones();
  // R27_COLISIONES=<file> writes the whole table: list language, list, word, where it is everyday, times, state
  if (process.env.R27_COLISIONES) {
    writeFileSync(process.env.R27_COLISIONES,
      tabla.map((c) => [c.lang, c.lista, c.w, "in " + c.otro, c.n, c.estado].join("\t")).join("\n") + "\n");
  }
  assert.deepEqual(tabla.filter((c) => c.estado === "OPEN").map((c) => c.lang + ":" + c.w + " in " + c.otro), []);
  // «son» is the one this was found by
  assert.ok(S.ninoDe.en.con.son, "«son» is read with its context");
});

test("one rule says what a children's row is: it ends at 15 or before", () => {
  const fila = (id, max, cluster) => ({ id, nombre: id, cluster, edad: { min: null, max } });
  const general = fila("odontologia", null, "odonto"), hasta15 = fila("odonto-15", 15, "odonto");
  const hasta14 = fila("odonto-14", 14, "odonto"), hasta16 = fila("odonto-16", 16, "odonto");
  const todas = [general, hasta15, hasta14, hasta16];
  // the sibling of the cluster and the ranking read the same ceiling
  const con = S.conVariantes([general], todas, todos, "odonto para mi hijo", "es");
  assert.deepEqual(con.map((r) => r.id), ["odontologia", "odonto-15", "odonto-14"]);
  assert.deepEqual(S.porEdad(con.concat([hasta16]), "odonto para mi hijo", nombre, "es").map((r) => r.id),
    ["odonto-15", "odonto-14", "odontologia", "odonto-16"]);
  assert.equal(S.filaDeChicos(hasta15), true);
  assert.equal(S.filaDeChicos(hasta16), false);
  assert.equal(S.filaDeChicos(general), false);
  assert.equal(S.filaDeChicos({ edad: { max: "" } }), false);
});

test("round the clock is read as the page reads it, however it is written", () => {
  // the cases site_schedule.round_the_clock is pinned with (tests/test_usability_round27_review.py)
  const casos = JSON.parse(readFileSync(new URL("./fixtures/round_the_clock.json", import.meta.url), "utf8"));
  assert.ok(casos.yes.length > 5 && casos.no.length > 5);
  for (const h of casos.yes) assert.equal(S.todoElDia(h), true, h);
  for (const h of casos.no.concat([null, undefined])) assert.equal(S.todoElDia(h), false, String(h));
});

test("the children's walk-in comes with the round-the-clock one of its center, by what the hours say", () => {
  const q = "mi hijo de 9 años tiene fiebre";
  const fila = (id, centro, modo, max, horario, extra) =>
    Object.assign({ id, nombre: id, centro, modo, edad: { min: null, max }, horario }, extra || {});
  const guardia = fila("guardia", "hospital", "walkin", null, "Las 24 horas, todos los días", { palabras: ["corte"] });
  // written another way, and with no search word in common
  const propia = fila("guardia-ped", "hospital", "walkin", 15, "24 hs", { palabras: ["se cayó"] });
  const otroCentro = fila("ped-otro", "caps", "walkin", 14, "24 hs");
  const conTurno = fila("pediatria", "hospital", "solicitud", 14, "24 hs");
  const deDia = fila("nino-enfermo", "hospital", "walkin", 14, "Lunes a viernes de 8 a 12 h", { palabras: ["corte"] });
  const adultos = fila("demanda", "hospital", "walkin", null, "24 hs", { palabras: ["corte"] });
  const vacunatorio = fila("vacunatorio", "hospital", "walkin", null, "Lunes a viernes de 8 a 14 h", { palabras: ["gripe"] });
  const todas = [guardia, propia, otroCentro, conTurno, deDia, adultos, vacunatorio];
  assert.deepEqual(S.conVariantes([guardia], todas, todos, q, "es").map((r) => r.id), ["guardia", "guardia-ped"]);
  // a daytime room brings nothing, whatever words it shares
  assert.deepEqual(S.conVariantes([vacunatorio], todas, todos, "en el jardin de la nena me piden el carnet de vacunas", "es")
    .map((r) => r.id), ["vacunatorio"]);
  // never twice
  assert.deepEqual(S.conVariantes([guardia, propia], todas, todos, q, "es").map((r) => r.id), ["guardia", "guardia-ped"]);
  // the reader's own age does not hide the row of the child she is asking for
  assert.deepEqual(S.conVariantes([guardia], todas, (r) => r !== propia, q, "es").map((r) => r.id),
    ["guardia", "guardia-ped"]);
  // and with nobody's child in the sentence the reader's age decides as before, and nothing comes
  assert.deepEqual(S.conVariantes([guardia], todas, todos, "tengo fiebre", "es").map((r) => r.id), ["guardia"]);
});

test("an adult's fever keeps the order the search gave: no child, no children's row brought or moved", () => {
  const guardia = pack.find((s) => s.id === GUARDIA), ped = pack.find((s) => s.id === PEDIATRICA);
  for (const q of ["tengo fiebre", "tengo fiebre hace 3 dias", "fiebre y tos desde hace 2 meses"]) {
    assert.equal(S.deUnChico(q, "es"), false, q);
    assert.deepEqual(S.conVariantes([guardia], pack, todos, q, "es").map((s) => s.id), [GUARDIA], q);
    const found = [guardia, ped];
    assert.equal(S.porEdad(found, q, nombre, "es"), found, q);
    assert.equal(S.conVariantes(found, pack, todos, q, "es"), found, q);
  }
  // the demo's two guards write the same hours, and pair by them
  assert.equal(S.todoElDia(guardia.horario) && S.todoElDia(ped.horario), true);
  assert.deepEqual(S.conVariantes([guardia], pack, todos, "mi hijo tiene fiebre", "es").map((s) => s.id),
    [GUARDIA, PEDIATRICA]);
});
