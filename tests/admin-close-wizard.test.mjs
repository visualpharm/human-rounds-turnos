// The closing wizard (static/platform/admin-close-wizard.mjs): what it sends to the one group
// reschedule, and what each step shows. The render functions are pure, so they run here as shipped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import * as Wizard from '../static/platform/admin-close-wizard.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE = readFileSync(join(ROOT, 'static/platform/admin-close-wizard.mjs'), 'utf8');

const slot = (dia, hora, extra) => Object.assign({ servicio_id: 'cardiologia', servicio: 'Cardiología', centro_slug: 'hospital',
  centro: 'Hospital', medico: 'Ana Ruiz', dia, hora, nivel: 1, lejos: false }, extra || {});
const turno = (id, extra) => Object.assign({ id, paciente: 'PEREZ JUAN', servicio: 'Cardiología', medico: 'Ana Ruiz', medico_id: 'ana-ruiz',
  centro: 'Hospital', dia: '2026-12-01', hora: '09:00', en_hsi: false, nuevo: null, opciones: [], conflicto: null }, extra || {});

function proposal() {
  const otroCentro = [slot('2026-12-03', '10:00', { centro: 'CAPS Norte', centro_slug: 'caps-norte', medico: 'Luis Paz' }),
    slot('2026-12-04', '10:20', { centro: 'CAPS Norte', centro_slug: 'caps-norte', medico: 'Luis Paz' })];
  return { total: 3, sin_lugar: 1, conflictos: 2, turnos: [
    turno('a1', { nuevo: slot('2026-12-02', '09:00'), opciones: [slot('2026-12-02', '09:00')] }),
    turno('b2', { hora: '09:20', nuevo: otroCentro[0], opciones: otroCentro, conflicto: 'otro_centro' }),
    turno('c3', { hora: '09:40', conflicto: 'sin_lugar', en_hsi: true }),
  ] };
}

test('a whole-day closure is one date, a period is a range, hours are a block', () => {
  assert.deepEqual(Wizard.closureOf({ modo: 'dia', desde: '2026-12-01', hasta: '2026-12-01', motivo: 'enfermedad' }),
    { tipo: 'cerrado', fecha: '2026-12-01', motivo: 'Enfermedad' });
  assert.deepEqual(Wizard.closureOf({ modo: 'dia', desde: '2026-12-01', hasta: '2026-12-05', motivo: 'vacaciones' }),
    { tipo: 'cerrado', desde_fecha: '2026-12-01', hasta_fecha: '2026-12-05', motivo: 'Vacaciones' });
  assert.deepEqual(Wizard.closureOf({ modo: 'horas', desde: '2026-12-01', hora_desde: '09:00', hora_hasta: '11:00', motivo: 'otro' }),
    { tipo: 'bloqueado', fecha: '2026-12-01', desde: '09:00', hasta: '11:00', motivo: 'Otro' });
});

test('a closure with no date, a backwards period or backwards hours is named, not sent', () => {
  assert.ok(Wizard.closureOf({ modo: 'dia' }).error);
  assert.ok(Wizard.closureOf({ modo: 'dia', desde: '2026-12-05', hasta: '2026-12-01' }).error);
  assert.ok(Wizard.closureOf({ modo: 'horas', desde: '2026-12-01', hora_desde: '11:00', hora_hasta: '09:00' }).error);
});

test('by default every turno with a place moves and the one with no room waits', () => {
  const prop = proposal();
  const choices = Wizard.defaultChoices(prop);
  assert.deepEqual(choices, { b2: 'o0', c3: 'despues' });
  assert.deepEqual(Wizard.movimientos(prop, choices), [
    { id: 'a1', accion: 'mover', servicio_id: 'cardiologia', medico: 'Ana Ruiz', dia: '2026-12-02', hora: '09:00' },
    { id: 'b2', accion: 'mover', servicio_id: 'cardiologia', medico: 'Luis Paz', dia: '2026-12-03', hora: '10:00' },
  ]);
  assert.deepEqual(Wizard.tally(prop, choices), { mover: 2, cancelar: 0, dejar: 0, despues: 1 });
});

