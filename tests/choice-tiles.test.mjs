// The patient forms' big choice buttons (static/platform/choice-tiles.mjs):
// native radios inside labels, so a form reads `input[name=X]:checked`
// exactly as it read a <select> or a segmented control.
import test from "node:test";
import assert from "node:assert/strict";
import { tilesHtml, unitRowHtml, CSS } from "../static/platform/choice-tiles.mjs";

test("tiles are one radiogroup of native radios with the given name", () => {
  const html = tilesHtml({ name: "dep-vinculo", label: "Who", options: [
    { value: "hijo", label: "Hijo/a", icon: "family-sf-regular.svg" },
    { value: "madre", label: "Madre" },
  ], value: "madre" });
  assert.match(html, /role="radiogroup"/);
  assert.match(html, /aria-label="Who"/);
  assert.equal((html.match(/type="radio" name="dep-vinculo"/g) || []).length, 2);
  assert.match(html, /value="madre" checked/);
  assert.doesNotMatch(html, /value="hijo" checked/);
  assert.match(html, /\/static\/icons\/family-sf-regular\.svg/);
});

test("a visible question names the group by id instead of a hidden label", () => {
  const html = tilesHtml({ name: "sexo", id: "sc-sexo-seg", label: "Sexo", labelledBy: "sc-sexo-label",
    options: [{ value: "F", label: "Femenino" }] });
  assert.match(html, /id="sc-sexo-seg" role="radiogroup" aria-labelledby="sc-sexo-label"/);
  assert.doesNotMatch(html, /aria-label="/);
});

test("labels and values are escaped", () => {
  const html = tilesHtml({ name: "x", options: [{ value: '"><b>', label: "<i>" }] });
  assert.doesNotMatch(html, /<b>|<i>/);
});

test("tiles without icons get the plain grid", () => {
  assert.match(tilesHtml({ name: "s", options: [{ value: "F", label: "F" }] }), /ct-tiles ct-plain/);
});

test("unit row: field as wide as its content, unit after it, optional No se", () => {
  const html = unitRowHtml({ id: "peso", label: "Peso", unit: "kg", maxlength: 2, unknownLabel: "No se" });
  assert.match(html, /<label class="ct-unit-lab" for="peso">Peso<\/label>/);
  assert.match(html, /maxlength="2" style="width:calc\(2ch \+ 26px\)"/);
  assert.match(html, /<span class="ct-unit-u">kg<\/span>/);
  assert.match(html, /id="peso-unknown"/);
  assert.doesNotMatch(unitRowHtml({ id: "p" }), /unknown/);
});

test("the checked tile shows through the accent tokens, not a hard-coded colour", () => {
  assert.match(CSS, /input:checked\+\.ct-face\{border-color:var\(--accent\)/);
});
