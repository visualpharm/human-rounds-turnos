// Usability round 35, F6 (c4, J11): on the change calendar a holiday (Tue 8 Dec) and a day with no
// web hours (Tue 15 Dec) were disabled buttons that answered nothing. The server now explains them
// (`dias_grises` estado «feriado» / «cerrado», tests/test_usability_round35_calendar.py); the wizard's
// calendar — the same one on the service page, the doctor's grid and the change — draws them as live
// days of their own kind: not the dashed «opens later» day, not the red full day, and a tap says
// the one line, with no waitlist (nothing can free up on a holiday).
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gridHtml, css } from "../static/platform/calendar-grid.mjs";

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

function helpers() {
  const body = between(SERVICE, "function diasDelCalendario(", "function renderSlots(d) {");
  return new Function("T", "esc", "wiz", "CAMBIO", "cambio", "importStatic",
    body + "\nreturn { diasDelCalendario, diaGrisHtml };")(
    T, esc, {}, "", null, () => Promise.reject(new Error("no import in this test")));
}

const FERIADO = { dia: "2026-12-08", estado: "feriado", texto: "El martes 8 de diciembre es feriado." };
const CERRADO = { dia: "2026-12-15", estado: "cerrado", texto: "El martes 15 de diciembre no hay turnos para pedir." };
const LIBRES = ["2026-12-22"];

test("a holiday and a closed day are drawn as their own kind of day", () => {
  const { diasDelCalendario } = helpers();
  const dias = diasDelCalendario(LIBRES, [FERIADO, CERRADO]);
  const de = (dia) => dias.find((d) => d.dia === dia);
  for (const g of [FERIADO, CERRADO]) {
    assert.equal(de(g.dia).className, "medcal-cerrado", g.estado + " is not an «opens later» day");
    assert.equal(de(g.dia).label, g.texto);
  }
  assert.match(css, /\.medcal-cerrado\{/, "the grid styles the closed day");
});

test("they are buttons a tap reaches, named by their reason", () => {
  const { diasDelCalendario } = helpers();
  const html = gridHtml(diasDelCalendario(LIBRES, [FERIADO, CERRADO]),
    { dateAttr: "data-slot-date", disableMissing: true, from: "2026-12-01", to: "2026-12-31" });
  for (const g of [FERIADO, CERRADO]) {
    const boton = html.match(new RegExp('<button[^>]*data-slot-date="' + g.dia + '"[^>]*>'));
    assert.ok(boton, g.dia);
    assert.doesNotMatch(boton[0], / disabled/);
    assert.match(boton[0], new RegExp('aria-label="' + g.texto + '"'));
  }
});

test("a tap on them says the one line and offers no waitlist", () => {
  const { diaGrisHtml } = helpers();
  for (const g of [FERIADO, CERRADO]) {
    assert.equal(diaGrisHtml(g, ""), "<p>" + g.texto + "</p>");
    assert.equal(diaGrisHtml(g, "2026-12-29"), "<p>" + g.texto + "</p>");
  }
});
