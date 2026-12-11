// tests/admin-toolbar-one-source.test.mjs — one Toolbar for every staff list
// (2026-11-29, the product owner: «I want one component for the toolbar, and
// you edit it»).
//
// The row of a list — search, filters, tools — is emitted by the Toolbar block
// of static/platform/admin-filter-controls.mjs. A screen that writes the row or its search
// input by hand is what made every fix a screen-by-screen tour, so this scans
// the panel for one. PENDING is a ratchet towards zero: a screen listed there
// still builds its own row; its count may only go down, and a screen that
// reached zero must leave the list.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");

const SOURCE = "static/platform/admin-filter-controls.mjs";
// The Jinja mirror: the same row for a screen whose row has to be in the page
// before its controller runs. It is the one allowed second writer, and only
// because the parity test below renders both and compares them.
const MIRROR = "templates/admin/partials/toolbar.html";
const MIRROR_IMPORT = '{% from "admin/partials/toolbar.html" import toolbar %}';
// A search that is not a list's: the consult form's diagnosis/study picker.
const NOT_A_LIST = new Set(["app/modules/intake/admin-consult.mjs"]);

// What a hand-built row looks like in markup, whatever the quoting.
const HAND_BUILT = [
  // the row's class anywhere in a class literal, or set through className
  /class(?:Name)?\s*=\s*\\?["'][^"']*?\b(?<![-\w])(?:cnt-toolbar|kn-toolbar|medcal-filters|queue-controls|adm-band)(?![-\w])/g,
  /<input[^>]*type=\\?["']?search/g,
  /\.type\s*=\s*["']search["']/g,
];

// Screens that still build their own row, and how many pieces of it. Only
// ever lower a number; delete the line at zero.
const PENDING = {
  // The queue is held by its own open work (docs/decisions/2026-11.md,
  // 2026-11-29) and moves right after it lands.
  "static/platform/admin-queue.mjs": 2,
  "templates/admin/partials/day_queue_initial.html": 3,
};

function panelFiles() {
  const out = [];
  const dirs = [
    ["static/platform/", (n) => /^admin-.*\.mjs$/.test(n)],
    ["static/root/", (n) => /^admin-.*\.js$/.test(n)],
    ["templates/admin/", (n) => n.endsWith(".html")],
    ["templates/admin/partials/", (n) => n.endsWith(".html")],
  ];
  const modules = new URL("app/modules/", root);
  for (const entry of fs.readdirSync(modules, { withFileTypes: true })) {
    if (entry.isDirectory()) dirs.push(["app/modules/" + entry.name + "/", (n) => /^admin-.*\.mjs$/.test(n)]);
  }
  for (const [dir, keep] of dirs) {
    const abs = new URL(dir, root);
    if (!fs.existsSync(abs)) continue;
    for (const name of fs.readdirSync(abs)) if (keep(name)) out.push(dir + name);
  }
  return out;
}

function handBuilt(rel) {
  const text = read(rel);
  return HAND_BUILT.reduce((n, re) => n + (text.match(re) || []).length, 0);
}

test("no panel screen builds a list toolbar or its search by hand", () => {
  const counts = {};
  for (const rel of panelFiles()) {
    if (rel === SOURCE || rel === MIRROR || NOT_A_LIST.has(rel)) continue;
    const n = handBuilt(rel);
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " builds a toolbar by hand (" + n
      + "): use Filters.toolbarHtml / searchHtml of " + SOURCE);
    assert.ok(n <= PENDING[rel], rel + ": " + n + " hand-built toolbar pieces, the ratchet allows " + PENDING[rel]);
  }
  for (const [rel, allowed] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer builds a toolbar by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("the Toolbar block emits the one row and the one search", async () => {
  const Filters = await import(new URL(SOURCE, root));
  const html = Filters.toolbarHtml({
    name: "kn-toolbar",
    search: { id: "q", placeholder: "Buscar", value: 'a"b', attrs: { "data-x": "1", disabled: false } },
    filters: "<i>f</i>",
    tools: Filters.toolHtml({ icon: "add", label: "Nuevo", attrs: { "data-new": true } }),
  });
  assert.equal(html,
    '<div class="cnt-toolbar kn-toolbar"><div class="cnt-toolbar-filters">'
    + '<input class="adm-search cnt-search" type="search" autocomplete="off" id="q" value="a&quot;b"'
    + ' placeholder="Buscar" aria-label="Buscar" data-x="1"><i>f</i></div>'
    + '<div class="cnt-toolbar-right"><button type="button" class="cnt-gear-btn" data-new'
    + ' aria-label="Nuevo" title="Nuevo"><span class="adm-icon adm-icon-add" aria-hidden="true"></span></button>'
    + "</div></div>");
  // A list too short to search keeps the row (its tools) without the input.
  assert.doesNotMatch(Filters.toolbarHtml({ tools: "x" }), /<input/);
});

// ---- The Jinja mirror -------------------------------------------------
//
// Rendered with the application's own autoescape rule (app/core/jinja_env.py:
// select_autoescape) from the same specs the module gets. `filters`, `tools`
// and a string `attrs` are markup on both sides.
const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "from markupsafe import Markup",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "tpl = env.from_string('{% from \"admin/partials/toolbar.html\" import toolbar %}{{ toolbar(**spec) }}')",
  "out = []",
  "for spec in json.load(sys.stdin):",
  "    for key in ('filters', 'tools'):",
  "        if key in spec:",
  "            spec[key] = Markup(spec[key])",
  "    out.append(tpl.render(spec=spec))",
  "json.dump(out, sys.stdout)",
].join("\n");

// The two escapers spell a double quote differently; a browser reads both as
// the same character.
const sameQuotes = (html) => html.replace(/&#34;/g, "&quot;");

const PARITY_SPECS = [
  {},
  { name: "sol-toolbar", search: { id: "q", placeholder: "Paciente o médico" },
    filters: '<select class="adm-sel" id="f-estado"><option value="">Todas</option></select>',
    attrs: { "data-data-tool": true } },
  { name: "kn-toolbar",
    search: { id: "q", placeholder: "Buscar", value: 'a"b <c> & \'d\'', attrs: { "data-x": "1", disabled: false, hidden: true, "data-n": null } },
    filters: "<i>f</i>", tools: '<button type="button" class="cnt-gear-btn">x</button>' },
  { search: { placeholder: "Buscar", label: "Buscar paciente" } },
  { search: { placeholder: "Buscar", label: "" } },
  { search: { id: "s", value: 0 }, attrs: 'data-a="1" hidden' },
  { search: { attrs: 'data-list="pac"' }, tools: "x" },
  { tools: "x", attrs: { id: "row", "data-count": 3, "aria-hidden": false } },
  { name: 'a"b', filters: "", tools: "" },
];

test("the Jinja mirror emits the same row as the Toolbar block", async () => {
  const Filters = await import(new URL(SOURCE, root));
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(PARITY_SPECS), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  assert.equal(mirrored.length, PARITY_SPECS.length);
  PARITY_SPECS.forEach((spec, i) => {
    assert.equal(sameQuotes(mirrored[i]), sameQuotes(Filters.toolbarHtml(spec)),
      MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(spec));
  });
});

test("a server-rendered list takes its row from the mirror, never from its own markup", () => {
  // Solicitudes: the row is one call of the mirror's macro.
  const sol = read("templates/admin/solicitudes.html");
  assert.ok(sol.includes(MIRROR_IMPORT), "Solicitudes imports the Toolbar mirror");
  assert.match(sol, /\{\{ toolbar\(name='sol-toolbar', search=\{'id': 'q'/);
  // The mirror holds the row's markup and nothing of any screen.
  const mirror = read(MIRROR).replace(/\{#[\s\S]*?#\}/g, "");
  assert.equal((mirror.match(/class="cnt-toolbar[ {"]/g) || []).length, 1);
  assert.equal((mirror.match(/<input/g) || []).length, 1);
  assert.doesNotMatch(mirror, /<select|<button|\bt\(/);
});
