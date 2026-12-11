// Usability round 6 (2026-11-27), #41 + #42: «Mis turnos» names who each turno
// is for the way Confirmá does («Para Elsa Prueba, Madre»), says «Para vos»
// on the holder's own rows only when the list mixes both, and an approved
// turno still ahead says «Confirmado» where a pending one says «Pediste: …».
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS, Cards} from './lineage/appointment-card.mjs';

const file = 'static/platform/account-requests.mjs';
const Dates = {
  hoyIsoInstalacion: () => '2026-11-27',
  paredInstalacion: iso => { const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(iso)); return m ? {dia: m[1], hora: m[2]} : null; },
  pasada: dia => 'día ' + dia,
  delServidor: iso => 'cuando ' + String(iso).slice(0, 16),
  amigable: (d, h) => d + (h ? ' ' + h : ''),
};
// The real wording lives in dependents.mjs; this double answers like it does.
const Dependents = {vinculoMeta: v => ({madre: 'Madre', hijo: 'Hijo/a'})[v] || ''};

function list(items, wording = Dependents) {
  let html = '';
  const host = {style: {}, getAttribute: () => true, querySelectorAll: () => [],
    get innerHTML() { return html; }, set innerHTML(v) { html = v; }};
  const T = (_key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (_, name) => vars?.[name] ?? '');
  // The production renderList (it decides `mixed`) over the real card.
  const c = runtime(file, ['renderList', 'wireCards', 'avisoHtml', ...CARD_WRAPPERS], {
    T, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, titleRowHtml: () => '<h1>Mis turnos</h1>',
    ...cardGlobals({T, dates: Dates, prep: null, dependents: wording, esc: String, serviceName: it => it.servicio_id}),
    nombreServicio: it => it.servicio_id, esc: String,
  }, 'var avisoLista = ""; var lastItems = null; var listaMixta = false;');
  c.renderList(items);
  return html;
}

const mine = {id: 1, estado: 'aprobada', servicio_id: 'Clinica', turno_dt: '2026-12-02T09:00:00-03:00', turno_pasado: false,
  paciente_nombre: 'Laura Prueba', paciente_vinculo: null};
const mother = {id: 2, estado: 'pendiente', servicio_id: 'Cardiologia', preferencia_horario: 'Lunes 9:00',
  paciente_nombre: 'Elsa Prueba', paciente_vinculo: 'madre'};

test('a row for a person in care names her with the relationship, like Confirmá', () => {
  const html = list([mine, mother]);
  assert.match(html, /<div class="pt-para">Para Elsa Prueba, Madre<\/div>/);
});

test('in a mixed list the holder\'s own rows say «Para vos»', () => {
  const html = list([mine, mother]);
  assert.match(html, /<div class="pt-para">Para vos<\/div>/);
  assert.doesNotMatch(html, /Para Laura Prueba/);
});

test('a list of only the holder\'s own rows says nothing about who', () => {
  const html = list([mine, {...mine, id: 3, servicio_id: 'Odontologia'}]);
  assert.doesNotMatch(html, /pt-para/);
});

test('«otro» and an unknown relationship print the name only', () => {
  for (const vinculo of ['otro', 'vecina']) {
    const html = list([{...mother, paciente_nombre: 'Marta Vecina', paciente_vinculo: vinculo}]);
    assert.match(html, /<div class="pt-para">Para Marta Vecina<\/div>/);
  }
});

test('history rows name the person too, in the muted card\'s own secondary style', () => {
  const html = list([mine, {...mother, estado: 'cancelada', cancelada_por: 'paciente'}]);
  // One markup for every state: the history card is the same card, and its
  // weight (`req-muted`) is what makes the line secondary.
  const muted = h => /<section class="req req-muted [^]*?<\/section>/.exec(h)[0];
  assert.match(muted(html), /<span class="pt-title">Cardiologia<\/span><div class="pt-para">Para Elsa Prueba, Madre<\/div>/);
  assert.match(html, /<section class="req req-rich [^]*?<div class="pt-para">Para vos<\/div>/, 'the live card keeps the strong line');
  const past = list([{...mine, turno_pasado: true}, mother]);
  assert.match(muted(past), /<span class="pt-title">Clinica<\/span><div class="pt-para">Para vos<\/div>/);
  assert.match(Cards.css, /\.pt-para\{font-size:var\(--fs-body\);font-weight:600;/, 'strong on a live card');
  assert.match(Cards.css, /\.req-muted \.pt-medico,\.req-muted \.pt-para\{font-size:var\(--fs-body\);font-weight:400;/, 'secondary in the history');
});

test('approved without its day and time: «A confirmar», never also «Confirmado»', () => {
  const html = list([{...mine, turno_dt: null}]);
  assert.match(html, /A confirmar/);
  assert.doesNotMatch(html, /Confirmado/);
});

test('while the relationship wording has not loaded the line names the person and marks what to word', () => {
  const html = list([mine, mother], null);
  assert.match(html, /<div class="pt-para" data-vinculo="madre">Para Elsa Prueba<\/div>/);
  assert.doesNotMatch(list([mine, mother]), /data-vinculo/);
});

test('an approved turno still ahead says «Confirmado»; a pending one does not', () => {
  const html = list([mine, mother]);
  assert.equal(html.split('Confirmado<').length, 2, 'once, on the approved row');
  assert.ok(html.indexOf('Confirmado<') < html.indexOf('Cardiologia'), 'on the approved card, not the pending one');
  assert.match(html, /Pediste: Lunes 9:00/);
});

test('a past approved turno is history, not «Confirmado»', () => {
  const html = list([{...mine, turno_pasado: true}]);
  assert.doesNotMatch(html, /Confirmado/);
});
