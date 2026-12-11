// «Cambiar día» (2026-11-27): the booking's own day-and-hour picker opened on a turno the patient
// already has (?change=<id>). One step moves it; a refused move leaves the turno where it was and
// says what to do next; Mis turnos links every turno with a day to that picker.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runtime, flush} from './lineage/runtime.mjs';
import {card} from './lineage/appointment-card.mjs';

// `extra`: `card: true` runs the real confirm card (turnoCardHtml) instead of a stand-in;
// `search` is the page's query; any other key is a global of the closure (PROFESIONALES,
// PREFERRED_MEDICO, TURNOS, servicio…). The row is copied: the 409 marks it.
function wizard(status, body, cambio, extra = {}) {
  const {card: realCard, search = '', ...globals} = extra;
  const clicks = {}, calls = {posts: [], horario: 0, grillas: [], perdido: [], holds: [], liberar: 0, assign: [],
    replaced: [], stored: {}, url: null};
  const button = {addEventListener: (n, fn) => { clicks.send = fn; }};
  const message = {style: {}};
  const host = {innerHTML: ''};
  const wiz = {slotDia: '2026-12-03', slotHora: '10:20', holdToken: 'hold-1', preferencia: 'Dra. Uno · jueves 3'};
  const names = ['stepCambio', 'startCambio', 'cambioAntes', 'sinHorariosCambio', 'cambioFijo', 'mismaPersona', 'normTxt',
    'esSuMedico', 'medicoFijoDelCambio', 'bloquesDelCambio', 'fijarEnSuMedico', 'fraseSuMedico', 'soloSuMedicoHtml',
    'quienesTienenLaHora', 'medicoNuevoDelCambio', 'medicoDelTurnoPedido', 'quienesHtml', 'quienLink', 'slotEnAgenda',
    'profesionalDelTurno', 'centroAnimales', 'ponerEnUrl'].concat(realCard ? ['turnoCardHtml'] : []);
  const c = runtime('app/modules/turnos/service.mjs', names, {
    servicio: {id: 'svc'}, URLSearchParams, URL, encodeURIComponent, data: {},
    CAMBIO: '77', MIS_TURNOS: '/my-requests', CAMBIO_AVISO_KEY: 'st_turno_cambiado', cambio: cambio && {...cambio}, wiz, host,
    holdGen: 0, esc: String, PROFESIONALES: [], UNICO: null, PREFERRED_MEDICO: '', TURNOS: null,
    T: (key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (m, k) => (vars && k in vars ? vars[k] : m)),
    $: selector => selector === '#wz-send' ? button : selector === '#wz-msg' ? message : null,
    holdRenovar() {}, setStep() {}, widenHost() {}, finishScheduleBoot() {}, conocerFotos() {},
    stepHeader: key => `<h2>${key}</h2>`, turnoCardHtml: () => '<div>turno</div>',
    // the real card's own boundaries: no appointment-card module, so the turno is one line
    turnoConTitulo: () => '', friendlyDia: dia => dia, Card: () => null, servicioNombre: () => 'Servicio',
    slotGuardado: (dia, hora) => `${dia} ${hora}`, recordarSlotEnUrl() {}, slotParam: () => '',
    stepHorario: () => { calls.horario++; }, renderSlots: d => { calls.grillas.push(d); },
    holdLiberar: () => { calls.liberar++; },
    saveHoldToken: t => calls.holds.push(t), perdido: (...a) => calls.perdido.push(a),
    avisoDelServidor: j => j.detalle || '',
    history: {state: null, replaceState: (s, t, url) => { calls.url = url; }},
    window: {scrollTo() {}, location: {search, href: 'https://turnos.test/service/svc/book' + search,
        assign: url => calls.assign.push(url), replace: url => calls.replaced.push(url)},
      sessionStorage: {setItem: (k, v) => { calls.stored[k] = v; }}},
    fetch: async (url, options) => {
      if (options && options.body) calls.posts.push({url, body: JSON.parse(options.body)});
      return new Response(JSON.stringify(body), {status});
    },
    ...globals
  });
  return {c, wiz, calls, message, button, host, clicks};
}