test('a conflict solved in its row travels in the same confirmation', () => {
  const prop = proposal();
  const moves = Wizard.movimientos(prop, { b2: 'o1', c3: 'cancelar' });
  assert.deepEqual(moves[1], { id: 'b2', accion: 'mover', servicio_id: 'cardiologia', medico: 'Luis Paz', dia: '2026-12-04', hora: '10:20' });
  assert.deepEqual(moves[2], { id: 'c3', accion: 'cancelar' });
  assert.deepEqual(Wizard.movimientos(prop, { b2: 'dejar', c3: 'despues' })[1], { id: 'b2', accion: 'dejar' });
  assert.deepEqual(Wizard.tally(prop, { b2: 'dejar', c3: 'cancelar' }), { mover: 1, cancelar: 1, dejar: 1, despues: 0 });
});

test('the distribution lists every turno, names a doctor or center only when it changes, as was → now', () => {
  const html = Wizard.listaHtml(proposal());
  assert.equal(html.split('<tr>').length - 1, 4);                       // the head and three turnos
  // Usability 2026-11-26: the new name alone read as «the same doctor».
  assert.match(html, /Ana Ruiz → Luis Paz, Hospital → CAPS Norte/);
  assert.equal(html.split('Ana Ruiz').length - 1, 1);                   // a turno that stays with her names nobody
  assert.equal(Wizard.placeChange(turno('x'), slot('2026-12-02', '09:00')), '');
  assert.equal(Wizard.placeChange(turno('x', { medico: '' }), slot('2026-12-02', '09:00')), 'Ana Ruiz');
  assert.match(html, /Sin lugar con su médico \(cargado en HSI\)/);
  assert.match(html, /data-cw="conflictos">Resolver 2 conflictos</);
  assert.doesNotMatch(html, /data-cw="confirmar"/);
});

test('with no conflict the distribution is confirmed with one press that names the outcome', () => {
  const prop = proposal();
  prop.turnos = prop.turnos.slice(0, 1);
  const html = Wizard.listaHtml(prop);
  assert.match(html, /data-cw="confirmar">Mover 1 turno</);
  assert.equal(Wizard.titleOf('lista', prop), '1 turno para reprogramar');
});

test('opened from one center of a doctor, the title names that center until every center is asked for', () => {
  const opts = { nombre: 'Ana Prueba', centro: 'CAPS Ostende' };
  assert.equal(Wizard.titleOf('cierre', null, opts, { todos: false }), 'Cerrar días de Ana Prueba en CAPS Ostende');
  assert.equal(Wizard.titleOf('cierre', null, opts, { todos: true }), 'Cerrar días de Ana Prueba');
  assert.equal(Wizard.titleOf('cierre', null, { nombre: 'Ana Prueba' }, { todos: false }), 'Cerrar días de Ana Prueba');
});

test('turnos the new hours left outside are named so in the title; a mixed list keeps the usual one', () => {
  const prop = proposal();
  prop.turnos.forEach((t) => { t.causa = 'horario'; });
  assert.equal(Wizard.titleOf('lista', prop), '3 turnos quedan fuera del nuevo horario');
  prop.turnos[0].causa = 'cierre';
  assert.equal(Wizard.titleOf('lista', prop), '3 turnos para reprogramar');
});

test('each conflict offers the nearest places, cancelling, an overbooking and later', () => {
  const prop = proposal();
  const html = Wizard.conflictosHtml(prop, Wizard.defaultChoices(prop));
  assert.equal(html.split('data-cw-choice=').length - 1, 2);
  assert.match(html, /<option value="o0" selected>/);
  assert.match(html, /<option value="o1">/);
  assert.match(html, /<option value="cancelar">Cancelar y avisar</);
  assert.match(html, /<option value="dejar">Atender igual, como sobreturno</);
  assert.match(html, /<option value="despues" selected>Decidir después</);
  assert.match(html, /2 se mueven, 1 queda en Pendientes/);
  assert.match(html, /data-cw="confirmar">Mover 2 turnos</);
});

