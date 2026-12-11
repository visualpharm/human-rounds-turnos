// Mis turnos, 2026-11-10: the cancel question names what it cancels (an
// approved appointment is a «turno», a pending one is still a «solicitud»)
// with two real buttons; today's visits form their own «Hoy» group on top
// instead of hiding in «Anteriores»; a cancelled request that never named a
// slot still shows a date — the day it was asked for.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS} from './lineage/appointment-card.mjs';

const file = 'static/platform/account-requests.mjs';
const TODAY = '2026-11-10';
// Stand-in for platform/dates.mjs with the three functions the list reads.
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
  // platform/i18n.mjs fills {vars} into the Spanish fallback the same way.
  const T = (_key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (_, name) => vars?.[name] ?? '');
  // The list is the production renderList; the cards are the real
  // platform/appointment-card.mjs, reading the stand-in calendar above.
  const c = runtime(file, ['renderList', 'wireCards', 'avisoHtml', ...CARD_WRAPPERS], {
    T, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, titleRowHtml: () => '<h1>Mis turnos</h1>',
    ...cardGlobals({T, dates: Dates, prep: null, esc: String, serviceName: it => it.servicio_id,
      centers: {hospital: {name: 'Hospital', address: 'Av. Shaw 250'}}}),
    nombreServicio: it => it.servicio_id, esc: String,
  }, 'var avisoLista = ""; var lastItems = null;');
  c.renderList(items);
  return html;
}

