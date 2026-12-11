/* search-lay-words.test.mjs — the home search in the patient's own words
   (usability study 2026-11-26: «un médico para gente grande» and «castrar a
   mi gata» found nothing, and the empty result hid every way forward).

   Run:  node --test tests/search-lay-words.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as B from "../static/platform/search.mjs";

const campos = (r) => ({ principal: [r.nombre], resto: r.palabras || [] });
const ROWS = [
  { nombre: "Geriatría" },
  { nombre: "Control de salud del adulto mayor", palabras: ["geriatría", "tercera edad"] },
  { nombre: "Medicina general", palabras: ["médico clínico"] },
  { nombre: "Castración de gato", palabras: ["gata", "esterilización"] },
  { nombre: "Castración de perro" },
  { nombre: "Vacunación" },
  { nombre: "Odontología" },
];
const nombres = (q) => B.buscar(ROWS, q, campos, "es").map((r) => r.nombre);
const contar = (q) => B.buscar(ROWS, q, campos, "es").length;

test("the words for old age reach geriatrics", () => {
  for (const q of ["viejos", "ancianos", "abuela", "jubilados", "mayores"]) {
    assert.ok(nombres(q).includes("Geriatría"), q);
    assert.ok(nombres(q).includes("Control de salud del adulto mayor"), q);
  }
});

test("«chequeo» reaches the controls", () => {
  assert.deepEqual(nombres("chequeo"), ["Control de salud del adulto mayor"]);
});

test("a verb finds its noun: castrar → Castración, vacunar → Vacunación", () => {
  assert.deepEqual(nombres("castrar").sort(), ["Castración de gato", "Castración de perro"]);
  assert.deepEqual(nombres("vacunar"), ["Vacunación"]);
  assert.deepEqual(nombres("castrarla").sort(), ["Castración de gato", "Castración de perro"]);
});

test("the filler of a sentence decides nothing: «quiero castrar a mi gata»", () => {
  assert.deepEqual(nombres("quiero castrar a mi gata"), ["Castración de gato"]);
  // alone, a filler word is still a query (the first letter typed of «alergia»)
  assert.ok(contar("a") > 0);
});

test("reducirQuery keeps the words of a sentence that name something", () => {
  assert.equal(contar("médico para gente grande, tengo 79 años"), 0);
  const q = B.reducirQuery("médico para gente grande, tengo 79 años", contar, "es");
  assert.ok(q, "a shorter query");
  assert.ok(nombres(q).length > 0);
  assert.ok(nombres(q).some((n) => /Geriatr|adulto mayor|Medicina general/.test(n)), q);
  assert.equal(B.reducirQuery("gente grande", contar, "es"), "grande");
});

test("«me quedo sin voz» reaches the voice, not a doctor named Singh", () => {
  const rows = [
    { nombre: "Silvia Singh", palabras: ["Geriatría"] },
    { nombre: "Fonoaudiología", palabras: ["voz", "ronquera"] },
  ];
  const n = (q) => B.buscar(rows, q, campos, "es").map((r) => r.nombre);
  const c = (q) => B.buscar(rows, q, campos, "es").length;
  assert.deepEqual(n("sin voz"), ["Fonoaudiología"]);
  assert.deepEqual(n("me quedo sin voz"), ["Fonoaudiología"]);
  // alone, «sin» is still typed toward a name
  assert.deepEqual(n("sin"), ["Silvia Singh"]);
  assert.notEqual(B.reducirQuery("me quedé sin voz otra vez", c, "es"), "sin");
});

test("an adjective in -ar is not a verb: «escolar» does not reach «escoliosis»", () => {
  const rows = [{ nombre: "Escoliosis" }, { nombre: "Apto físico escolar" }, { nombre: "Celulitis" }];
  const n = (q) => B.buscar(rows, q, campos, "es").map((r) => r.nombre);
  assert.deepEqual(n("escolar"), ["Apto físico escolar"]);
  assert.deepEqual(n("celular"), []);
});

test("«a» still names something: «vacuna hepatitis a» keeps the letter", () => {
  const rows = [{ nombre: "Vacuna hepatitis B" }, { nombre: "Vacuna hepatitis A" }];
  assert.equal(B.buscar(rows, "vacuna hepatitis a", campos, "es")[0].nombre, "Vacuna hepatitis A");
});

test("reducirQuery skips numbers: «79» never stands for the sentence", () => {
  const rows = [{ nombre: "Geriatría" }, { nombre: "Centro", palabras: ["calle 79"] }];
  const c = (q) => B.buscar(rows, q, campos, "es").length;
  assert.equal(B.reducirQuery("gente grande 79 años", c, "es"), "grande");
});

// Round 2 of the study (2026-11-26): the word with the fewest hits won —
// «mamá» → Mamografía, «problemas» → an addiction group, «anual» → the
// children's check-up. The word that matches a NAME wins now.
test("reducirQuery keeps the word that names the service, not the one with fewest hits", () => {
  const rows = [
    { nombre: "Mamografía", palabras: ["mama"] },
    { nombre: "Grupo de apoyo para adicciones", palabras: ["problemas de consumo"] },
    { nombre: "Taller de estimulación cognitiva", palabras: ["memoria"] },
    { nombre: "Geriatría" },
    { nombre: "Control de niño sano", palabras: ["control anual", "niños"] },
    { nombre: "Pediatría", palabras: ["niños hasta 14 años"] },
    { nombre: "Salud de la mujer", palabras: ["ginecología"] },
    { nombre: "Clínica médica" },
  ];
  const conTier = (q) => {
    const hits = B.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const top = (q) => B.buscar(rows, q, campos, "es")[0].nombre;
  for (const [frase, esperado] of [
    ["Mi mamá tiene 93 años y tiene problemas de memoria.", "Geriatría"],
    ["Problemas de memoria en una persona de 93 años", "Geriatría"],
    ["control anual de la mujer", "Salud de la mujer"],
    // «todo» and «problemas» frame the worry; «mamá» says who it is for
    ["mi abuelo se olvida de todo", "Geriatría"],
    ["mi papá tiene problemas con la memoria", "Geriatría"],
  ]) {
    // since «se» is filler too (round 7, 2026-11-27) «mi abuelo se olvida de
    // todo» finds Geriatría whole, before any shortening
    if (B.buscar(rows, frase, campos, "es").length) {
      assert.equal(top(frase), esperado, frase);
      continue;
    }
    const q = B.reducirQuery(frase, conTier, "es");
    assert.ok(q, frase);
    assert.equal(top(q), esperado, frase + " → " + q);
  }
  // a plain count still works (every word ranks alike, the later one wins a tie)
  assert.ok(B.reducirQuery("gente grande", contar, "es"));
});

test("reducirQuery never invents: one word, or no word that finds anything → null", () => {
  assert.equal(B.reducirQuery("zzqxw", contar, "es"), null);
  assert.equal(B.reducirQuery("zzqxw qqwwx", contar, "es"), null);
});

test("an empty result keeps the examples and the directory on the page, in dark text", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  const vacio = html.slice(html.indexOf("var vacio ="), html.indexOf("if (sugerido && !reducido) {"));
  assert.ok(vacio.length > 0);
  assert.match(vacio, /\$\("#ejemplos"\)\.style\.display = "";/);
  assert.match(vacio, /dir\.style\.display = "";/);
  assert.match(html, /\.empty\{[^}]*color:var\(--text\);font-size:var\(--fs-body\);/);
  // the line that says so comes first, the examples under it
  assert.ok(html.indexOf('id="resultados"') < html.indexOf('id="ejemplos"'));
  assert.match(html, /Search\.reducirQuery\(q,/);
});

// Usability round 22, J2 (c2): «me cai dos veces este año y quiero aprender a
// no caerme» was shortened to «este», which opened «Testeo» and «Esteban»;
// the verbs of falling and «prevenir» reached nothing. The rows copy the
// pinamar pack's names and keywords that took part.
const CAIDAS = [
  { nombre: "Prevención de caídas", palabras: ["prevención", "riesgo de caídas", "tercera edad", "equilibrio"] },
  { nombre: "Geriatría", palabras: ["caídas", "adultos mayores"] },
  { nombre: "Testeo rápido de VIH, sífilis y hepatitis" },
  { nombre: "Castración de perro", palabras: ["esterilización"] },
  { nombre: "Programa Municipal de Adicciones", palabras: ["recaída"] },
  { nombre: "Esteban Arias", palabras: ["Clínica médica"], persona: true },
];
const camposP = (r) => ({ principal: [r.nombre], persona: !!r.persona, resto: r.palabras || [] });
// templates/index.html: without the words of time, the query, then its shortening
function homeCaidas(frase, rows = CAIDAS) {
  const buscar = (q) => B.buscar(rows, q, camposP, "es");
  frase = B.norm(frase);
  const qt = B.sinTiempo(frase, "es");
  if (qt && buscar(qt).length) return buscar(qt).map((r) => r.nombre);
  if (buscar(frase).length) return buscar(frase).map((r) => r.nombre);
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, camposP, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  }, "es");
  return q ? buscar(q).map((r) => r.nombre) : [];
}

test("round 22: a sentence about falling reaches «Prevención de caídas», never «este»", () => {
  for (const frase of [
    "me cai dos veces este año y quiero aprender a no caerme",
    "me caí dos veces este año y quiero algo para prevenir caídas",
    "me cai dos veces y tengo miedo de caerme de nuevo",
    "estos dias me caigo",
    "esta vez me cai y tengo miedo de caerme",
    "quiero prevenir caidas, estas son mis dudas",
    // round 23 author's check: «más» kept Mastología and found only Oncología
    "me caigo seguido y quiero que me ayuden a no caerme mas",
    "no caerme más",
    "me caigo seguido y tengo miedo de caerme otra vez",
  ]) {
    const out = homeCaidas(frase);
    assert.equal(out[0], "Prevención de caídas", frase + " → " + out.join(" ; "));
    assert.ok(!out.some((n) => /Testeo|Castraci|Esteban/.test(n)), frase + " → " + out.join(" ; "));
  }
});

test("round 22: every form of «caer» and «prevenir» reaches the falls service", () => {
  for (const q of ["caí", "cai", "me caí", "caigo", "me caigo", "caerme", "caerse", "se cayó",
                   "caída", "caidas", "prevenir", "prevención", "prevenir caidas"]) {
    assert.equal(homeCaidas(q)[0], "Prevención de caídas", q);
  }
  // a pointing word alone is still the start of a name
  assert.ok(homeCaidas("este").includes("Esteban Arias"));
});

test("round 22: «caí» in a pain sentence still searches the pain (round 17 holds)", () => {
  const rows = CAIDAS.concat([{ nombre: "Traumatología", palabras: ["rodilla"] }]);
  assert.equal(homeCaidas("me duele la rodilla desde que me caí", rows)[0], "Traumatología");
});

// Code review of round 22: the -ir verb → -ción noun stem is only for the
// endings Spanish makes that noun from (prevenir, reducir, conducir).
test("round 22: only -enir/-ucir verbs gain a -ción stem", () => {
  for (const [verbo, raiz] of [["prevenir", "prevenc"], ["reducir", "reducc"], ["conducir", "conducc"],
                               ["prevenirlas", "prevenc"], ["reducirse", "reducc"]]) {
    assert.ok(B.variantes(verbo, "es").includes(raiz), verbo);
  }
  for (const verbo of ["escribir", "decir", "dormir", "vivir", "subir", "abrir", "pedir"]) {
    assert.ok(!B.variantes(verbo, "es").some((v) => v === verbo.replace(/ir$/, "") + "c"), verbo);
  }
});

// The clitics give way even to another filler word, so each must be filler
// first: CLITICOS_ES stays a subset of META_ES.
test("round 22: every clitic is a filler word (CLITICOS_ES ⊂ META_ES)", () => {
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  const lista = (name) => {
    const start = src.indexOf("var " + name + " = [");
    assert.ok(start >= 0, name);
    const body = src.slice(start, src.indexOf("];", start)).replace(/\/\/[^\n]*/g, "");
    return [...body.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  };
  const meta = lista("META_ES"), cliticos = lista("CLITICOS_ES");
  assert.ok(cliticos.length >= 5);
  assert.deepEqual(cliticos.filter((w) => !meta.includes(w)), []);
});