// Usability 2026-11-26 (participant 11): the desk did not press «Mover N y avisar» blind. Before the
// button: where each notice goes, who gets none, and the message itself as the server builds it.
function notifiedProposal() {
  const prop = proposal();
  prop.turnos = [
    turno('a1', { nuevo: slot('2026-12-02', '09:00'), avisos: ['email'] }),
    turno('a2', { paciente: 'GOMEZ ANA', hora: '09:20', nuevo: slot('2026-12-02', '09:20'), avisos: ['email', 'whatsapp'] }),
    turno('a3', { paciente: 'DIAZ LUIS', hora: '09:40', nuevo: slot('2026-12-02', '09:40'), avisos: [], telefono: '2254 51-1234' }),
    turno('a4', { paciente: 'SOSA MARTA', hora: '10:00', nuevo: slot('2026-12-02', '10:00'), avisos: [], dni: '30111222' }),
  ];
  prop.muestras = [
    { id: 'a1', accion: 'mover', servicio_id: 'cardiologia', medico: 'Ana Ruiz', dia: '2026-12-02', hora: '09:00',
      paciente: 'Juan', antes: 'martes 1 de diciembre, 09:00', despues: 'miércoles 2 de diciembre, 09:00',
      subject: 'Tu turno cambió de horario', text: 'Hola Juan,\nTu turno pasó al miércoles 2 de diciembre, 09:00.', whatsapp: 'Tu turno pasó al miércoles.' },
    { id: 'a1', accion: 'cancelar', paciente: 'Juan', antes: 'martes 1 de diciembre, 09:00',
      subject: 'Tu turno fue cancelado', text: 'Hola Juan,\nCancelamos tu turno.', whatsapp: 'Cancelamos tu turno.' },
  ];
  return prop;
}

test('before the button: by which channel each patient hears, and whom to call', () => {
  const html = Wizard.listaHtml(notifiedProposal());
  assert.match(html, /Aviso por email a 2 pacientes y por WhatsApp a 1 paciente\./);
  // Round 5 (2026-11-27): «llamar» carries the number; whoever has none is a record to complete.
  assert.match(html, /Sin aviso, llamar: <span class="cw-callee"><b>D[Ii][Aa][Zz] L[Uu][Ii][Ss]<\/b> <a href="tel:[^"]*2254[^"]*">[^<]*51-?1234<\/a><\/span>/);
  assert.match(html, /Sin teléfono, cargá un contacto en su ficha: <a href="\/admin\/pacientes\?patient=30111222" target="_blank" rel="noopener">S[Oo][Ss][Aa] M[Aa][Rr][Tt][Aa]<\/a>/);
  assert.doesNotMatch(html, /llamar:[^<]*<[^>]*>[^<]*S[Oo][Ss][Aa]/);
  assert.ok(html.indexOf('cw-notice') < html.indexOf('data-cw="confirmar"'));
});

test('the message sample folds open with the old and new date, and WhatsApp only when it goes', () => {
  const prop = notifiedProposal();
  const html = Wizard.listaHtml(prop);
  assert.match(html, /<details class="cw-sample" data-cw-sample="mover"><summary>Ver el mensaje<\/summary>/);
  assert.match(html, /martes 1 de diciembre, 09:00 → miércoles 2 de diciembre, 09:00/);
  assert.match(html, /Tu turno cambió de horario/);
  assert.match(html, /Hola Juan,\nTu turno pasó/);
  assert.match(html, /Tu turno pasó al miércoles\./);
  prop.turnos.forEach((t) => { t.avisos = (t.avisos || []).filter((c) => c !== 'whatsapp'); });
  assert.doesNotMatch(Wizard.listaHtml(prop), /Por WhatsApp|Tu turno pasó al miércoles\./);
});

