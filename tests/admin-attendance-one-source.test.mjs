// tests/admin-attendance-one-source.test.mjs — one set of attendance bars for
// the panel (2026-11-30, the product owner: «one and the same code for every
// repeated thing in the panel; I don't want to fix each page separately»).
//
// A patient's attendance history («Historial», three rising bars, as many
// filled as the level) is drawn once, by static/platform/attendance-forecast.mjs:
// ONE band list (BANDS + bandOptions for a filter), barsHtml / cellHtml /
// headerHtml, and a server template takes the same markup from
// templates/admin/partials/attendance.html. A screen that draws the segments,
// spells a band's catalog key or paints its own attendance dot is a second
// copy. PENDING is a ratchet towards zero: its numbers only go down, a file
// at zero leaves the list, every line says why it is still there.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");

const SOURCE = "static/platform/attendance-forecast.mjs";
const MIRROR = "templates/admin/partials/attendance.html";

// The bars' segments, a band's own catalog key, an attendance dot.
const SEGMENT = /med-occupancy-segment/g;
const BAND_KEY = /\b(?:always_comes|sometimes_misses|often_misses)\b/g;
const DOT = /attendance-dot--/g;

const PENDING = {
  // «Pacientes de hoy»: the marked attendance's dot, and the first paint's own
  // bars, header and band table on the server.
  "static/platform/admin-queue.mjs": { n: 1, why: "held by its own open work" },
  "templates/admin/partials/day_queue_initial.html": { n: 4, why: "held by its own open work" },
  "app/admin_panel/admin_cola_initial.py": { n: 3, why: "held by its own open work" },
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

test("no panel file draws the attendance bars or words a band by hand", () => {
  const counts = {};
  for (const rel of scanned()) {
    if (rel === SOURCE || rel === MIRROR) continue;
    const text = read(rel);
    const n = (text.match(SEGMENT) || []).length + (text.match(BAND_KEY) || []).length + (text.match(DOT) || []).length;
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " draws the attendance history by hand (" + n + "): use barsHtml / cellHtml / bandOptions of " + SOURCE + " (or the " + MIRROR + " macros)");
    assert.ok(n <= PENDING[rel].n, rel + ": " + n + " hand-made attendance copies, the ratchet allows " + PENDING[rel].n);
  }
  for (const [rel, { n: allowed }] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer draws the attendance history by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("the screens that show the history take it from the one renderer", () => {
  const uses = {
    "static/platform/admin-patients.mjs": [/Forecast\.barsHtml\(r, T, \{ cls: "pat-bars"/, /BANDAS = Forecast\.bandOptions\(T\)/],
    "static/platform/admin-doctor-patients.mjs": [/Forecast\.cellHtml\(r, T\)/, /Forecast\.headerHtml\(\)/, /options: Forecast \? Forecast\.bandOptions\(T\) : \[\]/],
    "static/platform/admin-queue.mjs": [/Forecast\.cellHtml\(t\.ranking, T\)/],
  };
  for (const [rel, list] of Object.entries(uses)) for (const re of list) assert.match(read(rel), re, rel);
});

const T = (key, vars, fallback) => fallback;
const ROWS = [
  { banda: "viene-siempre", nivel: "good", hechos: 7, motivos: [] },
  { banda: "falta-a-veces", nivel: "warn", hechos: 1, motivos: ["1 ausencia", 'avisó "tarde" <ayer> & hoy\'s'] },
  { banda: "falta-seguido", nivel: "bad", hechos: 4, motivos: ["3 ausencias"] },
  { banda: "suele-venir", hechos: 2 },
  { banda: "sin-historial", sin_historial: true, hechos: 0 },
  null,
];

test("one band list, one markup", async () => {
  const F = await import(new URL(SOURCE, root));
  assert.deepEqual(F.bandOptions(T), [
    { value: "viene-siempre", label: "Viene siempre" },
    { value: "falta-a-veces", label: "Falta a veces" },
    { value: "falta-seguido", label: "Falta seguido" },
    { value: "sin-historial", label: "Sin historial" },
  ]);
  const bars = F.barsHtml(ROWS[1], T, { cls: "pat-bars", title: 'a"b' });
  assert.equal(bars, '<span class="med-occupancy queue-forecast queue-forecast--warn pat-bars" role="img" title="a&quot;b" aria-label="Falta a veces, según 1 turno" data-segments="2">'
    + '<span class="med-occupancy-segment is-filled" aria-hidden="true"></span><span class="med-occupancy-segment is-filled" aria-hidden="true"></span><span class="med-occupancy-segment" aria-hidden="true"></span></span>');
  assert.equal(F.barsHtml(ROWS[4], T, { none: "" }), "", "no history, no bars where the screen asks for nothing");
  assert.match(F.barsHtml(ROWS[4], T), /^<span class="queue-referral-no" aria-label="Sin historial">—<\/span>$/);
  assert.equal(F.barsHtml(ROWS[0], T), F.barsHtml(ROWS[0], T, {}), "no options, the plain bars");
});

// The row as the server prepares it for the mirror (admin_cola_initial.py):
// the patient's line, the reasons one per line, the tone and the level.
function serverRow(F, r) {
  const level = F.level(r);
  return { line: level ? F.patientLine(r, T) : "", why: ((r && r.motivos) || []).join("\n"), tone: level === 2 ? "warn" : level === 1 ? "bad" : "good", level };
}

const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "env.globals['t'] = lambda key, fallback='': fallback",
  "src = '{% from \"admin/partials/attendance.html\" import bars, cell, head %}'",
  "tpl = {",
  "  'bars': env.from_string(src + '{{ bars(f, cls, title) }}'),",
  "  'cell': env.from_string(src + '{{ cell(f) }}'),",
  "  'head': env.from_string(src + '{{ head() }}'),",
  "}",
  "json.dump([tpl[s['kind']].render(**s) for s in json.load(sys.stdin)], sys.stdout)",
].join("\n");

const sameQuotes = (html) => html.replace(/&#34;/g, "&quot;");

test("the Jinja mirror emits the same bars, cell and head as the module", async () => {
  const F = await import(new URL(SOURCE, root));
  const specs = [{ kind: "head", f: null, cls: "", title: "" }];
  const want = [F.headerHtml()];
  for (const r of ROWS) {
    const f = serverRow(F, r);
    specs.push({ kind: "bars", f, cls: "", title: "" });
    want.push(F.barsHtml(r, T));
    specs.push({ kind: "bars", f, cls: "pat-bars", title: 'Falta <a> "veces"' });
    want.push(F.barsHtml(r, T, { cls: "pat-bars", title: 'Falta <a> "veces"' }));
    specs.push({ kind: "cell", f, cls: "", title: "" });
    want.push(F.cellHtml(r, T));
  }
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(specs), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  assert.equal(mirrored.length, want.length);
  want.forEach((html, i) => {
    assert.equal(sameQuotes(mirrored[i]), sameQuotes(html), MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(specs[i]));
  });
});
