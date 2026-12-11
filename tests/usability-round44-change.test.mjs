// Usability round 44, A (c1): a turno booked with «Cualquiera» and then changed opened the calendar
// locked on the doctor the system had assigned. The booking now says the patient took any doctor
// (`cualquiera`), the row gives it back, and «Cambiar día» keeps every doctor of the service open.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runtime, flush} from './lineage/runtime.mjs';

function cambio(solicitud, extra = {}) {
  const {search = '?slots=1&change=77', ...globals} = extra;
  const calls = {horario: 0, grillas: [], replaced: []};
  const c = runtime('app/modules/turnos/service.mjs',
    ['startCambio', 'cambioFijo', 'fijarEnSuMedico', 'ponerEnUrl', 'eligioCualquiera'], {
      servicio: {id: 'svc'}, URLSearchParams, URL, encodeURIComponent,
      CAMBIO: '77', MIS_TURNOS: '/my-requests', cambio: null, wiz: {}, PREFERRED_MEDICO: '', TURNOS: {medicos: []},
      slotParam: () => '', stepHorario: () => { calls.horario++; }, renderSlots: d => { calls.grillas.push(d); },
      history: {state: null, replaceState() {}},
      window: {location: {search, href: 'https://turnos.test/service/svc/book' + search,
        replace: url => calls.replaced.push(url)}},
      fetch: async () => new Response(JSON.stringify({solicitud}), {status: 200}),
      ...globals
    });
  return {c, calls};
}

const APROBADA = {id: 77, estado: 'aprobada', turno_dt: '2026-12-21T09:00:00', servicio_id: 'svc',
  medico_asignado: 'Dra. Uno', medico_asignado_id: 'dra-uno'};

test('a turno booked with «Cualquiera» changes with any doctor of the service', async () => {
  const w = cambio({...APROBADA, cualquiera: true});
  w.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(w.c.PREFERRED_MEDICO, '', 'not the doctor the system assigned');
  assert.equal(w.calls.grillas.length, 1, 'the page’s own any-doctor grid is drawn');
});

test('a turno booked with a named doctor still opens on that doctor', async () => {
  const w = cambio(APROBADA);
  w.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(w.c.PREFERRED_MEDICO, 'dra-uno');
  // a pending request picked from a named block keeps its doctor too
  const p = cambio({id: 77, estado: 'pendiente', servicio_id: 'svc', medico_pedido_id: 'dr-dos'});
  p.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(p.c.PREFERRED_MEDICO, 'dr-dos');
});

test('a held turno stays on its doctor even when it was booked with «Cualquiera»', async () => {
  const w = cambio({...APROBADA, cualquiera: true, mismo_profesional: true});
  w.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(w.c.PREFERRED_MEDICO, 'dra-uno');
});

test('the booking says «Cualquiera» only for a time taken from the any-doctor grid', () => {
  const de = wiz => cambio(null, {wiz}).c.eligioCualquiera();
  assert.equal(de({slotDia: '2026-12-21', slotHora: '09:00', slotMedicoId: null, slotUnico: {id: 'dra-uno'}}), true,
    'the one holder of the minute is not the patient’s choice');
  assert.equal(de({slotDia: '2026-12-21', slotHora: '09:00', slotMedicoId: 'dra-uno'}), false, 'a named block');
  assert.equal(de({slotDia: null, slotHora: null, slotMedicoId: null}), false, 'no time: nothing to say');
  // the booking POST carries it next to the minute's holder
  const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.match(src, /payload\.slot_medico_id = wiz\.slotUnico\.id;\s*if \(eligioCualquiera\(\)\) payload\.cualquiera = true;/);
});
