// «Resumen del paciente» as a background job (owner, 2026-11-30: heavy work never in the web process).
// Where the server answers «generando», the panel asks the job's state — never the summary itself, so no
// access-log row per poll — until it is «listo», then reads the summary once more.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

function context(answers, tope = 120000) {
  const asked = [];
  const c = runtime('static/platform/admin-patient-summary.mjs', ['esperarResumen'], {
    setTimeout: (fn) => setImmediate(fn), Date,
    api: async (url) => {
      asked.push(url);
      const next = answers.shift();
      if (next instanceof Error) throw next;
      return next;
    },
  }, `var RESUMEN_CADA_MS = 0, RESUMEN_TOPE_MS = ${tope};`);
  return {c, asked};
}

test('generating, generating, ready: the state only, by the job id', async () => {
  const {c, asked} = context([
    {ok: true, j: {estado: 'generando'}},
    {ok: true, j: {estado: 'listo'}},
  ]);
  assert.equal(await c.esperarResumen('job-1'), 'listo');
  assert.deepEqual(asked, ['/api/admin/patient-summary/estado/job-1', '/api/admin/patient-summary/estado/job-1']);
});

test('an unknown job, a failure or the ceiling: no summary', async () => {
  for (const [answers, tope, expected] of [
    [[{ok: false, j: {error: 'no_encontrado'}}], 120000, 'sin_resumen'],
    [[new Error('offline')], 120000, 'sin_resumen'],
    [[], 0, 'tiempo'],
  ]) {
    const {c} = context(answers, tope);
    assert.equal(await c.esperarResumen('job-1'), expected);
  }
});