const APROBADA = {id: 77, estado: 'aprobada', turno_dt: '2026-12-01T09:00:00', servicio_id: 'svc'};

test('el paso dice qué turno reemplaza y lo cambia con un solo botón', async () => {
  const w = wizard(200, {ok: true}, APROBADA);
  w.c.stepCambio();
  assert.match(w.host.innerHTML, /Reemplaza al turno anterior: 2026-12-01 09:00\./);
  assert.match(w.host.innerHTML, /id="wz-send"><span>Cambiar el turno<\/span>/);
  assert.equal((w.host.innerHTML.match(/<button/g) || []).length, 1, 'una sola acción');
  w.clicks.send();
  await flush(); await flush();
  assert.deepEqual(w.calls.posts, [{url: '/api/requests/77/reprogramar',
    body: {dia: '2026-12-03', hora: '10:20', hold_token: 'hold-1', preferencia: 'Dra. Uno · jueves 3'}}]);
  assert.deepEqual(w.calls.holds, [null], 'la reserva del navegador se olvida, no se libera');
  assert.equal(w.calls.liberar, 0);
  assert.equal(w.calls.stored.st_turno_cambiado, '2026-12-03 10:20');
  assert.deepEqual(w.calls.assign, ['/my-requests']);
});

test('una solicitud en espera muestra el turno pedido como el que se reemplaza', () => {
  const w = wizard(200, {}, {id: 77, estado: 'pendiente', turno_dt: null, turno_pedido: '2026-12-02T11:40:00'});
  w.c.stepCambio();
  assert.match(w.host.innerHTML, /Reemplaza al turno anterior: 2026-12-02 11:40\./);
});

test('otro tomó el horario: vuelve a la grilla, el turno sigue donde estaba', async () => {
  const w = wizard(409, {error: 'turno_tomado'}, APROBADA);
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.calls.perdido.length, 1);
  assert.deepEqual(Array.from(w.calls.perdido[0]).slice(0, 3), ['2026-12-03', '10:20', 'taken']);
  assert.equal(w.calls.liberar, 1);
  assert.equal(w.calls.horario, 1);
  assert.equal(w.wiz.slotDia, null);
  assert.deepEqual(w.calls.assign, []);
});

test('un horario de otro profesional viaja con su id; sin elección, el servidor busca al dueño del horario', async () => {
  // Usability round 21, J1: «Ver con cualquiera» picks a minute only another doctor holds.
  // With no pick nothing is guessed here: the server resolves the minute's holder.
  const w = wizard(200, {ok: true}, APROBADA);
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.calls.posts[0].body.slot_medico_id, undefined);
  const v = wizard(200, {ok: true}, APROBADA);
  v.wiz.slotMedicoId = 'dr-tres';
  v.c.stepCambio();
  v.clicks.send();
  await flush(); await flush();
  assert.equal(v.calls.posts[0].body.slot_medico_id, 'dr-tres', 'la elección explícita gana');
});

test('un turno que solo se mueve con su profesional: vuelve a la grilla y lo nombra, no dice que lo tomaron', async () => {
  const w = wizard(409, {error: 'mismo_profesional'}, {...APROBADA, medico_asignado: 'Dr. Salas'});
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.calls.perdido.length, 1);
  assert.deepEqual(Array.from(w.calls.perdido[0]),
    ['2026-12-03', '10:20', 'gone', 'Este turno se cambia solo a otro horario con Dr. Salas.']);
  assert.equal(w.calls.liberar, 1);
  assert.equal(w.calls.horario, 1);
  assert.equal(w.wiz.slotMedicoId, null);
});

// Usability round 24, J1: the change screen of a confirmed turno offered only its own doctor's
// days, while the server has moved it to another doctor of the service since round 21. The
// screen now offers what the server accepts: everyone, unless the turno is already in the EMR.
const DE_UNO = {...APROBADA, medico_asignado: 'Dra. Uno', medico_asignado_id: 'dra-uno'};
const GENTE = [{id: 'dra-uno', nombre: 'Dra. Uno'}, {id: 'dr-dos', nombre: 'Dr. Dos'}];