// Round 5 (2026-11-27, J1): with «Cancelar» chosen the preview showed the confirmation of the move.
test('the sample is the message of what the desk chose: the cancellation, or the move to that very option', () => {
  const prop = proposal();
  const [o0, o1] = prop.turnos[1].opciones;
  prop.turnos[0].avisos = [];
  prop.turnos[1].avisos = ['email'];
  const move = (o, text) => ({ id: 'b2', accion: 'mover', servicio_id: o.servicio_id, medico: o.medico, dia: o.dia, hora: o.hora,
    antes: 'martes 1, 09:20', despues: text, subject: 'Cambió', text: 'Pasó al ' + text });
  prop.muestras = [move(o0, 'jueves 3, 10:00'), move(o1, 'viernes 4, 10:20'),
    { id: 'b2', accion: 'cancelar', antes: 'martes 1, 09:20', subject: 'Tu turno fue cancelado', text: 'Cancelamos tu turno.' }];
  assert.equal(Wizard.sampleFor(prop, { b2: 'o0', c3: 'despues' }).despues, 'jueves 3, 10:00');
  assert.equal(Wizard.sampleFor(prop, { b2: 'o1', c3: 'despues' }).despues, 'viernes 4, 10:20');
  const cancel = Wizard.sampleHtml(prop, { b2: 'cancelar', c3: 'despues' });
  assert.match(cancel, /data-cw-sample="cancelar"/);
  assert.match(cancel, /se cancela el turno del martes 1, 09:20/);
  assert.match(cancel, /Cancelamos tu turno\./);
  assert.doesNotMatch(cancel, /Pasó al|→/);
  // Nothing the desk chose has a sample (it waits, or stays as an extra): no preview of another message.
  assert.equal(Wizard.sampleHtml(prop, { b2: 'dejar', c3: 'despues' }), '');
  assert.equal(Wizard.sampleFor(prop, { b2: 'despues', c3: 'despues' }), null);
  // A confirmation that moves one and cancels another sends two kinds of message: both are shown, the
  // move first. Of two cancellations the preview is of the patient a notice reaches.
  prop.muestras.unshift({ id: 'c3', accion: 'cancelar', antes: 'martes 1, 09:40', subject: 'Tu turno fue cancelado', text: 'Sin aviso.' });
  assert.deepEqual(Wizard.samplesFor(prop, { b2: 'cancelar', c3: 'cancelar' }).map((m) => m.text), ['Cancelamos tu turno.']);
  // A cancellation no notice carries has no preview: nobody gets that message.
  assert.deepEqual(Wizard.samplesFor(prop, { b2: 'o1', c3: 'cancelar' }).map((m) => m.accion), ['mover']);
  assert.equal(Wizard.sampleHtml(prop, { b2: 'despues', c3: 'cancelar' }), '');
  prop.turnos[2].avisos = ['email'];
  const both = Wizard.sampleHtml(prop, { b2: 'o1', c3: 'cancelar' });
  assert.match(both, /data-cw-sample="mover cancelar"/);
  assert.ok(both.indexOf('Pasó al viernes 4, 10:20') < both.indexOf('Sin aviso.'));
  assert.equal(both.split('<summary>').length - 1, 1);
});

// Code review of round 5: the split «call / complete the record / neither» is per person, not per turno.
test('a number on any turno of a person is that person\'s number, and each group has its own title', () => {
  const prop = proposal();
  prop.turnos = [
    turno('p1', { paciente: 'DIAZ LUIS', dni: '20111222', nuevo: slot('2026-12-02', '09:00'), avisos: [], telefono: null }),
    turno('p2', { paciente: 'DIAZ LUIS', dni: '20111222', hora: '09:20', nuevo: slot('2026-12-02', '09:20'), avisos: [], telefono: '2254 51-1234' }),
    turno('p3', { paciente: 'SOSA MARTA', dni: '30111222', hora: '09:40', nuevo: slot('2026-12-02', '09:40'), avisos: [], telefono: null }),
    turno('p4', { paciente: 'VEGA INES', hora: '10:00', nuevo: slot('2026-12-02', '10:00'), avisos: [], telefono: null }),
  ];
  const before = Wizard.channelsHtml(prop, {});
  assert.equal(before.split('class="cw-callee"').length - 1, 1);
  assert.match(before, /Sin teléfono, cargá un contacto en su ficha: <a href="\/admin\/pacientes\?patient=30111222"[^>]*>[^<]*<\/a><\/p>/);
  assert.match(before, /Sin aviso ni teléfono: <b>V[Ee][Gg][Aa] I[Nn][Ee][Ss]<\/b>/);
  assert.doesNotMatch(before, /patient=20111222/);
  // The channel line counts people too: two turnos of one patient are one patient told.
  prop.turnos.push(turno('p5', { paciente: 'RUIZ EVA', hora: '10:20', nuevo: slot('2026-12-02', '10:20'), avisos: ['email'] }),
    turno('p6', { paciente: 'RUIZ EVA', hora: '10:40', nuevo: slot('2026-12-02', '10:40'), avisos: ['email'] }));
  assert.match(Wizard.channelsHtml(prop, {}), /Aviso por email a 1 paciente\./);
  const done = { resultados: prop.turnos.map((t) => ({ id: t.id, estado: 'movido' })) };
  assert.match(Wizard.avisadosHtml(done, prop, {}), /Se avisó por email a 1 paciente\./);
  const after = Wizard.avisadosHtml(done, prop, {});
  assert.match(after, /Sin aviso: llamar a 1 paciente</);
  assert.match(after, /1 paciente sin teléfono: cargale un contacto en su ficha</);
  assert.match(after, /1 paciente sin aviso ni teléfono</);
  // Both turnos of the person to call are listed, each with the number.
  assert.equal(after.split('<td class="cw-tel"><a href="tel:').length - 1, 2);
  assert.equal(after.split('<table').length - 1, 3);
});

