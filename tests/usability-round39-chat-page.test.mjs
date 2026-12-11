// Usability round 39, D1: the chat opened on a service page answered for the
// service the saved conversation was about, because the widget posted only
// {mensaje, session_id, adjunto}. The body now carries the page it was
// written on — its service, and the request just created there — read from
// the page's root element, where the service page writes them
// (`data-chat-servicio`, `data-chat-solicitud`).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {runtime} from './lineage/runtime.mjs';

function documento(attrs) {
  return {documentElement: {getAttribute: name => (name in attrs ? attrs[name] : null)}};
}

function cuerpo(attrs, ...args) {
  const c = runtime('static/platform/chat-widget.mjs', ['cuerpoDelMensaje'], {document: documento(attrs)});
  // what the fetch sends: the JSON (the runtime's objects come from another realm)
  return JSON.parse(JSON.stringify(c.cuerpoDelMensaje(...args)));
}

test('a message written on a service page carries that service', () => {
  assert.deepEqual(cuerpo({'data-chat-servicio': 'kinesiologia-caps'}, '¿y el jueves 10?', 'abc'),
    {mensaje: '¿y el jueves 10?', session_id: 'abc', pagina: {servicio_id: 'kinesiologia-caps'}});
});

test('and the request just created on it', () => {
  const body = cuerpo({'data-chat-servicio': 'kinesiologia-caps', 'data-chat-solicitud': '42'}, 'hola', 'abc');
  assert.deepEqual(body.pagina, {servicio_id: 'kinesiologia-caps', solicitud_id: 42});
});

test('a page with no service sends no page, and the attachment still rides', () => {
  const body = cuerpo({}, 'hola', null, {filename: 'orden.pdf'});
  assert.equal('pagina' in body, false);
  assert.deepEqual(body.adjunto, {filename: 'orden.pdf'});
  assert.equal('pagina' in cuerpo({'data-chat-solicitud': 'x'}, 'hola', null), false);
});

test('the service page writes its service and the request it just made', () => {
  const src = fs.readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.match(src, /data-chat-servicio/);
  assert.match(src, /data-chat-solicitud/);
});
