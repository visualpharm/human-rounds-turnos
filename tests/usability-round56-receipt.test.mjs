/* usability-round56-receipt.test.mjs — usability round 56, J7 (c5,
   marcapasos-hospital), twin of tests/test_usability_round56_receipt.py.

   The «Solicitud enviada» receipt of a pending request said nothing of what
   to bring, while the Mis turnos card of the same request said «Qué llevar:
   Tu DNI y la orden médica». The receipt now prints the list the server's
   answer carries (`llevar`) as that same line when the service has no guide,
   joined by the one formatter the card uses (prep.mjs llevarTexto).

   Run:  node --test tests/usability-round56-receipt.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as P from "../static/platform/prep.mjs";

const SRC = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
const CARD = readFileSync(new URL("../static/platform/appointment-card.mjs", import.meta.url), "utf8");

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

test("J7: one line out of the request's list, as the card says it", () => {
  assert.equal(typeof P.llevarTexto, "function");
  assert.equal(P.llevarTexto(["Tu DNI", "la orden médica"], "es"), "Tu DNI y la orden médica");
  assert.equal(P.llevarTexto(["Tu DNI"], "es"), "Tu DNI");
  assert.equal(P.llevarTexto([" Tu DNI ", "", null, "la orden médica"], "es"), "Tu DNI y la orden médica");
  assert.equal(P.llevarTexto([], "es"), "");
  assert.equal(P.llevarTexto(undefined, "es"), "");
  assert.equal(P.default.llevarTexto, P.llevarTexto);
});

test("J7: the receipt with no guide prints the answer's list under «Qué llevar»", () => {
  const recibo = body("reciboHtml");
  assert.match(recibo, /prepDelTurnoHtml\(\)\s*\|\|\s*reciboBringHtml\(\)/);
  const bring = body("reciboBringHtml");
  assert.match(bring, /Prep\.llevarTexto\(\(wiz\.successResp \|\| \{\}\)\.llevar/);
  assert.match(bring, /upload\.prep\.section\.traer/);
  assert.match(bring, /wz-bring/);
});

test("J7: a receipt drawn before the guides arrived gets the guide or the line", () => {
  assert.match(body("reciboPrep"), /prepDelTurnoHtml\(\)\s*\|\|\s*reciboBringHtml\(\)/);
});

test("J7: the Mis turnos card joins with the same formatter", () => {
  assert.match(CARD, /P\.llevarTexto\(items, lang\)/);
});
