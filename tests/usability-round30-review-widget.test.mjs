// usability-round30-review-widget.test.mjs — code review of usability round 30, finding 9.
//   `servicioYaNombrado` hid the service heading over the cards on a substring
//   match: «Medicina general - Salud de la mujer no tiene turnos; te muestro
//   otros» above cards of «Medicina general» read as naming it. The heading
//   goes only on a whole-name match bounded by non-letters that no longer
//   catalog name covers (`turnos_otros_nombres`, sent by the server); when the
//   other names cannot be known, only when the last line names the service and
//   nothing but punctuation follows.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const widget = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");

function between(src, from, to) {
  const a = src.indexOf(from);
  const b = src.indexOf(to, a);
  assert.ok(a !== -1 && b !== -1, "could not find " + from + " … " + to);
  return src.slice(a, b);
}

function servicioYaNombrado() {
  const src = between(widget, "function textoDeTurnos(", "function addTurnosEnRespuesta(");
  return new Function("T", src + "\nreturn servicioYaNombrado;")(() => "");
}

const MG = [{ nombre: "Medicina general" }];
const VARIANT = "Medicina general - Salud de la mujer";

test("a longer service that contains the name is not the name", () => {
  const named = servicioYaNombrado();
  assert.equal(named(MG, VARIANT + " no tiene turnos; te muestro otros", [VARIANT]), false);
  assert.equal(named(MG, "Para " + VARIANT + ":", [VARIANT, "Pediatría"]), false);
});

test("the name inside another word is not the name", () => {
  const named = servicioYaNombrado();
  assert.equal(named([{ nombre: "Clínica médica" }], "Turnos de policlinica medica.", []), false);
  assert.equal(named(MG, "Medicina generalista", []), false);
});

test("the exact name, bounded, hides the heading", () => {
  const named = servicioYaNombrado();
  assert.equal(named(MG, "Los primeros turnos de Medicina general son estos.", [VARIANT]), true);
  // the variant named elsewhere does not hide the plain name said on its own
  assert.equal(named(MG, VARIANT + " no tiene; de medicina general hay estos.", [VARIANT]), true);
});

test("other names unknown: only a last line that ends at the name", () => {
  const named = servicioYaNombrado();
  assert.equal(named(MG, "No hay de la variante.\nLos primeros de Medicina general:", null), true);
  assert.equal(named(MG, "Hay de Medicina general.", null), true);
  assert.equal(named(MG, VARIANT + " no tiene turnos; te muestro otros", null), false);
  assert.equal(named(MG, "Medicina general tiene estos turnos.", null), false);
});

test("the round 30 two-argument call still works", () => {
  const named = servicioYaNombrado();
  assert.equal(named([{ nombre: "Clínica médica" }], "Os primeiros horários de clinica medica em Lakeview."), true);
});

test("the reply's other names reach the cards", () => {
  assert.match(widget, /addTurnosEnRespuesta\(turnos, cuerpo\.mas_horarios_href, cuerpo\.turnos_textos,\s*partes \? partes\[0\] : respuesta, cuerpo\.turnos_otros_nombres\)/);
  const cards = between(widget, "function addTurnosEnRespuesta(", "msgsEl.appendChild(wrap);");
  assert.ok(cards.includes("servicioYaNombrado(servicios, encima, otros)"), "the cards pass the other names");
});
