import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {runtime, source, flush} from './lineage/runtime.mjs';

// NVDA + Chrome (2026-11-20, «Solicitudes» walk, then the review of its fix):
// Chrome moves the focus of a control that becomes disabled to the page body.
// Every place of the queue that disables the control the operator is on while
// a request runs gives the focus back when it ends — the agenda reread after a
// 409 on «Aprobar», the bulk actions and the inline correction of a field.

const body = {tagName: 'BODY'};
function el(props = {}) {
  const e = {disabled: false, isConnected: true, focused: 0, dataset: {}, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; },
    getClientRects: () => [1], ...props};
  e.focus = () => { e.focused++; doc.activeElement = e; };
  return e;
}
const doc = {body, activeElement: body, contains: () => true};

test('the agenda reread after a 409 gives the focus back to «Aprobar»', () => {
  const sel = el(), btn = el();
  const card = {querySelector: s => s === '.turno-sel' ? sel : s === '[data-act="aprobar"]' ? btn : null};
  const ctx = runtime('static/root/admin-app.js', ['agendaMarcar', 'soltarBoton'], {document: doc});
  doc.activeElement = btn;                 // soltarBoton put it back after the 409
  ctx.agendaMarcar(card, 'cargando');
  assert.equal(btn.disabled, true);
  doc.activeElement = body;                // disabled: Chrome drops it to the page
  ctx.agendaMarcar(card, '');
  assert.equal(btn.disabled, false);
  assert.equal(doc.activeElement, btn, 'the focus is back on «Aprobar»');

  doc.activeElement = sel;                 // the operator was on the hour
  ctx.agendaMarcar(card, 'cargando');
  const elsewhere = {tagName: 'A'};
  doc.activeElement = elsewhere;           // … and moved on while it loaded
  ctx.agendaMarcar(card, '');
  assert.equal(doc.activeElement, elsewhere, 'a focus the operator moved is left alone');
  assert.equal(sel.focused, 0);
});

test('a bulk action gives the focus back to its button, or to the first request when the bar is gone', () => {
  const filas = [];
  let bar = null;
  const ctx = runtime('static/root/admin-app.js', ['focoTrasLote'], {
    document: {...doc, get activeElement() { return doc.activeElement; }, querySelector: () => bar},
    CSS: {escape: String}, enfocarFila: id => filas.push(id),
  });
  const origen = el({dataset: {bulkAction: 'aprobar'}});
  doc.activeElement = body;
  ctx.focoTrasLote(origen);                // the selection is cleared: no bar
  assert.deepEqual(filas, [null], 'the first request takes the focus');

  bar = el({dataset: {bulkAction: 'aprobar'}});
  ctx.focoTrasLote(origen);                // the bar was redrawn with its button
  assert.equal(doc.activeElement, bar);

  const elsewhere = {tagName: 'INPUT'};
  doc.activeElement = elsewhere;
  ctx.focoTrasLote(origen);
  assert.equal(doc.activeElement, elsewhere, 'a focus the operator moved is left alone');
  assert.equal(filas.length, 1);
});

test('the inline correction saved with Enter keeps the focus in its field', async () => {
  const listeners = [];
  let campo, nuevo, ok = true;
  const ctx = runtime('static/root/admin-app.js', ['soltarBoton'], {
    document: {get body() { return body; }, get activeElement() { return doc.activeElement; },
      addEventListener: (name, fn) => { if (name === 'change') listeners.push(fn); },
      querySelector: () => nuevo},
    CSS: {escape: String}, ALL: [{id: 'r1', ai_json: {}}], toast() {}, errText: (_j, f) => f,
    yaAvisado: () => false, render: () => { campo.isConnected = false; nuevo = el(); },
    api: async () => new Response(JSON.stringify(ok ? {campos: {}} : {}), {status: ok ? 200 : 400}),
    verificarMatricula() {},
  });
  const text = source('static/root/admin-app.js');
  const start = text.indexOf("document.addEventListener('change', async (e)=>{");
  const end = text.indexOf('\n});\n', start);
  assert.ok(start >= 0 && end > start, 'change listener boundary exists');
  vm.runInContext(text.slice(start, end + 4), ctx, {filename: 'admin-app.js'});
  const cambiar = async ({focused}) => {
    campo = el({value: 'Dra. Soler', dataset: {sid: 'r1', campo: 'medico'}});
    campo.closest = s => s === '.campo-edit' ? campo : null;
    doc.activeElement = focused ? campo : {tagName: 'BUTTON'};
    const done = listeners[0]({target: campo});
    if (focused) doc.activeElement = body;   // disabled while it saves
    await done; await flush();
  };

  await cambiar({focused: true});
  assert.equal(doc.activeElement, nuevo, 'saved: the redrawn field has the focus');

  ok = false;
  await cambiar({focused: true});
  assert.equal(campo.disabled, false);
  assert.equal(doc.activeElement, campo, 'refused: the field has the focus again');

  ok = true;
  await cambiar({focused: false});           // saved on Tab: the focus is on the next control
  assert.equal(doc.activeElement.tagName, 'BUTTON');
});
