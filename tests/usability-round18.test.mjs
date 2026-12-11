// Agent usability study 2026-11-29, round 18. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
// J3 (the calendar line says the last day that can be chosen) is pinned in
// tests/test_no_slots_options.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");

// J1: «me golpeé el hombro … me duele al levantar el brazo» and «se cayó de
// la bici, la muñeca está hinchada» found Guardia and Oncología, never
// Traumatología.
test("an injury sentence has words that name traumatology", () => {
  const svs = JSON.parse(read("packs/example-town/servicios.json")).servicios;
  const pal = (id) => (svs.find((s) => s.id === id) || {}).palabras || [];
  const trauma = pal("traumatologia-hospital");
  for (const w of ["golpe", "dolor al levantar el brazo", "muñeca hinchada", "dolor de hombro", "rodilla"]) {
    assert.ok(trauma.includes(w), w);
  }
  assert.ok(pal("guardia-pediatrica-hospital").includes("muñeca hinchada"));
  // «caída» in a child's words sent «caída del pelo» to the children's ER
  assert.ok(!pal("guardia-pediatrica-hospital").some((w) => /ca[ií]da/.test(w)));
});

// J2: «antes de fin de año, en estas dos semanas» typed; the card said
// «Pediste: Cualquier horario».
test("an end-of-year or two-weeks timing reaches the card", () => {
  const service = read("app/modules/turnos/service.mjs");
  const RE = new Function("return " + service.match(/var PLAZO_LIBRE_RE = (\/.*\/g);/)[1])();
  const ETIQUETA = new Function("return " + service.match(/var PLAZO_ETIQUETA = (\{[\s\S]*?\});/)[1])();
  const plazo = (txt) => {
    let out = null, hit;
    const t = txt.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    RE.lastIndex = 0;
    while ((hit = RE.exec(t))) out = ETIQUETA[hit[1]] || out;
    return out;
  };
  assert.equal(plazo("Antes de fin de año"), "Antes de fin de año");
  assert.equal(plazo("antes de fin de año, en estas dos semanas"), "En dos semanas");
  assert.equal(plazo("para fin de mes"), "Este mes");
  assert.equal(plazo("within two weeks"), "In two weeks");
  // a bare «Cualquier horario» is the slotless contract, not her choice
  // …so the real card (static/platform/appointment-card.mjs) says nothing was asked.
  const draw = (pref) => card({ dates: null }).cardHtml({ id: 1, estado: "pendiente", preferencia_horario: pref }, { idx: 0 });
  assert.doesNotMatch(draw("Cualquier horario"), /Pediste|Cualquier horario/);
  assert.doesNotMatch(draw("cualquier horario"), /Pediste|ualquier horario/);
  assert.match(draw("En dos semanas"), /<div class="req-pref">Pediste: En dos semanas<\/div>/);
});

// J4: the case chat's last answer left «Continuar» below the fold.
test("the end of the case chat brings Continuar into view", () => {
  const src = read("app/modules/turnos/service.mjs");
  const i = src.indexOf("wiz.casoChatFin = true;");
  assert.ok(i > 0);
  assert.match(src.slice(i, i + 400), /\$\("#wz-horario-next", host\)[\s\S]*scrollIntoView\(\{ block: "nearest"/);
});
