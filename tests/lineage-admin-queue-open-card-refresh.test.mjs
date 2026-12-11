import test from 'node:test';
import assert from 'node:assert/strict';
import {mounted, click, flush, patient, queue} from './lineage/queue-fixture.mjs';
import {installCardDom} from './lineage/card-dom.mjs';

// The appointment card stays open while another desk changes the same
// appointment: each reread of the day redraws the open card from the new
// appointment, part by part, and what this desk is in the middle of stays
// (the cancel question with its focus, «Corregir» opened, a mark still being
// saved). An appointment cancelled or moved elsewhere says so and offers no
// action on it any more.
const DAY = '2032-06-01';
const DAY_URL = '/api/admin/day-queue?dia=' + DAY;
const onDay = rows => ({...queue(rows[0]), dia: DAY, grupos: [{...queue(rows[0]).grupos[0], turnos: rows}]});
const answer = body => new Response(JSON.stringify(body));
const dayReads = f => f.requests.filter(r => r.url === DAY_URL);

async function openCard(t, row = patient) {
  const f = await mounted(t, row, {dia: DAY});
  const dom = installCardDom(f);
  click(f, '[data-cola-abrir]', {'data-cola-abrir': 'r1'});
  assert.ok(dom.card(), 'the card is open');
  return {f, dom};
}
async function reread(f, rows) {
  f.streams[0].emit('queue-update', {data: JSON.stringify({day: DAY})});
  dayReads(f).at(-1).resolve(answer(onDay(rows))); await flush(); await flush();
}

test('lineage: another desk marks the appointment, the open card shows the mark', async t => {
  const {f, dom} = await openCard(t);
  const head = dom.part('solmod-head');
  assert.ok(dom.part('queue-card-asis').querySelector('[data-asis]'), 'Atendió / No vino offered');
  await reread(f, [{...patient, asistencia: 'presente', asistencia_en: DAY + 'T09:30:00-03:00'}]);
  const asis = dom.part('queue-card-asis');
  assert.match(asis.outerHTML, /queue-attendance-marked/);
  assert.match(asis.outerHTML, /Atendió/);
  assert.equal(asis.querySelector('[data-asis]'), null, 'no buttons left to press twice');
  assert.equal(dom.part('solmod-cancel'), null, 'a marked appointment is no longer cancelled');
  assert.equal(dom.part('solmod-head'), head, 'an unchanged part stays the same node');
});

test('lineage: the cancel question stays open, with its focus, while the rest of the card updates', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-cancel]'));
  const no = dom.part('solmod-cancel').querySelector('[data-cola-cancel-no]');
  assert.ok(no, 'the question is asked');
  assert.equal(f.doc.activeElement, no);
  await reread(f, [{...patient, ai_campos: {prepaga: {valor: 'Current Health'}}}]);
  assert.match(dom.card().outerHTML, /Current Health/, 'the new coverage is shown');
  assert.doesNotMatch(dom.card().outerHTML, /Original Health/);
  assert.ok(dom.part('solmod-cancel').querySelector('[data-cola-cancel-yes]'), 'the question is still open');
  assert.equal(f.doc.activeElement, no, 'and the focus did not move');
});

test('lineage: «Corregir» opened in the card stays open across a reread', async t => {
  const {f, dom} = await openCard(t, {...patient, asistencia: 'ausente', asistencia_en: DAY + 'T09:05:00-03:00'});
  click(f, '[data-corregir]', {'data-corregir': 'r1'});
  assert.ok(dom.part('queue-card-asis').querySelector('[data-asis]'), 'the correction buttons are shown');
  await reread(f, [{...patient, asistencia: 'ausente', asistencia_en: DAY + 'T09:05:00-03:00', ai_campos: {prepaga: {valor: 'Current Health'}}}]);
  assert.match(dom.card().outerHTML, /Current Health/);
  assert.ok(dom.part('queue-card-asis').querySelector('[data-asis]'), 'the correction is still open');
});

test('lineage: a mark being saved keeps its box until its own answer', async t => {
  const {f, dom} = await openCard(t);
  click(f, '[data-asis]', {'data-asis': 'r1', 'data-valor': 'ausente'});
  const box = dom.part('queue-card-asis');
  await reread(f, [{...patient, asistencia: 'presente', asistencia_en: DAY + 'T09:30:00-03:00', ai_campos: {prepaga: {valor: 'Current Health'}}}]);
  assert.equal(dom.part('queue-card-asis'), box, 'the box being saved is not swapped under the desk');
  assert.match(dom.card().outerHTML, /Current Health/, 'the rest of the card updates');
});

test('lineage: an appointment cancelled by another desk says so and offers nothing', async t => {
  const {f, dom} = await openCard(t);
  await reread(f, [{...patient, id: 'r9', paciente: 'Otra Persona', dni: '30999000'}]);
  const card = dom.card();
  assert.ok(dom.part('queue-card-gone'), 'the card says the appointment left the day');
  assert.match(card.outerHTML, /ya no está en la agenda del día/);
  assert.equal(card.querySelector('[data-asis]'), null);
  assert.equal(dom.part('solmod-cancel'), null);
  assert.match(card.outerHTML, /Ana Original/, 'what it was stays readable');
  assert.match(dom.part('solmod-svc').outerHTML, /Doctor One/, 'with whom, too');
});

test('lineage: an open cancel question asks with the hour another desk moved the appointment to', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-cancel]'));
  const no = dom.part('solmod-cancel').querySelector('[data-cola-cancel-no]');
  await reread(f, [{...patient, hora: '10:30'}]);
  const q = dom.part('solmod-cancel').querySelector('.solmod-cancel-q');
  assert.match(q.outerHTML, /10:30/);
  assert.doesNotMatch(q.outerHTML, /09:00/);
  assert.equal(f.doc.activeElement, no, 'the focus stays on «No»');
});