test('today\'s visits — the one to come and the one already past — sit under «Hoy», above everything', () => {
  const html = list([
    {id: 'a', estado: 'aprobada', servicio_id: 'Futuro', turno_dt: '2026-11-20T09:00:00-03:00', turno_pasado: false},
    {id: 'b', estado: 'aprobada', servicio_id: 'HoyPasado', turno_dt: TODAY + 'T08:00:00-03:00', turno_pasado: true},
    {id: 'c', estado: 'aprobada', servicio_id: 'HoyLuego', turno_dt: TODAY + 'T17:00:00-03:00', turno_pasado: false},
    {id: 'd', estado: 'aprobada', servicio_id: 'Viejo', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('<h2 class="mt-hist">Hoy</h2>') >= 0, '«Hoy» heading');
  assert.ok(at('Hoy</h2>') < at('HoyPasado') && at('HoyPasado') < at('HoyLuego'), 'today in time order');
  assert.ok(at('HoyLuego') < at('Próximos</h2>') && at('Próximos</h2>') < at('Futuro'), 'then the rest of what comes');
  assert.ok(at('Futuro') < at('Anteriores</h2>') && at('Anteriores</h2>') < at('Viejo'), 'then history');
  assert.equal(html.split('HoyPasado').length, 2, 'today\'s past visit is not repeated under «Anteriores»');
  // Bajo «Hoy» la tarjeta dice sólo la hora: el encabezado ya dijo el día.
  assert.doesNotMatch(html, /Hoy, \d\d:/);
  // …and the one whose hour passed says so (2026-11-30).
  assert.match(html, /pt-cuando">Fue a las 08:00</);
  assert.match(html, /pt-cuando">17:00</);
});

// 2026-11-30: a turno of today whose hour already passed is still today's
// card — someone running late needs where to go — with nothing left to move.
test('today\'s visit after its hour keeps the place, the room and «Cómo llegar», and offers no cancel or change', () => {
  const html = list([
    {id: 'b', estado: 'aprobada', servicio_id: 'HoyPasado', servicio_id_real: 1, centro_slug: 'hospital', consultorio: 'Consultorio 4',
      turno_dt: TODAY + 'T08:00:00-03:00', turno_pasado: true},
    {id: 'd', estado: 'aprobada', servicio_id: 'Viejo', centro_slug: 'hospital', consultorio: 'Consultorio 9',
      turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
  ]);
  const card = id => new RegExp('<section[^>]*id="turno-' + id + '">[^]*?</section>').exec(html)[0];
  const hoy = card('b'), viejo = card('d');
  assert.match(hoy, /^<section class="req req-rich req-st-today req-today-after" data-state="today" data-phase="after"/);
  assert.match(hoy, /class="pt-centro" href="\/center\/hospital">Hospital</);
  assert.match(hoy, /class="req-addr">[^]*?Av\. Shaw 250, Consultorio 4</);
  assert.match(hoy, /<a class="req-btn" data-llegar href="\/center\/hospital">[^]*?Cómo llegar<\/a>/);
  assert.doesNotMatch(hoy, /data-cancel|data-cambiar|\.ics|data-again/);
  // The history names the center and nothing about getting there.
  assert.match(viejo, /^<section class="req req-muted req-st-previous" data-state="previous"/);
  assert.match(viejo, /class="pt-centro"/);
  assert.doesNotMatch(viejo, /req-addr|Consultorio 9|data-llegar|data-cancel/);
});

test('without a visit today there is no «Hoy» and no «Próximos» heading', () => {
  const html = list([
    {id: 'a', estado: 'aprobada', servicio_id: 'Futuro', turno_dt: '2026-11-20T09:00:00-03:00', turno_pasado: false},
    {id: 'd', estado: 'aprobada', servicio_id: 'Viejo', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
  ]);
  assert.doesNotMatch(html, />Hoy<\/h2>|Próximos/);
  assert.match(html, /<h2 class="mt-hist">Anteriores<\/h2>/);
});

test('a cancelled request with no slot shows the day it was asked for', () => {
  const html = list([
    {id: 'x', estado: 'cancelada', servicio_id: 'Pedida', cancelada_por: 'paciente', created: '2026-11-03T12:00:00-03:00'},
    {id: 'y', estado: 'cancelada', servicio_id: 'HoyMismo', cancelada_por: 'paciente', created: TODAY + 'T07:00:00-03:00'},
  ]);
  assert.match(html, /Pedida el día 2026-11-03/);
  assert.match(html, /Pedida hoy/);
});

test('a cancelled request offers the way back to the same service, like a rejected one', () => {
  const html = list([
    {id: 'x', estado: 'cancelada', servicio_id: 'kinesiologia', cancelada_por: 'paciente', created: '2026-11-03T12:00:00-03:00'},
  ]);
  assert.match(html, /<a class="req-btn" data-again href="\/service\/kinesiologia\/book">(?:<span[^>]*><\/span>)?Volver a solicitar<\/a>/);
});

// 2026-11-30: the history is never a dead end — a visit that happened offers
// the same service again too; a row imported from the EMR has no service of ours.
test('every row of the history with a service of ours offers «Volver a solicitar»', () => {
  const html = list([
    {id: 'd', estado: 'aprobada', servicio_id: 'clinica', turno_dt: '2026-10-02T10:00:00-03:00', turno_pasado: true},
    {id: 'h', estado: 'aprobada', servicio_id: 'importado', hsi_imported: true, turno_dt: '2026-09-02T10:00:00-03:00', turno_pasado: true},
    {id: 'n', estado: 'aprobada', servicio_nombre: 'Sin servicio', turno_dt: '2026-08-02T10:00:00-03:00', turno_pasado: true},
  ]);
  assert.match(html, /data-again href="\/service\/clinica\/book"/);
  assert.equal(html.split('data-again').length, 2, 'only the row with a service of ours');
});

// Review 2026-11-15 (items 11-12): unconfirmed requests are not mixed into
// «Próximos»; the request date sits with the status on the left, the right
// column says only when the appointment was; a past unconfirmed request has a
// way back.
test('unconfirmed requests get their own heading with ONE note, after the confirmed ones', () => {
  const html = list([
    {id: 'p1', estado: 'pendiente', servicio_id: 'PendUno', medico_asignado: 'Dra. Pérez'},
    {id: 'a', estado: 'aprobada', servicio_id: 'Futuro', turno_dt: '2026-11-20T09:00:00-03:00', turno_pasado: false},
    {id: 'p2', estado: 'pendiente', servicio_id: 'PendDos'},
  ]);
  const at = s => html.indexOf(s);
  assert.ok(at('Próximos</h2>') >= 0 && at('Próximos</h2>') < at('Futuro'), 'confirmed ones under «Próximos»');
  assert.ok(at('Futuro') < at('Esperan confirmación</h2>'), 'then the unconfirmed heading');
  assert.ok(at('Esperan confirmación</h2>') < at('PendUno') && at('PendUno') < at('PendDos'));
  assert.equal(html.split('class="mt-sec-note"').length, 2, 'the note is said once');
  assert.doesNotMatch(html, /asigne profesional|pt-pending-status|class="pt-note"/);
  assert.match(html, /class="pt-medico">Dra\. Pérez</, 'a known doctor is named on a pending card');
});

test('history: the request date goes left with the status, the right column only holds the appointment', () => {
  const html = list([
    {id: 'x', estado: 'cancelada', servicio_id: 'ConTurno', cancelada_por: 'paciente', created: '2026-11-03T12:00:00-03:00',
      turno_pedido: {fecha: '2026-11-07', hora: '10:00'}},
    {id: 'y', estado: 'cancelada', servicio_id: 'SinTurno', cancelada_por: 'paciente', created: '2026-11-04T12:00:00-03:00'},
  ]);
  assert.match(html, /pt-txt">[^]*?ConTurno[^]*?Pedida el día 2026-11-03[^]*?<div class="pt-when"><div class="pt-when-row"><div class="pt-cuando">[^<]*2026-11-07/);
  assert.doesNotMatch(html, /pt-cuando">Pedida/, 'the request date never sits in the appointment column');
});

test('a past request the hospital never confirmed offers to ask again', () => {
  const html = list([
    {id: 'z', estado: 'pendiente', servicio_id: 'ecografia', turno_pasado: true, created: '2026-11-01T12:00:00-03:00'},
  ]);
  assert.match(html, /No llegó a confirmarse/);
  assert.match(html, /<a class="req-btn" data-again href="\/service\/ecografia\/book">(?:<span[^>]*><\/span>)?Volver a solicitar<\/a>/);
});

function confirm(estado) {
  const c = runtime(file, ['cancelConfirmHtml'], {esc: String});
  return c.cancelConfirmHtml({id: 'r', estado});
}

test('the question says «turno» for an approved appointment and «solicitud» for a pending one', () => {
  const turno = confirm('aprobada'), solicitud = confirm('pendiente');
  assert.match(turno, /¿Cancelar el turno\?/);
  assert.match(turno, /data-si>Sí, cancelar el turno</);
  assert.match(solicitud, /¿Cancelar la solicitud\?/);
  assert.match(solicitud, /data-si>Sí, cancelar la solicitud</);
  assert.doesNotMatch(solicitud, /turno/);
});

test('the answers are two real buttons, not small links', () => {
  for (const html of [confirm('aprobada'), confirm('pendiente')]) {
    assert.match(html, /<button type="button" class="req-btn req-btn-danger-fill" data-si>/);
    assert.match(html, /<button type="button" class="req-btn" data-no>No<\/button>/);
    assert.doesNotMatch(html, /<a /);
  }
});
