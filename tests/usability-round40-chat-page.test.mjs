// Usability round 40, J1: on the Traumatología page, after a conversation on
// the home page about another service, the chat answered for that other
// service. The server half is in tests/test_usability_round40_chat.py; this
// file proves the page half on the page the server actually renders: the
// service page's own `#svc-data` names its service, the page boots the
// controller whose `paginaDelChat` writes it on the root element, and the
// widget's message body (`cuerpoDelMensaje`, the one body of both the stream
// and the plain POST) carries that service — not a hand-built payload.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runtime, source } from './lineage/runtime.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ENV_DIR = mkdtempSync(path.join(os.tmpdir(), 'r40-chat-page-'));
const EMPTY_ENV = path.join(ENV_DIR, 'empty.env');
writeFileSync(EMPTY_ENV, '', 'utf8');

// Two services of the catalog the server loads, each page rendered for real.
const RENDER = String.raw`
import base64, json
from app.patient_web import site_catalog, site_page_service
ids = [s["id"] for s in site_catalog._services() if s.get("modo") in ("solicitud", "solicitud_con_orden")][:2]
print(json.dumps({i: base64.b64encode(site_page_service._page_service(i)).decode("ascii") for i in ids}))
`;
const PAGES = Object.fromEntries(Object.entries(JSON.parse(execFileSync('python3', ['-c', RENDER], {
  cwd: ROOT, encoding: 'utf8',
  env: { ...process.env, DATABASE_URL: '', TURNOS_ENV_FILE: EMPTY_ENV, TURNOS_FAKE_AI: '1', TURNOS_SKIP_HSI: '1' },
}))).map(([id, body]) => [id, Buffer.from(body, 'base64').toString('utf8')]));

function svcData(html) {
  const m = html.match(/<script[^>]*id="svc-data"[^>]*>([\s\S]*?)<\/script>/);
  assert.ok(m, 'the rendered service page carries #svc-data');
  return JSON.parse(m[1]);
}

// A root element whose attributes the page's controller writes and the
// widget reads: the same object for both, as `document.documentElement` is.
function documento() {
  const attrs = new Map();
  return { documentElement: {
    setAttribute: (k, v) => attrs.set(k, String(v)),
    removeAttribute: k => attrs.delete(k),
    getAttribute: k => (attrs.has(k) ? attrs.get(k) : null),
  } };
}

// What the widget posts after the page booted: the controller's
// `paginaDelChat` over the page's own `servicio`, then the widget's body.
function cuerpoEnLaPagina(html, doc, texto) {
  const servicio = svcData(html).servicio || {};
  const pagina = runtime('app/modules/turnos/service.mjs', ['paginaDelChat'], { document: doc, servicio });
  pagina.paginaDelChat();
  const widget = runtime('static/platform/chat-widget.mjs', ['cuerpoDelMensaje'], { document: doc });
  return JSON.parse(JSON.stringify(widget.cuerpoDelMensaje(texto, 'conv-1')));
}

const [A, B] = Object.keys(PAGES);

test('the catalog renders two service pages to compare', () => {
  assert.ok(A && B && A !== B, Object.keys(PAGES));
});

test('the rendered page names its own service and boots the controller that writes it', () => {
  for (const id of [A, B]) {
    assert.equal(svcData(PAGES[id]).servicio.id, id);
    assert.match(PAGES[id], /service\.[a-f0-9]{8}\.mjs/, 'the page boots service.mjs');
  }
  // the controller writes it on boot, before anything else can open the chat
  const src = source('app/modules/turnos/service.mjs');
  const boot = src.indexOf('paginaDelChat();');
  assert.ok(boot > 0 && boot < src.indexOf('function setServicioCentro'), 'paginaDelChat runs at boot');
});

test('a message written on page B carries B, after a conversation about A', () => {
  const doc = documento();
  // the conversation was about A (its page left the same root element)
  assert.equal(cuerpoEnLaPagina(PAGES[A], doc, '¿qué días atiende?').pagina.servicio_id, A);
  // opened now on B: the body names B, never the conversation's A
  const body = cuerpoEnLaPagina(PAGES[B], documento(), '¿hay algo para el miércoles 9?');
  assert.deepEqual(body, { mensaje: '¿hay algo para el miércoles 9?', session_id: 'conv-1', pagina: { servicio_id: B } });
});

test('the stream and the plain POST post the same body', () => {
  const src = source('static/platform/chat-widget.mjs');
  const calls = src.match(/cuerpoDelMensaje\(/g) || [];
  // the declaration and the one call whose body both endpoints send
  assert.equal(calls.length, 2, 'one body for both endpoints');
  assert.match(src, /\/api\/chat\/stream/);
});
