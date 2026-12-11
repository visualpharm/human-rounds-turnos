// tests/admin-empty-one-source.test.mjs — one empty state for the whole panel
// (2026-11-30, the product owner: «one and the same code for every repeated
// thing in the panel; I don't want to fix each page separately»).
//
// The line that stands where content would be — nothing here yet, the
// filters hid every row, loading, could not load — is emitted by the Empty
// state block of static/platform/admin-filter-controls.mjs (emptyStateHtml,
// noMatchHtml, emptyRowHtml). Two mirrors may write the same markup, and only
// because the parity test below renders all three and compares them: the
// shell's window.sanaEmptyState (static/root/admin-shell.js, for a line drawn
// before any module arrived) and the Jinja macro of
// templates/admin/partials/empty.html (a line the server renders).
//
// A screen with its own empty-state class is what made every fix a
// screen-by-screen tour, so this scans the panel for one. PENDING is a
// ratchet towards zero: a file listed there still writes its own; its count
// may only go down, and a file that reached zero must leave the list.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { sanaEmptyState, sanaLoadRetry } from "./helpers/shell-empty-state.mjs";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");

const SOURCE = "static/platform/admin-filter-controls.mjs";
const SHELL = "static/root/admin-shell.js";
const MIRROR = "templates/admin/partials/empty.html";
const MIRROR_IMPORT = '{% from "admin/partials/empty.html" import empty_state %}';
const WRITERS = new Set([SOURCE, SHELL, MIRROR]);

