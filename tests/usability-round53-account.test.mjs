// Usability round 53, «Mis turnos».
//
// J3 (pinamar, c4): «Cancelados» listed the turno cancelled a minute ago
// below one cancelled days before, because the group went by the turno's own
// date. Rule: the most recent cancellation comes first, by the time it was
// cancelled (`cancelada_en`, the request's `cancelled_at`); a row that does
// not carry it keeps the order the server sends (newest request first) after
// the ones that do.
//
// J4 (pinamar, c4): cancelling a turno that had «Avisame si se libera un turno
// antes» on said nothing about that notice. Rule: the cancel confirmation adds
// one short line that the notice stopped, only when the turno had it on.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runtime} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS} from './lineage/appointment-card.mjs';

const file = 'static/platform/account-requests.mjs';
const read = p => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const TODAY = '2026-12-07';
const Dates = {
  hoyIsoInstalacion: () => TODAY,
  paredInstalacion: iso => { const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(iso)); return m ? {dia: m[1], hora: m[2]} : null; },
  pasada: dia => dia === TODAY ? 'Hoy' : 'día ' + dia,
  delServidor: iso => 'cuando ' + String(iso).slice(0, 16),
  amigable: (d, h) => d + (h ? ' ' + h : ''),
};
const T = (_key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (_, name) => vars?.[name] ?? '');

function list(items) {
  let html = '';
  const host = {style: {}, getAttribute: () => true, querySelectorAll: () => [],
    get innerHTML() { return html; }, set innerHTML(v) { html = v; }};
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
const cancelado = (id, nombre, turno, en) => ({id, estado: 'cancelada', servicio_id: nombre, turno_dt: turno,
  turno_pasado: false, cancelada_por: 'paciente', ...(en ? {cancelada_en: en} : {})});

test('J3: «Cancelados» puts the most recent cancellation first, whatever the turno\'s own day', () => {
  // the server sends newest request first; the cancellations happened in another order
  const html = list([
    cancelado('a', 'CanceladoAyer', '2026-12-09T10:00:00-03:00', '2026-12-06T09:00:00-03:00'),
    cancelado('b', 'CanceladoRecien', '2026-12-20T10:00:00-03:00', '2026-12-07T11:30:00-03:00'),
    cancelado('c', 'CanceladoSemanaPasada', '2026-12-08T10:00:00-03:00', '2026-11-30T18:00:00-03:00'),
    VIEJO,
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('Cancelados</h2>') >= 0, html);
  assert.ok(at('CanceladoRecien') < at('CanceladoAyer'), html);
  assert.ok(at('CanceladoAyer') < at('CanceladoSemanaPasada'), html);
  assert.ok(at('CanceladoSemanaPasada') < at('Anteriores</h2>'), html);
});

test('J3: a cancelled row without its cancellation time keeps the server\'s order, after the dated ones', () => {
  const html = list([
    cancelado('n1', 'SinHoraNuevo', '2026-12-09T10:00:00-03:00'),
    cancelado('d', 'ConHora', '2026-12-20T10:00:00-03:00', '2026-12-01T09:00:00-03:00'),
    cancelado('n2', 'SinHoraViejo', '2026-12-08T10:00:00-03:00'),
    VIEJO,
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('ConHora') < at('SinHoraNuevo'), html);
  assert.ok(at('SinHoraNuevo') < at('SinHoraViejo'), html);
});

const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, 'slice ' + a + ' .. ' + b);
  return src.slice(i, j);
};
const src = read(file);
const texto = new Function('nombreServicio', 'T', 'turnoTexto', 'turnoDt',
  between(src, 'function turnoQue(it)', 'function mostrarAviso(') + '\nreturn cancelacionTexto;')(
  () => 'Pediatría', T, t => (t ? 'lunes 8, 10:00' : ''), it => it.turno_dt);

test('J4: cancelling a turno with the earlier-slot notice on says the notice stopped, in one line', () => {
  const con = texto({estado: 'aprobada', turno_dt: 'x', paciente_vinculo: null, lista_espera_activo: true});
  assert.equal(con, 'Cancelaste el turno de Pediatría: lunes 8, 10:00. Ya no te avisamos si se libera un turno antes.');
  const pedido = texto({estado: 'pendiente', paciente_vinculo: null, lista_espera_activo: true});
  assert.match(pedido, /Ya no te avisamos si se libera un turno antes\.$/);
});

test('J4: without the notice on, the confirmation is the one it was', () => {
  assert.equal(texto({estado: 'aprobada', turno_dt: 'x', paciente_vinculo: null, lista_espera_activo: false}),
    'Cancelaste el turno de Pediatría: lunes 8, 10:00.');
  assert.equal(texto({estado: 'aprobada', turno_dt: 'x', paciente_vinculo: null}),
    'Cancelaste el turno de Pediatría: lunes 8, 10:00.');
});

test('J4: the line has its Spanish and English catalog entries, equal to the fallback', () => {
  const es = JSON.parse(read('locales/es/account.mine.json'));
  const en = JSON.parse(read('locales/en/account.mine.json'));
  const k = 'account.mine.requests.cancelled_waitlist_off';
  assert.equal(es[k], 'Ya no te avisamos si se libera un turno antes.');
  assert.ok(en[k], 'en');
  assert.ok(src.includes('T("' + k + '", null, ' + JSON.stringify(es[k]) + ')'));
});