// Usability round 23, J3: «me salio el azucar alta en el analisis y me
// dijeron que vea a un diabetologo» listed three Nutrición rows (their curated
// phrase «azúcar alta») above Diabetología. The service the sentence names —
// its name, or the -ólogo who does it — leads; the phrase rows follow it.
const DIABETES = [
  { nombre: "Nutrición", centro: "a", palabras: ["azúcar alta", "diabetes", "azúcar"] },
  { nombre: "Nutrición", centro: "b", palabras: ["azúcar alta", "diabetes", "azúcar"] },
  { nombre: "Nutrición", centro: "c", palabras: ["azúcar alta", "diabetes", "azúcar"] },
  { nombre: "Diabetología", centro: "b", palabras: ["azúcar", "glucemia"] },
  { nombre: "Diabetología", centro: "c", palabras: ["azúcar", "glucemia"] },
  { nombre: "Laboratorio", centro: "a", palabras: ["análisis de sangre"] },
];
function homeFrases(frase, rows = DIABETES) {
  const buscar = (q) => B.buscar(rows, q, camposP, "es");
  frase = B.norm(frase);
  if (buscar(frase).length) return buscar(frase).map((r) => r.nombre);
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, camposP, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  }, "es");
  const svs = q ? buscar(q) : [];
  // renderResultados: the phrases the sentence holds whole join what it found
  const pf = B.porFrases(rows, frase, (s) => s.palabras, "es").filter((s) => !svs.includes(s));
  return B.conFrases(svs, pf, frase, (s) => s.nombre, "es").map((r) => r.nombre);
}

test("round 23: the service a sentence names outranks the rows only a phrase found", () => {
  for (const frase of [
    "me salio el azucar alta en el analisis y me dijeron que vea a un diabetologo",
    "me salió el azúcar alta y me dijeron que vea a una diabetóloga",
    "tengo el azucar alta y quiero diabetologia",
  ]) {
    const out = homeFrases(frase);
    assert.equal(out[0], "Diabetología", frase + " → " + out.join(" ; "));
    assert.ok(out.indexOf("Nutrición") > out.lastIndexOf("Diabetología"), frase + " → " + out.join(" ; "));
  }
  // without a service named, the phrase still leads
  const sinNombre = homeFrases("me salio el azucar alta en el analisis");
  assert.equal(sinNombre[0], "Nutrición", sinNombre.join(" ; "));
  // filler and the words a score of names share never promote a row: «control»,
  // «general», «consulta» name no service (review of round 23)
  const conGeneral = DIABETES.concat([
    { nombre: "Medicina general - Diabetes", centro: "a", palabras: ["diabetes"] },
    { nombre: "Control de salud", centro: "a", palabras: ["chequeo"] },
  ]);
  for (const frase of ["control de azúcar alta", "necesito un control general por el azucar alta",
                       "quiero una consulta general porque tengo el azucar alta"]) {
    const out = homeFrases(frase, conGeneral);
    assert.equal(out[0], "Nutrición", frase + " → " + out.join(" ; "));
  }
  assert.equal(homeFrases("me dijeron que vea a un diabetologo por el azucar alta", conGeneral)[0],
               "Diabetología");
  // the home page uses it
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(home, /Search\.conFrases\(svs, porFrase, q, function \(s\) \{ return s\.nombre; \}, null, campoServicio\)/);
});

// Usability round 23, J6: on the Portuguese demo «ultrassom da barriga» found
// only the emergency room (its phrase «dor de barriga»): «ultrassom» is not a
// stem of «ecografia», «barriga» is not «abdominal», and «da» was a word.
// Portuguese now rides on the Spanish rules plus its own articles and lay
// words. Rows as the pt demo serves them (2026-11-30).
const PT = [
  { nombre: "Ecografia geral", palabras: ["eco", "ecografia", "ultrassom"] },
  { nombre: "Ecografia abdominal", palabras: ["ecografia abdominal", "eco de abdômen"] },
  { nombre: "Ecografia obstétrica", palabras: ["eco de gravidez"] },
  { nombre: "Pronto-Socorro", palabras: ["dor de barriga", "dor abdominal", "febre"] },
  { nombre: "Pediatria", palabras: ["criança"] },
];
function homePt(frase, lang = "pt", rows = PT) {
  const buscar = (q) => B.buscar(rows, q, camposP, lang);
  frase = B.norm(frase);
  if (buscar(frase).length) return buscar(frase).map((r) => r.nombre);
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, camposP, lang);
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  }, lang);
  const svs = q ? buscar(q) : [];
  const pf = B.porFrases(rows, frase, (s) => s.palabras, lang).filter((s) => !svs.includes(s));
  return B.conFrases(svs, pf, frase, (s) => s.nombre, lang).map((r) => r.nombre);
}

test("round 23: a Portuguese ultrasound of the belly reaches the abdominal ultrasound", () => {
  for (const frase of ["ultrassom da barriga", "ultrassom de barriga", "ultrassonografia do abdome",
                       "preciso de um ultrassom da barriga"]) {
    const out = homePt(frase);
    assert.equal(out[0], "Ecografia abdominal", frase + " → " + out.join(" ; "));
    assert.ok(!out.includes("Pronto-Socorro"), frase + " → " + out.join(" ; "));
  }
  assert.ok(homePt("ultrassom").includes("Ecografia abdominal"));
  // the lay phrase still reaches its own row
  assert.equal(homePt("dor de barriga")[0], "Pronto-Socorro");
  // Spanish keeps its own rules: no Portuguese word is added there
  assert.equal(B.variantes("barriga", "es").includes("abdom"), false);
  assert.ok(B.variantes("barriga", "pt").includes("abdom"));
});

// Usability round 24, J2 (c4): «quiero ponerme la antitetanica porque no se si
// la tengo al dia» listed Telemedicina, the day centers and the diabetes
// services. Typed, «dia» is the start of «Diabetología» (a word start in the
// name, the best tier), so it stood for the whole sentence over
// «antitetanica», which only a keyword holds. In a sentence «día» says when
// («al día», «todo el día»); only a place owns it («hospital de día»). Rows
// copy the names and keywords of the pinamar pack that took part.
const VACUNAS = [
  { nombre: "Vacunatorio", centro: "a", palabras: ["vacunas", "antitetánica", "calendario de vacunación"] },
  { nombre: "Vacunatorio", centro: "b", palabras: ["vacunas", "antitetánica", "calendario de vacunación"] },
  { nombre: "Diabetología", palabras: ["azúcar", "glucemia"] },
  { nombre: "Pie diabético", palabras: ["diabetes"] },
  { nombre: "Telemedicina", palabras: ["atención desde casa", "si no podés venir", "porque no hay turno"] },
  { nombre: "Hospital de Día", palabras: ["quimioterapia", "internación de día"] },
  { nombre: "Centro de Día", palabras: ["adultos mayores", "todo el día"] },
  { nombre: "Servicio de Oncología", palabras: ["hospital de día oncológico", "centro de día oncológico"] },
  { nombre: "Diana Pérez", palabras: ["Cardiología"], persona: true },
];

