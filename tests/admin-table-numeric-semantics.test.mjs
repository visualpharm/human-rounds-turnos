import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("..", import.meta.url);
const read = (name) => fs.readFileSync(new URL(name, root), "utf8");
const patients = read("static/platform/admin-patients.mjs");
const mine = read("static/platform/admin-my-appointments.mjs");
const preparations = read("static/platform/admin-preparations.mjs");

test("numeric alignment follows declared meaning in the patient registries", () => {
  // The patient registry has no age column any more: the age is part of the
  // person line («Nombre Apellido, 48»), so only the appointment count is numeric.
  assert.doesNotMatch(patients, /key: "edad"/);
  assert.match(patients, /key: "turnos"[\s\S]*?numeric: true/);
  assert.match(mine, /key: "edad"[\s\S]*?numeric: true/);
  assert.match(preparations, /key: "ayuno"[\s\S]*?numeric: true/);
  // Pacientes, Mis turnos and Preparaciones take the class from the panel's
  // one table head.
  assert.match(patients, /Filters\.headHtml\(activas, ORDEN\)/);
  assert.match(mine, /Filters\.headHtml\(activas\.map\(/);
  assert.match(mine, /numeric: c\.numeric/);
  assert.match(preparations, /Filters\.headHtml\(cols\(\), null, \{ sortable: false \}\)/);
  assert.match(read("static/platform/admin-filter-controls.mjs"), /c\.numeric \? " cnt-numeric"/);
});

// Reportes › Búsquedas drew «Veces» in the middle while its numbers sat on the
// right edge (critical review 2026-11-08, E15). Every hand-built report table
// whose cells align a number right heads that column the same way.
test("a report table with numeric cells heads them as numeric", () => {
  const reports = read("static/platform/admin-reports.mjs");
  const chunks = reports.split(/\n\s+function /).filter((c) => c.includes('<table class="cnt-table') && c.includes('td class="cnt-numeric"'));
  assert.ok(chunks.length >= 4, "the report tables are found");
  for (const c of chunks) {
    const name = c.slice(0, c.indexOf("("));
    // The head comes from the panel's one table head (headRow → Filters.headHtml),
    // where a numeric column is declared, not spelled as a class.
    assert.match(c, /headRow\(/, name + ": the head comes from the panel's one table head");
    assert.match(c, /numeric: true/, name + ": the numeric column's header aligns right");
  }
});

test("digit-shaped identifiers, phones, and dates stay out of numeric alignment", () => {
  assert.doesNotMatch(patients, /key: "dni"[\s\S]{0,180}numeric: true/);
  assert.doesNotMatch(patients, /key: "contacto"[\s\S]{0,180}numeric: true/);
  assert.doesNotMatch(patients, /key: "nacimiento"[\s\S]{0,180}numeric: true/);
  assert.doesNotMatch(mine, /key: "dni"[\s\S]{0,180}numeric: true/);
  assert.doesNotMatch(mine, /key: "contacto"[\s\S]{0,180}numeric: true/);
});
