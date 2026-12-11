// Every panel list takes the full content width (data-list-view lifts the
// 1040px content cap in admin-direct.css), and a filter button inside a list
// cell reads in the cell's dark ink. Chats, Registro de IA and Roles y
// permisos ended at 1256px of 1440 (Roles at 938px) and the specialty of
// Médicos sat in light grey at 14px (demo, 2026-11-07).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const read = (p) => fs.readFileSync(new URL("../" + p, import.meta.url), "utf8");
const directCss = read("static/root/admin-direct.css");
const chats = read("app/modules/chat/admin_chats.html");
const register = read("templates/admin/ai-register.html");
const roles = read("static/platform/admin-roles.mjs");
const content = read("static/platform/admin-content.mjs");

test("the content cap lifts for a direct child marked as a list", () => {
  assert.match(directCss, /\.adm-content-wrap:has\(> \[data-list-view="1"\]:not\(\[style\*="none"\]\)\)\{max-width:none;\}/);
});

test("Chats and Registro de IA mark their list as a list view", () => {
  assert.match(chats, /<div class="adm-content-wrap">\s*(\{#[\s\S]*?#\}\s*)?<section id="sec-chats"[^>]*data-list-view="1"/);
  // The register's wrap is the content wrap itself: the mark goes on its direct child, the table block.
  assert.match(register, /<div class="air-table-wrap" data-list-view="1">/);
});

test("Roles y permisos: the list is a full-width list that spreads its columns, the editor keeps the cap", () => {
  const list = /function list\(roles\) \{([\s\S]*?)\n  \}/.exec(roles)?.[1] || "";
  const editor = /function editor\(role, catalog, seq\) \{([\s\S]*?)host\.innerHTML/.exec(roles)?.[1] || "";
  assert.match(list, /listView\(true\)/);
  assert.doesNotMatch(list, /fill: false/);
  // One column, the name, takes the width; no «Activo» column of «Sí» in every
  // row, a switched-off role is marked after its name. Headers are the panel's
  // one table head, with that single column.
  assert.match(list, /key: 'name', [^}]*flex: 1 \}\]/);
  assert.match(list, /Filters\.headHtml\(\[\{ key: 'name', label: [^\]]*\}\], null, \{ sortable: false \}\)/);
  assert.doesNotMatch(list, /data-col="enabled"/);
  assert.match(list, /role\.enabled \? '' : ' <span class="roles-off">'/);
  assert.match(editor, /listView\(false\)/);
  assert.match(roles, /host\.setAttribute\('data-list-view', '1'\)/);
  assert.match(roles, /host\.removeAttribute\('data-list-view'\)/);
});

test("Entrevista previa: columns as wide as their content, the rest of the row left empty (C15)", () => {
  // Four columns used to spread over the whole width at 1440: Médico 410 px
  // for 130 px names, the capture checkbox far from the doctor's name.
  const intake = read("app/modules/intake/admin-entrevistas.mjs");
  const engine = read("static/platform/admin-table.mjs");
  assert.match(intake, /<table class="cnt-table ent-table" data-tbl-natural /);
  assert.match(engine, /var natural = vistas\[k\]\.some\(function \(tb\) \{ return tb\.hasAttribute\("data-tbl-natural"\); \}\);/);
  assert.match(engine, /fill: natural \? false : undefined,/);
  // The engine leaves the spare width unspread only when asked.
  assert.match(engine, /if \(diff > 0 && cfg\.fill !== false\)/);
  // Measured at its natural width: a 100% wide table reports stretched columns.
  assert.match(engine, /medirClase: natural \? "tbl-natural-midiendo" : undefined,/);
  assert.match(directCss, /\.tbl-natural-midiendo>table\[data-tbl-natural\]\{width:auto!important;\}/);
});

