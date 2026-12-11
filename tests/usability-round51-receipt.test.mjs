/* usability-round51-receipt.test.mjs — usability round 51, J2.

   «Solicitud enviada» showed «Cómo prepararte / Qué llevar» under the receipt;
   «Turno confirmado» (a service that confirms on the spot) showed none, so a
   patient with a confirmed turno never read what to bring. Both endings now
   draw ONE receipt body (service.mjs reciboHtml) that carries the guide of the
   turno (prepDelTurnoHtml), and a receipt drawn before the guides arrived gets
   them once they do.

   Run:  node --test tests/usability-round51-receipt.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SRC = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");

function body(name) {
  const start = SRC.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `${name} exists`);
  let i = SRC.indexOf("{", start), depth = 0;
  for (let j = i; j < SRC.length; j++) {
    if (SRC[j] === "{") depth++;
    else if (SRC[j] === "}" && --depth === 0) return SRC.slice(i, j + 1);
  }
  throw new Error(`${name} has no end`);
}

test("J2: every ending of renderSuccess draws the shared receipt body", () => {
  const render = body("renderSuccess");
  const draws = render.match(/host\.innerHTML\s*=[^;]*;/g) || [];
  assert.ok(draws.length >= 1, render);
  for (const d of draws) assert.match(d, /reciboHtml\(/, `a receipt drawn without the shared body: ${d}`);
  // both titles come out of the same function, over the same body
  assert.match(render, /title_confirmed/);
  assert.match(render, /title_sent/);
});

test("J2: the shared receipt body carries the turno's guide for a confirmed and a sent turno", () => {
  const recibo = body("reciboHtml");
  assert.match(recibo, /successHtml\(confirmado\)/);
  assert.match(recibo, /prepDelTurnoHtml\(\)/);
  assert.doesNotMatch(recibo, /confirmado\s*\?[^:]*prepDelTurnoHtml/, "the guide never depends on the ending");
});

test("J2: a receipt drawn before the guides arrived fills them in", () => {
  const fill = body("reciboPrep");
  assert.match(fill, /loadPrep\(\)/);
  assert.match(fill, /prepDelTurnoHtml\(\)/);
  assert.match(fill, /currentStep !== "success"/);
});
