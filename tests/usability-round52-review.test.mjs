// Code review of usability round 52: «Mis turnos» when a reload fails (J2's keep-list line).
//
// R1 — a cancel the server accepted, followed by a reload that fails, left the card on
//      «Cancelando…» with no buttons, and the focus jumped to an OLDER notice («Cancelaste el
//      turno de A») though B was the one just cancelled. Now the card is drawn in its true
//      state (cancelled), the notice of THIS cancel is the one on screen and focused, and no
//      older notice stays.
// R3 — a read that fails after a later read already drew a fresh list says nothing.
// R5 — only a failed READ (network, HTTP) keeps the list; a list that fails to draw is no
//      reason to offer «Reintentar» forever.
// R6 — the alert line enters the page empty and gets its text after (a live region inserted
//      already speaking is not announced).
//
// The list, its cards, the cancel and the reload are the production code (account-requests.mjs
// and the real appointment card), run in a VM over a small element tree.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime, flush, storage} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS, fill} from './lineage/appointment-card.mjs';
import {cardDom} from './lineage/card-dom.mjs';

const file = 'static/platform/account-requests.mjs';
const A = {id: 'a', estado: 'aprobada', servicio_id: 'Odontología', turno_dt: '2027-03-10T09:00:00-03:00', turno_pasado: false};
const B = {id: 'b', estado: 'aprobada', servicio_id: 'Pediatría', turno_dt: '2027-03-12T10:00:00-03:00', turno_pasado: false};

function deferred() {
  let resolve;
  const promise = new Promise(r => { resolve = r; });
  return {promise, resolve};
}

// `server` answers each request in order: [status, body] or a deferred that resolves to one.
function account(items, server) {
  const doc = {};
  const host = cardDom(doc);
  doc.body = host;
  doc.activeElement = host;
  host.style = {};
  host.setAttribute('data-embedded', '1');
  const requests = [];
  const c = runtime(file, ['renderList', 'wireCards', 'avisoHtml', 'cancelConfirmHtml', 'turnoQue', 'cancelacionTexto',
    'mostrarAviso', 'renderLoadError', 'load', ...CARD_WRAPPERS], {
    T: fill, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, renderLogin() {}, waitlistUi() {}, openInterviewSide() {},
    titleRowHtml: () => '<div class="mt-titlerow"><h1 class="mt-h1">Mis turnos</h1></div>',
    ...cardGlobals({T: fill, esc: String, serviceName: it => it.servicio_id, centers: {}}),
    nombreServicio: it => it.servicio_id, esc: String,
    nombresQueFaltan: () => Promise.resolve(), timers: new Set(), NOMBRES_ESPERA_MS: 1200, setTimeout, clearTimeout,
    console: {error() {}},
    window: {sessionStorage: storage(), location: {search: ''}},
    document: {createElement: tag => { const box = cardDom(doc); box.innerHTML = '<' + tag + '></' + tag + '>'; return box.children[0]; }},
    fetch: async (url, options) => {
      requests.push((options && options.method || 'GET') + ' ' + url);
      let answer = server.shift();
      if (answer && answer.promise) answer = await answer.promise;
      if (answer instanceof Error) throw answer;
      const [status, body] = answer;
      return new Response(JSON.stringify(body), {status});
    },
  }, 'var avisoLista = ""; var lastItems = null; var lecturaN = 0; var canceladoAqui = null; var listaMixta = false;');
  c.renderList(items);
  return {c, host, doc, requests};
}

function card(host, id) {
  return host.querySelector('.req-list').children.find(n => n.getAttribute('id') === 'turno-' + id) || null;
}

async function cancel(p, id) {
  const btn = card(p.host, id).querySelector('[data-cancel]');
  btn.parentElement = btn.parent;
  btn.emit('click', {});
  card(p.host, id).querySelector('[data-si]').emit('click', {});
  for (let i = 0; i < 8; i++) await flush();
}

