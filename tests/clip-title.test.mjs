// A text the layout cuts says itself whole on hover — one helper for the panel
// and the patient site (static/platform/a11y.mjs, part 3). The product owner,
// 2026-11-30: «wherever the text is cut, hovering writes it whole».
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const { clipTitle, installClipTitles } = await import(join(ROOT, 'static/platform/a11y.mjs'));

function el(text, box = {}, attrs = {}) {
  const a = { ...attrs };
  return {
    nodeType: 1, textContent: text, parentElement: null,
    scrollWidth: box.sw ?? 100, clientWidth: box.cw ?? 100, scrollHeight: box.sh ?? 20, clientHeight: box.ch ?? 20,
    style: box.style || {},
    getAttribute: (k) => (k in a ? a[k] : null), hasAttribute: (k) => k in a,
    setAttribute: (k, v) => { a[k] = String(v); }, removeAttribute: (k) => { delete a[k]; },
  };
}
const view = { getComputedStyle: (e) => e.style };

test('a line cut with an ellipsis gets its whole text as title, and loses it when it fits', () => {
  const e = el('  Lower right belly pain\n since last night ', { sw: 300, cw: 120, style: { textOverflow: 'ellipsis' } });
  assert.equal(clipTitle(e, view), 'Lower right belly pain since last night');
  assert.equal(e.getAttribute('title'), 'Lower right belly pain since last night');
  e.clientWidth = 300;
  assert.equal(clipTitle(e, view), '');
  assert.equal(e.hasAttribute('title'), false);
  assert.equal(e.hasAttribute('data-clip-title'), false);
});

test('a clamped block counts by its height; a text that fits or only scrolls gets nothing', () => {
  const clamped = el('one two three', { sh: 80, ch: 40, style: { webkitLineClamp: '2' } });
  assert.equal(clipTitle(clamped, view), 'one two three');
  assert.equal(clipTitle(el('fits', { style: { textOverflow: 'ellipsis' } }), view), '');
  assert.equal(clipTitle(el('a scrolling box', { sh: 900, ch: 100, style: { textOverflow: 'clip', webkitLineClamp: 'none' } }), view), '');
});

test('a title of its own is never replaced; a text cut by hand names its whole', () => {
  const own = el('cut', { sw: 300, cw: 100, style: { textOverflow: 'ellipsis' } }, { title: 'Its own words' });
  assert.equal(clipTitle(own, view), '');
  assert.equal(own.getAttribute('title'), 'Its own words');
  const hand = el('\u2026 chest pain', {}, { 'data-clip-full': 'Smoker: chest pain' });
  assert.equal(clipTitle(hand, view), 'Smoker: chest pain');
});

test('one listener for the page: the hover walks up from the pointer to the cut box', () => {
  const listeners = {};
  const attrs = {};
  const head = { appendChild(n) { this.style = n; } };
  const doc = {
    body: {}, head, defaultView: view,
    documentElement: { hasAttribute: (k) => k in attrs, setAttribute: (k, v) => { attrs[k] = v; } },
    getElementById: () => null, createElement: () => ({}),
    addEventListener: (name, fn) => { (listeners[name] ||= []).push(fn); },
  };
  installClipTitles(doc);
  installClipTitles(doc);
  assert.equal(listeners.mouseover.length, 1);
  assert.match(head.style.textContent, /\.hr-clip\{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;\}/);
  assert.match(head.style.textContent, /\.hr-clip-lines\{[^}]*-webkit-line-clamp:var\(--clip-lines,2\)/);
  const cell = el('Whole summary of the patient', { sw: 400, cw: 150, style: { textOverflow: 'ellipsis' } });
  const mark = el('summary', { style: {} });
  mark.parentElement = cell;
  cell.parentElement = doc.body;
  listeners.mouseover[0]({ target: mark });
  assert.equal(cell.getAttribute('title'), 'Whole summary of the patient');
  assert.equal(mark.hasAttribute('title'), false);
});

// No cut text outside the helper's reach: every file that cuts text is drawn
// inside a shell that loads a11y.mjs. A new file here names its shell.
const SHELL = {
  'static/platform/chat-widget.mjs': 'site',
  'static/platform/admin-alerts.mjs': 'panel',
  'static/platform/admin-charts.mjs': 'panel',
  'static/platform/admin-content.mjs': 'panel',
  'static/platform/admin-solicitudes.mjs': 'panel',
  'static/platform/admin-queue.css': 'panel',
  'static/platform/admin-patients.mjs': 'panel',
  'static/platform/a11y.mjs': 'helper',
  'static/root/admin-direct.css': 'panel',
  'static/root/human-rounds.css': 'site',
  'app/patient_web/health_data.py': 'site',
  'templates/account.html': 'site',
};
const CUT = /text-overflow\s*:\s*ellipsis|line-clamp\s*:/;

function walk(dir, out) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '__pycache__' || entry.name === 'vendor') continue;
    const p = join(dir, entry.name);
    if (entry.isDirectory()) walk(p, out);
    else if (/\.(css|mjs|js|html|py)$/.test(entry.name) && CUT.test(fs.readFileSync(p, 'utf8'))) out.push(relative(ROOT, p));
  }
  return out;
}

test('every file that cuts text is drawn in a shell that loads the helper', () => {
  const found = ['static', 'templates', 'app', 'admin-app.js'].flatMap((top) => {
    const p = join(ROOT, top);
    if (!fs.existsSync(p)) return [];
    return fs.statSync(p).isDirectory() ? walk(p, []) : (CUT.test(fs.readFileSync(p, 'utf8')) ? [top] : []);
  }).sort();
  assert.deepEqual(found.filter((f) => !SHELL[f]), [], 'a new file cuts text: name its shell in SHELL');
  assert.deepEqual(Object.keys(SHELL).filter((f) => !found.includes(f)), [], 'no longer cuts text: drop it from SHELL');
  // the panel's shell and the patient site's shell both load the helper
  assert.match(fs.readFileSync(join(ROOT, 'templates/admin/base.html'), 'utf8'), /platform\/a11y\.mjs/);
  assert.match(fs.readFileSync(join(ROOT, 'static/platform/nav.mjs'), 'utf8'), /import\(window\.SANA_STATIC\["platform\/a11y\.mjs"\]\)/);
  for (const f of ['templates/index.html', 'app/patient_web/site_shell.py', 'app/patient_web/health_data.py']) {
    assert.match(fs.readFileSync(join(ROOT, f), 'utf8'), /nav\.mjs/, f);
  }
});