test('round 24: a confirmed turno is held to its doctor only when the server says so', () => {
  const de = cambio => { const c = wizard(200, {}, cambio).c; return [c.cambioFijo(), c.medicoFijoDelCambio()]; };
  assert.deepEqual(de(DE_UNO), [false, ''], 'confirmed, not in the EMR: any doctor of the service');
  assert.deepEqual(de({...DE_UNO, mismo_profesional: true}), [true, 'dra-uno'], 'already in the EMR: its own doctor');
  assert.deepEqual(de({...DE_UNO, estado: 'pendiente', mismo_profesional: true}), [false, ''], 'a request moves anywhere');
  assert.deepEqual(de(null), [false, ''], 'a new booking');
  // the grid reads that one answer: no other rule decides who is offered
  const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.ok(src.includes('var soloMedico = cambioFijo();'));
  assert.ok(src.includes('var medicos = bloquesDelCambio(d);'));
  assert.ok(src.includes('m.siguiente.otros && !soloMedico ? " " + quienLink("", T("service.slots.see_any"'), 'no «Ver con cualquiera»');
  assert.doesNotMatch(src, /cambio\.estado === "aprobada" \? \(cambio\.medico_asignado_id/);
  assert.doesNotMatch(src, /function esDelMedico/, 'an unnamed block is not the own doctor’s by default');
});

test('round 24: the change screen of a confirmed turno offers the other doctor and «Cualquiera»', () => {
  const w = wizard(200, {}, DE_UNO, {search: '?slots=1&change=77&medico=dra-uno&slot=2026-12-03T10:20'});
  const html = w.c.cambioFijo() ? '' : w.c.quienesHtml(GENTE, 'dra-uno');
  assert.match(html, /^<p class="wz-quienes">Podés elegir quién te atiende: /);
  assert.match(html, /<strong aria-current="true">Dra\. Uno<\/strong>/, 'opens on the turno’s own doctor');
  assert.match(html, /<a class="stz-link" href="\/service\/svc\/book\?slots=1&change=77&medico=dr-dos">Dr\. Dos<\/a>/);
  assert.match(html, /<a class="stz-link" href="\/service\/svc\/book\?slots=1&change=77&medico=">Cualquiera<\/a>/);
});

test('round 24: a turno already in the EMR says whose times these are, in the sentence of the 409', () => {
  const w = wizard(200, {}, {...DE_UNO, mismo_profesional: true});
  const html = w.c.soloSuMedicoHtml(GENTE);
  assert.equal(html, '<p class="wz-quienes">Este turno se cambia solo a otro horario con Dra. Uno.</p>');
  assert.equal(w.c.soloSuMedicoHtml([GENTE[0]]), '', 'one person in the service: nothing to explain');
  assert.equal(w.c.soloSuMedicoHtml(null), '');
  const sinNombre = wizard(200, {}, {...APROBADA, medico_asignado_id: 'dra-uno', mismo_profesional: true});
  assert.equal(sinNombre.c.soloSuMedicoHtml(GENTE), '', 'no name to say: no line');
  // one sentence, one catalog key, for the grid's line and the notice after the 409
  const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.equal((src.match(/"service\.change\.same_doctor"/g) || []).length, 1);
  assert.doesNotMatch(src, /service\.change\.only_doctor/);
  for (const lang of ['es', 'en', 'pt', 'fr', 'it', 'de', 'ru', 'uk', 'ja', 'zh']) {
    const cat = JSON.parse(readFileSync(new URL(`../locales/${lang}/service.json`, import.meta.url), 'utf8'));
    assert.ok(cat['service.change.same_doctor'], lang);
    assert.equal(cat['service.change.only_doctor'], undefined, lang);
  }
});

test('round 24: a confirmed turno moved to another doctor sends that doctor and names both before confirming', async () => {
  const w = wizard(200, {ok: true}, DE_UNO);
  Object.assign(w.wiz, {slotMedico: 'Dr. Dos', slotMedicoId: 'dr-dos', preferencia: 'Dr. Dos · jueves 3'});
  w.c.stepCambio();
  assert.match(w.host.innerHTML, /<p class="wz-cambio-note">El nuevo horario es con Dr\. Dos; el turno anterior era con Dra\. Uno\.<\/p>/);
  w.clicks.send();
  await flush(); await flush();
  assert.deepEqual(w.calls.posts, [{url: '/api/requests/77/reprogramar',
    body: {dia: '2026-12-03', hora: '10:20', hold_token: 'hold-1', preferencia: 'Dr. Dos · jueves 3', slot_medico_id: 'dr-dos'}}]);
  assert.deepEqual(w.calls.assign, ['/my-requests']);
  // the same doctor again: one line less, never «con Dra. Uno; … era con Dra. Uno»
  const v = wizard(200, {ok: true}, DE_UNO);
  Object.assign(v.wiz, {slotMedico: 'Dra. Uno', slotMedicoId: 'dra-uno'});
  v.c.stepCambio();
  assert.doesNotMatch(v.host.innerHTML, /El nuevo horario es con/);
});

test('round 24: a time of «Cualquiera» that another doctor holds names both too', () => {
  // A service that confirms itself: the slot hold names who the server will put on the turno.
  const w = wizard(200, {ok: true}, DE_UNO);
  w.wiz.holdMedico = {dia: '2026-12-03', hora: '10:20', nombre: 'Dr. Dos', id: 'dr-dos'};
  w.c.stepCambio();
  assert.match(w.host.innerHTML, /El nuevo horario es con Dr\. Dos; el turno anterior era con Dra\. Uno\./);
  // the hold of another time, or of the turno's own doctor, says nothing
  for (const hold of [{dia: '2026-12-04', hora: '10:20', nombre: 'Dr. Dos', id: 'dr-dos'},
    {dia: '2026-12-03', hora: '10:20', nombre: 'Dra. Uno', id: 'dra-uno'}, null]) {
    const v = wizard(200, {ok: true}, DE_UNO);
    v.wiz.holdMedico = hold;
    v.c.stepCambio();
    assert.doesNotMatch(v.host.innerHTML, /El nuevo horario es con/);
  }
});

// Code review of round 24. The grid, the confirm card and the move run for real; the grids
// are the shapes /api/service-slots answers with (`medicos`, `profesionales[].horas`,
// `profesional_unico`).
const HORA = '2026-12-03T10:20';
const T1020 = {dia: '2026-12-03', hora: '10:20'}, T1000 = {dia: '2026-12-03', hora: '10:00'};
const DR_TRES = {id: 'dr-tres', nombre: 'Dr. Tres'};
const horasDe = (persona, horas) => ({...persona, horas});
// (the blocks come out of the VM's realm: copied into plain arrays to compare)
const horasDeBloques = bloques => Array.from(bloques, m => [m.medico_id || '', Array.from(m.turnos || [], t => t.hora).join(',')]);

test('review 1: the 409 mismo_profesional makes it a held turno and reopens its own doctor’s grid', async () => {
  // She came with ?medico=dr-dos; the turno reached the EMR while the screen was open.
  const w = wizard(409, {error: 'mismo_profesional'}, DE_UNO,
    {search: '?slots=1&change=77&medico=dr-dos&slot=' + HORA, PREFERRED_MEDICO: 'dr-dos'});
  Object.assign(w.wiz, {slotMedico: 'Dr. Dos', slotMedicoId: 'dr-dos'});
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.c.cambio.mismo_profesional, true, 'held from here on');
  assert.equal(w.c.PREFERRED_MEDICO, 'dra-uno', 'the next grid is asked for her own doctor');
  assert.equal(w.calls.url, '/service/svc/book?slots=1&change=77&slot=2026-12-03T10%3A20', 'the foreign medico= leaves the URL');
  assert.deepEqual(Array.from(w.calls.perdido[0]),
    ['2026-12-03', '10:20', 'gone', 'Este turno se cambia solo a otro horario con Dra. Uno.']);
  assert.equal(w.calls.horario, 1, 'the grid is read again');
  // and whatever that grid brings, only her doctor's block is offered
  const grid = {medicos: [{medico: 'Dr. Dos', medico_id: 'dr-dos', turnos: [T1000]},
    {medico: 'Dra. Uno', medico_id: 'dra-uno', turnos: [T1020]}], profesionales: GENTE};
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(grid)), [['dra-uno', '10:20']]);
  assert.equal(w.c.slotEnAgenda(grid, '2026-12-03T10:00'), null, 'a ?slot= of the other doctor is not taken');
});

