import test from 'node:test';
import assert from 'node:assert/strict';
import {mounted, click, flush, patient, queue, overlayDOM} from './lineage/queue-fixture.mjs';

// The day revision (Alembic 0047): every read of /api/admin/day-queue says
// how many writes of the day's appointments it had seen, and so does the
// answer of the desk's own write. A read below what the screen already shows
// was taken before something already on it: applied, it would put the old
// state back. It is dropped and read again — the write paths do not have to
// remember to restart reads. A second answer still below means the count
// went back (a restored database, the demo regenerated): the server wins.
const DAY_URL = '/api/admin/day-queue?dia=2026-09-16';
const STAMP = '2026-09-16T09:05:00-03:00';
const at = (rev, row) => ({...queue(row), revision: rev});
const answer = body => new Response(JSON.stringify(body));
const dayReads = f => f.requests.filter(r => r.url === DAY_URL);
const marked = valor => ({...patient, asistencia: valor, asistencia_en: STAMP});
function reopened(f, overlays) {
  click(f, '[data-cola-abrir]', {'data-cola-abrir': 'r1'});
  return overlays.at(-1).html;
}

test('lineage: a day read older than the day on screen is dropped and read again', async t => {
  // the screen was drawn from revision 5 (initial data of the page)
  const f = await mounted(t, marked('ausente'), {revision: 5}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  // ...but this read answered from before the mark (revision 4)
  dayReads(f).at(-1).resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 2, 'the older read starts one fresh read');
  assert.match(reopened(f, overlays), /No vino/, 'the older read is not applied');
  dayReads(f).at(-1).resolve(answer(at(6, {...patient, asistencia: 'presente', asistencia_en: STAMP}))); await flush(); await flush();
  assert.match(reopened(f, overlays), /Atendió/, 'the fresh read is applied');
});

