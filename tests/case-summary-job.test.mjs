// The summary of «Contanos tu caso» as a background job (owner, 2026-11-30: heavy work never in the web
// process). Where the server answers «preparando», the wizard asks finish again until the summary is
// stored, within the same 15 s Confirmá already waits; then the request goes as before.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

function context(answers) {
  const asked = [];
  const c = runtime('app/modules/turnos/service.mjs', ['pedirSintesisCaso'], {
    setTimeout: (fn) => setImmediate(fn), Date,
    fetch: async (url, opts) => {
      asked.push([url, opts.method]);
      const next = answers.shift();
      if (next instanceof Error) throw next;
      return new Response(JSON.stringify(next), {status: 200});
    },
  }, 'var CASO_SINTESIS_CADA_MS = 0;');
  return {c, asked};
}

test('preparing, preparing, stored: finish is asked until the summary is there', async () => {
  const {c, asked} = context([{ok: true, estado: 'preparando'}, {ok: true, estado: 'preparando'}, {ok: true}]);
  const j = await c.pedirSintesisCaso('tok-1', Date.now() + 60000);
  assert.deepEqual(JSON.parse(JSON.stringify(j)), {ok: true});
  assert.equal(asked.length, 3);
  assert.deepEqual(asked[0], ['/api/intake/case/tok-1/finish', 'POST']);
});

test('without the worker the first answer ends it', async () => {
  const {asked, c} = context([{ok: true}]);
  await c.pedirSintesisCaso('tok-1', Date.now() + 60000);
  assert.equal(asked.length, 1);
});

test('past the wait it stops asking', async () => {
  const {asked, c} = context([{ok: true, estado: 'preparando'}, {ok: true}]);
  await c.pedirSintesisCaso('tok-1', Date.now() - 1);
  assert.equal(asked.length, 1);
});
