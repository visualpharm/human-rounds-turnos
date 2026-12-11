import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

// A batch where the row open on screen is one of the ticked ones and a closed row goes
// first: the closed row takes the doctor's first free time, and the open card still
// shows that same time. Product rule (2026-10-25): every row of the batch takes the
// next free time of its service; on a 409 the row tries the next one. The open card is
// no exception, unless the desk typed the time by hand.
const FIRST = '2026-12-04T12:00', SECOND = '2026-12-04T12:30';
const SLOTS = [{dia: '2026-12-04', hora: '12:00'}, {dia: '2026-12-04', hora: '12:30'}];

function fixture({manual = false, taken = new Set(), doctor = 'Doc', sobreturno = false} = {}) {
  const posted = [], asked = [];
  const hid = {value: FIRST, dataset: manual ? {manual: '1'} : {}};
  const nodes = {'.turno': hid, '.med-sel': {value: doctor}, '.sobreturno': {checked: sobreturno}};
  const card = {nodeType: 1, dataset: {id: 'open'}, querySelector: sel => nodes[sel] ?? null};
  const context = runtime('static/root/admin-app.js', ['turnoDeLote', 'turnoLibreDe', 'turnoDelRef', 'aprobarEnLote'], {
    defaultsDe: s => ({servicio_id: 'svc', medico: 'Doc', turno: s.medico_sugerido ? s.medico_sugerido.slot_iso : ''}),
    svcDeTarjeta: () => 'svc',
    slotsPara: async (svc, med) => { asked.push(med); return SLOTS.filter(t => !posted.includes(`${t.dia}T${t.hora}`)); },
    turnoPreferido: libres => `${libres[0].dia}T${libres[0].hora}`,
    prefGeneral: () => '',
    executePending: async (ref, action, motivo, turno) => {
      const code = taken.has(turno) || posted.includes(turno) ? 'turno_medico_tomado' : null;
      if (code) return {ok: false, message: 'tomado', code};
      posted.push(turno);
      return {ok: true, message: 'ok'};
    }
  }, "const TURNO_TOMADO = new Set(['turno_tomado', 'turno_medico_tomado']);");
  return {context, card, posted, hid, asked};
}

const row = {id: 'closed', medico_sugerido: {slot_iso: FIRST}};

test('the open card goes second and takes the next free time, not the one the batch already gave', async () => {
  const f = fixture();
  const usados = new Set();
  const a = await f.context.aprobarEnLote(row, row, usados);
  const b = await f.context.aprobarEnLote(f.card, {id: 'open'}, usados);
  assert.equal(a.ok, true);
  assert.equal(b.ok, true, 'the open card is approved too');
  assert.deepEqual(f.posted, [FIRST, SECOND]);
});

test('the open card retries the next free time after a 409 the batch did not know about', async () => {
  const f = fixture({taken: new Set([FIRST])});
  const b = await f.context.aprobarEnLote(f.card, {id: 'open'}, new Set());
  assert.equal(b.ok, true);
  assert.deepEqual(f.posted, [SECOND]);
});

test('the next free time comes from the doctor on the card, not the request default', async () => {
  const f = fixture({doctor: 'Other'});
  const b = await f.context.aprobarEnLote(f.card, {id: 'open'}, new Set([FIRST]));
  assert.equal(b.ok, true);
  assert.deepEqual(f.asked, ['Other']);
  assert.deepEqual(f.posted, [SECOND]);
});

test('a card with sobreturno ticked keeps its time and its 409', async () => {
  const f = fixture({sobreturno: true, taken: new Set([FIRST])});
  const b = await f.context.aprobarEnLote(f.card, {id: 'open'}, new Set([FIRST]));
  assert.equal(b.ok, false);
  assert.deepEqual(f.posted, []);
});

test('a time typed by hand in the open card is never swapped silently', async () => {
  const f = fixture({manual: true, taken: new Set([FIRST])});
  const b = await f.context.aprobarEnLote(f.card, {id: 'open'}, new Set());
  assert.equal(b.ok, false, 'the 409 reaches the desk as its own message');
  assert.equal(b.code, 'turno_medico_tomado');
  assert.deepEqual(f.posted, []);
});