test('review 1: a held turno opened with a foreign medico= starts on its own doctor', async () => {
  const held = {...DE_UNO, mismo_profesional: true};
  const page = {medicos: [{medico: 'Dr. Dos', medico_id: 'dr-dos', turnos: [T1000]}]};
  const w = wizard(200, {solicitud: held}, null,
    {search: '?slots=1&change=77&medico=dr-dos', PREFERRED_MEDICO: 'dr-dos', TURNOS: page});
  w.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(w.c.PREFERRED_MEDICO, 'dra-uno');
  assert.equal(w.calls.url, '/service/svc/book?slots=1&change=77');
  assert.deepEqual([w.calls.horario, w.calls.grillas.length], [1, 0], 'the page’s grid was Dr. Dos’: read again');
  // opened on her own doctor already: the grid on hand is drawn, nothing is fetched twice
  const v = wizard(200, {solicitud: held}, null, {search: '?slots=1&change=77', PREFERRED_MEDICO: 'dra-uno', TURNOS: page});
  v.c.startCambio();
  await flush(); await flush(); await flush();
  assert.deepEqual([v.calls.horario, v.calls.grillas.length], [0, 1]);
  // a turno free to move keeps the doctor the link asked for
  const libre = wizard(200, {solicitud: DE_UNO}, null, {search: '?slots=1&change=77&medico=dr-dos', PREFERRED_MEDICO: 'dr-dos', TURNOS: page});
  libre.c.startCambio();
  await flush(); await flush(); await flush();
  assert.equal(libre.c.PREFERRED_MEDICO, 'dr-dos');
  assert.equal(libre.calls.grillas.length, 1);
});

