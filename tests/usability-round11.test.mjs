// Agent usability study 2026-11-29, round 11. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));

// J16: on Confirmá the limit moves the held turno to the time just picked.
test("the limit's button moves the held turno to the picked time and doctor", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function elegidoDelLimite()", "function mostrarLimite(dest)");
  const Dates = { cortaFija: (d) => (d === "2026-12-04" ? "vie 4 dic" : "") };
  const make = (wiz) => new Function("wiz", "Dates", "T", body +
    "\nreturn { el: elegidoDelLimite(), a: cambioAlElegido, t: textoMoverAlElegido };")(wiz, Dates, T);
  const r = make({ slotDia: "2026-12-04", slotHora: "10:15", slotMedico: "Andrea Olmedo", slotMedicoId: "ao" });
  assert.equal(r.t(r.el), "Mover tu turno al vie 4 dic, 10:15 con Andrea Olmedo");
  assert.equal(r.a("/service/x?cambio=7", r.el), "/service/x?cambio=7&slot=2026-12-04T10%3A15&medico=ao");
  const sin = make({ slotDia: "2026-12-04", slotHora: "10:15" });
  assert.equal(sin.t(sin.el), "Mover tu turno al vie 4 dic, 10:15");
  assert.equal(make({ slotDia: "2026-12-04" }).el, null);
  // the change screen opens on that time instead of the grid
  // (otraGrilla: a held turno whose doctor is not the grid's one asks for its own, round 24 review)
  assert.ok(service.includes("if (TURNOS && !slotParam() && !otraGrilla) renderSlots(TURNOS); else stepHorario();"));
  for (const lang of ["es", "en"]) {
    const cat = read("locales/" + lang + "/service.json");
    assert.ok(cat.includes('"service.slots.limit_move_to"') && cat.includes('"service.slots.limit_move_to_doctor"'));
  }
});

// J17: under a query the «no order needed» footnote is gone; the column still says it.
test("a search hides the no-order footnote", () => {
  const listing = read("static/platform/listing.mjs");
  // round 12: the home's results list (searchResults) hides it too, with no state.q of its own
  assert.ok(listing.includes('var buscado = !!norm(state.q) || opts.searchResults === true;'), "a query of spaces filters nothing");
  assert.ok(listing.includes('return !(t === "sin_orden" && buscado) && dichas.indexOf(t) < 0;'));
});

// J18: Confirmá shows the preparation of the turno before it is sent.
test("Confirmá shows how to prepare before sending", () => {
  const service = read("app/modules/turnos/service.mjs");
  const confirm = between(service, "function confirmPrep()", "function stepConfirm()");
  assert.ok(confirm.includes('box.innerHTML = prepDelTurnoHtml();'));
  assert.ok(confirm.includes('currentStep !== "confirm"'));
  assert.ok(service.includes("'<div id=\"wz-confirm-prep\"></div>'"));
  assert.ok(service.includes("if (!g) confirmPrep();"));
  // the receipt reads the same block (round 51, J2: both endings through reciboHtml)
  const recibo = between(service, "function reciboHtml(", "function reciboPrep(");
  assert.ok(recibo.includes("prepDelTurnoHtml()"));
});

// J19: Mis turnos lists what to bring under the steps, as Confirmá and the receipt do.
test("the request card lists what to bring", () => {
  const Prep = {
    ayuno: () => ({ hay: false }),
    antes: (e) => e.antes || [],
    traer: (e) => e.traer || [],
  };
  // The box of the real card (static/platform/appointment-card.mjs).
  const run = (it) => prepBox(Prep, it);
  const html = run({ preparacion: [{ traer: ["DNI", "Orden médica"] }, { traer: ["DNI"] }] });
  assert.ok(html.includes("Qué llevar"));
  assert.equal(html.split("<li>").length - 1, 2, "DNI listed once");
  assert.equal(run({ preparacion: [{}] }), "");
  for (const lang of ["es", "en"]) assert.ok(read("locales/" + lang + "/account.mine.json").includes('"account.mine.requests.prep_bring"'));
});

// J20: a center's search puts a service found by its own words before doctors
// found through their specialty; the memory workshop answers the sentence.
test("a center's search leads with the service found by its own words", () => {
  const listing = read("static/platform/listing.mjs");
  const fn = between(listing, "function arrangeGroup()", "if (GROUP) {");
  assert.ok(fn.includes("bestScore(true) == null"), "doctors found by name keep the lead");
  assert.ok(fn.includes("s <= mine"));
  const css = read("static/platform/listing.css");
  assert.ok(css.includes(".lst-pair--lead>.lst-lead{order:1;"));
  // the doctors' heading goes down with their rows, under the services
  assert.ok(css.includes(".lst-pair--lead>.lst-drv>.lst-slot>.lst-h,"));
  const centers = read("app/patient_web/site_page_centers.py");
  assert.ok(centers.includes('"groupLead": bool(hay_ambas)'));
  assert.ok(centers.includes("<div class=\"lst-pair\">{meds_html}{svs_html}</div>"));
  const pack = JSON.parse(read("packs/example-town/servicios.json"));
  const taller = (pack.servicios || pack).find((s) => s.id === "taller-memoria-lakeview-clinic");
  for (const w of ["ejercitar la memoria", "gente de mi edad"]) assert.ok(taller.palabras.includes(w), w);
});
