// Code review of usability round 32, finding 8: «Mis turnos» reads its list
// again on every chat booking and every menu choice. A request whose service
// was deleted never finds its name, so each read fetched the whole catalog
// again; and a catalog that hangs held the list off the screen for good.
// Each catalog is fetched once per page, and the list waits a bounded time
// for the names, then draws again when they arrive.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime, flush} from './lineage/runtime.mjs';

const file = 'static/platform/account-requests.mjs';
const SERVICES = {servicios: [{id: 'odontologia', nombre: 'Odontología'}]};
const CENTERS = {centros: [{slug: 'hospital', name: 'Hospital', address: 'Calle 1'}]};

function page(rows, {services} = {}) {
  const drawn = [], asked = [], clocks = [];
  const c = runtime(file, ['load', 'nombresQueFaltan', 'loadServicios', 'loadCentros', 'nombreServicio', 'humanizeId'], {
    alive: () => true, renderLogin() {}, renderLoadError(e) { throw e; },
    setTimeout: (fn, ms) => { clocks.push({fn, ms}); return clocks.length; },
    clearTimeout: id => { if (clocks[id - 1]) clocks[id - 1].fn = null; },
    fetch: async url => {
      asked.push(url);
      if (url === '/api/services' && services) await services;
      const body = url === '/api/requests' ? rows : url === '/api/services' ? SERVICES : CENTERS;
      return new Response(JSON.stringify(body), {status: 200});
    },
  }, 'var svcName = {}; var centroInfo = {}; var svcNamesReady = false;' +
     'var catalogoPedido = {servicios: null, centros: null}; var NOMBRES_ESPERA_MS = 1200;' +
     'var lecturaN = 0; var timers = new Set();' +
     'function renderList(items) { __drawn.push(items.map(function (it) {' +
     '  var c = centroInfo[it.centro_slug] || {};' +
     '  return [nombreServicio(it, ""), c.name || ""].join(" | "); })); }');
  c.__drawn = drawn;
  const tick = () => clocks.splice(0).forEach(t => t.fn && t.fn());
  return {c, drawn, asked, clocks, tick};
}

test('a deleted service fetches the catalog once, however often the list is read', async () => {
  const p = page([{id: 1, estado: 'pendiente', servicio_id: 'borrado', centro_slug: 'hospital'}]);
  await p.c.load();
  await p.c.load();
  await p.c.load();
  assert.equal(p.asked.filter(u => u === '/api/services').length, 1, p.asked.join(', '));
  assert.equal(p.asked.filter(u => u === '/api/centers').length, 1, p.asked.join(', '));
  assert.equal(p.drawn.length, 3);
  assert.equal(p.drawn.at(-1)[0], 'Borrado | Hospital');
});

test('a hung catalog draws the list after a bounded wait, and again when the names arrive', async () => {
  let llega;
  const services = new Promise(r => { llega = r; });
  const p = page([{id: 2, estado: 'pendiente', servicio_id: 'odontologia', centro_slug: 'hospital'}], {services});
  const leido = p.c.load();
  for (let i = 0; i < 5; i++) await flush();
  assert.equal(p.drawn.length, 0, 'nothing drawn before the wait ends');
  assert.ok(p.clocks.length >= 1 && p.clocks.every(t => t.ms > 0 && t.ms <= 3000), 'a bounded wait');
  p.tick();
  await leido;
  assert.equal(p.drawn.length, 1, 'drawn once the wait ends');
  assert.doesNotMatch(p.drawn[0][0], /Odontolog/);
  llega();
  for (let i = 0; i < 5; i++) await flush();
  assert.equal(p.drawn.length, 2, 'drawn again with the names');
  assert.equal(p.drawn[1][0], 'Odontología | Hospital');
});