test('review 2: a held turno whose row has only the doctor’s name is held all the same', async () => {
  const SOLO_NOMBRE = {...APROBADA, medico_asignado: 'DRA. UNÓ', mismo_profesional: true};
  const GENTE_N = [{id: 'dra-uno', nombre: 'Dra. Uno'}, {id: 'dr-dos', nombre: 'Dr. Dos'}];
  const w = wizard(200, {ok: true}, SOLO_NOMBRE, {card: true, PROFESIONALES: [horasDe(GENTE_N[0], [HORA]), horasDe(GENTE_N[1], [HORA])]});
  assert.equal(w.c.cambioFijo(), true);
  // named blocks: hers by name, never the other's
  const nombrada = {medicos: [{medico: 'Dr. Dos', medico_id: 'dr-dos', turnos: [T1000]},
    {medico: 'Dra. Uno', medico_id: 'dra-uno', turnos: [T1020]}], profesionales: GENTE_N};
  assert.equal(w.c.medicoFijoDelCambio(nombrada), 'dra-uno', 'the grid gives the name its id');
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(nombrada)), [['dra-uno', '10:20']]);
  // the unnamed grid: only the minutes her doctor's own hours hold
  const comun = {medicos: [{medico: '', turnos: [T1000, T1020]}],
    profesionales: [horasDe(GENTE_N[0], [HORA]), horasDe(GENTE_N[1], ['2026-12-03T10:00', HORA])]};
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(comun)), [['', '10:20']]);
  // the one person of the service: hers when it is her doctor, nothing when it is someone else
  const unica = quien => ({medicos: [{medico: '', turnos: [T1020]}], profesional_unico: quien});
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(unica(GENTE_N[0]))), [['', '10:20']]);
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(unica(GENTE_N[1]))), []);
  // nobody of the grid bears the name: nothing the server would refuse is offered
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio({medicos: [{medico: '', turnos: [T1020]}, {medico: 'Dr. Dos', medico_id: 'dr-dos', turnos: [T1000]}],
    profesionales: [horasDe(GENTE_N[1], [HORA]), horasDe(DR_TRES, [HORA])]})), []);
  // the hold and the move carry the id the grid gave, so the server picks her among the holders
  w.wiz.turnosData = comun;
  assert.equal(w.c.medicoDelTurnoPedido(''), 'dra-uno');
  w.wiz.preferencia = 'jueves 3';
  w.c.stepCambio();
  assert.match(w.host.innerHTML, /Te atiende <strong>DRA\. UNÓ<\/strong>\./);
  assert.doesNotMatch(w.host.innerHTML, /medico=|Podés elegir|El nuevo horario es con|lo asigna el centro/);
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.calls.posts[0].body.slot_medico_id, 'dra-uno');
});

