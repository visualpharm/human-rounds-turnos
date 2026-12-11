import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Ratchet for divider lines on the public site and the patient account
// (product owner, 2026-11-29): a line between a block and a block or text is
// never needed, spacing is enough. The footer carries NO top line. Only lines
// between rows of lists and tables, tabs and steps remain; their count does
// not grow. A new line means raising a ceiling here on purpose.
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(ROOT, p), 'utf8');

const PUBLIC_TEMPLATES = readdirSync(join(ROOT, 'templates'))
  .filter((f) => f.endsWith('.html') && f !== 'auth-test.html');
const FOOTER_FILES = [
  'static/root/human-rounds.css',
  'app/patient_web/site_shell.py',
  'app/patient_web/health_data.py',
  ...PUBLIC_TEMPLATES.map((f) => 'templates/' + f),
];

test('no <hr> on public templates or patient scripts', () => {
  const files = [
    ...PUBLIC_TEMPLATES.map((f) => 'templates/' + f),
    ...readdirSync(join(ROOT, 'static/platform'))
      .filter((f) => f.endsWith('.mjs') && !f.startsWith('admin-'))
      .map((f) => 'static/platform/' + f),
  ];
  files.forEach((f) => assert.ok(!/<hr[\s>/]/i.test(read(f)), f + ' has an <hr>'));
});

test('the public footer has no top line, in any template or theme', () => {
  FOOTER_FILES.forEach((f) => {
    const src = read(f);
    const re = /(?:^|[}\s,])([^{}]*footer[^{}]*)\{([^}]*)\}/g;
    let m;
    while ((m = re.exec(src))) {
      if (/@media|@font/.test(m[1])) continue;
      assert.ok(!/border-top\s*:\s*(?!0|none)[^;]*\dpx/.test(m[2]) || /fnotice|\.admin|tid-/.test(m[1]),
        f + ': footer rule "' + m[1].trim() + '" draws a divider line');
    }
  });
});

test('no inline footer style draws a top line', () => {
  ['app/patient_web/health_data.py', ...PUBLIC_TEMPLATES.map((f) => 'templates/' + f)].forEach((f) => {
    const m = read(f).match(/<footer[^>]*style="[^"]*"/g) || [];
    m.forEach((tag) => assert.ok(!/border-top/.test(tag), f + ': ' + tag));
  });
});

test('about hero keeps spacing only, no rule', () => {
  const about = read('templates/about.html');
  const rule = about.match(/\.about-hero-rule\{[^}]*\}/)?.[0] || '';
  assert.ok(!/border/.test(rule));
});

test('the count of 1px border-top/bottom lines in public styles does not grow', () => {
  // Estas son líneas de filas de lista/tabla, pestañas y pasos: separan
  // elementos hermanos de una lista, no un bloque de su texto.
  const CAP = {
    'static/root/human-rounds.css': 3,
    'static/platform/listing.css': 5,
    'static/platform/tiles.mjs': 1,
    'static/platform/account-form.mjs': 3,
    'static/platform/account-labs.mjs': 2,
    'static/platform/dependents.mjs': 1,
    'templates/index.html': 1,
  };
  Object.entries(CAP).forEach(([f, cap]) => {
    const n = (read(f).match(/border-(?:top|bottom)\s*:\s*[12]px/g) || []).length;
    assert.ok(n <= cap, f + ' has ' + n + ' divider lines, cap ' + cap);
  });
});