test('the WhatsApp line of the shell sits with the notice; nothing is said when nobody is notified', () => {
  const prop = notifiedProposal();
  const html = Wizard.noticeHtml(prop, {}, '<p class="adm-wa-notice">x</p>');
  assert.ok(html.indexOf('cw-avisos') < html.indexOf('adm-wa-notice'));
  assert.ok(html.indexOf('adm-wa-notice') < html.indexOf('cw-sample'));
  assert.doesNotMatch(Wizard.noticeHtml(prop, {}, ''), /adm-wa-notice/);
  // The wizard takes the line from the shell's one fragment, not a copy of its own.
  assert.match(SOURCE, /sanaWaNotice\(\)/);
  const quiet = proposal();
  quiet.turnos = quiet.turnos.slice(2);                                 // only «decidir después»
  assert.equal(Wizard.noticeHtml(quiet, { c3: 'despues' }, '<p class="adm-wa-notice">x</p>'), '');
  // With conflicts first, the notice waits for the step whose button sends.
  assert.doesNotMatch(Wizard.listaHtml(proposal()), /cw-notice/);
  assert.match(Wizard.conflictosHtml(proposal(), Wizard.defaultChoices(proposal())), /cw-notice/);
});

test('nothing to send leaves the confirmation disabled', () => {
  const prop = proposal();
  prop.turnos = prop.turnos.slice(2);
  assert.match(Wizard.conflictosHtml(prop, { c3: 'despues' }), /data-cw="confirmar" disabled>/);
});

test('the outcome counts as phrases and says what still waits', () => {
  const html = Wizard.resultadoHtml({ movidos: 2, cancelados: 1, dejados: 0,
    resultados: [{ id: 'x', estado: 'error' }] }, 1);
  assert.match(html, /2 turnos movidos/);
  assert.match(html, /1 turno cancelado/);
  assert.match(html, /1 no se pudo mover/);
  assert.match(html, /2 siguen en Pendientes\./);
  assert.doesNotMatch(html, /sobreturno/);
  // Nothing is said about notices the wizard cannot account for.
  assert.doesNotMatch(html, /avisad|Se avisó|llamar/);
});

// Usability round 4 (2026-11-27): the last step said «Los pacientes ya fueron avisados» over patients no
// notice reached, and the desk called nobody. It names the channel of those who heard and lists the rest.
function finishedProposal() {
  const prop = proposal();
  prop.turnos = [
    turno('m1', { nuevo: slot('2026-12-02', '09:00'), avisos: ['email'] }),
    turno('m2', { paciente: 'GOMEZ ANA', nuevo: slot('2026-12-02', '09:20'), avisos: ['email'] }),
    turno('m3', { paciente: 'RUIZ EVA', nuevo: slot('2026-12-02', '09:40'), avisos: ['email', 'whatsapp'] }),
    turno('s1', { paciente: 'DIAZ LUIS', nuevo: slot('2026-12-03', '10:00', { centro: 'CAPS Norte', centro_slug: 'caps-norte' }),
      avisos: [], telefono: '2254 51-1234' }),
    turno('s2', { paciente: 'SOSA MARTA', conflicto: 'sin_lugar', avisos: [], telefono: null, dni: '30111222' }),
    turno('e1', { paciente: 'LOPEZ JOSE', nuevo: slot('2026-12-02', '11:00'), avisos: [], telefono: '2254 40-0000' }),
    turno('d1', { paciente: 'VEGA INES', conflicto: 'sin_lugar', avisos: [], telefono: '2254 41-1111' }),
  ];
  return prop;
}
const finished = { movidos: 4, cancelados: 1, dejados: 0, resultados: [
  { id: 'm1', estado: 'movido' }, { id: 'm2', estado: 'movido' }, { id: 'm3', estado: 'movido' },
  { id: 's1', estado: 'movido' }, { id: 's2', estado: 'cancelado' }, { id: 'e1', estado: 'error' }] };