test('R1: a cancel the server accepted, then a failed reload: the card says it is cancelled and the focus is on this notice', async () => {
  const p = account([A, B], [
    [200, {ok: true}], [200, [{...A, estado: 'cancelada', cancelada_por: 'paciente'}, B]],
    [200, {ok: true}], [502, {error: 'bad_gateway'}],
  ]);
  await cancel(p, 'a');
  assert.match(p.host.querySelector('.mt-aviso').innerHTML, /Cancelaste el turno de Odontología/);
  await cancel(p, 'b');
  assert.deepEqual(p.requests, ['POST /api/requests/a/cancel', 'GET /api/requests', 'POST /api/requests/b/cancel', 'GET /api/requests']);
  const html = p.host.innerHTML;
  assert.doesNotMatch(html, /Cancelando/, 'no card stays on «Cancelando…»');
  assert.ok(!card(p.host, 'b').querySelector('[data-cancel]'), 'B offers no cancel any more');
  assert.match(card(p.host, 'b').innerHTML, /Cancelada por vos/, 'B says it is cancelled');
  const avisos = p.host.querySelectorAll('.mt-aviso');
  assert.equal(avisos.length, 1, 'one notice');
  assert.match(avisos[0].innerHTML, /Cancelaste el turno de Pediatría/);
  assert.doesNotMatch(html, /Cancelaste el turno de Odontología/, 'the older notice is gone');
  // (identity, never a deep diff: a node's diff walks the whole page)
  assert.ok(p.doc.activeElement === avisos[0], 'the focus is on this cancel\'s notice');
  assert.ok(p.host.querySelector('.mt-recarga'), 'and the line says the list could not be refreshed');
});

test('R1: a failed reload with no cancel behind it redraws nothing and moves no focus', async () => {
  const p = account([A, B], [[200, {ok: true}], [200, [{...A, estado: 'cancelada', cancelada_por: 'paciente'}, B]], [502, {}]]);
  await cancel(p, 'a');
  const focused = p.doc.activeElement;
  const lista = p.host.querySelector('.req-list');
  await p.c.load();
  // the notice of A's cancel is still true over a list that did not move
  assert.equal(p.host.querySelectorAll('.mt-aviso').length, 1);
  assert.match(p.host.querySelector('.mt-aviso').innerHTML, /Cancelaste el turno de Odontología/);
  assert.ok(p.host.querySelector('.req-list') === lista, 'the list is not redrawn');
  assert.ok(p.host.querySelector('.mt-recarga'));
  assert.ok(p.doc.activeElement === focused, 'the focus stays where it was');
});

test('R3: a read that fails after a later read drew the list says nothing', async () => {
  const slow = deferred();
  const p = account([A, B], [slow, [200, [A, B]]]);
  const first = p.c.load();
  await p.c.load();
  slow.resolve([502, {}]);
  await first;
  for (let i = 0; i < 4; i++) await flush();
  assert.ok(!p.host.querySelector('.mt-recarga'), 'no refresh line over a fresh list');
  assert.ok(card(p.host, 'a') && card(p.host, 'b'));
});

test('R5: a network or HTTP failure keeps the list; a list that fails to draw does not', async () => {
  const p = account([A, B], [new TypeError('Failed to fetch')]);
  await p.c.load();
  assert.ok(p.host.querySelector('.mt-recarga'), 'a network failure keeps the list');
  p.c.renderLoadError(new Error('Cannot read properties of undefined'));
  assert.ok(!p.host.querySelector('.req, .mt-recarga'), 'the list gives way to the sentence');
  assert.match(p.host.innerHTML, /No pudimos cargar tus solicitudes/);
});

test('R6: the alert line enters the page empty and gets its words after', async () => {
  const p = account([A, B], [[502, {}]]);
  const wrap = p.host.querySelector('.mt-wrap');
  const insert = wrap.insertBefore.bind(wrap);
  const entering = [];
  wrap.insertBefore = (child, ref) => { entering.push(child.textContent); return insert(child, ref); };
  await p.c.load();
  assert.deepEqual(entering, [''], 'empty when it enters');
  assert.match(p.host.querySelector('.mt-recarga').innerHTML, /No pudimos actualizar tus turnos\./);
  assert.match(p.host.querySelector('.mt-recarga').innerHTML, /Reintentar/);
});
