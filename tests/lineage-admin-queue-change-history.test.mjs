import test from 'node:test';
import assert from 'node:assert/strict';
import {mounted, click, flush, patient} from './lineage/queue-fixture.mjs';
import {installCardDom} from './lineage/card-dom.mjs';

// «Historial de cambios» on the appointment card (2026-11-25): who changed the
// patient's data, when and from what, with «Restaurar». It is read only when
// the desk opens it, and a restore reads the list again.
const DAY = '2032-06-01';
const LOG = '/api/admin/requests/r1/changes';
const answer = (body, status = 200) => new Response(JSON.stringify(body), {status});
const item = {id: 7, target: 'turno', request_id: 'r1', field: 'nombre', old: 'María Pérez', new: '',
  operator: 'ana.lopez', at: '2032-06-01T12:03:00-03:00', restores_id: null};

async function openCard(t) {
  const f = await mounted(t, patient, {dia: DAY});
  const dom = installCardDom(f);
  click(f, '[data-cola-abrir]', {'data-cola-abrir': 'r1'});
  return {f, dom};
}
const reqOf = (f, url) => f.requests.filter(r => r.url === url).at(-1);

test('change history: closed on open, read only when asked', async t => {
  const {f, dom} = await openCard(t);
  assert.ok(dom.part('solmod-hist').querySelector('[data-hist]'), 'the button is there');
  assert.equal(reqOf(f, LOG), undefined, 'nothing read yet');
});

test('change history: rows say who, what and from what, and offer Restaurar', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-hist').querySelector('[data-hist]'));
  reqOf(f, LOG).resolve(answer({items: [item]}));
  await flush(); await flush();
  const html = dom.part('solmod-hist').outerHTML;
  assert.match(html, /ana\.lopez/);
  assert.match(html, /Nombre/);
  assert.match(html, /María Pérez/);
  assert.ok(dom.part('solmod-hist').querySelector('[data-hist-restore]'), 'Restaurar is offered');
});

test('change history: a restore is posted and the list is read again', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-hist').querySelector('[data-hist]'));
  reqOf(f, LOG).resolve(answer({items: [item]}));
  await flush(); await flush();
  dom.click(dom.part('solmod-hist').querySelector('[data-hist-restore]'));
  const post = f.requests.find(r => r.url === LOG + '/7/restore');
  assert.ok(post, 'posts the restore');
  assert.equal(post.options.method, 'POST');
  post.resolve(answer({ok: true}));
  await flush(); await flush();
  assert.equal(f.requests.filter(r => r.url === LOG).length, 2, 'the log is read again');
  assert.ok(f.toasts.some(m => /Dato restaurado/.test(String(m))), 'and says it was restored');
});

test('change history: a refused restore (409) says why and keeps the rows', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-hist').querySelector('[data-hist]'));
  reqOf(f, LOG).resolve(answer({items: [item]}));
  await flush(); await flush();
  dom.click(dom.part('solmod-hist').querySelector('[data-hist-restore]'));
  f.requests.find(r => r.url === LOG + '/7/restore').resolve(answer({error: 'El nombre no puede quedar vacío.'}, 409));
  await flush(); await flush();
  assert.ok(f.toasts.some(m => /No se pudo restaurar/.test(String(m))));
  assert.ok(dom.part('solmod-hist').querySelector('[data-hist-restore]'), 'the row is still there');
});

test('change history: Restaurar only on the latest word of a field, never on an older row', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-hist').querySelector('[data-hist]'));
  const later = {...item, id: 9, old: 'Ana', new: 'Anne', at: '2032-06-02T09:00:00-03:00'};
  const earlier = {...item, id: 8, old: 'María', new: 'Ana'};
  const otherField = {...item, id: 6, field: 'apellido', old: 'Gómez', new: 'Pérez'};
  reqOf(f, LOG).resolve(answer({items: [later, earlier, otherField]}));
  await flush(); await flush();
  const ids = [...dom.part('solmod-hist').querySelectorAll('[data-hist-restore]')].map(b => b.getAttribute('data-hist-restore'));
  assert.deepEqual(ids, ['9', '6'], 'the superseded row (8) has no button');
});

test('change history: the time is read from the installation-zone text, not the browser zone', async t => {
  const {f, dom} = await openCard(t);
  dom.click(dom.part('solmod-hist').querySelector('[data-hist]'));
  reqOf(f, LOG).resolve(answer({items: [{...item, at: '2032-06-01T23:30:00-03:00'}]}));
  await flush(); await flush();
  assert.match(dom.part('solmod-hist').outerHTML, /23:30/);
});
