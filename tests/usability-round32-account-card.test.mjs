// Usability round 32, J5: the card the chat's booking leaves in «Mis turnos»
// (inserted on `stz:turnos-changed`, re-read from /api/requests) is the card a
// reload draws. The page carries the names only for the requests it had when
// it loaded, so a service booked since read «Odontologia riverside clinic» and
// its centre had no address until the page was reloaded.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';

const file = 'static/platform/account-requests.mjs';
const SERVICES = {servicios: [{id: 'cardiologia', nombre: 'Cardiología'},
  {id: 'odontologia-riverside-clinic', nombre: 'Odontología'}]};
const CENTERS = {centros: [{slug: 'hospital', name: 'Hospital', address: 'Calle 1'},
  {slug: 'riverside-clinic', name: 'Riverside Clinic', address: 'Calle 2'}]};
const OLD = {id: 1, estado: 'pendiente', servicio_id: 'cardiologia', centro_slug: 'hospital'};
const NEW = {id: 2, estado: 'pendiente', servicio_id: 'odontologia-riverside-clinic', centro_slug: 'riverside-clinic'};

// The production load() and its name loaders, with the page's names as the
// server bootstrap left them (`catalogo`: only the requests it had).
function page(rows, catalogo) {
  const drawn = [], asked = [];
  const c = runtime(file, ['load', 'nombresQueFaltan', 'loadServicios', 'loadCentros', 'nombreServicio', 'humanizeId'], {
    alive: () => true, renderLogin() {}, renderLoadError(e) { throw e; },
    setTimeout, clearTimeout,
    fetch: async url => {
      asked.push(url);
      const body = url === '/api/requests' ? rows : url === '/api/services' ? SERVICES : CENTERS;
      return new Response(JSON.stringify(body), {status: 200});
    },
  }, 'var svcName = ' + JSON.stringify(catalogo.servicios) + ';' +
     'var centroInfo = ' + JSON.stringify(catalogo.centros) + ';' +
     'var svcNamesReady = true;' +
     'var catalogoPedido = {servicios: null, centros: null}; var NOMBRES_ESPERA_MS = 1200;' +
     'var lecturaN = 0; var timers = new Set();' +
     'function renderList(items) { __drawn.push(items.map(function (it) {' +
     '  var c = centroInfo[it.centro_slug] || {};' +
     '  return [nombreServicio(it, ""), c.name || "", c.address || ""].join(" | "); })); }');
  c.__drawn = drawn;
  return {c, drawn, asked};
}

const bootstrapOf = rows => ({
  servicios: Object.fromEntries(SERVICES.servicios.filter(s => rows.some(r => r.servicio_id === s.id)).map(s => [s.id, s.nombre])),
  centros: Object.fromEntries(CENTERS.centros.filter(x => rows.some(r => r.centro_slug === x.slug)).map(x => [x.slug, {name: x.name, address: x.address}])),
});

test('the card inserted live after a chat booking is the card a reload draws', async () => {
  // the page loaded with one request; the chat booked a second one
  const live = page([OLD, NEW], bootstrapOf([OLD]));
  await live.c.load();
  // a reload: the bootstrap carries the names of both
  const reload = page([OLD, NEW], bootstrapOf([OLD, NEW]));
  await reload.c.load();
  assert.deepEqual(live.drawn.at(-1), reload.drawn.at(-1));
  assert.equal(live.drawn.at(-1)[1], 'Odontología | Riverside Clinic | Calle 2');
  assert.doesNotMatch(live.drawn.join('\n'), /Odontologia riverside clinic/);
});

test('names already on the page cost no catalog fetch', async () => {
  const p = page([OLD], bootstrapOf([OLD]));
  await p.c.load();
  assert.deepEqual(p.asked, ['/api/requests']);
  assert.equal(p.drawn.length, 1);
});
