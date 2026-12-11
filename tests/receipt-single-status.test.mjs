// The receipt states the booking's status once, by its real state («Turno
// confirmado» / «Solicitud enviada»). The coverage block under it never adds a
// second status sentence: an auto-confirmed turno used to read «Turno
// confirmado» and «Tu solicitud ya quedó enviada» together (usability #52).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const root = new URL('../', import.meta.url);
const read = p => fs.readFileSync(new URL(p, root), 'utf8');

test('coverage messages under the receipt carry no status sentence', () => {
  const es = JSON.parse(read('locales/es/account.form.json'));
  for (const key of ['account.form.coverage.dependent', 'account.form.coverage.invalid']) {
    assert.ok(es[key], key);
    assert.doesNotMatch(es[key], /solicitud ya qued/i, key);
  }
  const src = read('static/platform/account-form.mjs');
  assert.doesNotMatch(src, /Tu solicitud ya qued/);
});
