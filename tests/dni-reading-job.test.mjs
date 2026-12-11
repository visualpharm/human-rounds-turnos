// The reading of a DNI photo as a background job (owner, 2026-11-30: heavy work never in the web process).
// Where the server answers the upload «leyendo», the form asks GET <url>/<lectura> until it is «listo»;
// after the minute, on a network failure or an unknown token it goes on as with the reader down — the
// form by hand, never another error.
import test from 'node:test';
import assert from 'node:assert/strict';

import { esperarLecturaDni } from '../static/platform/dni-scan.mjs';

const leyendo = { ok: true, j: { ok: true, estado: 'leyendo', lectura: 'tok-1' } };

function stub(t, answers, { now } = {}) {
  const asked = [];
  t.mock.method(globalThis, 'setTimeout', (fn) => setImmediate(fn));
  if (now) t.mock.method(Date, 'now', now);
  t.mock.method(globalThis, 'fetch', async (url) => {
    asked.push(url);
    const next = answers.shift();
    if (next instanceof Error) throw next;
    return new Response(JSON.stringify(next.body), { status: next.status });
  });
  return asked;
}

test('an answer that is not «leyendo» is the reading itself', async (t) => {
  const asked = stub(t, []);
  const read = { ok: true, j: { ok: true, patient: { dni: '30123456' } } };
  assert.equal(await esperarLecturaDni(read, '/api/ocr-dni'), read);
  assert.deepEqual(asked, []);
});

test('reading, reading, ready: the form gets what was read', async (t) => {
  const asked = stub(t, [
    { status: 200, body: { ok: true, estado: 'leyendo', lectura: 'tok-1' } },
    { status: 200, body: { ok: true, estado: 'listo', patient: { dni: '30123456' } } },
  ]);
  const r = await esperarLecturaDni(leyendo, '/api/admin/dni-photo');
  assert.equal(r.j.patient.dni, '30123456');
  assert.deepEqual(asked, ['/api/admin/dni-photo/tok-1', '/api/admin/dni-photo/tok-1']);
});

test('after the minute the form goes on by hand', async (t) => {
  let clock = 0;
  const asked = stub(t, [], { now: () => (clock += 61000) });
  const r = await esperarLecturaDni(leyendo, '/api/ocr-dni');
  assert.deepEqual(r.j, { ok: false, motivo: 'ia_no_disponible' });
  assert.equal(asked.length, 0);
});

test('a network failure or an unknown token: the reader is not available', async (t) => {
  for (const answer of [new Error('offline'), { status: 404, body: { error: 'no_encontrado' } }]) {
    stub(t, [answer]);
    const r = await esperarLecturaDni(leyendo, '/api/ocr-dni');
    assert.deepEqual(r.j, { ok: false, motivo: 'ia_no_disponible' });
    t.mock.restoreAll();
  }
});
