// One phone card for every panel table (the product owner, 2026-11-30: «one
// code, not every page fixed on its own»). A table reads as cards below 1024px
// through the table engine's rule (`tbl-cards` in admin-direct.css) and the
// columns' card roles (`card:` → `data-card`, Filters.cellHtml). A screen that
// hides a table header on its own, or prints a cell's column name with
// `attr(data-label)`, is a second hand-made card layout. This test counts them
// per file and only lets each number go down: a converted table lowers its
// count here in the same change.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');

// Hand-made card layouts left, per file (2026-11-30). Lower, never raise.
const LEFT = {
  'app/modules/chat/admin_chats.html': 1,
  'app/modules/intake/admin-consult.mjs': 2,
  'app/modules/intake/admin-entrevistas.mjs': 1,
  'static/platform/admin-close-wizard.mjs': 2,
  'static/platform/admin-content.mjs': 3,
  'static/platform/admin-hsi.mjs': 1,
  'static/platform/admin-patients.mjs': 2,
  'static/platform/admin-queue.css': 2,
  'static/platform/admin-usability.mjs': 2,
  'static/platform/chat-widget.mjs': 2,
  'static/platform/doctor-workspace.css': 1,
  'static/platform/listing.css': 1,
  'static/root/admin-direct.css': 4,
  'templates/admin/ai-register.html': 3,
};

const DIRS = ['static/platform', 'static/root', 'templates/admin'];
const EXT = /\.(mjs|js|css|html)$/;
// The engine's own rule is the one allowed place.
const ENGINE = /table\.cnt-table\.tbl-cards[^{]*thead/;

function scan(src) {
  let n = 0;
  const re = /([^{}]*)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(src))) {
    const sel = m[1];
    const body = m[2];
    if (ENGINE.test(sel)) continue;
    if (/thead\b/.test(sel) && /display:\s*none/.test(body)) n++;
    else if (/attr\(data-label\)/.test(body) && !/tbl-cards/.test(sel)) n++;
  }
  return n;
}

// Module screens live next to their code, at any depth.
const DEEP = ['app/modules'];

function walk(d, out) {
  for (const e of readdirSync(join(ROOT, d), { withFileTypes: true })) {
    if (e.isDirectory()) walk(d + '/' + e.name, out);
    else if (EXT.test(e.name)) out.push(d + '/' + e.name);
  }
}

function files() {
  const out = [];
  for (const d of DIRS) {
    for (const f of readdirSync(join(ROOT, d))) if (EXT.test(f)) out.push(d + '/' + f);
  }
  for (const d of DEEP) walk(d, out);
  return out;
}

test('no screen adds a hand-made phone card layout: the panel has one (tbl-cards)', () => {
  const found = {};
  for (const f of files()) {
    const src = readFileSync(join(ROOT, f), 'utf8').replace(/\/\*[\s\S]*?\*\//g, ' ');
    const n = scan(src);
    if (n) found[f] = n;
  }
  for (const [f, n] of Object.entries(found)) {
    assert.ok(n <= (LEFT[f] || 0), f + ': ' + n + ' hand-made card layouts (allowed ' + (LEFT[f] || 0) + '); use tbl-cards and the columns\' card roles');
  }
  for (const [f, n] of Object.entries(LEFT)) {
    assert.equal(found[f] || 0, n, f + ' went down to ' + (found[f] || 0) + ': lower its number in LEFT');
  }
});

test('the engine card rule and the card roles stay in one place', () => {
  const css = readFileSync(join(ROOT, 'static/root/admin-direct.css'), 'utf8');
  for (const role of ['end', 'line', 'label', 'break', 'hide']) {
    assert.match(css, new RegExp('table\\.cnt-table\\.tbl-cards [^{]*\\[data-card=' + role + '\\]'), role);
  }
  const filters = readFileSync(join(ROOT, 'static/platform/admin-filter-controls.mjs'), 'utf8');
  assert.match(filters, /export var CARD_ROLES = \["title", "end", "line", "label", "break", "hide"\];/);
});
