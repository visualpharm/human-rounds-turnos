import test from 'node:test';
import assert from 'node:assert/strict';
import {mounted, click, flush, patient} from './lineage/queue-fixture.mjs';
import {installCardDom} from './lineage/card-dom.mjs';

// «Reprogramar» on the appointment card (hospital meeting 2026-11-25): the
// desk picks another day and hour of the same doctor and service from the
// free hours the desk's own booking list offers, and the server moves it.
const DAY = '2032-06-01';
const SLOTS = '/api/admin/appointment-slots?servicio_id=consulta-general&calendario=1&medico=Doctor%20One';
const answer = (body, status = 200) => new Response(JSON.stringify(body), {status});
const row = {...patient, servicio_id: 'consulta-general'};

async function openCard(t, extra = row) {
  const f = await mounted(t, extra, {dia: DAY});
  const dom = installCardDom(f);
  click(f, '[data-cola-abrir]', {'data-cola-abrir': 'r1'});
  return {f, dom};
}
const reqOf = (f, url) => f.requests.filter(r => r.url === url).at(-1);

test('reschedule: the card offers it next to «Cancelar turno»', async t => {
  const {dom} = await openCard(t);
  const box = dom.part('solmod-cancel');
  assert.ok(box.querySelector('[data-cola-mover]'), 'Reprogramar is there');
  assert.ok(box.querySelector('[data-cola-cancel]'), 'and so is Cancelar turno');
});

test('reschedule: an overbooking or a row with no service id offers no move', async t => {
  const a = await openCard(t, {...row, sobreturno: true});
  assert.equal(a.dom.part('solmod-cancel').querySelector('[data-cola-mover]'), null);
  const b = await openCard(t, patient);
  assert.equal(b.dom.part('solmod-cancel').querySelector('[data-cola-mover]'), null);
  assert.ok(b.dom.part('solmod-cancel').querySelector('[data-cola-cancel]'), 'cancel stays');
});

test('reschedule: free hours load, the pick is sent, the day is read again', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-mover]'));
  assert.ok(reqOf(f, SLOTS), 'asks the free hours of this doctor and service');
  reqOf(f, SLOTS).resolve(answer({libres: [{dia: '2032-06-02', hora: '10:00'}, {dia: '2032-06-02', hora: '10:30'}, {dia: '2032-06-03', hora: '08:00'}]}));
  await flush(); await flush();
  const box = dom.part('solmod-cancel');
  assert.ok(box.querySelector('[data-cola-mover-go]'), 'the question is asked');
  assert.match(box.outerHTML, /10:30/);
  const hora = box.querySelector('[data-cola-mover-hora]');
  dom.body.querySelector('.solmod-back').emit('change', {target: Object.assign(hora, {value: '10:30'})});
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-mover-go]'));
  const post = f.requests.find(r => r.url === '/api/admin/requests/r1/reschedule');
  assert.ok(post, 'posts the move');
  assert.equal(post.options.method, 'POST');
  assert.deepEqual(JSON.parse(post.options.body), {dia: '2032-06-02', hora: '10:30'});
  post.resolve(answer({ok: true, solicitud: {}}));
  await flush(); await flush();
  assert.equal(dom.card(), null, 'the card closes');
  assert.ok(f.toasts.some(m => /Turno movido/.test(String(m))), 'and says it moved');
});

test('reschedule: no free hours says so and offers to go back', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-mover]'));
  reqOf(f, SLOTS).resolve(answer({libres: []}));
  await flush(); await flush();
  const box = dom.part('solmod-cancel');
  assert.match(box.outerHTML, /No hay horarios libres/);
  assert.equal(box.querySelector('[data-cola-mover-go]'), null);
  dom.click(box.querySelector('[data-cola-mover-no]'));
  assert.ok(dom.part('solmod-cancel').querySelector('[data-cola-mover]'), 'back to the two buttons');
});

test('reschedule: an hour taken meanwhile (409) is said and the list is read again', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-mover]'));
  reqOf(f, SLOTS).resolve(answer({libres: [{dia: '2032-06-02', hora: '10:00'}]}));
  await flush(); await flush();
  dom.click(dom.part('solmod-cancel').querySelector('[data-cola-mover-go]'));
  f.requests.find(r => r.url === '/api/admin/requests/r1/reschedule')
    .resolve(answer({error: 'Ese horario ya fue tomado.'}, 409));
  await flush(); await flush();
  assert.equal(f.requests.filter(r => r.url === SLOTS).length, 2, 'the free hours are read again');
  assert.ok(dom.card(), 'the card stays open');
});
