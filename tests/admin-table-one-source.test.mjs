// tests/admin-table-one-source.test.mjs — one table head for every staff list
// (2026-11-29, the product owner: «the same about tables»).
//
// A list's header cell — its classes, the sort attributes, the arrow of the
// sorted column — is emitted by the Table head block of
// static/platform/admin-filter-controls.mjs (headHtml / headCellHtml), and
// what a click or Enter/Space on it means by sortKeyOf / nextSort. A screen
// that writes its own <th> is what made every table fix a screen-by-screen
// tour, so this scans the panel for one. PENDING is a ratchet towards zero:
// a file listed there still writes header cells by hand; its count may only
// go down, and a file that reached zero must leave the list.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");

const SOURCE = "static/platform/admin-filter-controls.mjs";
// A header cell written by hand, whatever the quoting (never <thead>).
const HAND_BUILT = /<th(?=[\s>])/g;
// The comments of the table engine describe header cells; it emits none.
const NOT_MARKUP = new Set(["static/platform/admin-table.mjs"]);

// The Jinja mirror of the same cells, for tables the server renders whole;
// the parity test below holds it byte for byte to the module.
const MIRROR = "templates/admin/partials/table_head.html";

// Files that still write header cells by hand, and how many. Only ever lower
// a number; delete the line at zero.
const PENDING = {
  // Held by their own open work (docs/decisions/2026-11.md, 2026-11-29).
  "static/platform/admin-queue.mjs": 5,
  "templates/admin/partials/day_queue_initial.html": 4,
  // Row headers, not column heads: the heading of a group of rows inside the
  // body (Reportes, «Recorrido»: «Les dieron turno: llegaron 10 de 12») and
  // the doctor's name that heads each row of the agendas list.
  "static/platform/admin-reports.mjs": 1,
  "templates/admin/doctor-workspace.html": 1,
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
  // Panel renderers whose file name is not admin-*: the HSI block (its list
  // of centers and their HSI numbers, in «Sistema › HSI»).
  out.push("static/platform/hsi-sync.mjs");
  return out;
}

