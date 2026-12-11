import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// «Tu opinión»: one field that only sends. The screen must never list opinions back to the staff,
// and every I18n.<name> it uses must be a real export of i18n.mjs.
const read = name => fs.readFileSync(new URL('../' + name, import.meta.url), 'utf8');

test('the opinion screen posts one message and never reads a list', () => {
  const screen = read('static/platform/admin-opinion.mjs');
  assert.match(screen, /fetch\('\/api\/admin\/opinion', \{\s*method: 'POST'/);
  assert.doesNotMatch(screen, /api\/admin\/feedback/);
  assert.equal((screen.match(/fetch\(/g) || []).length, 1);
  assert.match(screen, /<textarea/);
  assert.equal((screen.match(/<textarea/g) || []).length, 1);
});

test('the opinion screen uses only functions that i18n.mjs exports', () => {
  const screen = read('static/platform/admin-opinion.mjs');
  const i18n = read('static/platform/i18n.mjs');
  const exported = new Set(
    (i18n.match(/export \{([^}]+)\}/) || ['', ''])[1].split(',').map(s => s.trim()).filter(Boolean),
  );
  const used = [...screen.matchAll(/I18n\.(\w+)/g)].map(m => m[1]);
  assert.ok(used.length > 0);
  for (const name of used) assert.ok(exported.has(name), `I18n.${name} is not exported`);
});

test('the Spanish catalog carries the question, the patient-data hint and the thanks', () => {
  const es = JSON.parse(read('locales/es/admin.opinion.json'));
  assert.equal(es['admin.opinion.label'], '¿Qué te falta? ¿Qué te gustaría que haga el sistema?');
  assert.match(es['admin.opinion.placeholder'], /pacientes/i);
  assert.equal(es['admin.opinion.thanks'], 'Gracias, lo leemos.');
});

test('the patient entrances are gone', () => {
  for (const file of ['templates/_site_footer.html', 'templates/account.html', 'static/platform/account.mjs',
    'app/modules/turnos/service.mjs']) {
    assert.doesNotMatch(read(file), /\/feedback/, file);
  }
});
