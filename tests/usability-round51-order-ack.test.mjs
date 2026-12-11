/* usability-round51-order-ack.test.mjs — usability round 51, J6.

   After the order upload the wizard went on to the sign-in step, whose line
   («Ingresá para autorizar el turno con tu identidad.») said nothing of the
   order: the patient wondered what had become of it. With an order the server
   stored (its token) the step's line now starts
   with one short receipt, «Recibimos tu orden.»; without one it is unchanged.

   Run:  node --test tests/usability-round51-order-ack.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SRC = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
const readJson = (p) => JSON.parse(readFileSync(new URL("../" + p, import.meta.url), "utf8"));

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

test("J6: with an uploaded order the sign-in line starts with its receipt", () => {
  assert.equal(conOrdenRecibida({ token: "tok" }, SUB), "Recibimos tu orden. " + SUB);
  // a file only read in the browser (its upload failed) is not received (review R2)
  assert.equal(conOrdenRecibida({ ordenRaw: { filename: "orden.jpg" } }, SUB), SUB);
  // the line waiting for the dependents module is empty: the receipt alone
  assert.equal(conOrdenRecibida({ token: "tok" }, ""), "Recibimos tu orden.");
});

test("J6: without an order the line is unchanged", () => {
  assert.equal(conOrdenRecibida({}, SUB), SUB);
  assert.equal(conOrdenRecibida({ ordenFilename: "x.jpg" }, SUB), SUB, "a file name alone is no upload");
});

test("J6: every line the sign-in step writes goes through the receipt", () => {
  const mount = body("mountAuth");
  const lines = mount.match(/setSub\([^;]*;/g) || [];
  assert.ok(lines.length >= 3, mount);
  for (const l of lines) assert.match(l, /setSub\(conOrdenRecibida\(/, l);
});

test("J6: the receipt is in es and en, Spanish fallback in the code", () => {
  assert.equal(readJson("locales/es/service.json")["service.order.received"], "Recibimos tu orden.");
  assert.equal(readJson("locales/en/service.json")["service.order.received"], "We received your referral.");
  assert.match(SRC, /T\("service\.order\.received", null, "Recibimos tu orden\."\)/);
});