// A screen's own empty-state class: the retired shared `adm-empty` line, or
// any `<something>-vacio/-vacia/-empty/-none`.
const TOKEN = /(?<![-\w])(?:adm-empty|[a-z][a-z0-9]*(?:-[a-z0-9]+)*-(?:vacio|vacia|empty|none))(?![-\w])/g;
// The save-status line of a form («Guardado.», «No se pudo guardar.») keeps
// `adm-empty`: a status of a form, not an empty state.
const STATUS_LINE = [
  /id=\\?["'][\w-]+-status\\?["'][^>]*?class=\\?["']adm-empty\\?["']/g,
  /className\s*=\s*["']adm-empty/g,
];
// The empty state's own markup written outside its three writers.
const HAND_BUILT = /class(?:Name)?\s*=\s*\\?["'][^"']*?(?<![-\w])adm-empty-(?:state|title|text|inline)(?![-\w])/g;

// Tokens the pattern catches that are not an empty state.
const NOT_AN_EMPTY_STATE = {
  "is-empty": "a field or tab without a value: a state of a control, not a line",
  "all-empty": "prose in a comment",
  "non-empty": "prose in a comment",
  "acct-vacio": "the «none» item of an account list: a field's value, not a screen line",
  "cmb-empty": "the combobox's own no-option row, part of the control",
  "cmb-none": "the combobox's own no-option row, part of the control",
  "data-vacio": "a data attribute, not markup of a line",
  "data-tbl-vacia": "a data attribute, not markup of a line",
  "data-empty": "a data attribute, not markup of a line",
  "sol-d-none": "the order dot's state mark",
  "cw-avisos-none": "the close wizard's notice heading",
  "mt-prep-none": "the «—» of an empty cell",
  "mt-vacio": "the «—» of an empty cell",
  "medcal-vacio": "the «—» of an empty calendar cell",
  "queue-td-empty": "the «—» of an empty cell",
};

// Files that still write their own empty state, and how many tokens of it.
// Only ever lower a number; delete the line at zero.
const PENDING = {
  // Held by their own open work (docs/decisions/2026-11.md, 2026-11-29).
  "static/platform/admin-queue.mjs": 10,
  "templates/admin/partials/day_queue_initial.html": 6,
  "static/platform/admin-solicitudes.mjs": 13,
  "static/platform/admin-alerts.mjs": 4,
  // The approval form's «no doctor of that specialty» hint; its rule lives in
  // admin-solicitudes.mjs, held by its own open work.
  "static/root/admin-app.js": 2,
};

// Rules that style the empty state's own classes outside admin-direct.css.
const STYLE = /\.adm-empty-(?:state|title|text|inline)(?:[.:][\w-]+)*\s*\{/g;
const PENDING_STYLE = {
  // The queue's renderer, held by its own open work.
  "static/platform/admin-solicitudes.mjs": 1,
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
    if (entry.isDirectory()) dirs.push(["app/modules/" + entry.name + "/", (n) => /^admin[-_].*\.(mjs|html)$/.test(n)]);
  }
  for (const [dir, keep] of dirs) {
    const abs = new URL(dir, root);
    if (!fs.existsSync(abs)) continue;
    for (const name of fs.readdirSync(abs)) if (keep(name)) out.push(dir + name);
  }
  return out;
}

function ratchet(counts, pending, what) {
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in pending, rel + " " + what + " (" + n + "): use Filters.emptyStateHtml of " + SOURCE
      + " (or " + MIRROR + " on the server)");
  }
  for (const [rel, allowed] of Object.entries(pending)) {
    assert.ok(counts[rel], rel + " no longer " + what + ": delete it from the list");
    assert.equal(counts[rel], allowed, rel + ": lower its number to " + counts[rel]);
  }
}

test("no panel screen writes an empty state of its own", () => {
  const counts = {};
  const unknown = new Set();
  for (const rel of panelFiles()) {
    if (WRITERS.has(rel)) continue;
    let text = read(rel);
    for (const re of STATUS_LINE) text = text.replace(re, "");
    let n = 0;
    for (const m of text.matchAll(TOKEN)) if (!(m[0] in NOT_AN_EMPTY_STATE)) { n += 1; unknown.add(rel + ": " + m[0]); }
    if (n) counts[rel] = n;
  }
  for (const rel of Object.keys(counts)) {
    assert.ok(rel in PENDING, "own empty state: " + [...unknown].filter((u) => u.startsWith(rel + ":")).join(", "));
  }
  ratchet(counts, PENDING, "writes an empty state of its own");
});

test("only the three writers emit the empty state's markup, and only admin-direct.css styles it", () => {
  const hand = [];
  const styles = {};
  for (const rel of panelFiles()) {
    const text = read(rel);
    if (!WRITERS.has(rel) && HAND_BUILT.test(text)) hand.push(rel);
    HAND_BUILT.lastIndex = 0;
    const n = (text.match(STYLE) || []).length;
    if (n) styles[rel] = n;
  }
  assert.deepEqual(hand, [], "the empty state's markup written by hand: call Filters.emptyStateHtml");
  ratchet(styles, PENDING_STYLE, "styles the empty state");
  // The one rule set, and no per-screen class left in it.
  const css = read("static/root/admin-direct.css");
  assert.match(css, /\.adm-empty-state\{/);
  for (const gone of ["orden-none", "rep-empty", "ent-empty", "kn-empty", "set-hol-empty"]) {
    assert.ok(!new RegExp("\\." + gone + "(?![-\\w])").test(css), gone + " is back in admin-direct.css");
  }
});

test("the Empty state block emits the one line", async () => {
  const Filters = await import(new URL(SOURCE, root));
  assert.equal(Filters.emptyStateHtml({ title: "Todavía no hay pacientes." }),
    '<div class="adm-empty-state" data-empty-state="empty"><p class="adm-empty-title">Todavía no hay pacientes.</p></div>');
  assert.equal(Filters.emptyStateHtml({ kind: "loading", title: "Cargando…", inline: true }),
    '<div class="adm-empty-state adm-empty-inline" data-empty-state="loading" role="status"><p class="adm-empty-title">Cargando…</p></div>');
  assert.equal(Filters.emptyStateHtml({
    kind: "error", title: "No se pudo cargar.", text: "Probá de nuevo.",
    attrs: { id: "x", "class": "hook" },
    action: { label: "Recargar", quiet: true, attrs: { "data-retry": true, "class": "r" } },
  }),
    '<div class="adm-empty-state hook" data-empty-state="error" role="alert" id="x">'
    + '<p class="adm-empty-title">No se pudo cargar.</p><p class="adm-empty-text">Probá de nuevo.</p>'
    + '<button type="button" class="btn btn-quiet r" data-retry>Recargar</button></div>');
  assert.equal(Filters.emptyStateHtml({ title: "Sin médicos.", link: { href: "/admin/medicos", label: "Agregar" },
    action: { label: "Ir", href: "/admin/x", accent: true } }),
    '<div class="adm-empty-state" data-empty-state="empty"><p class="adm-empty-title">Sin médicos. '
    + '<a href="/admin/medicos">Agregar</a></p><a class="btn btn-accent" href="/admin/x">Ir</a></div>');
  // Filters hid every row: the list's own «Quitar filtros».
  assert.equal(Filters.noMatchHtml({ title: "Ningún paciente coincide.", clearLabel: "Quitar filtros" }),
    '<div class="adm-empty-state" data-empty-state="no-match"><p class="adm-empty-title">Ningún paciente coincide.</p>'
    + '<button type="button" class="btn" data-clear-filters="">Quitar filtros</button></div>');
  assert.doesNotMatch(Filters.noMatchHtml({ title: "x" }), /<button/);
  // As the one row of a table body.
  assert.equal(Filters.emptyRowHtml(4, { title: "Nada." }),
    '<tr><td colspan="4"><div class="adm-empty-state adm-empty-inline" data-empty-state="empty">'
    + '<p class="adm-empty-title">Nada.</p></div></td></tr>');
});

// ---- The two mirrors --------------------------------------------------
const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "tpl = env.from_string('" + MIRROR_IMPORT.replace(/'/g, "\\'") + "{{ empty_state(**spec) }}')",
  "json.dump([tpl.render(spec=spec) for spec in json.load(sys.stdin)], sys.stdout)",
].join("\n");

// The two escapers spell a double quote differently; a browser reads both as
// the same character.
const sameQuotes = (html) => html.replace(/&#34;/g, "&quot;");

const PARITY_SPECS = [
  { title: "Todavía no hay nada." },
  { title: "Ningún resultado.", kind: "no-match", action: { label: "Quitar filtros", attrs: { "data-clear-filters": "" } } },
  { title: "Cargando…", kind: "loading" },
  { title: "No se pudo cargar.", kind: "error", action: { label: "Recargar", quiet: true, attrs: { "data-retry": true } } },
  { title: "No se pudo cargar.", kind: "error", attrs: { role: "log", id: "e" } },
  { title: "Sin permiso.", kind: "error", attrs: { role: false } },
  { title: "Cargando", kind: "loading", attrs: { role: null } },
  { title: "Sin turnos.", text: "Aparecen cuando un paciente pide uno.", inline: true },
  { title: "Sin médicos.", link: { href: "/admin/medicos?x=1&y=2", label: "Agregar", attrs: { "data-go": "m", "class": "dropped" } } },
  { title: "Ir", action: { label: "Abrir", href: "/admin/a", accent: true, attrs: { "class": "x y", "data-n": 3 } } },
  { title: "Nada", attrs: { id: "z", hidden: true, "aria-hidden": false, "data-none": null, "class": "hook", "data-e": "" } },
  { title: "Nada", kind: "empty", attrs: { role: "note" } },
  { title: 'Dijo "no" <b> & \'sí\'', text: "a<b>&\"c'", action: { label: "<x>&\"'", attrs: { "data-v": "\"'<&>" } } },
  { title: 0 },
];

test("the shell and the Jinja macro emit the same line as the module", async () => {
  const Filters = await import(new URL(SOURCE, root));
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(PARITY_SPECS), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  assert.equal(mirrored.length, PARITY_SPECS.length);
  PARITY_SPECS.forEach((spec, i) => {
    const expected = Filters.emptyStateHtml(spec);
    assert.equal(sanaEmptyState(spec), expected, SHELL + " drifted from " + SOURCE + " for " + JSON.stringify(spec));
    assert.equal(sameQuotes(mirrored[i]), sameQuotes(expected),
      MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(spec));
  });
  // The shell's «could not load» line is the error kind with its quiet button.
  assert.equal(sanaLoadRetry("No se pudo cargar.", "Recargar", { "data-retry": true, "class": "cnt-x" }, { id: "l" }),
    Filters.emptyStateHtml({ kind: "error", title: "No se pudo cargar.", attrs: { id: "l" },
      action: { label: "Recargar", quiet: true, attrs: { "data-retry": true, "class": "cnt-x" } } }));
});

test("a template that renders an empty state takes it from the mirror", () => {
  const dirs = ["templates/admin/", "templates/admin/partials/"];
  const modules = new URL("app/modules/", root);
  for (const entry of fs.readdirSync(modules, { withFileTypes: true })) {
    if (entry.isDirectory()) dirs.push("app/modules/" + entry.name + "/");
  }
  const users = [];
  for (const dir of dirs) {
    const abs = new URL(dir, root);
    if (!fs.existsSync(abs)) continue;
    for (const name of fs.readdirSync(abs)) {
      if (!name.endsWith(".html") || dir + name === MIRROR) continue;
      const text = read(dir + name);
      if (!/\bempty_state\(/.test(text)) continue;
      users.push(dir + name);
      assert.ok(text.includes(MIRROR_IMPORT), dir + name + " calls empty_state without importing " + MIRROR);
    }
  }
  assert.ok(users.length >= 10, "the server-rendered screens use the mirror (" + users.length + ")");
  // The mirror holds the line's markup and nothing of any screen.
  const mirror = read(MIRROR).replace(/\{#[\s\S]*?#\}/g, "");
  assert.equal((mirror.match(/<div class="adm-empty-state/g) || []).length, 1);
  assert.doesNotMatch(mirror, /\bt\(/);
});