test('the outcome says by which channel the notice went and lists whom to call', () => {
  const html = Wizard.resultadoHtml(finished, 1, finishedProposal(), { s2: 'cancelar', d1: 'despues' });
  // 3 heard by email, 1 of them also by WhatsApp, 2 to call: three different numbers on purpose.
  assert.match(html, /Se avisó por email a 3 pacientes y por WhatsApp a 1 paciente\./);
  // Round 5 (2026-11-27): «llamar» counts only who has a number; the other is a record to complete.
  assert.match(html, /<h3 class="cw-call-title">Sin aviso: llamar a 1 paciente<\/h3>/);
  assert.match(html, /<h3 class="cw-call-title cw-nocontact-title">1 paciente sin teléfono: cargale un contacto en su ficha<\/h3>/);
  assert.doesNotMatch(html, /ya fueron avisados|ya fue avisado/);
  const call = html.slice(html.indexOf('cw-call-title'));
  assert.equal(call.split('<tr><td class="cw-who').length - 1, 2);
  // Moved: the phone as a link, the new day and hour, and the centre when it changed.
  assert.match(call, /D[Ii][Aa][Zz] L[Uu][Ii][Ss]/);
  assert.match(call, /<a href="tel:[^"]*2254[^"]*">[^<]*51-?1234<\/a>/);
  assert.match(call, /<b>[^<]*3[^<]*10:00[^<]*<\/b> Hospital → CAPS Norte</);
  // Cancelled with no phone on file: the name opens the record, and nothing says «llamar» by it. A
  // list of cancellations only names the turno that is gone, never «Cancelado» row after row.
  assert.match(call, /<th scope="col" class="cnt-th">Turno cancelado<\/th>/);
  assert.match(call, /<td class="cw-who cw-nocontact"><a href="\/admin\/pacientes\?patient=30111222" target="_blank" rel="noopener">S[Oo][Ss][Aa] M[Aa][Rr][Tt][Aa]<\/a><\/td><td class="cw-new">[^<]*\d\d:\d\d</);
  assert.doesNotMatch(call, />Cancelado</);
  // One person with two turnos is named once in the line before the button.
  const twice = finishedProposal();
  twice.turnos.push(turno('s3', { paciente: 'DIAZ LUIS', nuevo: slot('2026-12-03', '10:20'), avisos: [], telefono: '2254 51-1234' }));
  assert.equal(Wizard.channelsHtml(twice, {}).split('class="cw-callee"').length - 1,
    Wizard.channelsHtml(finishedProposal(), {}).split('class="cw-callee"').length - 1);
  // A turno that failed or was left for later was told nothing and is not in the list.
  assert.doesNotMatch(call, /LOPEZ|Lopez|VEGA|Vega/);
});

test('with everyone reached there is no list, with nobody reached no channel line', () => {
  const prop = finishedProposal();
  prop.turnos = prop.turnos.slice(0, 3);
  const all = Wizard.avisadosHtml(finished, prop, {});
  assert.match(all, /Se avisó por email a 3 pacientes/);
  assert.doesNotMatch(all, /cw-call-title|<table/);
  const none = finishedProposal();
  none.turnos = none.turnos.slice(3, 5);
  const html = Wizard.avisadosHtml(finished, none, { s2: 'cancelar' });
  assert.doesNotMatch(html, /Se avisó/);
  assert.match(html, /Sin aviso: llamar a 1 paciente</);
  assert.match(html, /1 paciente sin teléfono: cargale un contacto en su ficha/);
  assert.equal(Wizard.avisadosHtml({ resultados: [] }, none, {}), '');
  // A turno the desk made with only a name has no record: nothing promises one.
  none.turnos[1].dni = null;
  const bare = Wizard.avisadosHtml(finished, none, { s2: 'cancelar' });
  assert.match(bare, /1 paciente sin aviso ni teléfono</);
  assert.doesNotMatch(bare, /ficha|admin\/pacientes/);
});

test('the button that sends promises a notice only when one goes', () => {
  const quiet = finishedProposal();
  quiet.turnos = quiet.turnos.slice(3, 4);
  assert.match(Wizard.listaHtml(quiet), /data-cw="confirmar">Mover 1 turno</);
  const told = finishedProposal();
  told.turnos = told.turnos.slice(0, 2);
  assert.match(Wizard.listaHtml(told), /data-cw="confirmar">Mover 2 y avisar a los pacientes</);
});

