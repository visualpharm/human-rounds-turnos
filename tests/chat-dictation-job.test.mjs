// Dictation as a background job (owner, 2026-11-30: heavy work never in the web process). Where the server
// answers the upload «transcribiendo», the composer asks GET /api/chat/transcribe/<lectura> until the text
// (or the server's own error) comes; after the minute or on a network failure, the usual «could not
// transcribe».
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime, plain} from './lineage/runtime.mjs';

const transcribiendo = {ok: true, body: {estado: 'transcribiendo', lectura: 'tok-1'}};

function context(answers, tope = 60000) {
  const asked = [];
  const c = runtime('static/platform/chat-ui.mjs', ['esperarTranscripcion'], {
    setTimeout: (fn) => setImmediate(fn), Date,
    fetch: async (url) => {
      asked.push(url);
      const next = answers.shift();
      if (next instanceof Error) throw next;
      return new Response(JSON.stringify(next.body), {status: next.status});
    },
  }, `var TRANSCRIPCION_CADA_MS = 0, TRANSCRIPCION_TOPE_MS = ${tope};`);
  return {c, asked};
}

test('transcribing, transcribing, text: the composer gets the text', async () => {
  const {c, asked} = context([
    {status: 200, body: {estado: 'transcribiendo', lectura: 'tok-1'}},
    {status: 200, body: {texto: 'me duele la cabeza'}},
  ]);
  const r = plain(await c.esperarTranscripcion(transcribiendo));
  assert.deepEqual(r, {ok: true, body: {texto: 'me duele la cabeza'}});
  assert.deepEqual(asked, ['/api/chat/transcribe/tok-1', '/api/chat/transcribe/tok-1']);
});

test("the server's own answer (no speech) reaches the composer as before", async () => {
  const {c} = context([{status: 422, body: {error: 'sin_voz', mensaje: 'No escuchamos una frase clara.'}}]);
  const r = plain(await c.esperarTranscripcion(transcribiendo));
  assert.deepEqual(r, {ok: false, body: {error: 'sin_voz', mensaje: 'No escuchamos una frase clara.'}});
});

test('after the minute or offline: could not transcribe', async () => {
  for (const [answers, tope] of [[[], 0], [[new Error('offline')], 60000]]) {
    const {c} = context(answers, tope);
    assert.deepEqual(plain(await c.esperarTranscripcion(transcribiendo)), {ok: false, body: {}});
  }
});