test('review 3: a held turno is offered only the minutes its own doctor holds', () => {
  const held = {...DE_UNO, mismo_profesional: true};
  const w = wizard(200, {}, held);
  // the service's shared agenda, two people with their own hours: 10:00 is Dr. Dos' alone
  const comun = {medicos: [{medico: '', turnos: [T1000, T1020], siguiente: {texto: 'x'}}],
    profesionales: [horasDe(GENTE[0], [HORA]), horasDe(GENTE[1], ['2026-12-03T10:00', HORA])]};
  const bloques = w.c.bloquesDelCambio(comun);
  assert.deepEqual(horasDeBloques(bloques), [['', '10:20']]);
  assert.deepEqual(bloques[0].siguiente, {texto: 'x'}, 'the block keeps the rest of what it carried');
  assert.equal(comun.medicos[0].turnos.length, 2, 'the grid on hand is not rewritten');
  assert.equal(w.c.slotEnAgenda(comun, '2026-12-03T10:00'), null, 'nor taken from a ?slot=');
  assert.equal(w.c.slotEnAgenda(comun, HORA).hora, '10:20');
  // her doctor's own grid (opened with the preference): the named block, whole
  const propia = {medicos: [{medico: 'Dra. Uno', medico_id: 'dra-uno', turnos: [T1000, T1020]}, {medico: '', turnos: [T1000]}]};
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio(propia)), [['dra-uno', '10:00,10:20']]);
  // an unnamed grid that says nothing of who holds what: not offered
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio({medicos: [{medico: '', turnos: [T1000]}]})), []);
  // her doctor holds none of the free minutes: the turno stays (renderSlots → sinHorariosCambio)
  assert.deepEqual(horasDeBloques(w.c.bloquesDelCambio({medicos: [{medico: '', turnos: [T1000]}],
    profesionales: [horasDe(GENTE[0], []), horasDe(GENTE[1], ['2026-12-03T10:00'])]})), []);
  const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.ok(src.includes('if (soloMedico && !medicos.length) {\n        sinHorariosCambio();'));
  // a turno free to move, a request, a new booking: every block
  for (const cambio of [DE_UNO, {...held, estado: 'pendiente'}, null]) {
    assert.deepEqual(horasDeBloques(wizard(200, {}, cambio).c.bloquesDelCambio(comun)), [['', '10:00,10:20']]);
  }
});

test('review 4: the confirm card of a held turno links to nobody else', () => {
  const held = {...DE_UNO, mismo_profesional: true};
  const w = wizard(200, {}, held, {card: true, search: '?slots=1&change=77',
    PROFESIONALES: [horasDe(GENTE[0], [HORA]), horasDe(GENTE[1], [HORA])]});
  w.wiz.preferencia = 'jueves 3';
  const html = w.c.turnoCardHtml();
  assert.match(html, /<p class="wz-pref-note">Te atiende <strong>Dra\. Uno<\/strong>\.<\/p>/);
  assert.doesNotMatch(html, /stz-link|medico=|Dr\. Dos|Podés elegir|lo asigna el centro/);
  // the same card of a new booking keeps the choice
  const nueva = wizard(200, {}, null, {card: true, search: '?slots=1',
    PROFESIONALES: [horasDe(GENTE[0], [HORA]), horasDe(GENTE[1], [HORA])]});
  nueva.wiz.preferencia = 'jueves 3';
  assert.match(nueva.c.turnoCardHtml(), /Podés elegir quién te atiende: .*medico=dr-dos/);
});

