// The browser mirror of app/core/given_names.py: same dictionary, same rule, same cases.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { sexFor } from "../static/platform/given-names.mjs";

const cases = JSON.parse(readFileSync(new URL("./given_names_cases.json", import.meta.url), "utf8")).cases;

test("the shared cases give the same answer as the Python rule", () => {
  for (const [nombre, esperado] of cases) assert.equal(sexFor(nombre), esperado, nombre);
});

test("nothing recognised or no value is the empty string", () => {
  assert.equal(sexFor("Xyzqw"), "");
  assert.equal(sexFor(null), "");
  assert.equal(sexFor(undefined), "");
});

test("the first recognised name decides, an ambiguous one is skipped", () => {
  assert.equal(sexFor("José María"), "M");
  assert.equal(sexFor("María José"), "F");
  assert.equal(sexFor("Andrea Pablo"), "M");
});
