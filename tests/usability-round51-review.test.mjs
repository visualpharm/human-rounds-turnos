/* usability-round51-review.test.mjs — usability round 51, review fixes R2 and R3.

   R2: the sign-in step said «Recibimos tu orden.» as soon as the browser had
   read the file (`wiz.ordenRaw`), even when /api/analyze-order failed and the
   order never reached the server. The receipt is said only for a stored order,
   the one with its `wiz.token`.

   R3: the receipt wraps its preparation cards in #wz-success-prep, so they are
   no longer children of .wz-panel-stack and fell back to the card's own
   2px/16px margin; an empty wrapper still added the stack's 10px gap. The
   wrapper lays its cards straight into the stack (display:contents) and they
   carry no margin of their own, like every card of the stack.

   Run:  node --test tests/usability-round51-review.test.mjs   (from the root) */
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
    else if (SRC[j] === "}" && --depth === 0) return SRC.slice(start, j + 1);
  }
  throw new Error(`${name} has no end`);
}

function conOrdenRecibida(wiz, linea) {
  // eslint-disable-next-line no-new-func
  return new Function("wiz", "T", "linea", body("conOrdenRecibida") + "; return conOrdenRecibida(linea);")(
    wiz, (k, vars, fb) => fb, linea);
}

const SUB = "Ingresá para autorizar el turno con tu identidad.";

test("R2: a failed upload (file read, no token) says nothing of a received order", () => {
  const fallida = { token: null, ai: null, ordenRaw: { filename: "orden.jpg", mime: "image/jpeg", data_b64: "x" } };
  assert.equal(conOrdenRecibida(fallida, SUB), SUB);
  assert.equal(conOrdenRecibida(fallida, ""), "");
});

test("R2: a stored order (its token) still opens the line with the receipt", () => {
  assert.equal(conOrdenRecibida({ token: "tok", ordenRaw: null }, SUB), "Recibimos tu orden. " + SUB);
});

// The wizard's CSS, as one string of rules.
const CSS = (SRC.match(/"[^"\n]*\{[^"\n]*\}"/g) || []).map((s) => s.slice(1, -1)).join("");

function rule(selector) {
  const at = CSS.indexOf(selector + "{");
  assert.ok(at >= 0, `a rule for ${selector}`);
  return CSS.slice(at + selector.length + 1, CSS.indexOf("}", at));
}

test("R3: the receipt's prep wrapper lays its cards straight into the stack", () => {
  assert.match(rule("#wz-success-prep"), /display:contents/);
});

test("R3: a prep card inside the receipt has no margin of its own, the stack's 10px gap only", () => {
  assert.match(rule("#wz-success-prep>.wz-prep"), /margin:0[;}]?/);
  assert.match(rule(".wz-panel-stack"), /gap:10px/);
  // the receipt still draws its cards inside that wrapper, inside the stack
  assert.match(body("reciboHtml"), /wz-panel-stack[\s\S]*id="wz-success-prep"/);
});