test('the closing button names what it closes', () => {
  assert.equal(Wizard.closeLabel({ modo: 'dia', desde: '2026-12-01', hasta: '2026-12-01' }), 'Cerrar el día');
  assert.equal(Wizard.closeLabel({ modo: 'dia', desde: '2026-12-01', hasta: '2026-12-05' }), 'Cerrar 5 días');
  assert.equal(Wizard.closeLabel({ modo: 'dia' }), 'Cerrar el día');
  assert.equal(Wizard.closeLabel({ modo: 'dia', desde: '2026-12-05', hasta: '2026-12-01' }), 'Cerrar el día');
  assert.equal(Wizard.closeLabel({ modo: 'horas', desde: '2026-12-01' }), 'Cerrar ese horario');
  const html = Wizard.cierreHtml({ modo: 'dia', desde: '2026-12-01', hasta: '2026-12-03' }, {});
  assert.match(html, /data-cw="cerrar">Cerrar 3 días</);
  assert.doesNotMatch(html, />Cerrar</);
});

test('a finished move tells the open screen, which reads its calendar and counts again', () => {
  assert.equal(Wizard.MOVED_EVENT, 'sana:turnos-movidos');
  const confirmar = SOURCE.slice(SOURCE.indexOf('async function confirmar'), SOURCE.indexOf('dlg.addEventListener("click"'));
  assert.match(confirmar, /document\.dispatchEvent\(new CustomEvent\(MOVED_EVENT/);
  for (const file of ['static/platform/admin-content.mjs', 'static/root/admin-app.js', 'static/platform/admin-pendientes.mjs']) {
    assert.match(readFileSync(join(ROOT, file), 'utf8'), /addEventListener\(['"]sana:turnos-movidos['"]/, file);
  }
});

test('the pending count has one place: the strip keeps quiet while the state filter shows «Pendientes (N)»', () => {
  const src = readFileSync(join(ROOT, 'static/platform/admin-pendientes.mjs'), 'utf8');
  const says = src.slice(src.indexOf('function filterSaysPending'), src.indexOf('function render'));
  assert.match(says, /getElementById\("f-estado"\)/);
  // Whatever shows the filter (on screen, behind the phone's funnel, pruned for a doctor): the
  // list below is the pending requests, and nothing counts them above it.
  assert.match(says, /return !!sel && sel\.value === "pendiente";/);
  assert.doesNotMatch(says, /getClientRects/);
  const render = src.slice(src.indexOf('function render'), src.indexOf('let opening'));
  assert.match(render, /filterSaid = filterSaysPending\(\);\n  const confirmar = filterSaid \? 0 : porConfirmar;/);
  assert.match(render, /strip\.hidden = !bandSettled\(\) \|\| !\(confirmar \|\| reprog\)/);
  // The filter shows or folds after the events that announce it: the answer is read again once the
  // screen's handlers ran, and the strip is redrawn only when it changed.
  assert.match(says, /if \(filterSaysPending\(\) !== filterSaid\) render\(\);/);
  for (const ev of ['change', 'click']) assert.ok(src.includes('document.addEventListener("' + ev + '", recheckFilter)'), ev);
  assert.match(src, /sana:pendientes[^\n]*render\(\); recheckFilter\(\);/);
});

test('the closing step asks for one reason from a list and, with several centers, where', () => {
  const html = Wizard.cierreHtml({ modo: 'dia', motivo: 'licencia' }, { variosCentros: true });
  assert.equal(html.split('<option').length - 1, Wizard.reasons().length);
  assert.match(html, /<option value="licencia" selected>/);
  assert.match(html, /name="cw-todos" checked/);
  assert.match(html, /name="cw-hasta"/);
  const horas = Wizard.cierreHtml({ modo: 'horas' }, {});
  assert.match(horas, /name="cw-hora-desde"/);
  assert.doesNotMatch(horas, /name="cw-todos"|name="cw-hasta"/);
});

test('one press confirms once: the wizard is busy and its button disabled while the request runs', () => {
  const confirmar = SOURCE.slice(SOURCE.indexOf('async function confirmar'), SOURCE.indexOf('dlg.addEventListener("click"'));
  assert.match(confirmar, /if \(state\.busy\) return;/);
  assert.match(confirmar, /state\.busy = true; button\.disabled = true;/);
  // There is one way of moving a turno: the group reschedule.
  assert.equal(SOURCE.split('fetch(').length - 1, 2);
  assert.match(SOURCE, /const API = "\/api\/admin\/requests\/group-reschedule";/);
});
