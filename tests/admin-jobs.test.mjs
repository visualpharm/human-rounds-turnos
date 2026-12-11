// A staff action that ran as a background job (owner, 2026-11-30: heavy work never in the web process):
// where the server answers «trabajando», the screen asks /api/admin/trabajos/<id> with its own api() until
// the action's own answer; its error reaches the screen as before; past the ceiling, the screen's text.
import test from 'node:test';
import assert from 'node:assert/strict';

import { descargar, esperarTrabajo } from '../static/platform/admin-jobs.mjs';

const trabajando = { estado: 'trabajando', lectura: 'job-1' };

function pedir(answers, asked) {
  return async (url) => {
    asked.push(url);
    const next = answers.shift();
    if (next instanceof Error) throw next;
    return next;
  };
}

test('an answer that is not a job is the answer', async () => {
  const asked = [];
  const out = { ok: true, properties: { title: 'T' } };
  assert.equal(await esperarTrabajo(out, pedir([], asked), { cada: 0 }), out);
  assert.deepEqual(asked, []);
});

test('working, working, done: the action\'s own answer', async () => {
  const asked = [];
  const done = { ok: true, item: { clave: 'x' } };
  const out = await esperarTrabajo(trabajando, pedir([{ estado: 'trabajando' }, done], asked), { cada: 0 });
  assert.equal(out, done);
  assert.deepEqual(asked, ['/api/admin/trabajos/job-1', '/api/admin/trabajos/job-1']);
});

test('the job\'s error is thrown by the screen\'s api() as the action\'s was', async () => {
  await assert.rejects(esperarTrabajo(trabajando, pedir([new Error('no se puede combinar')], []), { cada: 0 }),
    /no se puede combinar/);
});

test('past the ceiling: the screen\'s own text', async () => {
  await assert.rejects(esperarTrabajo(trabajando, pedir([], []), { cada: 0, tope: 0, mensaje: 'No se pudo guardar.' }),
    /No se pudo guardar\./);
});

// Each answer «takes» 15 ms of the mocked clock; the ceiling is 25 ms.
test('a job that tells its progress keeps the wait alive past the ceiling', async (t) => {
  // A group move of a hundred turnos takes minutes: each step done counts the ceiling again.
  t.mock.timers.enable({ apis: ['Date'], now: 0 });
  const asked = [];
  const done = { ok: true, movidos: 3 };
  const steps = [{ estado: 'trabajando', hecho: 1, total: 3 }, { estado: 'trabajando', hecho: 2, total: 3 },
    { estado: 'trabajando', hecho: 3, total: 3 }, done];
  const out = await esperarTrabajo(trabajando, async (url) => {
    asked.push(url);
    t.mock.timers.tick(15);
    return steps.shift();
  }, { cada: 0, tope: 25 });
  assert.equal(out, done);
  assert.equal(asked.length, 4);
});

test('a job whose progress stands still ends at the ceiling', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now: 0 });
  const still = { estado: 'trabajando', hecho: 1, total: 3 };
  await assert.rejects(esperarTrabajo(trabajando, async () => {
    t.mock.timers.tick(15);
    return still;
  }, { cada: 0, tope: 25, mensaje: 'tiempo' }), /tiempo/);
});

// A download a staff job may prepare (the patient-data zip, the door poster's PDF): the screen asks the URL
// how it comes; without the worker the URL itself downloads, with it the job's file once it is ready.
test('a download without the worker is the URL itself', async () => {
  const asked = [], went = [];
  await descargar('/api/admin/intake/door/7?format=pdf', (u) => went.push(u),
    { pedir: pedir([{ directo: true }], asked), cada: 0 });
  assert.deepEqual(asked, ['/api/admin/intake/door/7?format=pdf&como=trabajo']);
  assert.deepEqual(went, ['/api/admin/intake/door/7?format=pdf']);
});

test('a download the job prepares: its file once the job is done', async () => {
  const asked = [], went = [];
  await descargar('/api/admin/patients/30111222/data-export', (u) => went.push(u),
    { pedir: pedir([trabajando, { estado: 'trabajando' }, { ok: true, archivo: 'x.zip' }], asked), cada: 0 });
  assert.deepEqual(asked, ['/api/admin/patients/30111222/data-export?como=trabajo',
    '/api/admin/trabajos/job-1', '/api/admin/trabajos/job-1']);
  assert.deepEqual(went, ['/api/admin/trabajos/job-1/archivo']);
});

test('a download whose job failed goes nowhere and rejects', async () => {
  const went = [];
  await assert.rejects(descargar('/x?format=pdf', (u) => went.push(u),
    { pedir: pedir([trabajando, new Error('no_disponible')], []), cada: 0 }), /no_disponible/);
  assert.deepEqual(went, []);
});