test('review 5 and 6: an unnamed time in a service the desk confirms says who it will be with, and sends them', async () => {
  // The desk confirms (no auto_confirmar): the slot hold names nobody (no wiz.holdMedico).
  const paso = async gente => {
    const w = wizard(200, {ok: true}, DE_UNO, {card: true, search: '?slots=1&change=77&medico=', PROFESIONALES: gente});
    w.wiz.preferencia = 'jueves 3';
    assert.equal(w.wiz.holdMedico, undefined);
    w.c.stepCambio();
    const html = w.host.innerHTML;
    w.clicks.send();
    await flush(); await flush();
    return {html, sent: w.calls.posts[0].body.slot_medico_id};
  };
  // one holder, another doctor: named on the card, both in the note, sent with the move
  const uno = await paso([horasDe(GENTE[0], []), horasDe(GENTE[1], [HORA])]);
  assert.match(uno.html, /Te atiende <strong>Dr\. Dos<\/strong>\./);
  assert.match(uno.html, /<p class="wz-cambio-note">El nuevo horario es con Dr\. Dos; el turno anterior era con Dra\. Uno\.<\/p>/);
  assert.equal(uno.sent, 'dr-dos');
  // several holders, hers not among them: the server gives it to one of them — said once
  const varios = await paso([horasDe(GENTE[0], []), horasDe(GENTE[1], [HORA]), horasDe(DR_TRES, [HORA])]);
  assert.equal((varios.html.match(/El profesional lo asigna el centro\./g) || []).length, 1);
  assert.match(varios.html, /<p class="wz-cambio-note">El profesional lo asigna el centro\.<\/p>/);
  assert.doesNotMatch(varios.html, /El nuevo horario es con/);
  assert.equal(varios.sent, undefined, 'nobody was shown: the server resolves the holder');
  // several holders, hers among them: the server keeps her doctor, and the card says so
  const suya = await paso([horasDe(GENTE[0], [HORA]), horasDe(GENTE[1], [HORA])]);
  assert.match(suya.html, /Te atiende <strong>Dra\. Uno<\/strong>\./);
  assert.doesNotMatch(suya.html, /El nuevo horario es con|lo asigna el centro|Podés elegir/);
  assert.equal(suya.sent, 'dra-uno');
  // her own doctor the one holder: nothing to add
  const propia = await paso([horasDe(GENTE[0], [HORA]), horasDe(GENTE[1], [])]);
  assert.doesNotMatch(propia.html, /El nuevo horario es con|lo asigna el centro/);
  assert.equal(propia.sent, 'dra-uno');
  // the move sends who the card showed, as a new booking does
  const src = readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
  assert.ok(src.includes('slot_medico_id: wiz.slotMedicoId || (wiz.slotUnico && wiz.slotUnico.id) || medicoFijoDelCambio() || undefined })'));
});

test('el mismo horario que ya tiene: se queda en el paso y pide elegir otro', async () => {
  const w = wizard(409, {error: 'mismo_horario'}, APROBADA);
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.equal(w.message.textContent, 'Ese es el horario que ya tenés. Elegí otro.');
  assert.equal(w.button.disabled, false);
  assert.equal(w.calls.horario, 0);
});

test('un fallo del servidor dice que el turno sigue como estaba', async () => {
  const w = wizard(502, {error: 'x'}, APROBADA);
  w.c.stepCambio();
  w.clicks.send();
  await flush(); await flush();
  assert.match(w.message.textContent, /Sigue como estaba/);
  assert.equal(w.button.disabled, false);
  assert.deepEqual(w.calls.assign, []);
});

