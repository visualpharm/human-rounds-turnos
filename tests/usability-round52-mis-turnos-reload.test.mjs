// Usability round 52, J2: «Mis turnos» reads its list again after a cancel, a chat booking or
// the menu. When that read fails (the server answers 502) the list on screen used to be
// replaced by one sentence. Now the list stays, one line above it says the refresh failed, and
// a «Reintentar» button reads it again — once, on the patient's click, never in a loop. A page
// that never drew its list keeps the sentence.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime, source} from './lineage/runtime.mjs';
import {cardDom} from './lineage/card-dom.mjs';

const file = 'static/platform/account-requests.mjs';
// `load` tags a failed READ (network, HTTP) so: only that keeps the list (round 52 review, R5).
const leer = message => Object.assign(new Error(message), {lectura: true});

function page(lastItems) {
  const doc = {};
  const host = cardDom(doc);
  host.style = {};
  host.innerHTML = '<div class="mt-wrap"><div class="mt-titlerow"><h1 class="mt-h1">Mis turnos</h1></div>' +
    '<div class="req-list"><article class="req-card" id="turno-7">Odontología, martes 9:00</article></div></div>';
  const reads = [];
  const c = runtime(file, ['renderLoadError'], {
    host, lastItems, avisoLista: '', canceladoAqui: null, alive: () => true, load: () => { reads.push(1); },
    console: {error() {}},
    esc: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'),
    document: {
      createElement(tag) {
        const box = cardDom(doc);
        box.innerHTML = '<' + tag + '></' + tag + '>';
        return box.children[0];
      },
    },
  });
  return {c, host, reads};
}

test('a failed reload keeps the list on screen and adds one line with a retry button', () => {
  const p = page([{id: 7, estado: 'aprobada'}]);
  p.c.renderLoadError(leer('Requests lookup failed'));
  assert.ok(p.host.querySelector('.req-card'),'the card the patient was reading is still there');
  const line = p.host.querySelector('.mt-recarga');
  assert.ok(line, 'one line says the refresh failed');
  assert.match(line.innerHTML, /No pudimos actualizar tus turnos\./);
  const wrap = p.host.querySelector('.mt-wrap');
  assert.ok(wrap.children.indexOf(line) < wrap.children.indexOf(p.host.querySelector('.req-list')),
    'the line sits above the list');
  assert.equal(p.reads.length, 0, 'no automatic retry');
  p.c.renderLoadError(leer('again'));
  assert.equal(p.host.querySelectorAll('.mt-recarga').length, 1, 'said once, however often it fails');
  const retry = p.host.querySelector('[data-reintentar-lista]');
  assert.match(retry.innerHTML, /Reintentar/);
  retry.emit('click', {});
  assert.equal(p.reads.length, 1, 'the click reads the list again');
  assert.equal(p.host.querySelector('.mt-recarga'), null, 'the line leaves with the click');
});

test('a page that never drew its list says the sentence alone', () => {
  const p = page(null);
  p.c.renderLoadError(leer('Requests lookup failed'));
  assert.equal(p.host.querySelector('.req-card'), null);
  assert.match(p.host.innerHTML, /No pudimos cargar tus solicitudes/);
});

test('the retry text reuses the list\'s existing «Reintentar» key and the new line has its Spanish fallback', () => {
  const text = source(file);
  assert.match(text, /T\("account\.mine\.requests\.retry", null, "Reintentar"\)/);
  assert.match(text, /T\("account\.mine\.requests\.refresh_error", null, "No pudimos actualizar tus turnos\."\)/);
});
