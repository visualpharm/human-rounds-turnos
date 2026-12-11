// Solicitudes filters (the product owner 05.09 C1, 21.10, 26.10: «fewer than ~10 records — do not
// draw filters at all»; 15.07, 28.07: «default option — the name
// of the field, never "Todos"»). podarFiltros() is run from admin-app.js against the
// real shared rule (static/platform/admin-filter-controls.mjs).
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
import * as FilterControls from '../static/platform/admin-filter-controls.mjs';
// format.mjs needs the country block the server injects (same file as formato.test.mjs).
globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL('../packs/ar/country.json', import.meta.url), 'utf8')).phone;
const Format = await import('../static/platform/format.mjs');

const APP = readFileSync(new URL('../static/root/admin-app.js', import.meta.url), 'utf8');
const TPL = readFileSync(new URL('../templates/admin/solicitudes.html', import.meta.url), 'utf8');
const take = (name) => {
  const match = APP.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(match, `missing ${name} in admin-app.js`);
  return match[0];
};

function fakeSelect(values, value = '') {
  return { value, hidden: false, querySelectorAll: () => values.map(v => ({ value: v })) };
}

function prune(rows, { estado = 'pendiente' } = {}) {
  const els = {
    'f-medico': fakeSelect(['', 'id:med-1', 'id:med-2']),
    'f-especialidad': fakeSelect(['', 'Cardiología', 'Pediatría']),
    'f-servicio': fakeSelect(['', 'cardio', 'pediatria']),
    'f-centro': fakeSelect(['', 'norte', 'sur']),
    'f-verdict': fakeSelect(['', 'ok', 'revisar']),
    'f-sug': fakeSelect(['', 'aprobar', 'rechazar']),
    'f-estado': fakeSelect(['pendiente', 'aprobada', 'rechazada', 'todas'], estado),
  };
  const context = {
    FilterControls, ALL: rows, sinMedicoAprobada: () => false,
    suggestFor: (s) => s.sug,
    $: (sel) => els[sel.replace(/^#/, '')],
    document: { querySelectorAll: () => Object.values(els).filter(e => 'querySelectorAll' in e) },
  };
  vm.runInNewContext(take('podarFiltros') + '\npodarFiltros();', context);
  return els;
}

const rows = (n, estados = ['pendiente']) => Array.from({ length: n }, (_, i) => ({
  estado: estados[i % estados.length], sug: i % 2 ? 'aprobar' : 'rechazar',
}));

test('fewer than ten requests: no filter selects and no phone «Filtros» toggle', () => {
  const els = prune(rows(7));
  for (const id of ['f-medico', 'f-especialidad', 'f-servicio', 'f-centro', 'f-verdict', 'f-sug', 'f-estado']) {
    assert.equal(els[id].hidden, true, id + ' on a seven-row list');
  }
  // The phone toggle is the Toolbar's shared one: the panel hides it by rule
  // while the row has no select to show, so the screen sets nothing on it.
  const css = readFileSync(new URL('../static/root/admin-direct.css', import.meta.url), 'utf8');
  assert.ok(css.includes('.adm5-main :is(.cnt-toolbar-filters,.queue-controls):not(:has(select.adm-sel:not([hidden]))) [data-filter-toggle]{display:none;}'));
  assert.doesNotMatch(take('podarFiltros'), /adm-filter-toggle/);
});

test('ten requests or more: the filters with two values come back', () => {
  const els = prune(rows(12));
  for (const id of ['f-servicio', 'f-centro', 'f-verdict', 'f-sug']) {
    assert.equal(els[id].hidden, false, id + ' on a twelve-row list');
  }
  // The specialty repeats the service: shown only once set (demo review 2026-11-29).
  assert.equal(els['f-especialidad'].hidden, true);
});

// The product owner, 02.11 (R36): no separate doctor filter — there will be
// many doctors, the desk types the name in the search. Admin review
// 2026-11-08, A5: the select shows only once a doctor is set (the
// «Ver los turnos» link from Médicos), so it can be read and cleared.
test('the doctor is not a filter select on a long list; it is found by the search', () => {
  assert.equal(prune(rows(40))['f-medico'].hidden, true);
  const empty = { q: '', medico: '', especialidad: '', servicio: '', centro: '', verdict: '', sug: '' };
  const context = {
    Format, SOLO_PROXIMOS: false, FILTERS: { ...empty, q: 'lópez' },
    medicoClaveDe: () => 'id:med-7', especialidadDe: () => '', verdictOf: () => '', suggestFor: () => '',
    campo: () => '', medicoEtiquetaDe: (s) => (s.slot_medico_id === 'med-7' ? 'Ana López' : ''),
  };
  vm.runInNewContext("const SIN_MEDICO_VALOR='__sin_medico__';" + take('_norm') + '\n' + take('sinMedicoAprobada') + '\n' + take('matchesFilters') + '\nglobalThis.m=matchesFilters;', context);
  // A request booked on a slot carries the doctor only as an id: the
  // catalog name is what the search reads.
  assert.equal(context.m({ dni: '30111222', nombre: 'Juan', slot_medico_id: 'med-7' }), true);
  assert.equal(context.m({ dni: '30111223', nombre: 'Juan', slot_medico_id: 'med-8' }), false);
  // Typed without the accent, the name is found all the same (code review 2026-11-22).
  context.FILTERS.q = 'lopez';
  assert.equal(context.m({ dni: '30111222', nombre: 'Juan', slot_medico_id: 'med-7' }), true);
  context.FILTERS.q = 'LÓPEZ';
  assert.equal(context.m({ dni: '30111222', nombre: 'Juan', slot_medico_id: 'med-7' }), true);
  // Word starts in any order: «lop ana» finds Ana López.
  context.FILTERS.q = 'lop ana';
  assert.equal(context.m({ dni: '30111222', nombre: 'Juan', slot_medico_id: 'med-7' }), true);
  assert.equal(context.m({ dni: '30111223', nombre: 'Juan', slot_medico_id: 'med-8' }), false);
});

test('the state select is the way to the history: kept on a short list with two states', () => {
  const els = prune(rows(3, ['pendiente', 'aprobada']));
  assert.equal(els['f-estado'].hidden, false);
  assert.equal(els['f-medico'].hidden, true);
});

test('a filter already set stays on a short list, so it can be cleared', () => {
  const els = prune(rows(4));
  assert.equal(els['f-medico'].hidden, true);
  const set = { ...els };
  set['f-medico'] = fakeSelect(['', 'id:med-1', 'id:med-2'], 'id:med-2');
  const context = {
    FilterControls, ALL: rows(4), sinMedicoAprobada: () => false, suggestFor: (s) => s.sug,
    $: (sel) => set[sel.replace(/^#/, '')],
    document: { querySelectorAll: () => [set['f-medico']] },
  };
  vm.runInNewContext(take('podarFiltros') + '\npodarFiltros();', context);
  assert.equal(set['f-medico'].hidden, false);
});

test('the filters are labelled with the field name, never «Todos los…»', () => {
  const firstOption = (id) => TPL.match(new RegExp(`<select id="${id}"[^>]*><option value="">([^<]*)</option>`))[1];
  assert.match(firstOption('f-medico'), /'Médico'/);
  assert.match(firstOption('f-especialidad'), /'Especialidad'/);
  assert.match(firstOption('f-servicio'), /'Servicio'/);
  assert.doesNotMatch(TPL, /Todos los|Todas las/);
});
