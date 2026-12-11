// tests/admin-triage-one-source.test.mjs — one triage chip for the panel
// (2026-11-30, the product owner: «one and the same code for every repeated
// thing in the panel; I don't want to fix each page separately»).
//
// An interview's triage level (ROJO, NARANJA, AMARILLO, VERDE on the wire) is
// worded and drawn once, by static/platform/format.mjs: ONE level → word map
// (TRIAJE), triajeTexto / triajeHtml, ONE look (.queue-triage--<level> in
// admin-direct.css, the colours «Pacientes de hoy» shows), and a server
// template takes the same markup from templates/admin/partials/triage.html.
// A screen that spells a level's catalog key, or builds the chip's markup
// itself, is a second copy. PENDING is a ratchet towards zero: its numbers
// only go down, a file at zero leaves the list, every line says why.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");
globalThis.SANA_COUNTRY_PHONE = JSON.parse(read("packs/ar/country.json")).phone;

const SOURCE = "static/platform/format.mjs";
const MIRROR = "templates/admin/partials/triage.html";

// A level's own catalog key, or the chip's level class.
const LEVEL_KEY = /admin\.queue\.triage\.(?:rojo|naranja|amarillo|verde)\b/g;
const CHIP = /queue-triage--/g;

const PENDING = {
  // «Pacientes de hoy» keeps its own map and chip while the queue is reworked.
  "static/platform/admin-queue.mjs": { n: 5, why: "held by its own open work" },
  "templates/admin/partials/day_queue_initial.html": { n: 2, why: "held by its own open work" },
  "app/admin_panel/admin_cola_initial.py": { n: 4, why: "held by its own open work" },
};

const PANEL_EXTRA = new Set(["doctor-workspace.mjs", "intake-explainer.mjs", "hsi-sync.mjs", "appointment-card.mjs"]);
function scanned() {
  const out = [];
  for (const name of fs.readdirSync(new URL("static/platform/", root))) {
    if (name.endsWith(".mjs") && (name.startsWith("admin-") || PANEL_EXTRA.has(name))) out.push("static/platform/" + name);
  }
  out.push("static/root/admin-app.js");
  const walk = (dir, keep) => {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/", keep);
      else if (keep(entry.name)) out.push(dir + entry.name);
    }
  };
  walk("templates/admin/", (name) => name.endsWith(".html"));
  walk("app/modules/", (name) => /^admin[-_].*\.(mjs|html)$/.test(name));
  walk("app/admin_panel/", (name) => name.endsWith(".py"));
  return out;
}

test("no panel file words or draws a triage level by hand", () => {
  const counts = {};
  for (const rel of scanned()) {
    if (rel === SOURCE || rel === MIRROR) continue;
    const text = read(rel);
    const n = (text.match(LEVEL_KEY) || []).length + (text.match(CHIP) || []).length;
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " words or draws a triage level by hand (" + n + "): use triajeHtml of " + SOURCE + " (or the " + MIRROR + " macro)");
    assert.ok(n <= PENDING[rel].n, rel + ": " + n + " hand-made triage copies, the ratchet allows " + PENDING[rel].n);
  }
  for (const [rel, { n: allowed }] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer words a triage level by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("the screens that show a level take it from the one renderer", () => {
  const uses = {
    "static/platform/admin-my-appointments.mjs": /Format\.triajeHtml\(/,
    "app/modules/intake/admin-consult.mjs": /Format\.triajeHtml\(/,
    "static/platform/intake-explainer.mjs": /Format\.triajeHtml\("AMARILLO"\)/,
  };
  for (const [rel, re] of Object.entries(uses)) assert.match(read(rel), re, rel);
});

test("the one map says what «Pacientes de hoy» says, in its colours", async () => {
  const F = await import(new URL(SOURCE, root));
  const want = { ROJO: "Rojo", NARANJA: "Naranja", AMARILLO: "Amarillo", VERDE: "Verde" };
  for (const [level, word] of Object.entries(want)) {
    assert.equal(F.triajeTexto(level), word);
    assert.equal(F.triajeTexto(level.toLowerCase()), word);
    assert.equal(F.triajeHtml(level), '<span class="queue-triage queue-triage--' + level.toLowerCase() + '">' + word + "</span>");
  }
  for (const nothing of ["", null, undefined, "AZUL"]) assert.equal(F.triajeHtml(nothing), "");
  // The queue's own copies (PENDING) carry the same keys and words.
  const queue = read("static/platform/admin-queue.mjs");
  const server = read("app/admin_panel/admin_cola_initial.py");
  for (const [level, word] of Object.entries(want)) {
    const key = "admin.queue.triage." + level.toLowerCase();
    assert.ok(queue.includes(level + ': T("' + key + '", null, "' + word + '")'), "admin-queue.mjs " + level);
    assert.ok(server.includes('"' + level + '": ("' + key + '", "' + word + '")'), "admin_cola_initial.py " + level);
  }
  const css = read("static/root/admin-direct.css");
  for (const [level, ink] of [["rojo", "--danger"], ["naranja", "--triage-naranja"], ["amarillo", "--triage-amarillo"], ["verde", "--done"]]) {
    assert.ok(css.includes(".queue-triage--" + level + "{color:var(" + ink + ");}"), level + " colour");
    assert.ok(css.includes(".queue-triage--" + level + "::before{background:var(" + ink + ");}"), level + " dot");
  }
});

// Rendered with the application's own autoescape rule; `t` answers with the
// Spanish fallback, as the module's T does without a catalog.
const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "env.globals['t'] = lambda key, fallback='': fallback",
  "tpl = env.from_string('{% from \"admin/partials/triage.html\" import triage %}{{ triage(level) }}')",
  "json.dump([tpl.render(level=level) for level in json.load(sys.stdin)], sys.stdout)",
].join("\n");

const LEVELS = ["ROJO", "naranja", "AMARILLO", "Verde", "", null, "AZUL"];

test("the Jinja mirror emits the same chip as triajeHtml", async () => {
  const F = await import(new URL(SOURCE, root));
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(LEVELS), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  LEVELS.forEach((level, i) => {
    assert.equal(mirrored[i], F.triajeHtml(level), MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(level));
  });
});
