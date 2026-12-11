// Agent usability study 2026-11-29, round 19. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
// J2 (a doctor's window names the doctor and how far the others reach) is
// pinned in tests/test_no_slots_options.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as Search from "../static/platform/search.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");

// J1: «se me dobló el tobillo derecho … sigue hinchado» kept «derecho» (Trabajo
// Social's rights) and «no quiere levantar el brazo, le duele el codo» kept
// «quiere» (one Guardia phrase): neither reached Traumatología.
test("the side and the wanting of an injury sentence are filler", () => {
  const src = read("static/platform/search.mjs");
  const meta = src.slice(src.indexOf("var META_ES"), src.indexOf("];", src.indexOf("var META_ES")));
  for (const w of ["derecho", "derecha", "izquierdo", "izquierda", "quiere", "donde", "esta"]) {
    assert.ok(meta.includes('"' + w + '"'), w);
  }
  // the side alone still searches: what is left is the body part
  const rows = [{ nombre: "Traumatología", palabras: ["tobillo"] }, { nombre: "Trabajo Social", palabras: ["derechos"] }];
  const contar = (q) => Search.buscar(rows, q, (r) => ({ principal: [r.nombre], resto: r.palabras }), "es").length;
  assert.equal(Search.reducirQuery("se me doblo el tobillo derecho", contar, "es"), "tobillo");
  // a right that follows it keeps «derecho» (review of round 19)
  const salud = [{ nombre: "Trabajo Social", palabras: ["derechos", "salud"] }, { nombre: "Clínica", palabras: ["salud"] }];
  const hits = Search.buscar(salud, "derecho a la salud", (r) => ({ principal: [r.nombre], resto: r.palabras }), "es");
  assert.deepEqual(hits.map((r) => r.nombre), ["Trabajo Social"]);
});

test("an elbow or a twisted ankle has words that name traumatology", () => {
  const svs = JSON.parse(read("packs/example-town/servicios.json")).servicios;
  const pal = (id) => (svs.find((s) => s.id === id) || {}).palabras || [];
  for (const w of ["codo", "dolor de codo", "tobillo", "se me dobló"]) {
    assert.ok(pal("traumatologia-hospital").includes(w), w);
  }
  // an adult's elbow never leads with the children's ER (round 20): the elbow
  // itself is not a children's ER word, a child who cannot lift the arm is
  for (const w of ["codo", "dolor de codo", "brazo"]) {
    assert.ok(!pal("guardia-pediatrica-hospital").includes(w), w);
  }
  assert.ok(pal("guardia-pediatrica-hospital").includes("no levanta el brazo"));
  assert.ok(!pal("guardia-pediatrica-hospital").some((w) => /ca[ií]da/.test(w)));
});

// J6: «dentro de las proximas 3 semanas» typed in the case chat; the card
// showed no timing at all.
test("a counted timing reaches the card, a past one does not", () => {
  const src = read("app/modules/turnos/service.mjs");
  const RE = new Function("return " + src.match(/var PLAZO_CUENTA_RE = (\/.*\/g);/)[1])();
  const body = src.match(/function plazoCuenta\(hit\) \{([\s\S]*?)\n    \}/)[1];
  const plazoCuenta = new Function("hit", body);
  const plazo = (txt) => {
    let out = null, hit;
    const t = txt.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    RE.lastIndex = 0;
    while ((hit = RE.exec(t))) out = plazoCuenta(hit);
    return out;
  };
  assert.equal(plazo("dentro de las próximas 3 semanas"), "En 3 semanas");
  assert.equal(plazo("lo necesito en un mes"), "En un mes");
  assert.equal(plazo("dentro de una semana"), "En una semana");
  assert.equal(plazo("within the next 2 weeks"), "In 2 weeks");
  assert.equal(plazo("en los proximos diez dias si se puede"), "En diez días");
  assert.equal(plazo("within ten days"), "In ten days");
  assert.equal(plazo("me pasa hace 3 semanas"), null);
});

// Review of round 19: the count ran on every message and the last one won,
// so «lo necesito esta semana, en 15 dias viajo» printed «En 15 días» and
// «baje 5 kilos en 2 meses» printed «En 2 meses».
test("a count is read only in the answer to the timing question, a named timing wins", () => {
  const src = read("app/modules/turnos/service.mjs");
  const grab = (name) => new Function("return " + src.match(new RegExp("var " + name + " = (.*?);\\n"))[1])();
  const etiqueta = new Function("return " + src.match(/var PLAZO_ETIQUETA = (\{[\s\S]*?\});/)[1])();
  const body = src.match(/function plazoCuenta\(hit\) \{([\s\S]*?)\n    \}/)[1];
  const plazoCuenta = new Function("hit", body);
  const plazoBody = src.match(/plazo: function \(\) \{([\s\S]*?)\n        \},\n/)[1];
  const plazo = (log) => new Function("wiz", "PLAZO_RE", "PLAZO_LIBRE_RE", "PLAZO_ETIQUETA", "PLAZO_CUENTA_RE", "plazoCuenta", plazoBody)(
    { casoChatLog: log }, grab("PLAZO_RE"), grab("PLAZO_LIBRE_RE"), etiqueta, grab("PLAZO_CUENTA_RE"), plazoCuenta);
  const pregunta = { role: "assistant", texto: "¿Para cuándo necesitás que te vean?", opciones: ["Esta semana", "Este mes", "Puede esperar"] };
  const otra = { role: "assistant", texto: "¿Desde cuándo te pasa?" };
  const yo = (texto) => ({ role: "user", texto });
  assert.equal(plazo([otra, yo("baje 5 kilos en 2 meses"), pregunta, yo("en los proximos diez dias si se puede")]), "En diez días");
  assert.equal(plazo([otra, yo("baje 5 kilos en 2 meses")]), null);
  assert.equal(plazo([pregunta, yo("lo necesito esta semana, en 15 dias viajo")]), "Esta semana");
  assert.equal(plazo([pregunta, yo("Este mes")]), "Este mes");
});
