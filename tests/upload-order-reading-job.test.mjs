// The reading of an order as a background job (owner, 2026-11-30: heavy work never in the web process;
// Ivan's hub: «Leyendo tu orden…» for up to a minute, then the patient goes on). Where the server
// answers the upload «leyendo», the wizard asks GET /api/analyze-order/<token> until it is «listo»;
// after the minute, on a network failure or an unknown token it goes on without a reading — never an
// error on screen.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

const leyendo = {ok: true, status: 200, j: {ok: true, token: 'tok-1', estado: 'leyendo'}};

function context(answers, tope = 1000) {
  const asked = [];
  const c = runtime('app/modules/turnos/upload-order.mjs', ['esperarLectura'], {
    setTimeout: (fn) => setImmediate(fn), Date,
    fetch: async (url) => {
      asked.push(url);
      const next = answers.shift();
      if (next instanceof Error) throw next;
      return new Response(JSON.stringify(next.body), {status: next.status});
    },
  }, `var LECTURA_CADA_MS = 0, LECTURA_TOPE_MS = ${tope};`);
  return {c, asked};
}

test('reading, reading, ready: the wizard gets the reading', async () => {
  const ai = {verdict: 'parece_correcta'};
  const {c, asked} = context([
    {status: 200, body: {ok: true, token: 'tok-1', estado: 'leyendo'}},
    {status: 200, body: {ok: true, token: 'tok-1', estado: 'listo', ai}},
  ]);
  const res = await c.esperarLectura(leyendo);
  assert.deepEqual(JSON.parse(JSON.stringify(res.j.ai)), ai);
  assert.equal(res.ok, true);
  assert.deepEqual(asked, ['/api/analyze-order/tok-1', '/api/analyze-order/tok-1']);
});

test('after the minute the patient goes on without a reading', async () => {
  const {c, asked} = context([], 0);
  const res = await c.esperarLectura(leyendo);
  assert.equal((res.ok && res.j.ok), true, 'never an error');
  assert.equal(res.j.ai, null);
  assert.equal(res.j.token, 'tok-1', 'the upload is still the request\'s');
  assert.equal(asked.length, 0);
});

test('a network failure or an unknown token: on without a reading', async () => {
  for (const answer of [new Error('offline'), {status: 404, body: {error: 'no_encontrado'}}]) {
    const {c} = context([answer]);
    const res = await c.esperarLectura(leyendo);
    assert.equal(res.ok && res.j.ok, true);
    assert.equal(res.j.ai, null);
  }
});
