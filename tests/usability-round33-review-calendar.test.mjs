// Code review of usability round 33, finding 10. The wizard kept every day the server listed as greyed,
// also a day the block offers (drawn green): touching that green day showed a «full» reason instead of
// filtering the day. And a re-render of the grid (a refresh, a picked date) dropped the reason and the
// waitlist toggle of the greyed day the person had open. Now only the days drawn grey are kept, and the open
// one is shown again after every render.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, _vars, s) => s;
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const SERVICE = read("app/modules/turnos/service.mjs");

function helpers(wiz) {
  const body = between(SERVICE, "function diasDelCalendario(", "function renderSlots(d) {");
  return new Function("T", "esc", "wiz", "CAMBIO", "cambio", "importStatic",
    body + "\nreturn { grisesDibujados, restaurarDiasGrises };")(
    T, esc, wiz, "", null, () => Promise.reject(new Error("no import in this test")));
}

const FULL = { dia: "2031-03-07", estado: "lleno", texto: "El viernes 7 de marzo ya no tiene turnos libres." };
const FREE_TOO = { dia: "2031-03-06", estado: "lleno", texto: "El jueves 6 de marzo ya no tiene turnos libres." };

test("only the days drawn grey are kept: a day the block offers is no greyed day", () => {
  const { grisesDibujados } = helpers({});
  const kept = grisesDibujados(["2031-03-06"], [FULL, FREE_TOO, { dia: "2031-03-09" }, null]);
  assert.deepEqual(kept.map((g) => g.dia), ["2031-03-07"]);
});

// a minimal DOM: one block, its calendar, the greyed day and the box that says why
function fakeHost(key, dia) {
  const caja = { innerHTML: "", querySelector: () => null };
  const panel = { querySelector: (sel) => (sel === ".wz-calendar-dia" ? caja : null), querySelectorAll: () => [] };
  const day = { closest: (sel) => (sel === ".wz-calendar" ? panel : null), disabled: false };
  const bloque = {
    getAttribute: (a) => (a === "data-key" ? key : null),
    querySelector: (sel) => (sel === '[data-slot-date="' + dia + '"]' ? day : null),
  };
  return { caja, host: { querySelectorAll: (sel) => (sel === ".wz-medico[data-key]" ? [bloque] : []) } };
}

test("the greyed day the person had open says why again after a re-render", () => {
  const wiz = { diasGrises: { "doc-1": { [FULL.dia]: FULL } }, diaGrisAbierto: { "doc-1": FULL.dia } };
  const { restaurarDiasGrises } = helpers(wiz);
  const { caja, host } = fakeHost("doc-1", FULL.dia);
  restaurarDiasGrises(host);
  assert.ok(caja.innerHTML.includes("ya no tiene turnos libres."), caja.innerHTML);
});

test("a day that is no longer grey after the render is forgotten, not shown", () => {
  const wiz = { diasGrises: { "doc-1": {} }, diaGrisAbierto: { "doc-1": FULL.dia } };
  const { restaurarDiasGrises } = helpers(wiz);
  const { caja, host } = fakeHost("doc-1", FULL.dia);
  restaurarDiasGrises(host);
  assert.equal(caja.innerHTML, "");
  assert.equal(wiz.diaGrisAbierto["doc-1"], undefined);
});

test("the render keeps only the drawn days, remembers the open one and restores it", () => {
  const render = between(SERVICE, "function renderSlots(d) {", "var b = e.target.closest(\"[data-slot]\")");
  assert.match(render, /grisesDibujados\(allDays, /);
  const pintar = render.indexOf("host.innerHTML = '<div class=\"sec\">' + stepHeader(\"horario\")");
  const restaurar = render.indexOf("restaurarDiasGrises(host)");
  assert.ok(pintar >= 0 && restaurar > pintar, "restored after the grid is on the page");
  const handler = between(SERVICE, 'var day = e.target.closest("[data-slot-date]");', "var b = e.target.closest(\"[data-slot]\")");
  assert.match(handler, /wiz\.diaGrisAbierto\[dkey\] = /);
  assert.match(handler, /delete wiz\.diaGrisAbierto\[dkey\]/);
  assert.match(SERVICE, /diasGrises: \{\}, diaGrisAbierto: \{\}/);
});
