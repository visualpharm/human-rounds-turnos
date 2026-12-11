// One feature, one name (product owner, 2026-11-22; critical review C2,
// R17 08.11: «either entrevista previa or captura de síntomas, not both»).
// The patient's pre-visit interview is «Entrevista previa» / «Pre-visit
// interview» on every staff screen, the AI register and the reports; the
// generated languages name it one way each.
import test from "node:test";
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const catalog = (dir) => {
  const out = {};
  for (const name of fs.readdirSync(path.join(ROOT, dir))) {
    if (!name.endsWith(".json") || name.startsWith("_")) continue;
    Object.assign(out, JSON.parse(read(path.join(dir, name))));
  }
  return out;
};

const OLD_ES = /captura de s[ií]ntomas|capturas de s[ií]ntomas|captura habilitada/i;
const OLD_EN = /symptom (capture|intake)|pre-consult interview/i;

test("es and en catalogs no longer name the feature the old ways", () => {
  const es = Object.assign(catalog("locales/es"), catalog("app/modules/intake/locales/es"));
  const en = Object.assign(catalog("locales/en"), catalog("app/modules/intake/locales/en"));
  const badEs = Object.keys(es).filter((k) => !k.startsWith("_") && OLD_ES.test(String(es[k])));
  const badEn = Object.keys(en).filter((k) => !k.startsWith("_") && OLD_EN.test(String(en[k])));
  assert.deepStrictEqual(badEs, []);
  assert.deepStrictEqual(badEn, []);
  assert.strictEqual(es["intake.nav.entrevistas"], "Entrevista previa");
  assert.strictEqual(en["intake.nav.entrevistas"], "Pre-visit interview");
  assert.strictEqual(es["admin.reports.entrevistas.titulo"], "Entrevista previa");
  assert.strictEqual(en["admin.reports.entrevistas.titulo"], "Pre-visit interview");
  assert.strictEqual(es["admin.queue.intake.switch"], "Entrevista previa");
  assert.strictEqual(es["admin.content.catalog.doctors.intake_title"], "Entrevista previa");
});

test("the Spanish fallbacks in code and the menu entry use the one name", () => {
  const files = [
    "app/modules/intake/admin_entrevistas.html",
    "app/modules/intake/admin-entrevistas.mjs",
    "static/platform/admin-content.mjs",
    "static/platform/admin-queue.mjs",
    "static/platform/admin-my-appointments.mjs",
    "static/platform/intake-explainer.mjs",
    // The server's first paint of «Pacientes de hoy» (code review 2026-11-22).
    "templates/admin/partials/day_queue_initial.html",
  ];
  for (const rel of files) {
    const src = read(rel);
    // Any quoted fallback, singular or plural; comments name it in «» and stay.
    assert.doesNotMatch(src, /["'][^"'\n]*[Cc]apturas? de s[ií]ntomas[^"'\n]*["']/, rel);
    assert.doesNotMatch(src, /null, "Captura"\)/, rel);
  }
  const manifest = JSON.parse(read("app/modules/intake/module.json"));
  const entry = manifest.admin_sections.find((s) => s.id === "entrevistas");
  assert.strictEqual(entry.label, "Entrevista previa");
  // The AI register's cost line for the interview's analysis.
  assert.match(read("app/ai/ai_costs.py"), /"analizar_entrevista": "Entrevista previa \(triage\)"/);
});

test("each generated language names the feature one way on the screen, the menu of the queue and the doctor card", () => {
  for (const lang of ["pt", "fr", "it", "de", "ru", "uk", "ja", "zh"]) {
    const c = catalog("locales/" + lang);
    const title = c["admin.reports.entrevistas.titulo"];
    assert.ok(title, lang + " has the screen title");
    assert.strictEqual(c["admin.queue.intake.switch"], title, lang + " queue switch");
    assert.strictEqual(c["admin.content.catalog.doctors.intake_title"], title, lang + " doctor card");
    assert.strictEqual(c["admin.queue.my_appointments.col_intake_summary"], title, lang + " Mis turnos column");
  }
});
