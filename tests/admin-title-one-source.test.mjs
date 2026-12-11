// tests/admin-title-one-source.test.mjs — one screen header for the panel
// (2026-11-29, the product owner: «there is no one header component in the
// template; I want one and the same code, not fixing every page separately»).
//
// The header row (templates/admin/base.html: .adm-h1row > h1#adm-h1, block
// title_band, the triage bell) has one JS owner, static/platform/admin-title.mjs:
// the actions at the right end of the title's line, the «Parent / Name» crumb
// and the title text. A screen that builds any of it by hand is what made
// every header fix a screen-by-screen tour, so this scans the panel for one.
// PENDING is a ratchet towards zero: a file listed there still writes the
// header itself; its count may only go down, and a file that reached zero
// must leave the list.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");

const SOURCE = "static/platform/admin-title.mjs";
// The bell mounts itself into the row; that is the other half of the header.
const BELL = "static/platform/admin-alerts.mjs";

// What a hand-made header write looks like.
const ACTION_CLASS = /adm-title-action/g;
const CRUMB_MARKUP = /class=\\?["']adm-crumb(?:-sep)?\\?["' ]/g;
// The row looked up as a node, in a file that also inserts nodes.
const ROW_LOOKUP = /(["'`])\.adm-h1row\1\s*[,)]/g;
const INSERTS = /\.(?:insertBefore|appendChild|prepend|before|insertAdjacentHTML|insertAdjacentElement)\(/;

// Files that still write the header by hand, and how many pieces of it. Only
// ever lower a number; delete the line at zero. It reached zero on
// 2026-11-30 (catalog, Usuarios, Solicitudes) and stays there.
const PENDING = {};

function scanned() {
  const out = [];
  for (const name of fs.readdirSync(new URL("static/platform/", root))) {
    if (name.endsWith(".mjs")) out.push("static/platform/" + name);
  }
  out.push("static/root/admin-app.js");
  (function walk(dir) {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/");
      else if (entry.name.endsWith(".mjs")) out.push(dir + entry.name);
    }
  })("app/modules/");
  return out;
}

function handMade(rel) {
  const text = read(rel);
  const count = (re) => (text.match(re) || []).length;
  return count(ACTION_CLASS) + count(CRUMB_MARKUP) + (INSERTS.test(text) ? count(ROW_LOOKUP) : 0);
}

test("no panel file writes the screen header by hand", () => {
  const counts = {};
  for (const rel of scanned()) {
    if (rel === SOURCE || rel === BELL) continue;
    const n = handMade(rel);
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " writes the screen header by hand (" + n
      + "): use action / drop / set / crumb of " + SOURCE);
    assert.ok(n <= PENDING[rel], rel + ": " + n + " hand-made header pieces, the ratchet allows " + PENDING[rel]);
  }
  for (const [rel, allowed] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer writes the header by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("a template that fills the title band uses the shared action class", () => {
  const templates = [];
  for (const name of fs.readdirSync(new URL("templates/admin/", root))) {
    if (name.endsWith(".html")) templates.push("templates/admin/" + name);
  }
  for (const entry of fs.readdirSync(new URL("app/modules/", root), { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    for (const name of fs.readdirSync(new URL("app/modules/" + entry.name + "/", root))) {
      if (/^admin_.*\.html$/.test(name)) templates.push("app/modules/" + entry.name + "/" + name);
    }
  }
  let filled = 0;
  for (const rel of templates) {
    const block = /\{%-?\s*block title_band\s*-?%\}([\s\S]*?)\{%-?\s*endblock/.exec(read(rel));
    if (!block) continue;
    const body = block[1].replace(/\{#[\s\S]*?#\}/g, "");
    if (!/<[a-z]/i.test(body)) continue;
    filled += 1;
    assert.match(body, /class="[^"]*\badm-title-action\b/, rel + ": the title band's action carries .adm-title-action");
  }
  assert.ok(filled >= 5, "the scan found the screens that fill the title band");
});

// A DOM small enough to read: the row, its children, ids and attributes.
function dom() {
  const byId = new Map();
  class El {
    constructor(tag) { this.tagName = tag; this.children = []; this.parentNode = null; this.attrs = {}; this.style = {}; this.listeners = {}; this.className = ""; this._id = ""; }
    set id(v) { this._id = v; byId.set(v, this); }
    get id() { return this._id; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    addEventListener(k, fn) { this.listeners[k] = fn; }
    insertBefore(el, ref) {
      if (el.parentNode) el.parentNode.removeChild(el);
      const at = ref ? this.children.indexOf(ref) : -1;
      if (at < 0) this.children.push(el); else this.children.splice(at, 0, el);
      el.parentNode = this;
      return el;
    }
    removeChild(el) { this.children = this.children.filter((x) => x !== el); el.parentNode = null; if (byId.get(el.id) === el) byId.delete(el.id); }
    querySelector(sel) {
      if (sel === "a") return this.innerHTML && this.innerHTML.includes("<a ") ? (this.link = this.link || new El("a")) : null;
      return this.children.find((x) => sel === "." + x.className) || null;
    }
  }
  const row = new El("div"), h1 = new El("h1"), bell = new El("div");
  h1.id = "adm-h1"; h1.style.display = "none"; bell.className = "alert-bell-wrap";
  row.insertBefore(h1, null); row.insertBefore(bell, null);
  const doc = {
    createElement: (tag) => new El(tag),
    getElementById: (id) => byId.get(id) || null,
    querySelector: (sel) => (sel === ".adm-h1row" ? row : null),
  };
  return { doc, row, h1, bell };
}

test("the Title block puts actions before the bell, replaces by id and drops by owner", async () => {
  const Title = await import(new URL(SOURCE, root));
  const { doc, row, bell } = dom();
  const clicks = [];
  const link = Title.action({ doc, id: "x-new", owner: "x", href: "/admin/x?new=1", label: "Nuevo", onClick: () => clicks.push(1) });
  assert.equal(link.tagName, "a");
  assert.equal(link.className, "btn btn-accent adm-title-action");
  assert.equal(link.getAttribute("href"), "/admin/x?new=1");
  assert.equal(link.getAttribute("data-title-owner"), "x");
  assert.equal(typeof link.listeners.click, "function");
  assert.equal(row.children[row.children.length - 1], bell, "the bell stays last");

  const tools = Title.action({ doc, id: "x-tools", owner: "x", markup: "<b>t</b>", before: link });
  assert.equal(tools.tagName, "span");
  assert.equal(tools.className, "adm-title-action mt-tools");
  assert.deepEqual(row.children.map((el) => el.id || el.className), ["adm-h1", "x-tools", "x-new", "alert-bell-wrap"]);

  const button = Title.action({ doc, id: "x-new", owner: "x", label: "Otro", attrs: { "data-k": "v" } });
  assert.equal(button.tagName, "button");
  assert.equal(button.type, "button");
  assert.equal(button.getAttribute("data-k"), "v");
  assert.equal(row.children.filter((el) => el.id === "x-new").length, 1, "the same id is one element");
  assert.equal(Title.action({ doc, id: "x-new", keep: true, label: "Ignored" }), button, "keep returns what is there");

  assert.equal(Title.drop("x-tools", { doc }), 1);
  assert.equal(Title.drop("x", { doc }), 1);
  assert.deepEqual(row.children.map((el) => el.id || el.className), ["adm-h1", "alert-bell-wrap"]);

  // No row, no document: nothing to do, never a throw.
  assert.equal(Title.action({ doc: { createElement: doc.createElement, querySelector: () => null }, label: "x" }), null);
  assert.equal(Title.action({ doc: null, label: "x" }), null);
  assert.equal(Title.drop("x", { doc: {} }), 0);
  assert.equal(Title.set("x", { doc: {} }), null);
  assert.equal(Title.crumb("a", "/b", "c", { doc: {} }), null);
});

test("the Title block writes the title and the crumb, escaped, and shows the h1", async () => {
  const Title = await import(new URL(SOURCE, root));
  const { doc, h1 } = dom();
  Title.set("Roles y permisos", { doc });
  assert.equal(h1.textContent, "Roles y permisos");
  assert.equal(h1.style.display, "");

  h1.style.display = "none";
  const seen = [];
  const link = Title.crumb("Médicos & más", "/admin/x?a=1&b=2", '<Ana "A">', { doc, attrs: { "data-k": "" }, onClick: () => seen.push(1) });
  assert.equal(h1.innerHTML,
    '<a class="adm-crumb" href="/admin/x?a=1&amp;b=2" data-k="">Médicos &amp; más</a>'
    + '<span class="adm-crumb-sep">/</span>&lt;Ana &quot;A&quot;&gt;');
  assert.equal(h1.style.display, "");
  assert.equal(typeof link.listeners.click, "function");

  // The listener alone as the fourth argument; trusted markup after the name.
  const again = Title.crumb("A", "/a", "B", () => {});
  assert.equal(again, null, "no global document here: nothing written");
  Title.crumb("A", "/a", "B", { doc, tail: ' <span class="cnt-h1-sub">C</span>' });
  assert.equal(h1.innerHTML, '<a class="adm-crumb" href="/a">A</a><span class="adm-crumb-sep">/</span>B <span class="cnt-h1-sub">C</span>');
});

test("the bell is at the right edge of its line, with or without actions", () => {
  const css = read("static/root/admin-direct.css");
  // A wrapped line of a row with actions is packed to the right...
  assert.match(css, /\.adm-h1row:has\(> \.adm-title-action\):not\(:has\(> \.queue-demo-stamp\)\)\{justify-content:flex-end;\}/);
  // ...and a row without actions keeps the bell's own auto margin.
  assert.match(read(BELL), /\.alert-bell-wrap\{position:relative;margin-left:auto;\}/);
});

// ---- The group heading ------------------------------------------------
//
// The heading of a group inside a screen (a settings card, a report block, a
// day of an agenda) is groupHtml() of the same module, one look in
// admin-direct.css (.adm-group), and the server templates take the same
// markup from the Jinja mirror.
const MIRROR = "templates/admin/partials/group.html";

test("the group heading is one markup, one look", async () => {
  const Title = await import(new URL(SOURCE, root));
  assert.equal(Title.groupHtml({ text: "Límites <de> reserva" }),
    '<div class="adm-group"><h2 class="adm-group-h">Límites &lt;de&gt; reserva</h2></div>');
  assert.equal(Title.groupHtml({ level: 3, html: "<b>B</b>", action: "<a>x</a>", id: "g", cls: "rep-table-head", attrs: { "data-k": "v" } }),
    '<div class="adm-group rep-table-head"><h3 class="adm-group-h" id="g" data-k="v"><b>B</b></h3><span class="adm-group-act"><a>x</a></span></div>');
  const css = read("static/root/admin-direct.css");
  assert.match(css, /\.adm-group\{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:24px 0 4px;\}/);
  assert.match(css, /\.adm-group-h\{[^}]*font-size:17px;font-weight:650;/);
  assert.match(css, /\.adm-group-act\{[^}]*margin-left:auto;/, "what acts on the group sits at the right edge of its line");
  // Nobody else spells the heading's own class: it comes only out of the two renderers.
  for (const rel of scannedGroup()) {
    if (rel === SOURCE || rel === MIRROR) continue;
    assert.doesNotMatch(read(rel), /class=\\?["']adm-group-h/, rel + " writes the group heading's markup by hand");
  }
});

// Rendered with the application's own autoescape rule (app/core/jinja_env.py:
// select_autoescape) from the same specs the module gets; `html`, `action`
// and a string `attrs` are markup on both sides.
const RENDER_MIRROR = [
  "import json, sys",
  "from jinja2 import Environment, FileSystemLoader, select_autoescape",
  "from markupsafe import Markup",
  "env = Environment(loader=FileSystemLoader('templates'), autoescape=select_autoescape())",
  "tpl = env.from_string('{% from \"admin/partials/group.html\" import group %}{{ group(**spec) }}')",
  "out = []",
  "for spec in json.load(sys.stdin):",
  "    for key in ('html', 'action'):",
  "        if spec.get(key) is not None:",
  "            spec[key] = Markup(spec[key])",
  "    out.append(tpl.render(spec=spec))",
  "json.dump(out, sys.stdout)",
].join("\n");

// The two escapers spell a double quote differently; a browser reads both as
// the same character.
const sameQuotes = (html) => html.replace(/&#34;/g, "&quot;");

const PARITY_SPECS = [
  {},
  { text: "Visible para pacientes" },
  { text: 'a"b <c> & \'d\'', level: 3, id: "x-h", attrs: { "data-off": "Apagado", hidden: true, "data-n": null, disabled: false } },
  { html: '<b>Rocky</b><span class="rep-centro-rating">3</span>', action: '<button type="button" class="btn">Editar</button>', cls: "acct-card-head" },
  { text: 0, level: "3" },
  { text: "Cambios", attrs: 'data-a="1" hidden', action: "" },
  { html: null, text: "T", action: "<a href=\"/x?a=1&amp;b=2\">x</a>", cls: 'mt-day-head' },
];

test("the Jinja mirror emits the same group heading as groupHtml", async () => {
  const Title = await import(new URL(SOURCE, root));
  const run = spawnSync("python3", ["-c", RENDER_MIRROR], {
    cwd: fileURLToPath(root), input: JSON.stringify(PARITY_SPECS), encoding: "utf8",
  });
  assert.equal(run.status, 0, "the mirror did not render: " + run.stderr);
  const mirrored = JSON.parse(run.stdout);
  assert.equal(mirrored.length, PARITY_SPECS.length);
  PARITY_SPECS.forEach((spec, i) => {
    assert.equal(sameQuotes(mirrored[i]), sameQuotes(Title.groupHtml(spec)),
      MIRROR + " drifted from " + SOURCE + " for " + JSON.stringify(spec));
  });
});

test("a server-rendered screen takes its group headings from the mirror", () => {
  for (const rel of ["templates/admin/ai-register.html", "templates/admin/doctor-workspace.html", "templates/admin/novedades.html"]) {
    const text = read(rel);
    assert.match(text, /\{%-? from "admin\/partials\/group\.html" import group -?%\}/, rel + " imports the mirror");
    assert.match(text, /\{\{ group\(/, rel + " calls it");
  }
});

// Every panel file that may draw a group heading: the panel's modules, the
// classic panel script, the panel templates and the modules' admin screens.
// The patient site (account*, directory, listing…) has its own headings and
// is not scanned.
const PANEL_EXTRA = new Set(["doctor-workspace.mjs", "intake-explainer.mjs", "hsi-sync.mjs"]);
function scannedGroup() {
  const out = [];
  for (const name of fs.readdirSync(new URL("static/platform/", root))) {
    if (name.endsWith(".mjs") && (name.startsWith("admin-") || PANEL_EXTRA.has(name))) out.push("static/platform/" + name);
  }
  out.push("static/root/admin-app.js");
  (function walk(dir, keep) {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/", keep);
      else if (keep(entry.name)) out.push(dir + entry.name);
    }
  })("templates/admin/", (name) => name.endsWith(".html"));
  (function walk(dir) {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/");
      else if (/^admin[-_].*\.(mjs|html)$/.test(entry.name)) out.push(dir + entry.name);
    }
  })("app/modules/");
  return out;
}

// A hand-written h2/h3 opening tag, in a JS string or in a template.
const HAND_HEADING = /<h[23][\s>]/g;

// Files that still write an h2/h3 themselves, how many, and why. Only ever
// lower a number; delete the line at zero. Most of what is left is not a
// group heading at all (a dialog's title, a list row's name, a diagram box),
// or belongs to work in progress elsewhere.
const GROUP_PENDING = {
  // Off limits while the queue is being reworked in another branch: the
  // doctor/service head of the day queue and «Entrevistas previas sin turno»,
  // the same three in the server-rendered first paint.
  "static/platform/admin-queue.mjs": { n: 3, why: "queue rework in progress elsewhere" },
  "templates/admin/partials/day_queue_initial.html": { n: 3, why: "queue rework in progress elsewhere" },
  // The shell's two dialogs (feedback, tips) and each tip's name.
  "templates/admin/base.html": { n: 3, why: "dialog titles and list items of the shell, file off limits" },
  // Dialog titles: a dialog's heading is its own component (close button beside it).
  "static/platform/admin-close-wizard.mjs": { n: 3, why: "close-of-day wizard: dialog title and call-list titles" },
  "static/platform/admin-create-appointment.mjs": { n: 2, why: "Crear turno dialog title" },
  "templates/admin/solicitudes.html": { n: 2, why: "attendance history and bulk reject dialog titles" },
  // One confirm dialog title, and the two «more» folds whose h2 lives inside
  // a <summary> (a div there is invalid HTML, the fold is its own component).
  "static/platform/admin-content.mjs": { n: 3, why: "confirm dialog title, two fold summaries" },
  // Rows of a navigation list: the h2 is the row's name, not a group.
  "static/platform/admin-legal.mjs": { n: 1, why: "navigation row title" },
  "static/platform/admin-prompts.mjs": { n: 1, why: "navigation row title" },
  // A booking-limit row's label when it has no input to label.
  "static/platform/admin-hours-editor.mjs": { n: 1, why: "limit row label" },
  // The calendar popup's title (its empty states come from Filters.emptyStateHtml).
  "static/platform/admin-my-appointments.mjs": { n: 2, why: "calendar popup title" },
  // Boxes of the go-live diagram.
  "static/platform/admin-roadmap.mjs": { n: 5, why: "diagram node titles" },
  // A sub-label inside the HSI card, beside two div.set-sub sub-labels of
  // the same card; moves with them.
  "static/platform/admin-settings.mjs": { n: 1, why: "sub-label inside a card, moves with its two siblings" },
  // «Recién aprobadas»: the HSI extension box, styled by hsi-sync.mjs; the
  // classic script loads no Title module yet.
  "static/root/admin-app.js": { n: 1, why: "HSI recent box title, classic script without Title" },
  // The consultation screen: the patient's name heads the page, the cards' titles.
  "app/modules/intake/admin-consult.mjs": { n: 8, why: "page head and card titles of the consultation (the review card of 2026-11-30 added one)" },
  // The print page has its own print stylesheet; the login gate its own card.
  "templates/admin/agenda-print.html": { n: 1, why: "print page block title" },
  "templates/admin/login.html": { n: 1, why: "login gate title" },
};

test("no panel file writes a group heading by hand", () => {
  const counts = {};
  for (const rel of scannedGroup()) {
    if (rel === SOURCE || rel === MIRROR) continue;
    const n = (read(rel).match(HAND_HEADING) || []).length;
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in GROUP_PENDING, rel + " writes " + n + " h2/h3 by hand: use groupHtml of " + SOURCE
      + " (or the " + MIRROR + " macro in a template)");
    assert.ok(n <= GROUP_PENDING[rel].n, rel + ": " + n + " hand-written h2/h3, the ratchet allows " + GROUP_PENDING[rel].n);
  }
  for (const [rel, { n: allowed }] of Object.entries(GROUP_PENDING)) {
    assert.ok(counts[rel], rel + " no longer writes h2/h3 by hand: delete it from GROUP_PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its GROUP_PENDING number to " + counts[rel]);
  }
});