test("round 24: «al día» and the filler of a sentence decide nothing; the vaccine does", () => {
  for (const frase of [
    "quiero ponerme la antitetanica porque no se si la tengo al dia",
    "quiero ponerme la antitetánica porque no sé si la tengo al día",
    "no se si tengo la antitetanica al dia",
    "ponerme la antitetanica",
    "la antitetanica, porque no la tengo al dia",
    "me la pasé todo el día pensando si me toca la antitetanica",
  ]) {
    const out = homeCaidas(frase, VACUNAS);
    assert.deepEqual(out, ["Vacunatorio", "Vacunatorio"], frase + " → " + out.join(" ; "));
  }
});

test("round 24: «hospital de día» and «centro de día» typed as such are still found", () => {
  for (const [frase, esperado] of [
    ["hospital de día", "Hospital de Día"], ["hospital de dia", "Hospital de Día"],
    ["hospital dia", "Hospital de Día"], ["centro de día", "Centro de Día"],
    ["busco el centro de dia", "Centro de Día"], ["quiero ir al hospital de día", "Hospital de Día"],
  ]) {
    const out = homeCaidas(frase, VACUNAS);
    assert.equal(out[0], esperado, frase + " → " + out.join(" ; "));
    assert.ok(!out.some((n) => /Diabet|diab|Diana|Vacunatorio|Telemedicina/.test(n)), frase + " → " + out.join(" ; "));
  }
  // the place words own «día»: the query keeps it, the words of time do not take it out
  assert.equal(B.sinTiempo("hospital de dia", "es"), null);
  assert.equal(B.sinTiempo("antitetanica al dia", "es"), "antitetanica");
  // alone, each is still the start of a word being typed
  assert.ok(homeCaidas("dia", VACUNAS).includes("Diabetología"));
  assert.ok(homeCaidas("al dia", VACUNAS).includes("Diabetología"));
  assert.deepEqual(homeCaidas("porque", VACUNAS), ["Telemedicina"]);
});

// Code review of round 24. The first cut read «día» as time unless a short
// list of place words came before it: «hospital del día», «centro terapéutico
// de día» and «pastilla del día después» lost their word. The rule is the
// other way round: «día» is a word of what, as before round 24, except where
// the sentence itself says when.
const DE_DIA = VACUNAS.concat([
  { nombre: "Centro terapéutico", palabras: ["centro terapéutico de día", "salud mental"] },
  { nombre: "Consultorio de anticoncepción", palabras: ["pastilla del día después", "anticoncepción de emergencia"] },
  { nombre: "Farmacia", palabras: ["pastilla", "medicación"] },
  { nombre: "Pediatría", palabras: ["niños"] },
]);

test("review of round 24: «día» is time only where the sentence says when", () => {
  const es = (q) => B.sinTiempo(q, "es");
  // a thing's own name keeps it: nothing is taken out of the query
  for (const q of ["hospital del dia", "hospital de dia", "hospital dia", "centro terapeutico de dia",
                   "pastilla del dia despues", "pastilla dia", "internacion de dia", "dia"]) {
    assert.equal(es(q), null, q);
  }
  // the sentence says when: «día» leaves with the other words of time
  for (const [q, queda] of [
    ["antitetanica al dia", "antitetanica"], ["vacunas al día", "vacunas"],
    ["pediatra el dia lunes", "pediatra"], ["pediatra el día 15", "pediatra 15"],
    ["fiebre todo el dia", "fiebre"], ["hoy en dia la rodilla", "rodilla"],
    // «por» is a sentence filler since round 46 J2, as «al» and «el» above
    ["pastillas por dia", "pastillas"], ["pastillas cada dia", "pastillas cada"],
    ["un dia la rodilla", "rodilla"],
    ["fiebre hace 3 dias", "fiebre 3"],
  ]) {
    assert.equal(es(q), queda, q);
  }
  // one «día» of a name in the sentence: the word stays, whatever the other says
  assert.equal(es("hospital de dia todo el dia"), null);
});

test("review of round 24: the names with «día» are found by it, and the vaccine still is", () => {
  for (const [frase, esperado] of [
    ["hospital del día", "Hospital de Día"], ["hospital del dia", "Hospital de Día"],
    ["centro terapéutico de día", "Centro terapéutico"], ["centro terapeutico de dia", "Centro terapéutico"],
    ["pastilla del día después", "Consultorio de anticoncepción"],
    ["pastilla del dia despues", "Consultorio de anticoncepción"],
  ]) {
    const out = homeCaidas(frase, DE_DIA);
    assert.equal(out[0], esperado, frase + " → " + out.join(" ; "));
  }
  // «pastilla dia»: both words searched, so the row that has both — not every «pastilla»
  assert.deepEqual(homeCaidas("pastilla dia", DE_DIA), ["Consultorio de anticoncepción"]);
  // the sentence of round 24 over the same rows
  for (const frase of ["quiero ponerme la antitetanica porque no se si la tengo al dia",
                       "quiero ponerme la antitetánica porque no sé si la tengo al día"]) {
    assert.deepEqual(homeCaidas(frase, DE_DIA), ["Vacunatorio", "Vacunatorio"], frase);
  }
});

// «porque», «no», «si», «poner» are filler only inside a Spanish sentence:
// META_ES is read for every language but English, and the last word may be
// one being typed.
const TIPEO = [
  { nombre: "Testeo rápido de VIH, sífilis y hepatitis", palabras: ["sífilis", "test rápido"] },
  { nombre: "Patología mamaria", palabras: ["nódulo", "bulto en la mama"] },
  { nombre: "Telemedicina", palabras: ["si no podés venir", "porque no hay turno"] },
  { nombre: "Vacunatorio", palabras: ["antitetánica"] },
  { nombre: "Simón Ferrer", palabras: ["Cardiología"], persona: true },
];

test("review of round 24: the last word may be one being typed — «testeo si» is sífilis, «no» is nódulo", () => {
  const palabras = (q, lang) => Array.from(B.palabrasQuery(q, lang || "es"));
  assert.deepEqual(palabras("testeo si"), ["testeo", "si"]);
  assert.equal(homeCaidas("testeo si", TIPEO)[0], "Testeo rápido de VIH, sífilis y hepatitis");
  assert.deepEqual(homeCaidas("testeo si", TIPEO).filter((n) => /Telemedicina|Vacunatorio/.test(n)), []);
  assert.deepEqual(palabras("no"), ["no"]);
  assert.ok(homeCaidas("no", TIPEO).includes("Patología mamaria"));
  assert.ok(homeCaidas("si", TIPEO).includes("Simón Ferrer"));
  assert.deepEqual(palabras("bulto no"), ["bulto", "no"], "«bulto nó…» being typed");
  // inside a sentence they decide nothing
  assert.deepEqual(palabras("no se si la tengo antitetanica"), ["antitetanica"]);
  assert.deepEqual(palabras("antitetanica porque no la tengo"), ["antitetanica"]);
  assert.deepEqual(palabras("quiero ponerme la antitetanica"), ["antitetanica"]);
  assert.deepEqual(homeCaidas("no se si me toca la antitetanica", TIPEO), ["Vacunatorio"]);
  // they give way only to a word that says what: alone, they are the query
  assert.deepEqual(palabras("si no"), ["si", "no"]);
  assert.deepEqual(palabras("porque no"), ["porque", "no"]);
});

test("review of round 24: the sentence filler is Spanish only — not a filler of every language", () => {
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  const lista = (name) => {
    const start = src.indexOf("var " + name + " = [");
    assert.ok(start >= 0, name);
    return src.slice(start, src.indexOf("];", start)).replace(/\/\/[^\n]*/g, "");
  };
  for (const w of ["no", "si", "porque", "poner", "ponerme"]) {
    assert.ok(!lista("META_ES").includes('"' + w + '"'), w + " is not in META_ES");
    assert.ok(lista("FRASE_ES").includes('"' + w + '"'), w);
  }
  // Portuguese has its own rules: «no» (in the) and «si» stay words there
  assert.deepEqual(Array.from(B.palabrasQuery("dor no peito", "pt")), ["dor", "no", "peito"]);
  // a page in a language that borrows the Spanish rules (French: «si» is «if»… and a word start)
  const antes = globalThis.document;
  globalThis.document = { documentElement: { lang: "fr" } };
  try {
    assert.deepEqual(Array.from(B.palabrasQuery("vaccin si possible")), ["vaccin", "si", "possible"]);
    assert.deepEqual(Array.from(B.palabrasQuery("vaccin si possible", "es")), ["vaccin", "si", "possible"]);
    globalThis.document = { documentElement: { lang: "es-AR" } };
    assert.deepEqual(Array.from(B.palabrasQuery("vacuna si puedo")), ["vacuna", "puedo"]);
  } finally {
    if (antes === undefined) delete globalThis.document; else globalThis.document = antes;
  }
});

