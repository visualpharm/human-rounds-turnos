// Usability round 39, D4: the notice that asks the person to tick the
// verification box said «la casilla de abajo» while the widget is drawn ABOVE
// the notice (the notice is the #wz-result appended under it). The text names
// no direction now, in the catalogs and in the code's Spanish fallback.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const KEY = 'service.analyze.turnstile_tick';
const DIRECCION = /\b(abajo|arriba|debajo|encima|below|above|underneath|beneath)\b/i;
const leer = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

for (const lang of ['es', 'en']) {
  test(`the ${lang} notice names no direction`, () => {
    const texto = JSON.parse(leer(`locales/${lang}/service.json`))[KEY];
    assert.ok(texto, KEY);
    assert.doesNotMatch(texto, DIRECCION);
  });
}

test("the code's Spanish fallback names no direction and matches the catalog", () => {
  const src = leer('app/modules/turnos/service.mjs');
  const m = src.match(/"service\.analyze\.turnstile_tick", null,\s*"([^"]+)"/);
  assert.ok(m, 'the fallback is found');
  assert.doesNotMatch(m[1], DIRECCION);
  assert.equal(m[1], JSON.parse(leer('locales/es/service.json'))[KEY]);
});
