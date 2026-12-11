// Code review of usability round 31, finding 7: the account page open beside
// the chat kept a card's old state after the chat changed a turno, because
// the widget announced only a booking's receipt (`recibo_href`), and the API
// never passed that on. The server now flags any turn that booked, cancelled
// or changed a turno (`turnos_cambiados`) and the widget announces it.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

function target() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) { (listeners.get(type) || listeners.set(type, new Set()).get(type)).add(fn); },
    dispatchEvent(ev) { for (const fn of listeners.get(ev.type) || []) fn(ev); return true; },
  };
}

test('the widget announces a turn the server flags as a change of turnos', () => {
  const win = target();
  const seen = [];
  win.addEventListener('stz:turnos-changed', ev => seen.push(ev.detail));
  class CustomEvent { constructor(type, init) { this.type = type; this.detail = init && init.detail; } }
  const c = runtime('static/platform/chat-widget.mjs', ['avisarCambioDeTurnos'], {window: win, CustomEvent});
  c.avisarCambioDeTurnos({texto: 'Para cancelar, abrí el turno.'});
  assert.equal(seen.length, 0, 'an answer that changed nothing announces nothing');
  c.avisarCambioDeTurnos({texto: 'Listo, cancelado.', turnos_cambiados: true});
  assert.equal(seen.length, 1, 'a cancel or a change is announced');
  c.avisarCambioDeTurnos({texto: 'Listo.', turnos_cambiados: true, recibo_href: '/request/9'});
  assert.equal(seen[1].href, '/request/9');
});
