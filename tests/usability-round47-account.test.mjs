// Usability round 47, J6 (c1/c3/c6): in «Mis turnos» a cancelled turno whose
// day is still ahead sat under «Anteriores», between visits that already
// happened. Rule: a cancelled turno or request whose day has not come yet has
// its own group, «Cancelados», with the same heading the other groups use,
// after what is still to come and before «Anteriores»; a cancelled one whose
// day already passed stays history.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS} from './lineage/appointment-card.mjs';

const file = 'static/platform/account-requests.mjs';
const TODAY = '2026-12-05';
const Dates = {
  hoyIsoInstalacion: () => TODAY,
  paredInstalacion: iso => { const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(iso)); return m ? {dia: m[1], hora: m[2]} : null; },
  pasada: dia => dia === TODAY ? 'Hoy' : 'día ' + dia,
  delServidor: iso => 'cuando ' + String(iso).slice(0, 16),
  amigable: (d, h) => d + (h ? ' ' + h : ''),
};

function list(items) {
  let html = '';
  const host = {style: {}, getAttribute: () => true, querySelectorAll: () => [],
    get innerHTML() { return html; }, set innerHTML(v) { html = v; }};
  const T = (_key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (_, name) => vars?.[name] ?? '');
  const c = runtime(file, ['renderList', 'wireCards', 'avisoHtml', ...CARD_WRAPPERS], {
    T, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, titleRowHtml: () => '<h1>Mis turnos</h1>',
    ...cardGlobals({T, dates: Dates, prep: null, esc: String, serviceName: it => it.servicio_id,
      centers: {hospital: {name: 'Hospital', address: 'Av. Shaw 250'}}}),
    nombreServicio: it => it.servicio_id, esc: String,
  }, 'var avisoLista = ""; var lastItems = null;');
  c.renderList(items);
  return html;
}

const ITEMS = [
  {id: 'a', estado: 'aprobada', servicio_id: 'Futuro', turno_dt: '2026-12-20T09:00:00-03:00', turno_pasado: false},
  {id: 'b', estado: 'cancelada', servicio_id: 'CanceladoAdelante', turno_dt: '2026-12-15T10:00:00-03:00', turno_pasado: false, cancelada_por: 'paciente'},
  {id: 'c', estado: 'cancelada', servicio_id: 'CanceladoViejo', turno_dt: '2026-11-02T10:00:00-03:00', turno_pasado: true, cancelada_por: 'paciente'},
  {id: 'd', estado: 'aprobada', servicio_id: 'Viejo', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
];

test('a cancelled turno still ahead sits under its own «Cancelados» heading, not «Anteriores»', () => {
  const html = list(ITEMS);
  const at = s => html.indexOf(s);
  assert.ok(at('<h2 class="mt-hist">Cancelados</h2>') >= 0, '«Cancelados» heading, same class as the others');
  assert.ok(at('Futuro') < at('Cancelados</h2>'), 'after what is still to come');
  assert.ok(at('Cancelados</h2>') < at('CanceladoAdelante'), 'the future cancelled one under it');
  assert.ok(at('CanceladoAdelante') < at('Anteriores</h2>'), 'before the history');
  assert.ok(at('Anteriores</h2>') < at('CanceladoViejo') && at('Anteriores</h2>') < at('Viejo'), 'a past cancelled one stays history');
  assert.equal(html.split('id="turno-b"').length, 2, 'one card, not repeated');
});

test('without a cancelled turno ahead there is no «Cancelados» heading', () => {
  const html = list(ITEMS.filter(it => it.id !== 'b'));
  assert.doesNotMatch(html, /Cancelados<\/h2>/);
});

test('a cancelled request with no flag reads its own day against today', () => {
  const html = list([
    {id: 'e', estado: 'cancelado', servicio_id: 'SinBandera', turno_dt: '2026-12-09T10:00:00-03:00'},
    {id: 'd', estado: 'aprobada', servicio_id: 'Viejo', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('Cancelados</h2>') >= 0 && at('Cancelados</h2>') < at('SinBandera') && at('SinBandera') < at('Anteriores</h2>'));
});