test('sin horarios libres: el turno sigue, con su día, y se vuelve a Mis turnos', () => {
  const w = wizard(200, {}, APROBADA);
  w.c.sinHorariosCambio();
  assert.match(w.host.innerHTML, /Tu turno sigue igual: 2026-12-01 09:00\./);
  assert.match(w.host.innerHTML, /<a class="wz-cta-lg" href="\/my-requests">Volver a Mis turnos<\/a>/);
});

test('los horarios no cargaron: no dice que no hay lugar, ofrece probar de nuevo', () => {
  const w = wizard(200, {}, APROBADA);
  w.c.window.location.pathname = '/service/svc/book';
  w.c.window.location.search = '?slots=1&change=77';
  w.c.sinHorariosCambio(true);
  assert.match(w.host.innerHTML, /No pudimos cargar los horarios\. Tu turno sigue como estaba\./);
  assert.doesNotMatch(w.host.innerHTML, /No hay otro horario/);
  assert.match(w.host.innerHTML, /href="\/service\/svc\/book\?slots=1&change=77">Probar de nuevo<\/a>/);
});

for (const [status, error] of [[409, 'no_reprogramable'], [400, 'turno_pasado'], [404, 'not_found'], [401, '']]) {
  test(`el turno ya no se puede mover (${status} ${error}): vuelve a Mis turnos sin reintento`, async () => {
    const w = wizard(status, {error}, APROBADA);
    w.c.stepCambio();
    w.clicks.send();
    await flush(); await flush();
    assert.deepEqual(w.calls.assign, ['/my-requests']);
    assert.equal(w.calls.liberar, 1, 'la reserva del horario nuevo se suelta');
    assert.equal(w.calls.horario, 0);
    assert.equal(w.calls.stored.st_turno_cambiado, undefined);
  });
}

test('Mis turnos: «Cambiar día» es un enlace al selector de ese turno, antes de cancelar', () => {
  // The real card (static/platform/appointment-card.mjs) draws the link.
  const Card = card({dates: null});
  const html = it => Card.cardHtml(it, {idx: 0});
  const cambiar = it => (/<a class="req-btn" data-cambiar href="[^"]*">[^]*?<\/a>/.exec(html(it)) || [''])[0];
  const aprobada = {id: 9, estado: 'aprobada', servicio_id: 'svc', turno_dt: '2026-12-01T09:00:00', turno_pasado: false};
  const pendiente = {id: 9, estado: 'pendiente', servicio_id: 'svc'};
  assert.equal(cambiar({...aprobada, turno_pasado: true}), '', 'ya pasó');
  assert.equal(cambiar({...aprobada, hsi_imported: true}), '', 'un turno que vino de HSI no se mueve desde acá');
  assert.match(cambiar({...aprobada, servicio_id: 'eco abdominal'}),
    /^<a class="req-btn" data-cambiar href="\/service\/eco%20abdominal\/book\?slots=1&change=9">(?:<span[^>]*><\/span>)?Cambiar día u hora<\/a>$/);
  assert.equal(cambiar({...pendiente, turno_pedido: '2026-12-01T09:00:00'}).includes('change=9'), true);
  assert.equal(cambiar(pendiente), '', 'sin día no hay qué cambiar');
  // aprobado y en espera, y cambiar va antes que cancelar
  for (const it of [aprobada, {...pendiente, turno_pedido: '2026-12-01T09:00:00'}]) {
    const h = html(it);
    assert.ok(h.indexOf('data-cambiar') >= 0 && h.indexOf('data-cambiar') < h.indexOf('data-cancel'), it.estado);
  }
});

test('the wizard subtitle reads in the main text colour, one step gap above the card', () => {
  const css = readFileSync(new URL('../app/patient_web/site_shell.py', import.meta.url), 'utf8');
  const rules = css.split('\n').filter(l => l.trim().startsWith('.svc-sub{') && l.includes('color:'));
  assert.ok(rules.length >= 2);
  for (const rule of rules) assert.match(rule, /color:var\(--text\);/, 'never the grey of a caption');
  assert.ok(css.includes('.svc-sub:not(:empty)+#svc-form-host>.sec:first-child{margin-top:0;}'));
});
