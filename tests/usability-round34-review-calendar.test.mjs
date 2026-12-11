// Code review of usability round 34, finding 10: the box with a greyed day's reason was scrolled into view on
// every re-render of the calendar (`restaurarDiasGrises` reopens the day the person had open), so a refresh of
// the grid or another date picked moved the page under the patient. The box scrolls only on the patient's own
// touch of the day; a re-render puts the reason back where it was, without moving the page.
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
    body + "\nreturn { mostrarDiaGris, restaurarDiasGrises };")(
    T, esc, wiz, "", null, () => Promise.reject(new Error("no import in this test")));
}

const OPENS = "Los turnos del martes 15 de diciembre abren el lunes 7 de diciembre a las 08:00.";
const GRIS = { dia: "2026-12-15", estado: "abre", texto: OPENS };

// one doctor block with its calendar: the greyed day, the box under the days, the line under the calendar
function fakeHost() {
  const scrolled = [];
  const caja = { innerHTML: "", querySelector: () => null, scrollIntoView: (o) => scrolled.push(o) };
  const next = [{ textContent: OPENS, hidden: false }];
  const panel = {
    querySelector: (sel) => (sel === ".wz-calendar-dia" ? caja : null),
    querySelectorAll: (sel) => (sel === ".wz-calendar-next" ? next : []),
  };
  const day = { closest: (sel) => (sel === ".wz-calendar" ? panel : null) };
  const bloque = {
    getAttribute: (a) => (a === "data-key" ? "k1" : null),
    querySelector: (sel) => (sel === '[data-slot-date="2026-12-15"]' ? day : null),
  };
  const host = { querySelectorAll: (sel) => (sel === ".wz-medico[data-key]" ? [bloque] : []) };
  return { host, caja, day, scrolled };
}

test("a re-render puts the open greyed day's reason back without scrolling the page", () => {
  const wiz = { diaGrisAbierto: { k1: "2026-12-15" }, diasGrises: { k1: { "2026-12-15": GRIS } } };
  const { restaurarDiasGrises } = helpers(wiz);
  const f = fakeHost();
  restaurarDiasGrises(f.host);
  assert.ok(f.caja.innerHTML.includes("abren"), f.caja.innerHTML);
  assert.equal(f.scrolled.length, 0);
});

test("the patient's touch of the greyed day scrolls the box into view", () => {
  const { mostrarDiaGris } = helpers({});
  const f = fakeHost();
  mostrarDiaGris(f.day, GRIS, true);
  assert.equal(f.scrolled.length, 1);
  assert.equal(f.scrolled[0].block, "nearest");
});

test("the touch handler is the one that asks for the scroll", () => {
  const handler = between(SERVICE, "wiz.diaGrisAbierto[dkey] = gris.dia;", "return;");
  assert.match(handler, /mostrarDiaGris\(day, gris, true\)/);
});
