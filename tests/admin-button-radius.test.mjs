// The panel's buttons take ONE radius, the token --btn-radius (10px under the
// panel shell); the public site keeps the pill. No panel rule may hard-code a
// pill on a button (the product owner 2026-11-25: "did you do it all in pills?").
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const read = (p) => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const platformDir = new URL('../static/platform/', import.meta.url);
const SOURCES = ['static/root/admin-direct.css', 'static/platform/admin-queue.css'].concat(
  fs.readdirSync(platformDir)
    .filter((f) => f.startsWith('admin-') && (f.endsWith('.mjs') || f.endsWith('.css')))
    .map((f) => 'static/platform/' + f),
);

function rules(src) {
  const out = [];
  const re = /([^{}"'`]+)\{([^{}]*)\}/g;
  src = src.replace(/\/\*[\s\S]*?\*\//g, ' ');
  let m;
  while ((m = re.exec(src))) out.push({ sel: m[1].trim(), body: m[2] });
  return out;
}

// A rule styling a button-like control: .btn*, button, .queue-give, -btn, -toggle.
const BUTTONISH = /(^|[\s>,])(button|\.btn[\w-]*|[\w.#-]*-btn|[\w.#-]*-give|[\w.#-]*-toggle)(?![\w-])/;
const PILL = /border-radius:\s*(999\d*px|9{2,}px|50px|100px|50%)/;

test('no panel button rule hard-codes a pill radius', () => {
  const offenders = [];
  for (const file of SOURCES) {
    for (const { sel, body } of rules(read(file))) {
      if (PILL.test(body) && sel.split(',').some((s) => BUTTONISH.test(s.trim()))) offenders.push(file + ': ' + sel);
    }
  }
  assert.deepEqual(offenders, [], 'panel buttons read var(--adm-btn-radius) / var(--btn-radius)');
});

test('the panel shell sets --btn-radius to 10px and every panel button reads the token', () => {
  const css = read('static/root/admin-direct.css');
  assert.match(css, /:root\[data-theme="humanrounds"\]:has\(\.adm5-shell\)\{--btn-radius:10px;--adm-btn-radius:10px;\}/);
  assert.match(css, /\.adm5-main :is\(\.btn,[^)]*\)\{[^}]*border-radius:var\(--adm-btn-radius\)/);
});
