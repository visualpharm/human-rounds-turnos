// Usability round 44, C (c1): a date picked under «Otras fechas» redraws the block with that one
// day, but the calendar it was picked in sat below the times: the chosen day's heading was off
// screen above, and the page looked unchanged. The heading now comes back under the sticky header.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runtime} from './lineage/runtime.mjs';

const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');

function pagina({nav = 72, cabecera, alto = 800, clave = 'dra-uno'}) {
  const calls = [];
  const head = {getBoundingClientRect: () => cabecera};
  const bloque = {getAttribute: n => (n === 'data-key' ? clave : null), querySelector: s => (s === '.wz-day-h' ? head : null)};
  const otro = {getAttribute: () => 'otro', querySelector: () => null};
  const c = runtime('app/modules/turnos/service.mjs', ['mostrarDiaElegido'], {
    host: {querySelectorAll: s => (s === '.wz-medico' ? [otro, bloque] : [])},
    document: {getElementById: id => (id === 'stznav' ? {getBoundingClientRect: () => ({bottom: nav})} : null)},
    window: {innerHeight: alto, pageYOffset: 1500, scrollTo: (x, y) => calls.push(y)}
  });
  return {c, calls};
}

test('the chosen day’s heading, above the screen, comes back under the sticky header', () => {
  const w = pagina({cabecera: {top: -300, bottom: -270}});
  w.c.mostrarDiaElegido('dra-uno');
  assert.deepEqual(w.calls, [1500 - 300 - 88]);
});

test('a heading hidden under the sticky header moves too; one in view does not', () => {
  const debajo = pagina({cabecera: {top: 40, bottom: 70}});
  debajo.c.mostrarDiaElegido('dra-uno');
  assert.deepEqual(debajo.calls, [1500 + 40 - 88]);
  const visible = pagina({cabecera: {top: 200, bottom: 230}});
  visible.c.mostrarDiaElegido('dra-uno');
  assert.deepEqual(visible.calls, [], 'already in view: nothing moves');
});

test('another block’s key or a page without the heading moves nothing', () => {
  const w = pagina({cabecera: {top: -300, bottom: -270}, clave: 'dr-dos'});
  w.c.mostrarDiaElegido('dra-uno');
  assert.deepEqual(w.calls, []);
});

test('picking a date in «Otras fechas» redraws the grid and then shows that day', () => {
  assert.match(src, /wiz\.calendarOpen\[dkey\] = false;\s*\}\s*renderSlots\(d\);\s*mostrarDiaElegido\(dkey\);/);
});
