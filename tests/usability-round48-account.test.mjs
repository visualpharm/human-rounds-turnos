// Usability round 48, J1 (c3/c5/c6): in «Mis turnos» a request cancelled while
// it was still pending — no booked date, only the time it asked for
// (`turno_pedido`) — sat under «Anteriores» though that time is still ahead.
// Rule: with no booked date the request goes by the time it asked for: ahead,
// «Cancelados»; already past, «Anteriores». A cancelled request with no date
// at all stays history (code review of round 47, R3, held in
// tests/usability-round47-review.test.mjs).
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

const VIEJO = {id: 'v', estado: 'aprobada', servicio_id: 'Viejo', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true};

test('a pending request cancelled before its asked time goes under «Cancelados»', () => {
  // the server's flag reads no booked date: false forever, whatever the asked time
  const html = list([
    {id: 'p', estado: 'cancelada', servicio_id: 'PedidoAdelante', turno_dt: null,
      turno_pedido: '2026-12-07T07:00:00-03:00', turno_pasado: false, cancelada_por: 'paciente'},
    VIEJO,
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('Cancelados</h2>') >= 0, html);
  assert.ok(at('Cancelados</h2>') < at('PedidoAdelante'), 'under «Cancelados»');
  assert.ok(at('PedidoAdelante') < at('Anteriores</h2>'), 'before the history');
});

test('a cancelled request whose asked time already passed stays history', () => {
  const html = list([
    {id: 'p', estado: 'cancelada', servicio_id: 'PedidoPasado', turno_dt: null,
      turno_pedido: '2026-11-20T07:00:00-03:00', turno_pasado: false, cancelada_por: 'paciente'},
    VIEJO,
  ]);
  assert.doesNotMatch(html, /Cancelados<\/h2>/);
  assert.ok(html.indexOf('Anteriores</h2>') < html.indexOf('PedidoPasado'));
});

test('a cancelled request with no date at all stays history (R3)', () => {
  const html = list([{id: 's', estado: 'cancelada', servicio_id: 'SinFecha', turno_pasado: false}, VIEJO]);
  assert.doesNotMatch(html, /Cancelados<\/h2>/);
});

// The group's ORDER went by that date until usability round 53, J3: it goes by
// the time each was cancelled now (tests/usability-round53-account.test.mjs);
// here both rows, booked and asked, still land in it.
test('the «Cancelados» group holds a booked and an asked date alike', () => {
  const html = list([
    {id: 'b', estado: 'cancelada', servicio_id: 'TurnoDia15', turno_dt: '2026-12-15T10:00:00-03:00', turno_pasado: false},
    {id: 'p', estado: 'cancelada', servicio_id: 'PedidoDia9', turno_dt: null, turno_pedido: '2026-12-09T08:00:00-03:00', turno_pasado: false},
    VIEJO,
  ]);
  const grupo = html.slice(html.indexOf('Cancelados</h2>'), html.indexOf('Anteriores</h2>'));
  assert.ok(grupo.includes('PedidoDia9') && grupo.includes('TurnoDia15'), html);
});