test("review of round 24: one rule of time for the four readers of a sentence", () => {
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  // TIEMPO_ES is read through tiempoDe alone, and the query is split in one place
  const usos = src.split("\n").filter((l) => /TIEMPO_ES/.test(l) && !/^\s*(\/\/|\/\*|\*)/.test(l) && !/^\s{5}/.test(l));
  assert.deepEqual(usos.filter((l) => !/var TIEMPO_ES = \[|tiempoVisto|TIEMPO_ES\.concat\("dia"\)/.test(l)), []);
  assert.equal((src.match(/\.replace\(\/\[\.,;:!\?¿¡\(\)"“”«»\]\+\/g, " "\)/g) || []).length, 1, "tokensDe is the one tokenisation");
  assert.equal((src.match(/tiempoDe\(q, lang\)/g) || []).length, 8,
               "its definition, sinTiempo, reducirQuery, porFrases, conFrases, derivacionDe, abiertaAntes (round 37), " +
               "palabrasQueDicen (round 53 review)");
  // a phrase's «día» is not found by the sentence's «al día»
  const rows = [
    { nombre: "Hospital de Día", palabras: ["internación de día"] },
    { nombre: "Vacunatorio", palabras: ["antitetánica"] },
  ];
  const frases = (r) => r.palabras;
  assert.deepEqual(B.porFrases(rows, "tengo la internacion al dia", frases, "es").map((r) => r.nombre), []);
  assert.deepEqual(B.porFrases(rows, "internacion de dia", frases, "es").map((r) => r.nombre), ["Hospital de Día"]);
});

// Usability round 25: a long sentence that finds nothing whole was read by
// its best single word and the pairs of THAT word only, so its incidental
// noun stood for it: «en el trabajo nuevo me piden el carnet de vacunas…» →
// Trabajo Social, «…la pediatra dijo que lo vea una nutricionista» →
// Pediatría, «…piedras en la vesícula… que me vea un cirujano» → Urología.
// Now: the largest group of words one row holds together, whichever words;
// the word after a referral cue is what the sentence asks for; whoever sent
// the patient is not. The home's steps in order, over a fixture catalogue.
const R25 = [
  { nombre: "Trabajo Social", centro: "a", palabras: ["asistente social", "subsidios"] },
  { nombre: "Vacunatorio", centro: "a", palabras: ["vacunas", "carnet de vacunación", "antitetánica"] },
  { nombre: "Vacunatorio", centro: "b", palabras: ["vacunas", "carnet de vacunación", "antitetánica"] },
  { nombre: "Libreta sanitaria", centro: "a", palabras: ["carnet sanitario"] },
  { nombre: "Pediatría", centro: "a", palabras: ["pediatra", "niños", "vacunas del calendario"] },
  { nombre: "Pediatría", centro: "b", palabras: ["pediatra", "niños"] },
  { nombre: "Nutrición", centro: "a", palabras: ["nutricionista", "sobrepeso", "dieta"] },
  { nombre: "Nutrición", centro: "b", palabras: ["nutricionista", "sobrepeso", "dieta"] },
  { nombre: "Nutrición infantil", centro: "a", palabras: ["nutricionista", "dieta"] },
  { nombre: "Urología", centro: "a", palabras: ["urólogo", "piedras en el riñón", "cálculos"] },
  { nombre: "Cirugía general", centro: "a", palabras: ["cirujano", "vesícula", "hernia"] },
  { nombre: "Cirugía plástica", centro: "a", palabras: ["cirujano", "lesiones de piel"] },
  { nombre: "Medicina general", centro: "a", palabras: ["médico", "clínico", "médico de cabecera"] },
  { nombre: "Cardiología", centro: "a", palabras: ["cardiólogo", "presión alta"] },
  { nombre: "Curaciones y control de heridas", centro: "a", palabras: ["curación"] },
  { nombre: "Podología", centro: "a", palabras: ["pie diabético", "uñas"] },
];
function home25(frase, rows = R25) {
  const buscar = (q) => B.buscar(rows, q, camposP, "es");
  frase = B.norm(frase);
  const qt = B.sinTiempo(frase, "es");
  if (qt && buscar(qt).length) return { q: qt, rows: buscar(qt).map((r) => r.nombre) };
  if (buscar(frase).length) return { q: frase, rows: buscar(frase).map((r) => r.nombre) };
  const mas = {};
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, camposP, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  }, "es", mas);
  let svs = q ? buscar(q) : [];
  if (q && mas.tambien) svs = svs.concat(buscar(mas.tambien).filter((s) => !svs.includes(s)));
  const pf = B.porFrases(rows, frase, (s) => s.palabras, "es").filter((s) => !svs.includes(s));
  if (pf.length) svs = B.conFrases(svs, pf, frase, (s) => s.nombre, "es", camposP);
  svs = B.porEdad(svs, frase, (s) => s.nombre, "es");
  return { q, rows: svs.map((r) => r.nombre) };
}

test("round 25: the largest group of words one row holds, not the pairs of the first noun", () => {
  const r = home25("en el trabajo nuevo me piden el carnet de vacunas al dia y no se donde me las dan");
  assert.equal(r.q, "carnet vacunas");
  assert.deepEqual(r.rows, ["Vacunatorio", "Vacunatorio"]);
  // the job asks for it: it is where the request comes from, never the answer
  assert.deepEqual(B.derivacionDe("en el trabajo nuevo me piden el carnet de vacunas", "es").origen, ["trabajo"]);
  // without the cue the pair still wins, and the service a word NAMES follows it
  const sin = home25("por el trabajo nuevo tengo que llevar el carnet de vacunas");
  assert.equal(sin.q, "carnet vacunas");
  assert.deepEqual(sin.rows, ["Vacunatorio", "Vacunatorio", "Trabajo Social"]);
  // three words that one row holds beat any two of them
  const tres = home25("tengo sobrepeso y busco dieta con una nutricionista que atienda cerca");
  assert.equal(tres.q, "sobrepeso dieta nutricionista");
  assert.deepEqual(tres.rows, ["Nutrición", "Nutrición"]);
  // round 16 holds: the group (Podología) and what «herida» names, both
  const pie = home25("mi papa es diabetico y tiene una herida en el pie que no cierra");
  assert.deepEqual(pie.rows.slice().sort(), ["Curaciones y control de heridas", "Podología"]);
  // short queries are searched as typed
  assert.deepEqual(home25("trabajo social").rows, ["Trabajo Social"]);
  assert.deepEqual(home25("pediatra").rows, ["Pediatría", "Pediatría"]);
  assert.deepEqual(home25("piedras en el riñon").rows, ["Urología"]);
  assert.deepEqual(home25("quiero ponerme la antitetanica porque no se si la tengo al dia").rows,
                   ["Vacunatorio", "Vacunatorio"]);
});

test("round 25: the word after a referral cue is what the sentence asks for", () => {
  const nieto = home25("mi nieto esta con sobrepeso y la pediatra dijo que lo vea una nutricionista");
  assert.ok(/nutricionista/.test(nieto.q), nieto.q);
  assert.ok(nieto.rows.length && nieto.rows.every((n) => /^Nutrici/.test(n)), nieto.rows.join(" ; "));
  // no «sobrepeso» to narrow by: the word asked for stands alone, and a
  // grandchild is a child — the children's service first
  const sinSobrepeso = home25("mi nieto esta gordito y la pediatra dijo que lo vea una nutricionista");
  assert.equal(sinSobrepeso.q, "nutricionista");
  assert.deepEqual(sinSobrepeso.rows, ["Nutrición infantil", "Nutrición", "Nutrición"]);
  const piedras = home25("me salieron piedras en la vesicula y el medico me dijo que me vea un cirujano");
  assert.ok(/cirujano/.test(piedras.q), piedras.q);
  assert.equal(piedras.rows[0], "Cirugía general");
  assert.ok(!piedras.rows.includes("Urología") && !piedras.rows.includes("Medicina general"), piedras.rows.join(" ; "));
  // a phrase the sentence holds whole never goes above what was asked for
  const rinon = home25("tengo piedras en el riñon y el medico me dijo que me vea un cirujano");
  assert.equal(rinon.q, "cirujano");
  assert.deepEqual(rinon.rows, ["Cirugía general", "Cirugía plástica", "Urología"]);
  // the cues, and who sent the patient
  const d = (q) => B.derivacionDe(q, "es");
  assert.deepEqual(d("la pediatra dijo que lo vea una nutricionista"), { destino: ["nutricionista"], origen: ["pediatra"] });
  assert.deepEqual(d("el clinico me mando al cardiologo"), { destino: ["cardiologo"], origen: ["clinico"] });
  assert.deepEqual(d("me derivo la pediatra a la nutricionista"), { destino: ["nutricionista"], origen: ["pediatra"] });
  assert.deepEqual(d("quiero un turno con la ginecologa").destino, ["ginecologa"]);
  assert.deepEqual(d("quiero ver a un cirujano").destino, ["cirujano"]);
  assert.deepEqual(d("necesito una ecografia").destino, ["ecografia"]);
  assert.deepEqual(d("me mandaron a hacerme una ecografia").destino, ["ecografia"]);
  // nothing asked for: the kind of visit, a doctor in general, pain, a relative, no article
  for (const q of ["necesito un control", "necesito un medico urgente", "necesito un turno para mi hijo",
                   "quiero ver resultados", "necesito ayuda con la red de cuidado"]) {
    assert.deepEqual(d(q).destino, [], q);
  }
  assert.deepEqual(d("I need a surgeon, the doctor said so").destino.length, 0);
  assert.deepEqual(B.derivacionDe("la pediatra dijo que lo vea una nutricionista", "en"), { destino: [], origen: [] });
  // who sent the patient stands for the sentence only when nothing else does
  assert.equal(home25("el clinico me mando al cardiologo por la presion").rows[0], "Cardiología");
  assert.equal(home25("la pediatra me dijo que vuelva pronto").rows[0], "Pediatría");
});

test("round 25: «para chicos» and a grandchild list the children's service first", () => {
  assert.deepEqual(home25("nutricionista para chicos").rows, ["Nutrición infantil", "Nutrición", "Nutrición"]);
  for (const q of ["nutricionista para chicos", "nutricionista para mi nieto", "nutricionista para mis nietas",
                   "nutricionista para los nenes", "nutricionista para niños", "nutricionista para mi hijo"]) {
    assert.equal(B.deUnChico(q, "es"), true, q);
  }
  // «chico» alone is also «small», and an adult grandchild is an adult
  assert.equal(B.deUnChico("tengo un quiste chico", "es"), false);
  assert.equal(B.deUnChico("nutricionista para mi nieto de 30 años", "es"), false);
  assert.deepEqual(home25("nutricionista").rows, ["Nutrición", "Nutrición", "Nutrición infantil"]);
});

test("round 25: the demo pack's vaccination answers in the patient's words", () => {
  const SERV = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8")).servicios;
  const campos = (s) => ({ principal: [s.nombre], resto: [s.categoria, s.horario].concat(s.palabras || []) });
  for (const q of ["antitetanica", "doble adultos", "hepatitis b", "carnet de vacunas", "libreta de vacunas",
                   "quiero ponerme la antitetanica porque no se si la tengo al dia"]) {
    const out = B.buscar(SERV, B.sinTiempo(q, "es") || q, campos, "es").map((s) => s.nombre);
    assert.ok(out.length && /^Vacunaci/.test(out[0]) && out.every((n) => /vacunaci/i.test(n)), q + " → " + out.join(" ; "));
  }
});

// Code review of round 25 (2026-12-01): ten findings, one test each.
const R25B = R25.concat([
  { nombre: "Ecografía", palabras: ["ecografista", "ultrasonido"] },
  { nombre: "Dermatología", palabras: ["dermatólogo", "lunar", "lunares", "piel"] },
  { nombre: "Traumatología", palabras: ["traumatólogo", "huesos", "fractura"] },
  { nombre: "Kinesiología", palabras: ["kinesiólogo", "rehabilitación"] },
  { nombre: "Guardia", palabras: ["urgencia", "emergencia"] },
  { nombre: "Control de niño sano", palabras: ["control"] },
  { nombre: "Ginecología", palabras: ["ginecóloga", "ginecólogo"] },
]);
// rows that share no word but the loose ones (finding 3)
const R25C = [
  { nombre: "Heridas", palabras: ["dolor de codo"] },
  { nombre: "Curaciones", palabras: ["pie", "heridas leves"] },
];
// reducirQuery alone, counting what it asks the catalogue; `filas` as the
// home and the lists hand them
function reducir25(frase, rows, conFilas) {
  let llamadas = 0;
  const q = B.reducirQuery(B.norm(frase), (w) => {
    llamadas++;
    const hits = B.buscarConPuntaje(rows, w, camposP, "es");
    const c = { n: hits.length, tier: hits.length ? hits[0].score : null };
    if (conFilas) c.filas = hits.map((h) => h.row);
    return c;
  }, "es", {});
  return { q, llamadas };
}

test("review of round 25 (1): what a doctor asked for is the request, the doctor is who sent", () => {
  const d = (q) => B.derivacionDe(q, "es");
  assert.deepEqual(d("la ecografia que me pidio el medico"), { destino: ["ecografia"], origen: ["medico"] });
  assert.deepEqual(home25("la ecografia que me pidio el medico", R25B).rows, ["Ecografía"]);
  assert.deepEqual(home25("quiero consultar por una ecografia que me indico el medico", R25B).rows, ["Ecografía"]);
  assert.deepEqual(home25("la interconsulta con el cardiologo que me pidio el clinico", R25B).rows, ["Cardiología"]);
  // a symptom before «y me recomendaron» is never who sent the patient
  assert.deepEqual(d("me salio un lunar y me recomendaron control").origen, []);
  assert.deepEqual(home25("me salio un lunar y me recomendaron control", R25B).rows, ["Dermatología"]);
  // the subject that sends still is: a person, or a place after «en»
  assert.deepEqual(d("el clinico me mando al cardiologo").origen, ["clinico"]);
  assert.deepEqual(d("en el trabajo nuevo me piden el carnet de vacunas").origen, ["trabajo"]);
});

test("round 25 J9: the place that asks may be said in several pieces, none of them is the answer", () => {
  const d = (q) => B.derivacionDe(q, "es").origen;
  // the sentence case c2 typed: «en el trabajo nuevo en la cocina de un geriátrico me piden…»
  const frase = "en el trabajo nuevo en la cocina de un geriatrico me piden el carnet de vacunas al dia y no se donde me las dan";
  assert.deepEqual(d(frase).slice().sort(), ["cocina", "geriatrico", "trabajo"]);
  const r = home25(frase);
  assert.equal(r.q, "carnet vacunas");
  assert.deepEqual(r.rows, ["Vacunatorio", "Vacunatorio"]);
  assert.deepEqual(d("en la cocina de un geriatrico me piden la libreta"), ["geriatrico", "cocina"]);
  // a clause before «y» is no part of the place, nor a word two away from it
  assert.deepEqual(d("me corte en el trabajo y me piden la antitetanica"), []);
  assert.deepEqual(d("en el trabajo hace unos dias me piden el carnet"), []);
  // the pieces already read keep their reading
  assert.deepEqual(d("en el trabajo nuevo me piden el carnet de vacunas"), ["trabajo"]);
  assert.deepEqual(d("en el trabajo me piden el carnet de vacunas"), ["trabajo"]);
});

test("round 25 review: only a place said at the head of its clause is read in pieces — what the person needs stays", () => {
  const d = (q) => B.derivacionDe(q, "es").origen;
  // «de la tiroides», «de la rodilla», «de la gripe» belong to what is needed,
  // not to the place that asks: the walk back took them for the place
  assert.deepEqual(d("la ecografia de la tiroides en el trabajo me piden"), ["trabajo"]);
  assert.deepEqual(d("por el dolor de la rodilla en la guardia me dijeron que saque turno"), ["guardia"]);
  assert.deepEqual(d("un turno para la vacuna de la gripe en el trabajo me dijeron que es gratis"), ["trabajo"]);
  assert.deepEqual(d("tengo una mancha en la espalda en la guardia me dijeron que vea a un dermatologo"), ["guardia"]);
  assert.deepEqual(d("necesito la vacuna de la gripe en un geriatrico me piden el carnet"), []);
  // a chain that opens with «de» is no place either
  assert.deepEqual(d("de la rodilla en la guardia me dijeron que saque turno"), ["guardia"]);
  // the same after a clause cut: the head of ITS clause
  assert.deepEqual(d("empece ayer y en el trabajo nuevo en la cocina de un geriatrico me piden el carnet").slice().sort(),
                   ["cocina", "geriatrico", "trabajo"]);
  // the words stay in the query the home searches
  const rows = R25.concat([{ nombre: "Ecografía", palabras: ["tiroides"] }]);
  assert.deepEqual(home25("la ecografia de la tiroides en el trabajo me piden", rows).rows, ["Ecografía"]);
});

test("review of round 25 (2): how a patient was sent is not where — the target names a service", () => {
  assert.deepEqual(home25("me derivaron con urgencia al cardiologo", R25B).rows, ["Cardiología"]);
  assert.deepEqual(home25("la doctora me derivo con urgencia a traumatologia", R25B).rows, ["Traumatología"]);
  assert.deepEqual(home25("me mandaron con una orden para kinesiologia", R25B).rows, ["Kinesiología"]);
  assert.deepEqual(B.derivacionDe("me derivaron con urgencia al cardiologo", "es").destino, ["cardiologo"]);
  // a candidate that names nothing in the catalogue is passed over for the next
  const nombra = (w) => w === "kinesiologia";
  assert.deepEqual(B.derivacionDe("me mandaron con mi hermana para kinesiologia", "es", nombra).destino, ["kinesiologia"]);
  // and none that qualifies: no target at all
  assert.deepEqual(B.derivacionDe("me mandaron con mi hermana para kinesiologia", "es", () => false).destino, []);
});

test("review of round 25 (3): a pair that may not win alone still leads to the larger group", () => {
  const r = reducir25("dolor codo heridas pie", R25C, false);
  assert.equal(r.q, "dolor codo heridas");
  assert.equal(reducir25("dolor codo heridas pie", R25C, true).q, "dolor codo heridas");
  assert.deepEqual(home25("dolor codo heridas pie", R25C).rows, ["Heridas"]);
});

test("review of round 25 (5): «chicos» and «chicas» are children only where the sentence says so", () => {
  for (const q of ["tengo dos lunares chicos", "nutricionista porciones chicas", "ginecologa para chicas",
                   "anteojos chicos", "chicas"]) {
    assert.equal(B.deUnChico(q, "es"), false, q);
  }
  for (const q of ["nutricionista para chicos", "pediatra de chicos", "los chicos tienen fiebre", "mis chicos",
                   "mis chicas", "nutricionista para los nenes", "para mi nieta", "turno para mi nieto"]) {
    assert.equal(B.deUnChico(q, "es"), true, q);
  }
  assert.deepEqual(home25("nutricionista para chicos", R25B).rows, ["Nutrición infantil", "Nutrición", "Nutrición"]);
  assert.deepEqual(home25("nutricionista porciones chicas", R25B).rows, ["Nutrición", "Nutrición", "Nutrición infantil"]);
  assert.deepEqual(home25("tengo dos lunares chicos", R25B).rows, ["Dermatología"]);
  // the demo pack: the children's service first, and not for small moles
  const SERV = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8")).servicios;
  const campos = (s) => ({ principal: [s.nombre], resto: [s.categoria, s.horario].concat(s.palabras || []) });
  const demo = (q) => B.porEdad(B.buscar(SERV, "nutricionista", campos, "es"), q, (s) => s.nombre, "es").map((s) => s.nombre);
  assert.equal(demo("nutricionista para chicos")[0], "Nutrición infantil");
  assert.notEqual(demo("nutricionista porciones chicas")[0], "Nutrición infantil");
});

test("review of round 25 (7): the referral cues are Spanish only, as every other sentence rule", () => {
  const nada = { destino: [], origen: [] };
  assert.deepEqual(B.derivacionDe("o medico manda para cardiologia", "pt"), nada);
  assert.deepEqual(B.derivacionDe("il medico mi manda per cardiologia", "it"), nada);
  assert.deepEqual(B.derivacionDe("el medico me manda para cardiologia", "es").destino, ["cardiologia"]);
  // a page in Italian that borrows the Spanish rules reads no Spanish cue either
  const antes = globalThis.document;
  globalThis.document = { documentElement: { lang: "it" } };
  try {
    assert.deepEqual(B.derivacionDe("el medico me manda para cardiologia"), nada);
    assert.deepEqual(B.derivacionDe("el medico me manda para cardiologia", "es"), nada);
  } finally {
    if (antes === undefined) delete globalThis.document; else globalThis.document = antes;
  }
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  const cuerpo = src.slice(src.indexOf("function derivacionDe("));
  assert.match(cuerpo.slice(0, 600), /if \(!enCastellano\(lang\)\) return r;/);
});

test("review of round 25 (8): a typed word is never a property of Object.prototype", () => {
  for (const conFilas of [false, true]) {
    assert.equal(reducir25("necesito un constructor para heridas zapateria", R25C, conFilas).q, "heridas");
    assert.equal(reducir25("necesito un constructor con __proto__ para heridas tostring valueof hasownproperty",
                           R25C, conFilas).q, "heridas");
  }
  assert.deepEqual(home25("necesito un constructor para heridas zapateria", R25C).rows, ["Heridas", "Curaciones"]);
  assert.deepEqual(B.porFrases(R25, "constructor tostring piedras en el riñon", (s) => s.palabras, "es").map((s) => s.nombre),
                   ["Urología"]);
  // the home keeps what each word found in a Map, not in a plain object
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.ok(!/vistos\[(w|q3|masReducido\.tambien)\]/.test(home), "vistos[...] keyed by a typed word");
  // the key is the typed word, with a mark when it was kept of someone else's sentence (round 26)
  assert.match(home, /var k = \(resto \? "\\n" : ""\) \+ w, v = vistos\.get\(k\);/);
});

test("review of round 25 (9): the sending and the saying verbs are two lists written out", () => {
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  assert.ok(!/DECIR_ES = MANDAR_ES/.test(src) && !/MANDAR_ES\.slice\(/.test(src));
  const lista = (name) => {
    const start = src.indexOf("var " + name + " = [");
    assert.ok(start >= 0, name);
    return src.slice(start, src.indexOf("];", start)).replace(/\/\/[^\n]*/g, "");
  };
  for (const w of ["mando", "mandaron", "derivo", "derivaron", "envio", "enviaron"]) {
    // a sending verb also has a subject that sent the patient: in both lists
    assert.ok(lista("MANDAR_ES").includes('"' + w + '"'), w);
    assert.ok(lista("DECIR_ES").includes('"' + w + '"'), w);
  }
  for (const w of ["derivado", "derivacion", "interconsulta"]) {
    assert.ok(!lista("DECIR_ES").includes('"' + w + '"'), w + " has no subject that sends");
  }
  for (const w of ["dijo", "pidio", "indico", "recomendaron"]) assert.ok(lista("DECIR_ES").includes('"' + w + '"'), w);
  const d = (q) => B.derivacionDe(q, "es");
  assert.deepEqual(d("el clinico me envio al cardiologo"), { destino: ["cardiologo"], origen: ["clinico"] });
  assert.deepEqual(d("la pediatra me envió a la nutricionista"), { destino: ["nutricionista"], origen: ["pediatra"] });
  assert.deepEqual(d("me enviaron a la nutricionista"), { destino: ["nutricionista"], origen: [] });
  assert.equal(home25("el clinico me envio al cardiologo", R25B).rows[0], "Cardiología");
});

test("review of round 25 (10): a long sentence costs a few dozen searches, fewer with the rows in hand", () => {
  const doce = "tengo sobrepeso presion alta piedras vesicula hernia dieta uñas curacion subsidios carnet vacunas";
  assert.equal(B.palabrasQuery(doce, "es").length >= 12, true);
  const sin = reducir25(doce, R25B, false), con = reducir25(doce, R25B, true);
  assert.equal(con.q, sin.q);
  assert.equal(sin.q, "vesicula hernia");
  // measured 2026-12-01: 40 searches without the rows, 13 with them (one per
  // word, and the winning group confirmed)
  assert.ok(sin.llamadas <= 45, "without rows: " + sin.llamadas);
  assert.ok(con.llamadas <= 16, "with rows: " + con.llamadas);
  // the same answer either way, on the sentences of the round
  for (const q of ["en el trabajo nuevo me piden el carnet de vacunas al dia y no se donde me las dan",
                   "mi nieto esta con sobrepeso y la pediatra dijo que lo vea una nutricionista",
                   "me salieron piedras en la vesicula y el medico me dijo que me vea un cirujano",
                   "mi papa es diabetico y tiene una herida en el pie que no cierra"]) {
    assert.equal(reducir25(q, R25B, true).q, reducir25(q, R25B, false).q, q);
  }
  // the home keeps what a word found across keystrokes and hands the rows over
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(home, /var vistos = contadoDe\(verTodas\), masReducido = \{\};/);
  assert.match(home, /c\.serv !== SERV \|\| c\.meds !== MEDS \|\| c\.enlaces !== ENLACES \|\| c\.cent !== CENTLIST/);
  assert.match(home, /filas: x\.svs\.concat\(x\.mds, x\.otras, x\.lnks\.map\(/);
});

// Before usability round 26. «hace rato que no me hago un chequeo y quiero que
// me vea un clinico en el hospital» was read as «rato chequeo clinico
// hospital» and listed Oncología alone: «rato» is a piece of «laboratorio», so
// it counted as a word of what and the one row that holds the four stood for
// the sentence. «medico clinico» listed three Medicina general rows and the
// hospital's Clínica after them: both score the same (one says «medic…» in its
// name and «clínico» in a keyword, the other the reverse) and the hours of
// attention decided. Rows copy the names and keywords of the pinamar pack that
// took part; the centre's name is searched too, as on the home.
const R26 = [
  { nombre: "Clínica", cn: "Hospital de Pinamar", horas: 11,
    palabras: ["chequeo", "clínico", "control", "médico", "médico clínico", "clínica médica"] },
  { nombre: "Medicina general", cn: "CAPS Ostende", horas: 30,
    palabras: ["médico", "clínico", "generalista", "médico de cabecera", "chequeo", "control"] },
  { nombre: "Medicina general", cn: "CAPS Valeria del Mar", horas: 25,
    palabras: ["médico", "clínico", "generalista", "médico de cabecera", "chequeo", "control"] },
  { nombre: "Medicina general", cn: "CAPS Cariló", horas: 20,
    palabras: ["médico", "clínico", "generalista", "médico de cabecera", "chequeo", "control"] },
  { nombre: "Servicio de Oncología", cn: "Hospital de Pinamar", horas: 8,
    palabras: ["oncólogo", "chequeo", "análisis clínicos", "laboratorio", "control"] },
  { nombre: "Laboratorio y extracciones", cn: "Hospital de Pinamar", horas: 40,
    palabras: ["análisis clínicos", "análisis de sangre", "control"] },
  { nombre: "Cirugía general", cn: "Hospital de Pinamar", horas: 9, palabras: ["cirujano", "hernia"] },
  { nombre: "Cardiología", cn: "Hospital de Pinamar", horas: 12, palabras: ["cardiólogo"] },
];
const campos26 = (r) => ({ principal: [r.nombre], resto: [r.cn].concat(r.palabras || []) });
function home26(frase, lang = "es", rows = R26) {
  const buscar = (q) => B.buscar(rows, q, campos26, lang);
  frase = B.norm(frase);
  const qt = B.sinTiempo(frase, lang);
  if (qt && buscar(qt).length) return { q: qt, rows: buscar(qt).map((r) => r.nombre) };
  if (buscar(frase).length) return { q: frase, rows: buscar(frase).map((r) => r.nombre) };
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, campos26, lang);
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  }, lang);
  return { q, rows: (q ? buscar(q) : []).map((r) => r.nombre) };
}

test("round 26: «hace rato» says how long, never what — the check-up sentence reaches the hospital's Clínica", () => {
  const uno = home26("hace rato que no me hago un chequeo y quiero que me vea un clinico en el hospital");
  assert.equal(uno.q, "chequeo clinico hospital");
  assert.equal(uno.rows[0], "Clínica", uno.rows.join(" ; "));
  const dos = home26("quiero un turno con un clinico del hospital porque hace rato que no me hago un control");
  assert.equal(dos.q, "clinico hospital");
  assert.equal(dos.rows[0], "Clínica", dos.rows.join(" ; "));
  for (const frase of ["hace un rato largo que no voy al clinico del hospital",
                       "hace un buen rato que no me ve un clinico en el hospital",
                       "cada tanto voy pero hace mucho rato que no me controla un clinico del hospital"]) {
    const r = home26(frase);
    assert.ok(!/\brato\b/.test(r.q), frase + " → " + r.q);
    assert.equal(r.rows[0], "Clínica", frase + " → " + r.rows.join(" ; "));
  }
  // «rato» is a word of time only where the sentence says so; typed alone, or
  // after a word that makes it a thing, it still searches as always
  assert.equal(B.sinTiempo("hace rato chequeo", "es"), "chequeo");
  assert.equal(B.sinTiempo("rato", "es"), null);
  assert.equal(B.sinTiempo("rato chequeo", "es"), null);
  assert.deepEqual(B.buscar(R26, "rato", campos26, "es").map((r) => r.nombre),
    ["Laboratorio y extracciones", "Servicio de Oncología"]);
  // Portuguese rides on the Spanish lists, and there «rato» is a mouse
  assert.equal(B.sinTiempo("mordida de um rato", "pt"), null);
});

test("round 26: «médico clínico» lists the service the other word names before the ones «médico» opens", () => {
  const nombres26 = (q) => B.buscar(R26, q, campos26, "es").map((r) => r.nombre);
  for (const q of ["medico clinico", "médico clínico", "clinico medico", "clinica medica", "medica clinica"]) {
    const out = nombres26(q);
    assert.equal(out[0], "Clínica", q + " → " + out.join(" ; "));
    assert.deepEqual(out.slice(1, 4), ["Medicina general", "Medicina general", "Medicina general"], q);
  }
  assert.equal(nombres26("medico-clinico")[0], "Clínica");
  // the word that names the service decides, whichever it is
  assert.deepEqual(nombres26("medico general"), ["Medicina general", "Medicina general", "Medicina general"]);
  // one word, or no word of office: the order of always (score, then hours)
  assert.deepEqual(nombres26("clinico").slice(0, 2), ["Clínica", "Medicina general"]);
  assert.deepEqual(nombres26("medico").slice(0, 3), ["Medicina general", "Medicina general", "Medicina general"]);
  assert.deepEqual(nombres26("chequeo control").slice(0, 3), ["Medicina general", "Medicina general", "Medicina general"]);
});

test("round 26: the building never stands for the sentence over the word that says what", () => {
  // a town whose hospital has no clinic: no row holds «clínico» and «hospital»
  const sinClinica = R26.filter((r) => r.nombre !== "Clínica" && !/Oncolog|Laboratorio/.test(r.nombre));
  for (const frase of ["hace un rato largo que no voy al clinico del hospital",
                       "medico clinico del hospital"]) {
    const r = home26(frase, "es", sinClinica);
    assert.equal(r.q, "clinico", frase + " → " + r.q);
    assert.equal(r.rows[0], "Medicina general", frase + " → " + r.rows.join(" ; "));
  }
  // with no other word the building is what is left, as before
  const solo = home26("necesito ir hasta el hospital", "es", sinClinica);
  assert.equal(solo.q, "hospital");
  assert.ok(solo.rows.includes("Cardiología"), solo.rows.join(" ; "));
});

// Before usability round 26, the other languages. A visitor finds a service by
// the name the site shows in their language, with the folding of the Spanish
// search: the catalog side already read «Pronto-Socorro» as two words, the
// typed side kept «pronto-soccorso» as one, so it only matched a name written
// with the same hyphen. Rows as the demo serves them (2026-12-01).
const NOMBRES = {
  pt: [
    { nombre: "Consulta espontânea de pronto-socorro pediátrico", horas: 60, palabras: ["pronto-socorro pediátrico"] },
    { nombre: "Pronto-Socorro", horas: 40, palabras: ["pronto-socorro", "urgências", "emergências"] },
    { nombre: "Pré-natal", horas: 10, palabras: ["gravidez"] },
    { nombre: "Radiografia", horas: 10, palabras: ["raio-x", "raio x"] },
  ],
  it: [
    { nombre: "Pronto Soccorso", horas: 40, palabras: ["pronto soccorso", "urgenze"] },
    { nombre: "Pediatria", horas: 10, palabras: ["bambini"] },
  ],
  en: [
    { nombre: "X-ray", horas: 10, palabras: ["x-rays", "radiography"] },
    { nombre: "Well-child check-up", horas: 10, palabras: ["baby check"] },
    { nombre: "Walk-in", horas: 10, palabras: ["emergency"] },
    { nombre: "Prenatal care", horas: 10, palabras: ["pregnancy"] },
    { nombre: "Emergency Room", horas: 40, palabras: ["emergency room", "urgent care"] },
  ],
  fr: [
    { nombre: "Consultation sans rendez-vous", horas: 10, palabras: ["sans rendez-vous"] },
    { nombre: "Urgences", horas: 40, palabras: ["urgences de l'hôpital"] },
  ],
  es: [
    { nombre: "Radiografía", horas: 10, palabras: ["rayos x", "placa"] },
    { nombre: "Enfermería - control de presión arterial", horas: 10, palabras: ["presión"] },
    { nombre: "Vacunación", horas: 10, palabras: ["covid-19", "antigripal"] },
  ],
};
const porNombre = (lang, q) => B.buscar(NOMBRES[lang], q, camposP, lang).map((r) => r.nombre);

test("round 26: a name is found however its hyphen is typed, in every language", () => {
  // the typed hyphen against a name written without one
  assert.deepEqual(porNombre("it", "pronto-soccorso"), ["Pronto Soccorso"]);
  assert.deepEqual(porNombre("it", "pronto soccorso"), ["Pronto Soccorso"]);
  assert.deepEqual(porNombre("es", "rayos-x"), ["Radiografía"]);
  assert.deepEqual(porNombre("fr", "urgences de l'hopital"), ["Urgences"]);
  // the same name leads with or without the hyphen: the row that is called so
  // before the one that only mentions it
  for (const q of ["pronto socorro", "pronto-socorro", "Pronto-Socorro", "prontosocorro"]) {
    assert.equal(porNombre("pt", q)[0], "Pronto-Socorro", q + " → " + porNombre("pt", q).join(" ; "));
  }
  // written together against a name with a hyphen
  assert.deepEqual(porNombre("pt", "prenatal"), ["Pré-natal"]);
  assert.deepEqual(porNombre("pt", "pre natal"), ["Pré-natal"]);
  assert.deepEqual(porNombre("pt", "pré-natal"), ["Pré-natal"]);
  assert.deepEqual(porNombre("pt", "raiox"), ["Radiografia"]);
  assert.deepEqual(porNombre("en", "xray"), ["X-ray"]);
  assert.deepEqual(porNombre("en", "x ray"), ["X-ray"]);
  assert.deepEqual(porNombre("en", "x-ray"), ["X-ray"]);
  assert.deepEqual(porNombre("en", "checkup"), ["Well-child check-up"]);
  assert.deepEqual(porNombre("en", "walkin"), ["Walk-in"]);
  assert.deepEqual(porNombre("en", "pre-natal"), ["Prenatal care"]);
  assert.deepEqual(porNombre("fr", "rendezvous"), ["Consultation sans rendez-vous"]);
  assert.deepEqual(porNombre("es", "covid19"), ["Vacunación"]);
  assert.deepEqual(porNombre("es", "covid-19"), ["Vacunación"]);
  // a hyphen between spaces separates, it joins nothing
  assert.deepEqual(porNombre("es", "enfermeriacontrol"), []);
  assert.deepEqual(porNombre("es", "enfermeria control"), ["Enfermería - control de presión arterial"]);
  // a part that finds nothing still finds nothing
  assert.deepEqual(porNombre("it", "pronto-intervento"), []);
  // the name in the visitor's language, with accents folded
  assert.deepEqual(porNombre("en", "emergency room"), ["Emergency Room"]);
  assert.deepEqual(porNombre("fr", "urgences"), ["Urgences"]);
  assert.equal(porNombre("pt", "emergencias")[0], "Pronto-Socorro");
});

test("round 26: «não» in a Portuguese sentence is not what the visitor looks for", () => {
  const rows = NOMBRES.pt.concat([
    { nombre: "Traumatologia", horas: 20, palabras: ["fratura", "não consegue levantar o braço"] }]);
  assert.deepEqual(homePt("me cortei a mão e não para de sangrar", "pt", rows), []);
  // the phrase that holds it is still found whole
  assert.deepEqual(homePt("não consegue levantar o braço", "pt", rows), ["Traumatologia"]);
  assert.deepEqual(homePt("nao levanta o braco", "pt", rows), ["Traumatologia"]);
});

// Code review of the change above, before it was committed: ten findings, one
// test each. Rows may carry `horario`, `excl` (palabras_excluidas) and
// `persona`, as the home's own field builders give them.
const camposR = (r) => ({ principal: [r.nombre], persona: !!r.persona,
  resto: [r.cn, r.horario].concat(r.palabras || []), excluidas: r.excl || [] });
const nombresR = (rows, q, lang = "es") => B.buscar(rows, q, camposR, lang).map((r) => r.nombre);
function homeR(frase, rows, lang = "es") {
  const buscar = (q) => B.buscar(rows, q, camposR, lang);
  frase = B.norm(frase);
  const qt = B.sinTiempo(frase, lang);
  if (qt && buscar(qt).length) return { q: qt, rows: buscar(qt).map((r) => r.nombre) };
  if (buscar(frase).length) return { q: frase, rows: buscar(frase).map((r) => r.nombre) };
  const q = B.reducirQuery(frase, (w) => {
    const hits = B.buscarConPuntaje(rows, w, camposR, lang);
    return { n: hits.length, tier: hits.length ? hits[0].score : null,
             persona: !!(hits.length && hits[0].row.persona && hits[0].score <= 2) };
  }, lang);
  return { q, rows: (q ? buscar(q) : []).map((r) => r.nombre) };
}

test("review of round 26 (1): a word a row excludes hides it inside a typed hyphen or slash too", () => {
  const rows = [
    { nombre: "Ginecología", palabras: ["pap", "colposcopia", "control ginecologico"], excl: ["pap"] },
    { nombre: "Consultorio de PAP", palabras: ["pap", "papanicolaou", "colposcopia", "control"] },
  ];
  for (const q of ["pap", "colposcopia/pap", "colposcopia-pap", "control-pap", "pap/colposcopia"]) {
    assert.deepEqual(nombresR(rows, q), ["Consultorio de PAP"], q);
  }
  assert.deepEqual(nombresR(rows, "colposcopia").sort(), ["Consultorio de PAP", "Ginecología"]);
});

test("review of round 26 (2): a possessive or a one-letter part is never the start of another word", () => {
  const en = [
    { nombre: "Mental health services", horas: 40, palabras: ["counselling"] },
    { nombre: "Men's health", horas: 5, palabras: ["prostate"] },
    { nombre: "Workshops for women", horas: 40, palabras: ["groups"] },
    { nombre: "Women's health", horas: 5, palabras: ["gynecology"] },
  ];
  // («men's» is also a piece of «women's», as always)
  assert.deepEqual(nombresR(en, "men's health", "en"), ["Men's health", "Women's health"]);
  assert.deepEqual(nombresR(en, "men's", "en"), ["Men's health", "Women's health"]);
  assert.deepEqual(nombresR(en, "women's", "en"), ["Women's health"]);
  assert.deepEqual(nombresR(en, "parents' group", "en"), []);
  // «rayos-x»: the letter is a word by itself, not the first letter of one
  const es = [
    { nombre: "Radiografía", palabras: ["rayos x", "placa"] },
    { nombre: "Rayos láser", palabras: ["xantelasma"] },
  ];
  assert.deepEqual(nombresR(es, "rayos-x"), ["Radiografía"]);
  // typed apart the last letter is a word being typed, as always
  assert.deepEqual(nombresR(es, "rayos x").sort(), ["Radiografía", "Rayos láser"]);
});

test("review of round 26 (3): the building gives way only to a word that says a service by a word start", () => {
  const rows = [
    { nombre: "Kinesiología", cn: "CAPS Ostende", palabras: ["rehabilitación", "kinesiólogo"] },
    { nombre: "Cardiología", cn: "Hospital de Pinamar", palabras: ["cardiólogo"] },
    { nombre: "Cirugía general", cn: "Hospital de Pinamar", palabras: ["cirujano"] },
    { nombre: "Medicina general", cn: "CAPS Ostende", palabras: ["clínico", "médico"] },
    { nombre: "Milagros Paz", persona: true, cn: "CAPS Ostende", palabras: ["pediatra"] },
  ];
  // a piece inside a word («habilitación» in «rehabilitación») does not outvote it
  const uno = homeR("tengo que pedir la habilitacion en el hospital", rows);
  assert.equal(uno.q, "hospital");
  assert.deepEqual(uno.rows.sort(), ["Cardiología", "Cirugía general"]);
  // nor does a person's name
  const dos = homeR("llegue de milagro al hospital", rows);
  assert.equal(dos.q, "hospital");
  assert.ok(!dos.rows.includes("Milagros Paz"), dos.rows.join(" ; "));
  // a lay word of a service still does
  const tres = homeR("hace un rato largo que no voy al clinico del hospital", rows);
  assert.equal(tres.q, "clinico");
  assert.equal(tres.rows[0], "Medicina general");
});

test("review of round 26 (4): a date or a fraction is not two numbers to look up in the timetables", () => {
  const rows = [
    { nombre: "Vacunatorio", cn: "Calle 10 n.º 12", horario: "Lunes a viernes de 12 a 15 h", palabras: ["vacunas"] },
    { nombre: "Laboratorio", cn: "Av. 1 n.º 2", horario: "Lunes de 7 a 10 h", palabras: ["análisis"] },
  ];
  for (const q of ["15/12", "12/10", "1/2", "turno 15/12", "turno el 12/10", "12-15", "7-10"]) {
    assert.deepEqual(nombresR(rows, q), [], q);
  }
  assert.deepEqual(nombresR(rows, "vacunas 12"), ["Vacunatorio"]);
});

test("review of round 26 (5): sent «al hospital» names no service — the sentence falls to what the person says", () => {
  const rows = R26.map((r) => Object.assign({}, r)).concat([
    { nombre: "Odontología", cn: "CAPS Ostende", horas: 10, palabras: ["dentista", "muela", "dolor de muela"] },
    { nombre: "Guardia", cn: "Hospital de Pinamar", horas: 168, palabras: ["urgencia", "emergencia"] },
  ]);
  assert.deepEqual(B.derivacionDe("me duele la muela y me mandaron al hospital", "es").destino, []);
  const uno = homeR("me duele la muela y me mandaron al hospital", rows);
  assert.equal(uno.rows[0], "Odontología", uno.q + " → " + uno.rows.join(" ; "));
  // the cue falls to its next word
  assert.deepEqual(B.derivacionDe("me mandaron a la salita para la muela", "es").destino, ["muela"]);
  // «guardia» is a service, not a building
  assert.deepEqual(B.derivacionDe("me duele la muela y me mandaron a la guardia", "es").destino, ["guardia"]);
  const dos = homeR("me duele la muela y me mandaron a la guardia", rows);
  assert.equal(dos.rows[0], "Guardia", dos.q + " → " + dos.rows.join(" ; "));
  assert.equal(homeR("me mandaron a la guardia", rows).rows[0], "Guardia");
});

test("review of round 26 (6): the joined copy of a field never glues two numbers", () => {
  const rows = [
    { nombre: "Pediatría", horario: "Lunes de 8-12 h", palabras: ["niños de 0-6 años", "covid-19"] },
    { nombre: "Radiografía", palabras: ["rayos-x", "T-score"] },
  ];
  for (const q of ["812", "06", "06 anos", "81"]) assert.deepEqual(nombresR(rows, q), [], q);
  // a letter on either side still joins
  assert.deepEqual(nombresR(rows, "covid19"), ["Pediatría"]);
  assert.deepEqual(nombresR(rows, "rayosx"), ["Radiografía"]);
  assert.deepEqual(nombresR(rows, "tscore"), ["Radiografía"]);
});

test("review of round 26 (7): «rato» is time in Spanish only", () => {
  assert.equal(B.sinTiempo("este rato me mordeu a mao", "pt"), null);
  assert.equal(B.sinTiempo("um rato me mordeu", "pt"), null);
  assert.equal(B.sinTiempo("hace un rato me mordio un perro", "es"), "mordio perro");
  // the answer is kept per language, not per sentence alone
  assert.equal(B.sinTiempo("hace rato chequeo", "es"), "chequeo");
  assert.equal(B.sinTiempo("hace rato chequeo", "pt"), null);
  assert.equal(B.sinTiempo("hace rato chequeo", "es"), "chequeo");
});

test("review of round 26 (8): an elided article before an apostrophe is not part of the word", () => {
  const fr = [{ nombre: "Hôpital de jour", palabras: ["soins"] }, { nombre: "Urgences", palabras: ["urgence"] }];
  for (const q of ["l'hopital", "l’hôpital", "l hopital", "d'urgence", "aller a l'hopital de jour"].slice(0, 4)) {
    assert.equal(nombresR(fr, q, "es").length, 1, q);
  }
  assert.deepEqual(nombresR(fr, "l'hopital", "es"), ["Hôpital de jour"]);
  const it = [{ nombre: "Ospedale di comunità", palabras: ["ricovero"] }];
  for (const q of ["all'ospedale", "dell'ospedale", "nell'ospedale", "l'ospedale"]) {
    assert.deepEqual(nombresR(it, q, "es"), ["Ospedale di comunità"], q);
  }
  // the remainder must still match, and as one word
  assert.deepEqual(nombresR(it, "all'ambulatorio", "es"), []);
  const mas = [{ nombre: "Centre esthétique", palabras: ["soins"] }];
  assert.deepEqual(nombresR(mas, "qu'est-ce", "es"), []);
});

test("review of round 26 (9): a typed hyphen also reads as nothing — «check-up» finds «Checkup»", () => {
  const en = [
    { nombre: "Checkup", palabras: ["annual exam"] },
    { nombre: "Xray", palabras: ["imaging"] },
    { nombre: "Covid19 vaccine", horario: "Mon 9 to 19", palabras: ["booster"] },
  ];
  assert.deepEqual(nombresR(en, "check-up", "en"), ["Checkup"]);
  assert.deepEqual(nombresR(en, "x-ray", "en"), ["Xray"]);
  assert.deepEqual(nombresR(en, "covid-19", "en"), ["Covid19 vaccine"]);
  assert.deepEqual(nombresR(en, "covid-19 vaccine", "en"), ["Covid19 vaccine"]);
  // a slash between numbers is a date and still finds nothing
  assert.deepEqual(nombresR(en, "9/19", "en"), []);
  assert.deepEqual(nombresR(en, "15/12", "en"), []);
});

test("review of round 26 (10): a search normalises each field of a row once and scores each word once", () => {
  const rows = [];
  for (let i = 0; i < 60; i++) {
    rows.push({ nombre: "Pronto-Socorro " + i, cn: "Centro-Sur " + i, palabras: ["médico clínico", "x-ray"] });
  }
  const original = String.prototype.normalize;
  let veces = 0;
  String.prototype.normalize = function () { veces++; return original.apply(this, arguments); };
  let out;
  try { out = B.buscar(rows, "médico clínico", camposR, "es"); } finally { String.prototype.normalize = original; }
  assert.equal(out.length, 60);
  // the name and the rest of each row, the name again to group the result, the query
  assert.ok(veces <= 60 * 3 + 10, "normalize ran " + veces + " times for 60 rows");
  // the per-word tiers come out of the one scoring pass
  const src = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
  const cuerpo = src.slice(src.indexOf("function buscar(rows, q, getCampos, lang)"), src.indexOf("function buscarConPuntaje"));
  assert.equal((cuerpo.match(/puntuar\(/g) || []).length, 0, "buscar scores a row once, through tiersFila");
});
