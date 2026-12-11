// Sorting redraws the header cells. The focus goes back to the header just
// sorted after a CLICK as after a key: a click used to leave it on the page
// body (Pacientes, Médicos / Servicios / Centros, the doctor's calendar days;
// 2026-12-01), so the next Tab started from the top of the page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(ROOT, p), 'utf8');

test('Pacientes: the one sort function gives the focus back, whatever the gesture', () => {
  const src = read('static/platform/admin-patients.mjs');
  const at = src.indexOf('function ordenarPor(key)');
  assert.ok(at > 0);
  const body = src.slice(at, src.indexOf('return true;', at));
  assert.match(body, /paintTable\(\);[\s\S]*again\.focus\(\)/, 'refocus lives in ordenarPor, shared by click and key');
});

test('catalog lists and the calendar days refocus without asking for a key', () => {
  const src = read('static/platform/admin-content.mjs');
  assert.doesNotMatch(src, /renderListaRows\(tipo\);\s*if \(e\.key == null\) return;/);
  assert.doesNotMatch(src, /if \(e\.key != null\) \{\s*var again/);
  assert.match(src, /renderListaRows\(tipo\);\s*var again = [^\n]+\n\s*if \(again\) again\.focus\(\);/);
});
