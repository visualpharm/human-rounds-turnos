// Usability round 31, J2 (390 px): with «Mis turnos» open beside the chat, a
// turno booked in the chat never appeared — the list was read once, when the
// tab first opened, and choosing the menu item again only switched panels.
// The widget now says a booking happened; the list reads itself again on that
// and on every choice of «Mis turnos».
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

function target() {
  const listeners = new Map();
  return {
    listeners,
    addEventListener(type, fn) { (listeners.get(type) || listeners.set(type, new Set()).get(type)).add(fn); },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    dispatchEvent(ev) { for (const fn of listeners.get(ev.type) || []) fn(ev); return true; },
  };
}

test('the list reads itself again when the chat books, and when «Mis turnos» is chosen', () => {
  const win = target();
  const c = runtime('static/platform/account-requests.mjs', ['escucharCambios'], {});
  let reads = 0;
  const stop = c.escucharCambios(win, () => { reads += 1; });
  win.dispatchEvent({type: 'stz:turnos-changed', detail: {href: '/request/7'}});
  assert.equal(reads, 1, 'a booking in the chat reads the list again');
  win.dispatchEvent({type: 'stz:account-tab', detail: {tab: 'turnos', turnos: true}});
  assert.equal(reads, 2, 'choosing «Mis turnos» reads the list again');
  win.dispatchEvent({type: 'stz:account-tab', detail: {tab: 'datos', turnos: true}});
  assert.equal(reads, 2, 'another tab does not');
  stop();
  win.dispatchEvent({type: 'stz:turnos-changed', detail: {}});
  assert.equal(reads, 2, 'an unmounted list stops listening');
});

test('the widget announces a booking, and only a booking', () => {
  const win = target();
  const seen = [];
  win.addEventListener('stz:turnos-changed', ev => seen.push(ev.detail.href));
  class CustomEvent { constructor(type, init) { this.type = type; this.detail = init && init.detail; } }
  const c = runtime('static/platform/chat-widget.mjs', ['avisarCambioDeTurnos'], {window: win, CustomEvent});
  c.avisarCambioDeTurnos({texto: 'Estos son los horarios'});
  assert.deepEqual(seen, []);
  c.avisarCambioDeTurnos({texto: 'Listo', recibo_href: '/request/42'});
  assert.deepEqual(seen, ['/request/42']);
});

// J13: on pinamar (no WhatsApp line) every chat open asked /api/chat/whatsapp
// and got a 404. The link now rides on /api/ai-status, which answers 200 and
// carries `whatsapp` only where a line exists.
async function openWith(answer) {
  const asked = [], put = [];
  const waEl = {getAttribute: () => null};
  const win = {fetch: async url => { asked.push(url); return new Response(JSON.stringify(answer), {status: 200}); }};
  const c = runtime('static/platform/chat-widget.mjs', ['pedirEnlaceWhatsapp'], {
    window: win, waEl, ponerWhatsapp: link => put.push(link)});
  c.pedirEnlaceWhatsapp();
  for (let i = 0; i < 5; i += 1) await new Promise(r => setImmediate(r));
  return {asked, put};
}

test('opening the chat never asks the WhatsApp route that 404s without a line', async () => {
  const none = await openWith({disponible: true});
  assert.deepEqual(none.asked, ['/api/ai-status']);
  assert.deepEqual(none.put, []);
  const line = await openWith({disponible: true, whatsapp: 'https://wa.me/5490000000000'});
  assert.deepEqual(line.put, ['https://wa.me/5490000000000']);
});

test('the account page mounts the listener and drops it on dispose', async () => {
  const {readFile} = await import('node:fs/promises');
  const src = await readFile(new URL('../static/platform/account-requests.mjs', import.meta.url), 'utf8');
  assert.match(src, /closeOverlays\.add\(escucharCambios\(/);
  const widget = await readFile(new URL('../static/platform/chat-widget.mjs', import.meta.url), 'utf8');
  assert.match(widget, /avisarCambioDeTurnos\(cuerpo\);/);
});