test("a filter button inside a list cell reads in the cell's dark ink and size", () => {
  // The specialty of Médicos is the one such button: it sets the specialty filter.
  assert.match(content, /class="cnt-inline-action" data-fesp-med=/);
  assert.match(directCss, /td \.cnt-inline-action\{font-size:inherit;font-weight:inherit;color:var\(--text\);[^}]*\}/);
  assert.match(directCss, /td \.cnt-inline-action:hover\{color:var\(--hover-link\);\}/);
});

test("Médicos cards: the checkbox has its own column, the name and the data share one left edge (B7)", () => {
  // At 390 the name started at 52px behind the checkbox and the data lines at 16px.
  assert.match(content, /"#sec-medicos \.cnt-table--medicos\.tbl-cards tr\{width:auto;margin-left:32px;\}"/);
  assert.match(content, /"#sec-medicos \.cnt-table--medicos \.cnt-td-check\{position:absolute;[^}]*margin:5px 0 0 -32px;/);
  // On the full-bleed phone list the step adds to the gutter, and the separator still reaches the left edge.
  assert.match(directCss, /\.adm-content-wrap>#sec-medicos>\.cnt-table-wrap>table\.cnt-table--medicos\.tbl-cards tr\{margin-left:calc\(var\(--adm-gutter\) \+ 32px\);border-image-outset:0 var\(--adm-gutter\) 0 calc\(var\(--adm-gutter\) \+ 32px\);\}/);
});

test("Chats headers wear the panel's one header class", () => {
  // Bare <th> showed 16px bold dark at 1440 (demo, 2026-11-07).
  const paint = /var html = '([^\n]*)/.exec(chats)?.[1] || "";
  const heads = paint.match(/<th\b[^>]*>/g) || [];
  assert.equal(heads.length, 4);
  for (const th of heads) assert.match(th, /class="cnt-th[ "]/);
});

test("stacked catalog cards: dark values, no separator on a line edge (Servicios, Centros, Médicos)", () => {
  // The three catalogs wear the table engine's ONE phone card rule
  // (`tbl-cards` in admin-direct.css), shared with Estadística.
  assert.match(content, /var tableClass = "cnt-table tbl-cards" \+/);
  // The row is a wrapping flex line; a datum is a block whose dot sits in the
  // 8px gap to its left, so a datum opening a line has its comma clipped.
  assert.match(directCss, /table\.cnt-table\.tbl-cards tr\{display:flex;flex-wrap:wrap;[^}]*column-gap:8px;[^}]*overflow:clip;/);
  assert.match(directCss, /table\.cnt-table\.tbl-cards td\[data-col\]\{[^}]*position:relative;[^}]*color:var\(--text\);\}/);
  assert.match(directCss, /table\.cnt-table\.tbl-cards td\[data-col\]:not\(\[data-col=nombre\]\):not\(\[data-card=title\]\):not\(\[data-card=end\]\):not\(\[data-card=line\]\):not\(\[data-card=label\]\):not\(\[data-card=break\]\):not\(:has\(>:is\(\.cnt-ico-link,\.cnt-wa-link,\.forecast-bars-btn,\.dp-asis\)\)\)::after,\s*table\.cnt-table\.tbl-cards td\[data-card=break\]:not\(:empty\) ~ td\[data-card=break\]:not\(:has\(>:is\(\.cnt-ico-link,\.cnt-wa-link,\.forecast-bars-btn,\.dp-asis\)\)\)::after\{content:",";position:absolute;top:0;right:100%;width:8px;[^}]*color:var\(--text\)/);
  assert.doesNotMatch(directCss, /content:"\\00b7"/);
  // An empty datum never leaves a dot with nothing after it.
  assert.match(content, /#sec-medicos \.cnt-table--medicos td\[data-col\]:empty\{display:none;\}/);
  // The old inline separators wrapped onto line edges («20 h ·», «· Próximo día»).
  assert.doesNotMatch(content, /td ~ td::before/);
  assert.doesNotMatch(content, /content:\\" · \\" attr\(data-label\)/);
});
