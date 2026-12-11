/* search-sentence.test.mjs — the home search with a whole sentence and with a
   short symptom word (usability round 7, 2026-11-27, findings 47 and 48), over
   the demo catalog (packs/example-town):
     - «me duele muchísimo una muela desde anoche» found only Telemedicina
       (the filler «desde» matched «atención desde casa» and won the reduction);
     - «tos» listed «Psicología adultos» and the seniors' gym (inside «adultos»);
     - «dolor de espalda» listed «Urgencias odontológicas» («dolor» alone).
   Same matcher as the home (platform/search.mjs), same field closures as
   templates/index.html, same order: buscar(), then reducirQuery().
   Run: node --test tests/search-sentence.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const pack = (f) => JSON.parse(readFileSync(new URL("../packs/example-town/" + f, import.meta.url), "utf8"));
const SERV = pack("servicios.json").servicios;
const CENTLIST = pack("centros-salud.json").centros || [];
const CENT = Object.fromEntries(CENTLIST.map((c) => [c.slug, c]));
const MEDS = pack("medicos.json").medicos || [];
const ENLACES = pack("enlaces.json").enlaces;

// templates/index.html: campoServicio / campoMedico / campoEnlace
const campoServicio = (s) => {
  const c = CENT[s.centro] || {};
  return { principal: [s.nombre], resto: [s.categoria, c.name, c.address, s.sede, s.horario].concat(s.palabras || []),
           excluidas: s.palabras_excluidas || [] };
};
const campoMedico = (m) => ({ principal: [m.nombre], resto: [m.especialidad, m.centro].concat(m.palabras || []),
                              excluidas: m.palabras_excluidas || [] });
const campoEnlace = (e) => ({ principal: [e.nombre], resto: e.palabras || [], excluidas: e.palabras_excluidas || [] });
const CATS = [[SERV, campoServicio], [MEDS, campoMedico], [ENLACES, campoEnlace]];

function todo(q) {
  return CATS.flatMap(([rows, campos]) => S.buscar(rows, q, campos, "es").map((r) => r.nombre));
}
// renderResultados: the query itself, else the words of the sentence that name something
function home(q) {
  q = S.norm(q);
  const qt = S.sinTiempo(q, "es");
  const sinT = qt ? todo(qt) : [];
  if (sinT.length) return sinT;
  const direct = todo(q);
  if (direct.length) return direct;
  const q3 = S.reducirQuery(q, (w) => {
    const n = todo(w).length;
    let tier = null;
    CATS.forEach(([rows, campos]) => {
      const top = n && S.buscarConPuntaje(rows, w, campos, "es")[0];
      if (top && (tier == null || top.score < tier)) tier = top.score;
    });
    return { n, tier };
  }, "es");
  return q3 ? todo(q3) : [];
}

test("a whole sentence about a toothache finds the dental emergency first", () => {
  const out = home("me duele muchísimo una muela desde anoche");
  assert.equal(out[0], "Urgencias odontológicas", out.join(" ; "));
  assert.ok(!out.includes("Telemedicina"), out.join(" ; "));
  assert.equal(home("me duele una muela")[0], "Urgencias odontológicas");
  assert.equal(home("dolor de muela")[0], "Urgencias odontológicas");
});

test("the filler of a sentence decides nothing, alone it is still a query", () => {
  for (const w of ["desde", "anoche", "muchísimo", "me"]) {
    assert.deepEqual(S.buscar([{ nombre: "Urgencias odontológicas", palabras: ["dolor de muela"] }],
      "muela " + w, (r) => ({ principal: [r.nombre], resto: r.palabras }), "es").length, 1, w);
  }
  // «me» typed alone is the start of «medicina»
  assert.equal(S.buscar([{ nombre: "Medicina general" }], "me", (r) => ({ principal: [r.nombre] }), "es").length, 1);
});

test("«duele» reaches what says «dolor»", () => {
  const rows = [{ nombre: "Urgencias odontológicas", palabras: ["dolor de muela"] }];
  assert.equal(S.buscar(rows, "duele muela", (r) => ({ principal: [r.nombre], resto: r.palabras }), "es").length, 1);
});

test("a short word matches the start of a word, never the inside: «tos»", () => {
  const out = home("tos");
  assert.ok(out.includes("Telemedicina"), out.join(" ; "));
  for (const n of out) assert.doesNotMatch(n, /adultos|Bustos|cognitiva/i, out.join(" ; "));
  const rows = [{ nombre: "Psicología adultos" }, { nombre: "Tos convulsa" }];
  assert.deepEqual(S.buscar(rows, "tos", (r) => ({ principal: [r.nombre] }), "es").map((r) => r.nombre), ["Tos convulsa"]);
  // a longer piece still finds the inside of a word (search study 2026-07-16)
  assert.equal(S.buscar([{ nombre: "Electrocardiograma" }], "cardio", (r) => ({ principal: [r.nombre] }), "es").length, 1);
  assert.equal(S.buscar([{ nombre: "Salud mental", palabras: ["psicología"] }], "sicolog",
    (r) => ({ principal: [r.nombre], resto: r.palabras }), "es").length, 1);
});

test("«dolor de espalda»: the word that says where wins when it finds something", () => {
  const rows = [{ nombre: "Urgencias odontológicas", palabras: ["dolor de muela"] }, { nombre: "Kinesiología", palabras: ["espalda"] }];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => S.buscar(rows, q, campos, "es").length;
  assert.equal(contar("dolor de espalda"), 0);
  assert.equal(S.reducirQuery("dolor de espalda", contar, "es"), "espalda");
  assert.deepEqual(S.buscar(rows, "espalda", campos, "es").map((r) => r.nombre), ["Kinesiología"]);
});

test("a pain sentence whose other words find nothing falls back to the pain word, never to nothing", () => {
  const rows = [{ nombre: "Guardia", palabras: ["dolor"] }, { nombre: "Cardiología" }];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => S.buscar(rows, q, campos, "es").length;
  assert.equal(S.reducirQuery("dolor de rodilla", contar, "es"), "dolor");
  assert.equal(S.reducirQuery("me duele mucho la cabeza", contar, "es"), "duele");
  // the demo catalogue has nothing for «ceja»: what «dolor» finds is shown (Guardia among it)
  const out = home("dolor de ceja");
  assert.ok(out.length, "empty");
  assert.ok(out.includes("Guardia"), out.join(" ; "));
  assert.deepEqual(out, home("dolor"));
  // «dolor de espalda» (round 18) and «dolor de codo» (round 19) are Traumatología phrases
  assert.ok(home("dolor de espalda").includes("Traumatología"), home("dolor de espalda").join(" ; "));
  assert.ok(home("dolor de codo").includes("Traumatología"), home("dolor de codo").join(" ; "));
});

test("reducirQuery without a language reads the active one (Spanish in Node)", () => {
  const rows = [{ nombre: "Guardia", palabras: ["dolor"] }, { nombre: "Kinesiología", palabras: ["espalda"] }];
  const contar = (q) => S.buscar(rows, q, (r) => ({ principal: [r.nombre], resto: r.palabras }), "es").length;
  assert.equal(S.reducirQuery("dolor de espalda", contar), "espalda");
  assert.equal(S.reducirQuery("mi mama tiene dolor de rodilla", contar), "dolor");
});

test("an unmatched single letter passes only as a Latin letter, the last word too", () => {
  const campos = (r) => ({ principal: [r.nombre] });
  const rows = [{ nombre: "Castración de gato" }];
  // «a» in the middle of a sentence decides nothing
  assert.equal(S.buscar(rows, "castrar a gato", campos, "es").length, 1);
  // a letter last ranks the rows it starts a word of first and drops none:
  // «hepatitis B» lists every row «hepatitis» lists (usability round 53, J2;
  // before it, «castración x» found nothing)
  assert.equal(S.buscar(rows, "castracion g", campos, "es").length, 1);
  assert.equal(S.buscar(rows, "castracion x", campos, "es").length, 1);
  assert.equal(S.buscar(rows, "x", campos, "es").length, 0);
  // a single character of another script is a whole word, as before
  const cjk = [{ nombre: "心臟科" }];
  assert.equal(S.buscar(cjk, "心 眼", campos, "es").length, 0);
  assert.equal(S.buscar(cjk, "心 臟", campos, "es").length, 1);
});

test("«clínico» and the street of the center beat «control» in a sentence (round 12)", () => {
  // usability round 12, 2026-11-29: the sentence listed twenty «Control …»
  // services and no general practitioner
  const q = S.norm("necesito un clínico en la salita de Harbor Ave. para un control");
  assert.equal(todo(q).length, 0);
  const contar = (w) => {
    const n = todo(w).length;
    let tier = null;
    CATS.forEach(([rows, campos]) => {
      const top = n && S.buscarConPuntaje(rows, w, campos, "es")[0];
      if (top && (tier == null || top.score < tier)) tier = top.score;
    });
    return { n, tier };
  };
  const q3 = S.reducirQuery(q, contar, "es");
  const rows = S.buscar(SERV, q3, campoServicio, "es");
  assert.ok(rows.length, q3);
  assert.equal(rows[0].nombre, "Medicina general", q3);
  assert.equal(rows[0].centro, "lakeview-clinic", q3);
  // «control» alone still finds the check-ups
  assert.ok(S.buscar(SERV, "control", campoServicio, "es").length > 3);
  assert.ok(todo(S.norm("necesito un control")).length > 3);
});

test("a word of time never narrows the kept word to one timetable (round 12 review)", () => {
  const rows = [
    { nombre: "Pediatra Ana", horario: "lunes por la mañana" },
    { nombre: "Pediatra Bruno", horario: "martes" },
    { nombre: "Pediatra Carla", horario: "jueves por la tarde" },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: [r.horario] });
  let llamadas = 0;
  const contar = (q) => {
    llamadas += 1;
    const hits = S.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  assert.equal(contar("pediatra martes tarde").n, 0);
  llamadas = 0;
  // «pediatra martes» would leave only Bruno: every pediatrician stays
  assert.equal(S.reducirQuery("pediatra martes tarde", contar, "es"), "pediatra");
  // each piece is counted once: three words and the whole sentence
  assert.ok(llamadas <= 4, String(llamadas));
});

test("round 13 on the demo catalog: «el martes» keeps every pediatrician", () => {
  const all = home("pediatra");
  const out = home("necesito un pediatra el martes para mi hijo");
  const peds = all.filter((n) => MEDS.some((m) => m.nombre === n));
  assert.ok(peds.length > 1, all.join(" ; "));
  for (const p of peds) assert.ok(out.includes(p), p + " missing from: " + out.join(" ; "));
  assert.deepEqual(home("pediatra martes"), all);
});

test("round 14: a whole sentence in a list's own box is read by the words that name a row", () => {
  const rows = [
    { nombre: "Extracción de sangre", horario: "lunes a viernes 7 a 10" },
    { nombre: "Odontología", horario: "jueves por la mañana" },
    { nombre: "Vacunación", horario: "martes" },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: [r.horario] });
  const contar = (q) => {
    const hits = S.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  assert.equal(S.reducirQuery("quiero sacarme sangre el jueves temprano", contar, "es"), "sangre");
  assert.equal(S.sinTiempo("sangre temprano", "es"), "sangre", "«temprano» says when");
  // «médico» says a doctor, the other word says which; alone it still searches
  const esp = [
    { nombre: "Neumología", palabras: ["pulmones", "tos"] },
    { nombre: "Clínica médica", palabras: ["médico de cabecera"] },
  ];
  const cEsp = (r) => ({ principal: [r.nombre], resto: r.palabras });
  assert.deepEqual(S.buscar(esp, "médico de los pulmones", cEsp, "es").map((r) => r.nombre), ["Neumología"]);
  assert.deepEqual(S.buscar(esp, "médico", cEsp, "es").map((r) => r.nombre), ["Clínica médica"]);
  // anywhere else «médico» stays a word of the query: «médico general» is
  // not «general», «clínica médica» not every «Clínica …»
  const gen = [
    { nombre: "Medicina general", palabras: [] },
    { nombre: "Cirugía general", palabras: [] },
    { nombre: "Clínica médica", palabras: [] },
    { nombre: "Clínica odontológica", palabras: [] },
  ];
  assert.deepEqual(S.buscar(gen, "médico general", cEsp, "es").map((r) => r.nombre), ["Medicina general"]);
  assert.deepEqual(S.buscar(gen, "clínica médica", cEsp, "es").map((r) => r.nombre), ["Clínica médica"]);
  // «ano» is a body part and «tercera edad» a service: never dropped
  const cuerpo = [{ nombre: "Proctología", palabras: ["ano"] }, { nombre: "Odontología", palabras: ["dolor"] }];
  const cCuerpo = (q) => {
    const hits = S.buscarConPuntaje(cuerpo, q, cEsp, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  assert.equal(S.reducirQuery("me duele el ano", cCuerpo, "es"), "ano");
  // «Hospital de día» keeps its day
  assert.equal(S.sinTiempo("hospital de día", "es"), null);
  const listing = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
  assert.match(listing, /if \(reduccion\.q3\) rows = porConsulta\(todas, norm\(reduccion\.q3\)\);/);
  // a professional's name never wins a sentence over the specialty (round 9)
  assert.match(listing, /persona: CON_PERSONAS && tier != null && tier <= 2/);
});

test("round 14 on the demo catalog: a child's age never beats the specialty", () => {
  const all = home("nutricionista");
  assert.ok(all.length > 1, all.join(" ; "));
  // «años» found only the one timetable that says it (Telemedicina) and won
  assert.deepEqual(home("busco nutricionista para mi nene de 7 años el jueves"), all);
  assert.deepEqual(home("nutricionista para mi hija de 8 meses"), all);
});

test("round 13: a weekday is never read together with the specialty", () => {
  const rows = [
    { nombre: "Pediatra Ana", horario: "lunes por la mañana" },
    { nombre: "Pediatra Bruno", horario: "martes" },
    { nombre: "Pediatra Carla", horario: "jueves por la tarde" },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: [r.horario] });
  const contar = (q) => {
    const hits = S.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  // two words left after the filler: «pediatra martes» found Bruno alone and won
  assert.equal(S.reducirQuery("necesito un pediatra el martes para mi hijo", contar, "es"), "pediatra");
  // typed short, the home searches without the weekday first
  assert.equal(S.sinTiempo("pediatra martes", "es"), "pediatra");
  const sin = S.sinTiempo("pediatra el miércoles a la mañana", "es");
  assert.match(sin, /pediatra/);
  assert.doesNotMatch(sin, /mi.rcoles|ma.ana/, "accents folded too");
  assert.equal(S.sinTiempo("martes", "es"), null, "a weekday alone is searched as typed");
  assert.equal(S.sinTiempo("pediatra", "es"), null);
  assert.equal(S.sinTiempo("pediatra tuesday", "en"), null);
  // what is left must say what: a bare number never replaces the query
  assert.equal(S.sinTiempo("turno martes 15", "es"), null);
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.ok(home.includes("var qt = Search.sinTiempo ? Search.sinTiempo(q) : null;"));
  // the search box of a listing (/doctors, a specialty, a center) does the same
  const listing = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
  assert.match(listing, /var qt = Search\.sinTiempo \? Search\.sinTiempo\(state\.q\) : null;/);
  assert.match(listing, /rows = porTema\.length \? porTema : porConsulta\(rows, q\);/);
});

// renderResultados after the reduction: the phrase a sentence holds whole,
// the children's service of the cluster, then the age order (round 16)
function homeServicios(q) {
  q = S.norm(q);
  const qt = S.sinTiempo(q, "es");
  const buscarSv = (x) => S.buscar(SERV, x, campoServicio, "es");
  const q1 = qt && todo(qt).length ? qt : q;
  let svs = buscarSv(q1);
  let reducido = false;
  if (!todo(q1).length) {
    const mas = {};
    const q3 = S.reducirQuery(q, (w) => {
      const n = todo(w).length;
      let tier = null;
      CATS.forEach(([rows, campos]) => {
        const top = n && S.buscarConPuntaje(rows, w, campos, "es")[0];
        if (top && (tier == null || top.score < tier)) tier = top.score;
      });
      return { n, tier };
    }, "es", mas);
    svs = q3 ? buscarSv(q3) : [];
    // the word that names a service and stayed out of the group (round 25)
    if (q3 && mas.tambien) svs = svs.concat(buscarSv(mas.tambien).filter((s) => !svs.includes(s)));
    reducido = !!q3;
  }
  if (reducido) {
    const pf = S.porFrases(SERV, q, (s) => s.palabras, "es").filter((s) => !svs.includes(s));
    if (pf.length) svs = S.conFrases(svs, pf, q, (s) => s.nombre, "es", campoServicio);
  }
  svs = S.conVariantes(svs, SERV, null, q, "es");
  return S.porEdad(svs, q, (s) => s.nombre, "es").map((s) => s.nombre);
}

test("round 16: a piece inside a word never beats the start of a word in a sentence", () => {
  // «frío» sits inside «resfrío» (Telemedicina), «muela» starts a word of
  // «dolor de muela»: the child's toothache found only Telemedicina
  const out = homeServicios("mi hijo de 6 años tiene dolor de muela cuando toma algo frío o come helado");
  assert.equal(out[0], "Odontopediatría", out.join(" ; "));
  assert.ok(out.includes("Urgencias odontológicas"), out.join(" ; "));
  // «hace tres días» says how long, never what — its amount too since round
  // 40 (J2): the «tres» left over joined a curated phrase of another service
  assert.equal(S.sinTiempo("fiebre hace tres dias", "es"), "fiebre");
});

test("round 16: the children's service of a cluster comes with what was found", () => {
  assert.ok(homeServicios("odontología").includes("Odontopediatría"));
  assert.ok(homeServicios("odontólogo").includes("Odontopediatría"));
  // only for a child or the cluster's own name: an adult's toothache stays
  assert.ok(!homeServicios("muela").includes("Odontopediatría"));
  const rows = [
    { nombre: "Odontología general", cluster: "odontologia", edad: { max: null } },
    { nombre: "Odontopediatría", cluster: "odontologia", edad: { max: 12 } },
    { nombre: "Nutrición infantil", cluster: "nutricion", edad: { max: 14 } },
  ];
  assert.deepEqual(S.conVariantes([rows[0]], rows, null, "dentista para mi hija", "es").map((r) => r.nombre),
    ["Odontología general", "Odontopediatría"]);
  // the visitor's own age keeps it out of her own search…
  assert.deepEqual(S.conVariantes([rows[0]], rows, () => false, "odontología", "es"), [rows[0]]);
  // …and not out of the one she makes for her child (code review of round 27)
  assert.deepEqual(S.conVariantes([rows[0]], rows, () => false, "dentista para mi hija", "es").map((r) => r.nombre),
    ["Odontología general", "Odontopediatría"]);
});

test("round 16: a sentence holding a curated phrase whole finds its service", () => {
  const out = homeServicios("mi papá es diabético y tiene una herida en el pie que le duele al caminar");
  assert.ok(out.some((n) => /^Podolog/.test(n)), out.join(" ; "));
  assert.ok(out.some((n) => /^Curaciones/.test(n)), out.join(" ; "));
  assert.ok(!out.some((n) => /infantil/.test(n)), out.join(" ; "));
  // every content word of the phrase, in any order; one word is not enough
  const rows = [{ nombre: "Podología", palabras: ["pie diabético"] }];
  assert.equal(S.porFrases(rows, "le duele el pie", (r) => r.palabras, "es").length, 0);
  assert.equal(S.porFrases(rows, "diabética con el pie lastimado", (r) => r.palabras, "es").length, 1);
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(home, /if \(reducido && Search\.porFrases\)/);
  assert.match(home, /svs = Search\.conVariantes\(svs, SERV, aptoEdad, q\);/);
});
