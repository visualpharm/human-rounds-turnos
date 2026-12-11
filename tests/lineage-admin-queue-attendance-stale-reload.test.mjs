import test from 'node:test';
import assert from 'node:assert/strict';
import {mounted, click, flush, patient, queue, overlayDOM} from './lineage/queue-fixture.mjs';

// The desk presses «No vino» while a read of the day is already on its way
// (the SSE reconciliation at `ready`, or the event of another change of the
// day). That read may have reached the database before the mark was
// committed; applied after the mark's answer it would put the turno back to
// unmarked, and the desk reopening the card would see «Atendió / No vino»
// again (e2e J29 step 1). The answer restarts such a read instead: only a
// read started after the answer is applied.
const STAMP = '2026-09-16T09:05:00-03:00';
const DAY_URL = '/api/admin/day-queue?dia=2026-09-16';
const answered = valor => new Response(JSON.stringify({ok:true,solicitud:{...patient,asistencia:valor,asistencia_actualizada_en:STAMP}}));
const day = row => new Response(JSON.stringify(queue(row)));
const dayReads = f => f.requests.filter(r => r.url === DAY_URL);

async function markDuringReload(t) {
  const f = await mounted(t), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  const reload = f.requests.at(-1);
  assert.equal(reload.url, DAY_URL, 'the reconciliation read is in flight');
  click(f, '[data-asis]', {'data-asis':'r1','data-valor':'ausente'});
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/attendance');
  assert.ok(post, 'the mark is sent while the read is still out');
  return {f, overlays, reload, post};
}
function reopened(f, overlays) {
  click(f, '[data-cola-abrir]', {'data-cola-abrir':'r1'});
  return overlays.at(-1).html;
}

test('lineage: a day read that started before the mark was answered never lands over it', async t => {
  const {f, overlays, reload, post} = await markDuringReload(t);
  post.resolve(answered('ausente')); await flush(); await flush();
  const fresh = dayReads(f).at(-1);
  assert.notEqual(fresh, reload, 'the answer starts a fresh read of the day');
  reload.resolve(day(structuredClone(patient))); await flush(); await flush();
  let html = reopened(f, overlays);
  assert.match(html, /queue-attendance-marked/, 'the superseded read is not applied');
  assert.match(html, /No vino/);
  assert.match(html, /09:05/, 'with the server time of the mark');
  fresh.resolve(day({...patient,asistencia:'ausente',asistencia_en:STAMP})); await flush(); await flush();
  html = reopened(f, overlays);
  assert.match(html, /No vino/);
});

test('lineage: a correction read after the commit but before a slow answer still shows', async t => {
  // Another desk corrects to «Atendió» right after this mark committed; its
  // event starts a read before this tab gets its own (slow) answer. The
  // answer must not end on this tab's value: the fresh read decides.
  const {f, overlays, reload, post} = await markDuringReload(t);
  reload.resolve(day(structuredClone(patient))); await flush(); await flush();
  f.streams[0].emit('queue-update', {data:JSON.stringify({day:'2026-09-16'})});
  const correction = dayReads(f).at(-1);
  assert.notEqual(correction, reload);
  post.resolve(answered('ausente')); await flush(); await flush();
  const fresh = dayReads(f).at(-1);
  assert.notEqual(fresh, correction, 'the answer restarts the read that was out');
  correction.resolve(day({...patient,asistencia:'presente',asistencia_en:'2026-09-16T09:30:00-03:00'})); await flush(); await flush();
  fresh.resolve(day({...patient,asistencia:'presente',asistencia_en:'2026-09-16T09:30:00-03:00'})); await flush(); await flush();
  const html = reopened(f, overlays);
  assert.match(html, /Atendió/);
  assert.match(html, /09:30/);
  assert.doesNotMatch(html, /No vino/);
});

test('lineage: a new appointment of the day restarts the day read that was out', async t => {
  const f = await mounted(t);
  f.nodes.get('sec-cola').isConnected = true;
  let opts = null;
  f.modules.set('platform/admin-create-appointment.mjs', Promise.resolve({abrir(_intent, o) { opts = o; }}));
  f.streams[0].emit('ready', {});
  const reload = dayReads(f).at(-1);
  click(f, '[data-cola-dar]', {'data-cola-dar':'09:30','data-cola-dar-medico':'Doctor One'});
  await flush(); await flush();
  assert.ok(opts, 'the create overlay opened');
  opts.onCreated({dia:'2026-09-16'});
  const fresh = dayReads(f).at(-1);
  assert.notEqual(fresh, reload, 'the answer restarts the read instead of queueing one after it');
  assert.equal(dayReads(f).length, 2);
});

test('lineage: with no read out, the answer starts none (the mark\'s own event rereads the day)', async t => {
  const f = await mounted(t), overlays = overlayDOM(f);
  click(f, '[data-asis]', {'data-asis':'r1','data-valor':'ausente'});
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/attendance');
  post.resolve(answered('ausente')); await flush(); await flush();
  assert.equal(dayReads(f).length, 0);
  assert.match(reopened(f, overlays), /No vino/);
});
