// A report's controls (critical review 2026-11-08, E5; the product owner R34,
// 15.09: «width defined by the current option»): no caption before a select,
// and every select as wide as the option it shows, measured by the panel's
// one helper (admin-control-fit.mjs), never by its longest option.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const reports = read("static/platform/admin-reports.mjs");
const screen = read("templates/admin/reportes.html");
const css = read("static/root/admin-direct.css");

test("the Reports screen loads the panel's select-width helper", () => {
  assert.match(screen, /<script type="module" src="\{\{ static\('platform\/admin-control-fit\.mjs'\) \}\}"><\/script>/);
});

test("a report's select takes the measured width of the option it shows", () => {
  assert.ok(css.includes(".rep-controls select.adm-sel{width:var(--control-fit-width,auto);max-width:100%;}"));
  // On a phone the Recorrido filters still share the row (flex:1 wins over width).
  assert.ok(css.includes(".rep-controls--rec .rep-ctl select{flex:1;min-width:0;}"));
});

test("no report select carries a visible caption", () => {
  assert.doesNotMatch(reports, /'<label for="' \+ id/);
  for (const name of ["periodo_label", "mes_label"]) {
    assert.match(reports, new RegExp('class="adm-sel" aria-label="\' \\+ esc\\(T\\("admin\\.reports\\.reports\\.' + name));
  }
});
