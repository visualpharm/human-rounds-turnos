// Usability round 34, J10 (c4): in the change calendar on a phone, touching a greyed day printed its
// «Los turnos del … abren …» in the box under the days AND the same sentence stayed in the line under the
// calendar, and both sat below the fold. The reason is now said once — the box shows it, the identical line
// under the calendar steps aside while it does — and the box is scrolled into view after the touch.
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
    body + "\nreturn { mostrarDiaGris };")(
    T, esc, wiz, "", null, () => Promise.reject(new Error("no import in this test")));
}

const OPENS = "Los turnos del martes 15 de diciembre abren el lunes 7 de diciembre a las 08:00.";

// the calendar panel of one block: the box under the days and the line(s) under the calendar
function fakePanel(lines) {
  const scrolled = [];
  const caja = {
    innerHTML: "",
    querySelector: () => null,
    scrollIntoView: (opts) => scrolled.push(opts),
  };
  const next = lines.map((text) => ({ textContent: text, hidden: false }));
  const panel = {
    querySelector: (sel) => (sel === ".wz-calendar-dia" ? caja : null),
    querySelectorAll: (sel) => (sel === ".wz-calendar-next" ? next : []),
  };
  const day = { closest: (sel) => (sel === ".wz-calendar" ? panel : null) };
  return { caja, next, day, scrolled };
}

const visible = ({ caja, next }, text) =>
  (caja.innerHTML.split(esc(text)).length - 1) +
  next.filter((p) => !p.hidden && p.textContent.includes(text)).length;

test("a greyed day's opening sentence is on the screen once after the touch", () => {
  const { mostrarDiaGris } = helpers({});
  const host = fakePanel([OPENS + " Ver con cualquiera"]);
  mostrarDiaGris(host.day, { dia: "2026-12-15", estado: "abre", texto: OPENS });
  assert.equal(visible(host, OPENS), 1, JSON.stringify({ box: host.caja.innerHTML, next: host.next }));
});

test("the box with the reason is scrolled into view after the touch", () => {
  const { mostrarDiaGris } = helpers({});
  const host = fakePanel([OPENS]);
  // the patient's touch (`true`): a re-render does not scroll (review of round 34, finding 10)
  mostrarDiaGris(host.day, { dia: "2026-12-15", estado: "abre", texto: OPENS }, true);
  assert.equal(host.scrolled.length, 1);
  assert.equal(host.scrolled[0].block, "nearest");
});

test("a full day leaves the line about another day in place", () => {
  const { mostrarDiaGris } = helpers({});
  const host = fakePanel([OPENS]);
  mostrarDiaGris(host.day, { dia: "2026-12-10", estado: "lleno",
    texto: "El jueves 10 de diciembre ya no tiene turnos libres." });
  assert.equal(host.next[0].hidden, false);
  // and touching the opening day after it hides the line again; back to the full day shows it
  mostrarDiaGris(host.day, { dia: "2026-12-15", estado: "abre", texto: OPENS });
  assert.equal(host.next[0].hidden, true);
  mostrarDiaGris(host.day, { dia: "2026-12-10", estado: "lleno",
    texto: "El jueves 10 de diciembre ya no tiene turnos libres." });
  assert.equal(host.next[0].hidden, false);
});