test("no panel screen writes a table header cell by hand", () => {
  const counts = {};
  for (const rel of panelFiles()) {
    if (rel === SOURCE || rel === MIRROR || NOT_MARKUP.has(rel)) continue;
    const n = (read(rel).match(HAND_BUILT) || []).length;
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " writes a header cell by hand (" + n
      + "): use Filters.headHtml / headCellHtml of " + SOURCE);
  }
  for (const [rel, allowed] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer writes header cells by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("the Table head block emits the one header cell and the one sort", async () => {
  const Filters = await import(new URL(SOURCE, root));
  const cols = [
    { key: "nombre", label: "Nombre" },
    { key: "edad", label: 'Ed"ad', numeric: true },
    { key: "pdf", label: "PDF", sortable: false },
    { cls: "cnt-th-check", html: "<input>" },
  ];
  assert.equal(Filters.headHtml(cols, { key: "edad", dir: -1 }),
    '<th scope="col" data-col="nombre" data-sort="nombre" aria-sort="none" tabindex="0" class="cnt-th cnt-th-sortable">Nombre</th>'
    + '<th scope="col" data-col="edad" data-sort="edad" aria-sort="descending" tabindex="0" class="cnt-th cnt-numeric cnt-th-sortable on">Ed&quot;ad ▼</th>'
    + '<th scope="col" data-col="pdf" class="cnt-th">PDF</th>'
    + '<th scope="col" class="cnt-th cnt-th-check"><input></th>');
  // A list too short to sort keeps the cells without the sort.
  assert.doesNotMatch(Filters.headHtml(cols, null, { sortable: false }), /data-sort|tabindex/);
  // ...and still says which order it is in.
  assert.equal(Filters.headHtml(cols.slice(1, 2), { key: "edad", dir: 1 }, { sortable: false }),
    '<th scope="col" data-col="edad" class="cnt-th cnt-numeric">Ed&quot;ad ▲</th>');
  // A new sort moves the mark in place: the cells, and the width handles
  // inside them, stay.
  const cell = (key, text) => {
    const attrs = { "data-sort": key };
    const on = new Set();
    return {
      firstChild: { nodeType: 3, nodeValue: text },
      getAttribute: (k) => attrs[k],
      setAttribute: (k, v) => { attrs[k] = v; },
      classList: { toggle: (c, v) => { if (v) on.add(c); else on.delete(c); } },
      attrs, on,
    };
  };
  const a = cell("a", "Nombre ▲"), b = cell("b", "Rol");
  Filters.markSorted({ querySelectorAll: () => [a, b] }, { key: "b", dir: -1 });
  assert.deepEqual([a.firstChild.nodeValue, a.attrs["aria-sort"], a.on.has("on")], ["Nombre", "none", false]);
  assert.deepEqual([b.firstChild.nodeValue, b.attrs["aria-sort"], b.on.has("on")], ["Rol ▼", "descending", true]);
  assert.equal(Filters.cellHtml({ key: "edad", label: "Edad", numeric: true }, "7"),
    '<td data-col="edad" data-label="Edad" class="cnt-numeric">7</td>');
  // The same column flips, another one starts ascending.
  assert.deepEqual(Filters.nextSort({ key: "a", dir: 1 }, "a"), { key: "a", dir: -1 });
  assert.deepEqual(Filters.nextSort({ key: "a", dir: -1 }, "b"), { key: "b", dir: 1 });
  // Only Enter and Space sort from the keyboard; the resize handle never does.
  const th = { getAttribute: () => "nombre" };
  const target = (inHandle) => ({ closest: (sel) => (sel === "th[data-sort]" ? th : inHandle ? {} : null) });
  let prevented = 0;
  const ev = (key, inHandle) => ({ key, target: target(inHandle), preventDefault() { prevented++; } });
  assert.equal(Filters.sortKeyOf({ target: target(false) }), "nombre");
  assert.equal(Filters.sortKeyOf(ev("Enter", false)), "nombre");
  assert.equal(Filters.sortKeyOf(ev("a", false)), "");
  assert.equal(Filters.sortKeyOf(ev("Enter", true)), "");
  assert.equal(prevented, 1);
});

const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "tpl = env.from_string('{% from \"" + MIRROR.replace("templates/", "") + "\" import head %}{{ head(cols) }}')",
  "json.dump([tpl.render(cols=cols) for cols in json.load(sys.stdin)], sys.stdout)",
].join("\n");

test("the server templates' head is the same cells as the module's", async () => {
  const Filters = await import(new URL(SOURCE, root));
  const specs = [
    [{ label: "Médico" }, { label: "Centro" }, { label: "Horario" }],
    [{ key: "nombre", label: 'Ed"ad <b> & \'x\'' }, { key: "n", label: "Veces", numeric: true }],
    [{ label: "Fuente", cls: "rp-med-fuente" }, {}, { label: 0 }],
    [{ key: "barras", label: "Asistencia", html: "<span>|</span>", attrs: { "aria-label": "Asistencia", hidden: true, off: false, none: null } }],
  ];
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(specs), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  // The two escapers spell a double quote differently; a browser reads both
  // as the same character.
  const sameQuotes = (html) => html.replace(/&#34;/g, "&quot;");
  specs.forEach((cols, i) => {
    assert.equal(sameQuotes(mirrored[i]), sameQuotes(Filters.headHtml(cols, null, { sortable: false })),
      MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(cols));
  });
  // Every server-rendered table takes its head from the mirror.
  for (const rel of ["templates/admin/doctor-workspace.html", "templates/admin/agenda-print.html", "templates/admin/ai-register.html"]) {
    assert.match(read(rel), /\{%-? from "admin\/partials\/table_head\.html" import head %\}/, rel + " imports the table head mirror");
  }
});