test('lineage: a second read still below the floor wins (the count went back)', async t => {
  const f = await mounted(t, marked('ausente'), {revision: 5}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  dayReads(f).at(-1).resolve(answer(at(2, structuredClone(patient)))); await flush(); await flush();
  const retry = dayReads(f).at(-1);
  retry.resolve(answer(at(2, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 2, 'no third read: one retry only');
  assert.doesNotMatch(reopened(f, overlays), /queue-attendance-marked/, 'the server day is applied');
  // and the floor is the server's again: the next read at 3 applies
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16'})});
  dayReads(f).at(-1).resolve(answer(at(3, marked('presente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 3);
  assert.match(reopened(f, overlays), /Atendió/);
});

test('lineage: the revision of the desk\'s own mark is a floor for later reads', async t => {
  // No read is out when the mark is answered, so nothing is restarted: only
  // the revision keeps a later answer from before the commit off the screen.
  const f = await mounted(t), overlays = overlayDOM(f);
  click(f, '[data-asis]', {'data-asis': 'r1', 'data-valor': 'ausente'});
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/attendance');
  post.resolve(answer({ok: true, solicitud: {...patient, asistencia: 'ausente', asistencia_actualizada_en: STAMP}, revision: 8, revision_dia: '2026-09-16'})); await flush(); await flush();
  assert.equal(dayReads(f).length, 0);
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16'})});
  dayReads(f).at(-1).resolve(answer(at(7, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 2, 'a read below the mark is read again');
  assert.match(reopened(f, overlays), /No vino/, 'and never applied over the mark');
  dayReads(f).at(-1).resolve(answer(at(8, marked('ausente')))); await flush(); await flush();
  assert.match(reopened(f, overlays), /No vino/);
});

test('lineage: the revision of a new appointment is a floor for the read it starts', async t => {
  const f = await mounted(t), overlays = overlayDOM(f);
  f.nodes.get('sec-cola').isConnected = true;
  let opts = null;
  f.modules.set('platform/admin-create-appointment.mjs', Promise.resolve({abrir(_intent, o) { opts = o; }}));
  click(f, '[data-cola-dar]', {'data-cola-dar': '09:30', 'data-cola-dar-medico': 'Doctor One'});
  await flush(); await flush();
  opts.onCreated({dia: '2026-09-16'}, {ok: true, id: 'r2', revision: 9, revision_dia: '2026-09-16'});
  const first = dayReads(f).at(-1);
  first.resolve(answer(at(8, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 2, 'the read from before the new appointment is read again');
  const nuevo = {...patient, id: 'r2', paciente: 'Bruno Nuevo', dni: '30111222', hora: '09:30'};
  dayReads(f).at(-1).resolve(answer({...at(9, structuredClone(patient)), grupos: [{...queue(patient).grupos[0], turnos: [structuredClone(patient), nuevo]}]})); await flush(); await flush();
  click(f, '[data-cola-abrir]', {'data-cola-abrir': 'r2'});
  assert.match(overlays.at(-1).html, /Bruno Nuevo/);
});

// Every write of an appointment is announced now (Alembic 0048), with the day's revision: the
// desk that already shows that revision — the read its own write started — has nothing to reread.
test('lineage: a queue-update at the revision on screen is not read again', async t => {
  const f = await mounted(t, marked('ausente'), {revision: 5});
  f.streams[0].emit('ready', {});
  dayReads(f).at(-1).resolve(answer(at(6, marked('ausente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 1);
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16', revision: 6})});
  await flush();
  assert.equal(dayReads(f).length, 1, 'the day on screen is that revision already');
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16', revision: 7})});
  await flush();
  assert.equal(dayReads(f).length, 2, 'a newer write is read');
  dayReads(f).at(-1).resolve(answer(at(7, marked('presente')))); await flush(); await flush();
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16'})});
  await flush();
  assert.equal(dayReads(f).length, 3, 'an update without a revision is read as before');
});

test('lineage: an answer without a revision is applied as before', async t => {
  const f = await mounted(t, marked('ausente'), {revision: 5}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  dayReads(f).at(-1).resolve(answer(queue(marked('presente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 1);
  assert.match(reopened(f, overlays), /Atendió/);
});

// The one retry belongs to the read it started. A retry that failed, or that a
// newer read replaced, never answered: the next read below the floor is still
// a read from before something on screen and is dropped too.
test('lineage: a retry that failed does not let the next older read through', async t => {
  const f = await mounted(t, marked('ausente'), {revision: 5}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  dayReads(f).at(-1).resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 2, 'the older read is read again');
  dayReads(f).at(-1).resolve(new Response('{}', {status: 500})); await flush(); await flush();
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16'})});
  assert.equal(dayReads(f).length, 3);
  dayReads(f).at(-1).resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 4, 'the next older read is dropped and read again as well');
  assert.match(reopened(f, overlays), /No vino/, 'and never applied over the mark');
  dayReads(f).at(-1).resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 4, 'its own retry still below: the server wins');
  assert.doesNotMatch(reopened(f, overlays), /queue-attendance-marked/);
});

test('lineage: a retry replaced by a newer read does not let that read through below the floor', async t => {
  const f = await mounted(t, marked('ausente'), {revision: 5}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  dayReads(f).at(-1).resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  const retry = dayReads(f).at(-1);
  // the desk's own write restarts the read that is out (an answer without a revision)
  click(f, '[data-asis]', {'data-asis': 'r1', 'data-valor': 'ausente'});
  f.requests.find(r => r.url === '/api/admin/requests/r1/attendance')
    .resolve(answer({ok: true, solicitud: {...patient, asistencia: 'ausente', asistencia_actualizada_en: STAMP}})); await flush(); await flush();
  const newer = dayReads(f).at(-1);
  assert.notEqual(newer, retry, 'a newer read replaces the retry');
  newer.resolve(answer(at(4, structuredClone(patient)))); await flush(); await flush();
  assert.equal(dayReads(f).length, 4, 'the newer read below the floor is read again');
  assert.match(reopened(f, overlays), /No vino/);
});

// The answer of a write names the day its revision counts: the turno's own
// day, which is not the day on screen when another desk moved it meanwhile.
test('lineage: the revision of a mark on another day never raises the floor of the day on screen', async t => {
  const f = await mounted(t), overlays = overlayDOM(f);
  click(f, '[data-asis]', {'data-asis': 'r1', 'data-valor': 'ausente'});
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/attendance');
  post.resolve(answer({ok: true, solicitud: {...patient, asistencia: 'ausente', asistencia_actualizada_en: STAMP}, revision: 8, revision_dia: '2026-09-17'})); await flush(); await flush();
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: '2026-09-16'})});
  dayReads(f).at(-1).resolve(answer(at(7, marked('presente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 1, 'the read of the day on screen is applied');
  assert.match(reopened(f, overlays), /Atendió/);
});

// The revision of an answer is read after the write committed, so it may also
// count a write of another desk that committed right after: the floor is then
// above what the screen saw, which costs one more read and never loses one.
test('lineage: an answer that also counts another desk\'s later write costs one read, not a lost write', async t => {
  const f = await mounted(t, patient, {revision: 7}), overlays = overlayDOM(f);
  f.streams[0].emit('ready', {});
  const out = dayReads(f).at(-1);
  click(f, '[data-asis]', {'data-asis': 'r1', 'data-valor': 'ausente'});
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/attendance');
  post.resolve(answer({ok: true, solicitud: {...patient, asistencia: 'ausente', asistencia_actualizada_en: STAMP}, revision: 9, revision_dia: '2026-09-16'})); await flush(); await flush();
  const fresh = dayReads(f).at(-1);
  assert.notEqual(fresh, out, 'the read that was out is restarted');
  fresh.resolve(answer(at(8, marked('ausente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 3, 'a read between the two commits is read once more');
  dayReads(f).at(-1).resolve(answer(at(9, marked('presente')))); await flush(); await flush();
  assert.equal(dayReads(f).length, 3);
  assert.match(reopened(f, overlays), /Atendió/, 'the other desk\'s write is on screen');
});
