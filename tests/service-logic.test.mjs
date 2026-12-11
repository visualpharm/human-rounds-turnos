// The pure logic of the service page's wizard (app/modules/turnos/service-logic.mjs), run as
// the real module: names, preparation matching, the moved turno's grid, the booking limit and
// the hold notice. Values, not calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../app/modules/turnos/service-logic.mjs';

const T = (_k, vars, fb) => String(fb).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : '{' + k + '}'));

test('text helpers fold accents, escape and split names', () => {
  assert.equal(L.esc('<a href="x">&'), '&lt;a href=&quot;x&quot;&gt;&amp;');
  assert.equal(L.esc(null), '');
  assert.equal(L.normTxt('Ecografía ÑANDÚ'), 'ecografia nandu');
  assert.equal(L.mismoNombre(' José ', 'jose'), true);
  assert.equal(L.mismoNombre('', ''), false);
  assert.equal(L.mismaPersona('Ana', 'ANA'), true);
  assert.equal(L.mismaPersona('', ''), false);
  assert.deepEqual(L.splitNombre('PEREZ, Juan Carlos'), { apellido: 'PEREZ', nombre: 'Juan Carlos' });
  assert.deepEqual(L.splitNombre('Juan Perez Gomez'), { nombre: 'Juan', apellido: 'Perez Gomez' });
  assert.deepEqual(L.splitNombre('Juan'), { nombre: 'Juan', apellido: '' });
  assert.deepEqual(L.splitNombre(''), { nombre: '', apellido: '' });
  assert.equal(L.normPhone(' +54 (2254) 12-3456 '), '+54225412' + '3456');
  assert.equal(L.normPhone('2254 12-3456'), '225412' + '3456');
  assert.equal(L.normPhone(''), '');
  assert.equal(L.personName({ nombre: 'Ana', apellido: 'Paz' }), 'Ana Paz');
  assert.equal(L.personName({ nombre: '', apellido: 'Paz' }), 'Paz');
});

test('age range and species of a service', () => {
  assert.equal(L.ageSignature({ edad: { min: 0, max: 14 } }), '0:14');
  assert.equal(L.ageSignature({ edad: { min: 18 } }), '18:');
  assert.equal(L.ageSignature({}), ':');
  assert.equal(L.conLimiteDeEdad({ edad: { max: 14 } }), true);
  assert.equal(L.conLimiteDeEdad({ edad: {} }), false);
  assert.equal(L.conLimiteDeEdad(null), false);
  assert.equal(L.especieDelServicio({ especie: 'Gato' }), 'gato');
  assert.equal(L.especieDelServicio({ especie: 'perro' }), 'perro');
  assert.equal(L.especieDelServicio({ especie: 'loro' }), '');
  assert.equal(L.especieDelServicio(null), '');
});

test('the hold notice speaks seconds in letters and only in the last minute', () => {
  assert.equal(L.enLetras(1), 'un');
  assert.equal(L.enLetras(21), 'veintiún');
  assert.equal(L.enLetras(30), 'treinta');
  assert.equal(L.enLetras(45), 'cuarenta y cinco');
  assert.equal(L.enLetras(60), 'sesenta');
  assert.equal(L.segundosTexto(1), 'un segundo');
  assert.equal(L.segundosTexto(59), 'cincuenta y nueve segundos');
  const wiz = { holdHasta: 100000, slotDia: '2026-12-07', slotHora: '09:00' };
  assert.equal(L.holdRestante(wiz, 70000), 30);
  assert.equal(L.holdRestante(wiz, 200000), 0);
  assert.equal(L.holdRestante({ holdHasta: 1, slotDia: '', slotHora: '' }, 0), null);
  assert.equal(L.holdAvisoTexto(null, T), '');
  assert.equal(L.holdAvisoTexto(61, T), '');
  assert.equal(L.holdAvisoTexto(30, T), 'Te guardamos el horario treinta segundos más');
  assert.match(L.holdAvisoTexto(0, T), /Se venció la reserva/);
});

const PREP = [
  { id: 'eco', match: ['ecografia'], nombre: 'Ecografía' },
  { id: 'ecoabd', match: ['ecografia abdominal'], nombre: 'Ecografía abdominal' },
  { id: 'tac', match: ['tac'], nombre: 'TAC' },
  { id: 'vet', match: ['ecografia'], animales: true, nombre: 'Eco animal' },
];

test('preparation: longest keyword wins, whole-word start, people vs animals, result pickup', () => {
  assert.equal(L.keywordIn('tac', 'rehabilitacion'), false);
  assert.equal(L.keywordIn('tac', 'una tac de torax'), true);
  assert.equal(L.keywordIn('tac', 'rehabilitacion tac'), true);   // second occurrence counts
  assert.equal(L.keywordIn('', 'x'), false);
  assert.equal(L.picksUpResults('Entrega de resultados'), true);
  assert.equal(L.picksUpResults('Retiro de su resultado'), true);
  assert.equal(L.picksUpResults('Ecografía'), false);
  assert.equal(L.matchPrep(PREP, 'Ecografía abdominal', false).id, 'ecoabd');
  assert.equal(L.matchPrep(PREP, 'Ecografía', false).id, 'eco');
  assert.equal(L.matchPrep(PREP, 'Ecografía', true).id, 'vet');
  assert.equal(L.matchPrep(PREP, 'Rehabilitación', false), null);
  assert.equal(L.matchPrep(PREP, 'Entrega de resultados de ecografía', false), null);
  assert.equal(L.matchPrep(null, 'Ecografía', false), null);
  assert.equal(L.matchPrep(PREP, '', false), null);
  assert.equal(L.prepTitle('Ecografía (tipo no especificado)'), 'Ecografía');
  assert.equal(L.prepTitle('Estudio (sin especificar)'), 'Estudio');
  assert.equal(L.prepTitle('Ecografía (abdominal)'), 'Ecografía (abdominal)');
  assert.equal(L.prepTitle(null), '');
});

test('preparation: the document beats the service page, results pickup has none', () => {
  const wiz = { ai: { campos: { especialidad: { valor: 'TAC de torax' } } } };
  assert.equal(L.prepFor(PREP, wiz, { nombre: 'Ecografía' }, false).id, 'tac');
  assert.equal(L.prepFor(PREP, {}, { nombre: 'Ecografía' }, false).id, 'eco');
  assert.equal(L.prepFor(PREP, wiz, { nombre: 'Entrega de resultados' }, false), null);
  assert.equal(L.prepFor(PREP, wiz, { nombre: 'Ecografía' }, true).id, 'vet');
});

test('agenda request: deadline, one retry, 4xx is an answer', async () => {
  await assert.rejects(L.conPlazo(new Promise(() => {}), 5, () => { throw new Error('abort'); }), /timeout 5/);
  assert.equal(await L.conPlazo(Promise.resolve(7), 50), 7);
  await assert.rejects(L.conPlazo(Promise.reject(new Error('x')), 50), /x/);
  let calls = 0;
  const pedir = async () => {
    calls++;
    return calls === 1 ? { status: 503, ok: false } : { status: 200, ok: true, json: async () => ({ medicos: [1] }) };
  };
  assert.deepEqual(await L.pedirSlots('/u', pedir, 50, 1, 50), { medicos: [1] });
  assert.equal(calls, 2);
  assert.deepEqual(await L.pedirSlots('/u', async () => ({ status: 404, ok: false }), 50, 1, 50), {});
  assert.deepEqual(await L.pedirSlots('/u', async () => ({ status: 200, ok: true, json: async () => { throw new Error('bad'); } }), 50, 1, 50), {});
  await assert.rejects(L.pedirSlots('/u', async () => { throw new Error('down'); }, 20, 1, 20), /down/);
});

test('urls and query params', () => {
  assert.equal(L.slotsUrl('a b', '', ''), '/api/service-slots/a%20b');
  assert.equal(L.slotsUrl('x', 'h1', 'Dr A'), '/api/service-slots/x?hold=h1&prefer_medico=Dr%20A');
  assert.equal(L.slotParam('?slot=2026-12-07T09%3A00&x=1'), '2026-12-07T09:00');
  assert.equal(L.slotParam('?other=1'), '');
  assert.equal(L.slotParam('?slot=%E0%A4%A'), '');
  assert.equal(L.animalParam('?animal=42&x=1'), '42');
  assert.equal(L.animalParam('?animal=abc'), '');
  assert.equal(L.misTurnosHref(12), '/my-requests?turno=12');
  assert.equal(L.misTurnosHref('x'), '/my-requests');
  assert.equal(L.misTurnosHref(0), '/my-requests');
  assert.equal(L.grillaVencida({ venceEn: 100 }, 100), true);
  assert.equal(L.grillaVencida({ venceEn: 100 }, 99), false);
  assert.equal(L.grillaVencida(null, 1), false);
});

test('server refusal that names the next free time', () => {
  assert.equal(L.avisoDelServidor({ detalle: 'lleno' }), 'lleno');
  assert.equal(L.avisoDelServidor(null), '');
  assert.deepEqual(L.avisoDelServidor({ detalle: 'Lleno. Hay lunes.', detalle_corto: 'Lleno.', proximo: { dia: 'd' }, accion: { url: '/u' } }),
    { texto: 'Lleno. Hay lunes.', corto: 'Lleno.', proximo: { dia: 'd' }, url: '/u' });
});

test('dates: friendly day, saved slot, wall time of a held turno', () => {
  const F = { diaSemana: iso => (iso === '2026-12-07' ? 'lun 7' : ''), larga: (d, h) => (h ? d + '@' + h : ''), diaFechado: () => '' };
  assert.equal(L.friendlyDia(F, '2026-12-07'), 'lun 7');
  assert.equal(L.friendlyDia(F, '2026-12-08'), '08/12');
  assert.equal(L.friendlyDia(null, '2026-12-08'), '08/12');
  assert.equal(L.friendlyDia(null, 'raro'), 'raro');
  assert.equal(L.slotGuardado(F, '2026-12-07', '09:00'), '2026-12-07@09:00');
  assert.equal(L.slotGuardado(null, '2026-12-07', '09:00'), '2026-12-07 09:00');
  assert.equal(L.slotGuardado(null, '2026-12-07', ''), '2026-12-07');
  const Dates = {
    paredInstalacion: s => ({ dia: s.slice(0, 10), hora: s.slice(11, 16) }),
    amigableSemana: (d, h) => d + ' ' + h,
  };
  assert.deepEqual(L.paredDe(Dates, { turno_dt: '2026-12-07T09:00:00-03:00' }), { dia: '2026-12-07', hora: '09:00' });
  assert.deepEqual(L.paredDe(Dates, { turno_pedido: '2026-12-08T10:30:00-03:00' }), { dia: '2026-12-08', hora: '10:30' });
  assert.deepEqual(L.paredDe(Dates, { hold: { dia: '2026-12-09', hora: '11:00' } }), { dia: '2026-12-09', hora: '11:00' });
  assert.equal(L.paredDe(Dates, {}), null);
  assert.equal(L.paredDe(null, {}), null);
  assert.equal(L.cuandoDe(Dates, { turno_dt: '2026-12-07T09:00:00-03:00' }), '2026-12-07 09:00');
  assert.equal(L.cuandoDe(Dates, {}), '');
});

test('the notice for a lost time', () => {
  assert.equal(L.perdidoAviso('', 'taken', 'Texto del servidor', T), 'Texto del servidor');
  assert.match(L.perdidoAviso('lun 7, 09:00', 'taken', '', T), /^lun 7, 09:00: otra persona acaba de tomar/);
  assert.match(L.perdidoAviso('', 'taken', '', T), /lo acaba de tomar otra persona/);
  assert.match(L.perdidoAviso('lun 7, 09:00', 'gone', '', T), /ya no está libre/);
  assert.match(L.perdidoAviso('', 'gone', '', T), /ya no está disponible/);
});

const HELD = { estado: 'aprobada', mismo_profesional: true, medico_asignado: 'Dra. Paz', medico_asignado_id: '7' };

test('«Cambiar día»: who holds the turno, which blocks are offered', () => {
  assert.equal(L.cambioFijo(HELD), true);
  assert.equal(L.cambioFijo({ estado: 'pendiente', mismo_profesional: true }), false);
  assert.equal(L.cambioFijo(null), false);
  assert.equal(L.esSuMedico(HELD, '7', 'otro'), true);
  assert.equal(L.esSuMedico(HELD, '8', 'Dra. Paz'), false);
  assert.equal(L.esSuMedico({ medico_asignado: 'Dra. Paz' }, '', 'dra. paz'), true);
  assert.equal(L.esSuMedico(null, '1', 'x'), false);
  assert.equal(L.medicoFijoDelCambio(HELD, {}), '7');
  assert.equal(L.medicoFijoDelCambio({ estado: 'pendiente' }, {}), '');
  const sinId = { estado: 'aprobada', mismo_profesional: true, medico_asignado: 'Dra. Paz' };
  assert.equal(L.medicoFijoDelCambio(sinId, { medicos: [{ medico_id: '9', medico: 'Dra. Paz' }] }), '9');
  assert.equal(L.medicoFijoDelCambio(sinId, { profesionales: [{ id: '4', nombre: 'DRA. PAZ' }] }), '4');
  assert.equal(L.medicoFijoDelCambio(sinId, { profesional_unico: { id: '5', nombre: 'Dra. Paz' } }), '5');
  assert.equal(L.medicoFijoDelCambio(sinId, null), '');

  const bloquePaz = { medico_id: '7', medico: 'Dra. Paz', turnos: [{ dia: 'd1', hora: '09:00' }] };
  const bloqueOtro = { medico_id: '8', medico: 'Dr. Gil', turnos: [{ dia: 'd1', hora: '10:00' }] };
  // not held: every block
  assert.equal(L.bloquesDelCambio({ estado: 'pendiente' }, { medicos: [bloquePaz, bloqueOtro] }, null).length, 2);
  // held: its own named block only
  assert.deepEqual(L.bloquesDelCambio(HELD, { medicos: [bloquePaz, bloqueOtro] }, null), [bloquePaz]);
  // held, nothing named is theirs: single professional of the unnamed grid
  const compartido = { turnos: [{ dia: 'd1', hora: '09:00' }, { dia: 'd1', hora: '10:00' }] };
  assert.deepEqual(L.bloquesDelCambio(HELD, { medicos: [compartido], profesional_unico: { id: '7' } }, null), [compartido]);
  assert.deepEqual(L.bloquesDelCambio(HELD, { medicos: [compartido], profesional_unico: { id: '99' } }, null), []);
  // held: several professionals, only the hours that are theirs
  const r = L.bloquesDelCambio(HELD, { medicos: [compartido], profesionales: [{ id: '7', horas: ['d1T10:00'] }, { id: '8', horas: ['d1T09:00'] }] }, null);
  assert.equal(r.length, 1);
  assert.deepEqual(r[0].turnos, [{ dia: 'd1', hora: '10:00' }]);
  assert.equal(compartido.turnos.length, 2);   // the original block is not touched
  // held: their hours are not listed, nothing is guessed
  assert.deepEqual(L.bloquesDelCambio(HELD, { medicos: [compartido], profesionales: [{ id: '7' }] }, null), []);
  assert.deepEqual(L.bloquesDelCambio(HELD, { medicos: [compartido], profesionales: [{ id: '7', horas: ['x'] }] }, null), []);
  // held: the doctor is only named and no id is known anywhere
  assert.deepEqual(L.bloquesDelCambio(sinId, { medicos: [compartido] }, null), []);
  // fallback grid used for the id
  assert.deepEqual(L.bloquesDelCambio(sinId, { medicos: [bloquePaz] }, null), [bloquePaz]);
});

test('«Cambiar día»: who attends after the move', () => {
  const aprobada = { estado: 'aprobada', medico_asignado: 'Dra. Paz', medico_asignado_id: '7' };
  const pros = [{ id: '7', nombre: 'Dra. Paz', horas: ['d1T09:00'] }, { id: '8', nombre: 'Dr. Gil', horas: ['d1T09:00'] }];
  assert.deepEqual(L.quienesTienenLaHora(pros, 'd1', '09:00').length, 2);
  assert.deepEqual(L.quienesTienenLaHora([{ id: '1' }], 'd1', '09:00').length, 1);
  assert.equal(L.medicoNuevoDelCambio(null, {}, []), null);
  assert.equal(L.medicoNuevoDelCambio(HELD, {}, []), null);
  assert.deepEqual(L.medicoNuevoDelCambio(aprobada, { slotMedico: 'Dr. Gil', slotMedicoId: '8', slotDia: 'd1', slotHora: '09:00' }, []), { nombre: 'Dr. Gil', id: '8' });
  assert.equal(L.medicoNuevoDelCambio(aprobada, { slotMedico: 'Dra. Paz', slotMedicoId: '7' }, []), null);
  assert.deepEqual(L.medicoNuevoDelCambio(aprobada, { slotUnico: { id: '8', nombre: 'Dr. Gil' } }, []), { nombre: 'Dr. Gil', id: '8' });
  assert.deepEqual(L.medicoNuevoDelCambio(aprobada, { holdMedico: { id: '8', nombre: 'Dr. Gil', dia: 'd1', hora: '09:00' }, slotDia: 'd1', slotHora: '09:00' }, []), { nombre: 'Dr. Gil', id: '8' });
  assert.equal(L.medicoNuevoDelCambio(aprobada, { slotDia: '', slotHora: '' }, pros), null);
  assert.equal(L.medicoNuevoDelCambio(aprobada, { slotDia: 'd1', slotHora: '09:00' }, pros), null);   // its own doctor is among them
  assert.deepEqual(L.medicoNuevoDelCambio(aprobada, { slotDia: 'd1', slotHora: '09:00' }, [{ id: '8', nombre: 'Dr. Gil' }, { id: '9', nombre: 'Dr. Ruiz' }]), { centro: true });
});

test('«Cambiar día»: the ?slot= is found in the agenda, the named block wins', () => {
  const decir = (d, h) => d + ' ' + h;
  const bloques = [
    { turnos: [{ dia: 'd1', hora: '09:00' }] },
    { medico: 'Dra. Paz', medico_id: '7', turnos: [{ dia: 'd1', hora: '09:00' }] },
  ];
  assert.deepEqual(L.slotEnAgenda(bloques, 'd1T09:00', decir),
    { preferencia: 'Dra. Paz · d1 09:00', medico: 'Dra. Paz', medico_id: '7', cuando: 'd1 09:00', dia: 'd1', hora: '09:00' });
  assert.equal(L.slotEnAgenda(bloques, 'd2T09:00', decir), null);
  assert.equal(L.slotEnAgenda([{ turnos: [{ dia: 'd1', hora: '09:00' }] }], 'd1T09:00', decir).preferencia, 'd1 09:00');
  assert.equal(L.slotEnAgenda([{}], 'x', decir), null);
});

test('who sees the patient at the chosen time', () => {
  assert.equal(L.profesionalDelTurno({}, { estado: 'aprobada', medico_asignado: 'Dra. Paz' }), 'Dra. Paz');
  assert.equal(L.profesionalDelTurno({ slotMedico: 'Dr. Gil' }, { medico_asignado: 'x' }), 'Dr. Gil');
  assert.equal(L.profesionalDelTurno({ slotDia: 'd1', slotUnico: { nombre: 'Dr. Unico' } }, {}), 'Dr. Unico');
  assert.equal(L.profesionalDelTurno({ slotDia: 'd1', slotHora: '09:00', holdMedico: { dia: 'd1', hora: '09:00', nombre: 'Dr. Hold' } }, {}), 'Dr. Hold');
  assert.equal(L.profesionalDelTurno({ slotDia: 'd1', slotHora: '10:00', holdMedico: { dia: 'd1', hora: '09:00', nombre: 'Dr. Hold' } }, {}), '');
  assert.equal(L.profesionalDelTurno({}, null), '');
});

test('the booking limit: which turnos count, where the held one moves, what is said', () => {
  const digits = s => String(s).replace(/\D/g, '');
  const items = [
    { id: 1, servicio_id: 's1', paciente_dni: '30.111.222', estado: 'aprobada', turno_pasado: false, turno_dt: '2026-12-07T09:00:00-03:00' },
    { id: 2, servicio_id: 's1', paciente_dni: '30111222', estado: 'aprobada', turno_pasado: true },
    { id: 3, servicio_id: 's2', paciente_dni: '30111222', estado: 'pendiente' },
    { id: 4, servicio_id: 's1', paciente_dni: '99', estado: 'pendiente' },
  ];
  const info = L.turnosAbiertosDe({ solicitudes: items }, '30111222', 's1', 1, digits);
  assert.equal(info.limite, 1);
  assert.deepEqual(info.abiertas.map(i => i.id), [1]);
  assert.equal(L.turnosAbiertosDe(items, '30111222', 's1', 2, digits), null);
  assert.equal(L.turnosAbiertosDe({ items }, '', 's1', 1, digits), null);
  assert.equal(L.turnosAbiertosDe(null, '3', 's1', 1, digits), null);
  assert.equal(L.cambioDelLimite(info, 's 1'), '/service/s%201/book?slots=1&change=1');
  assert.equal(L.cambioDelLimite({ abiertas: [{ id: 1, hsi_imported: true, turno_dt: 'x' }] }, 's1'), '');
  assert.equal(L.cambioDelLimite({ abiertas: [{ id: 1 }] }, 's1'), '');
  assert.equal(L.cambioDelLimite({ abiertas: [{ id: 1, turno_dt: 'x' }, { id: 2, turno_dt: 'y' }] }, 's1'), '');
  assert.equal(L.cambioDelLimite(null, 's1'), '');
  const el = L.elegidoDelLimite({ slotDia: 'd1', slotHora: '09:00', slotMedico: ' Dr. Gil ', slotMedicoId: '8' });
  assert.deepEqual(el, { dia: 'd1', hora: '09:00', medico: 'Dr. Gil', medicoId: '8' });
  assert.equal(L.elegidoDelLimite({}), null);
  assert.equal(L.cambioAlElegido('/b?change=1', el), '/b?change=1&slot=d1T09%3A00&medico=8');

  const held = { abiertas: [{ turno_dt: 'x', medico_asignado: 'Dra. Paz' }], limite: 1 };
  assert.equal(L.limiteTexto({ abiertas: [{}, {}], limite: 2 }, 'Clínica', '', T), 'Ya tenés 2 turnos de Clínica: es el máximo por persona.');
  assert.equal(L.limiteTexto(held, 'Clínica', 'lun 7, 09:00', T), 'Ya tenés tu turno de Clínica: lun 7, 09:00, con Dra. Paz. Se puede tener uno por vez.');
  assert.equal(L.limiteTexto({ abiertas: [{ turno_dt: 'x' }], limite: 1 }, 'Clínica', 'lun 7, 09:00', T), 'Ya tenés tu turno de Clínica: lun 7, 09:00. Se puede tener uno por vez.');
  assert.equal(L.limiteTexto({ abiertas: [{ medico_pedido: 'Dr. Gil' }], limite: 1 }, 'Clínica', 'lun 7, 09:00', T), 'Ya pediste un turno de Clínica: lun 7, 09:00, con Dr. Gil. Se puede tener uno por vez.');
  assert.equal(L.limiteTexto({ abiertas: [{}], limite: 1 }, 'Clínica', 'lun 7, 09:00', T), 'Ya pediste un turno de Clínica: lun 7, 09:00. Se puede tener uno por vez.');
  assert.equal(L.limiteTexto({ abiertas: [{ turno_dt: 'x' }], limite: 1 }, 'Clínica', '', T), 'Ya tenés tu turno de Clínica: se puede tener uno por vez.');

  const Dates = { cortaFija: d => 'lun ' + d, paredInstalacion: s => ({ dia: s.slice(0, 10), hora: s.slice(11, 16) }) };
  assert.equal(L.textoMoverAlElegido(Dates, el, T), 'Mover tu turno al lun d1, 09:00 con Dr. Gil');
  assert.equal(L.textoMoverAlElegido(Dates, { dia: 'd1', hora: '09:00', medico: '' }, T), 'Mover tu turno al lun d1, 09:00');
  assert.equal(L.textoMoverAlElegido({ cortaFija: () => '' }, { dia: 'd1', hora: '09:00', medico: '' }, T), 'Mover tu turno al 09:00');
  assert.equal(L.textoCambioDelLimite(Dates, { abiertas: [{ turno_dt: '2026-12-07T09:00:00-03:00' }] }, T), 'Cambiar tu turno del lun 2026-12-07');
  assert.equal(L.textoCambioDelLimite(Dates, { abiertas: [{}, {}] }, T), 'Cambiar día u hora');
  assert.equal(L.textoCambioDelLimite(Dates, null, T), 'Cambiar día u hora');
});

test('the grid card: who and where, greyed days, the calendar days', () => {
  const centro = { slug: 'caps1', name: 'CAPS 1' };
  assert.equal(L.quienDonde({ especialidad: 'Pediatría', esp_href: '/s/p', centro: 'caps1', sede: 'Sala 2' }, centro),
    '<div class="wz-medico-lugar"><a href="/s/p">Pediatría</a>, Sala 2</div>');
  assert.equal(L.quienDonde({ especialidad: 'Pediatría', centro: 'otro', centro_nombre: 'Hospital', centro_href: '/c/h', sede: 'A' }, centro),
    '<div class="wz-medico-lugar">Pediatría, <a href="/c/h">Hospital</a>, A</div>');
  assert.equal(L.quienDonde({ centro_nombre: 'CAPS 1', sede: 'Sala' }, centro), '<div class="wz-medico-lugar">Sala</div>');
  assert.equal(L.quienDonde({ centro_nombre: 'Hospital' }, centro), '<div class="wz-medico-lugar">Hospital</div>');
  assert.equal(L.quienDonde({ sede: 'Sala' }, centro), '<div class="wz-medico-lugar">Sala</div>');
  assert.equal(L.quienDonde({ lugar: 'Calle 1' }, centro), '<div class="wz-medico-lugar">Calle 1</div>');
  assert.equal(L.quienDonde({}, centro), '');
  assert.equal(L.quienDonde({ especialidad: '<b>' }, centro), '<div class="wz-medico-lugar">&lt;b&gt;</div>');

  const grises = [{ dia: 'd2', texto: 'Completo', estado: 'lleno' }, { dia: 'd1', texto: 'x' }, { dia: 'd3', texto: 'Abre pronto', estado: 'abre' }, { dia: 'd4', texto: 'Feriado' }, { dia: 'd5' }];
  assert.deepEqual(L.grisesDibujados(['d1'], grises).map(g => g.dia), ['d2', 'd3', 'd4']);
  assert.deepEqual(L.grisesDibujados([], null), []);
  assert.deepEqual(L.diasDelCalendario(['d1'], grises, T), [
    { dia: 'd1', className: 'medcal-libre', title: 'Hay turnos disponibles' },
    { dia: 'd2', className: 'medcal-lleno', title: 'Completo', label: 'Completo' },
    { dia: 'd3', className: 'medcal-abre', title: 'Abre pronto', label: 'Abre pronto' },
    { dia: 'd4', className: 'medcal-cerrado', title: 'Feriado', label: 'Feriado' },
  ]);
  assert.match(L.diaGrisHtml({ dia: 'd2', texto: 'Completo', estado: 'lleno' }, '', T), /<p>Completo Elegí otro día y, al terminar, marcá «Avisame si se libera un turno antes»\.<\/p>/);
  assert.equal(L.diaGrisHtml({ dia: 'd2', texto: 'Completo', estado: 'lleno' }, 'd5', T), '<p>Completo</p><div class="wz-calendar-wl" data-wl></div>');
  assert.equal(L.diaGrisHtml({ dia: 'd6', texto: 'Completo', estado: 'lleno' }, 'd5', T), '<p>Completo</p>');
  assert.equal(L.diaGrisHtml({ dia: 'd2', texto: 'Feriado <x>' }, '', T), '<p>Feriado &lt;x&gt;</p>');
});

test('contact: the turno\'s phone against the account\'s', () => {
  const Format = { telNacional: s => { const d = String(s).replace(/\D/g, ''); return d.length >= 10 ? d.slice(-10) : ''; } };
  const u = { contacto: '2254 123456', email: 'a@x.com', nombre: 'Ana', apellido: 'Paz', nacimiento: '1990-01-01', sexo: 'F', dni: '30' };
  assert.equal(L.telefonoDelTurno({ contactoTurno: null }, u), '2254 123456');
  assert.equal(L.telefonoDelTurno({ contactoTurno: '' }, u), '');
  assert.equal(L.telefonoDelTurno({ contactoTurno: null }, null), '');
  assert.equal(L.mismoTelefono(Format, '+54 2254 123456', '2254123456'), true);
  assert.equal(L.mismoTelefono(Format, '123', '123'), true);
  assert.equal(L.mismoTelefono(Format, '123', '124'), false);
  assert.equal(L.ofreceGuardarTelefono(Format, { contactoTurno: '2255 654321' }, u), true);
  assert.equal(L.ofreceGuardarTelefono(Format, { contactoTurno: null }, u), false);
  assert.equal(L.ofreceGuardarTelefono(Format, { contactoTurno: '2255 654321' }, { contacto: '' }), false);
  assert.equal(L.telefonoParaCuenta(Format, { contactoTurno: '2255 654321' }, u, false), '2254123456');
  assert.equal(L.telefonoParaCuenta(Format, { contactoTurno: '2255 654321' }, u, true), '2255654321');
  assert.equal(L.telefonoParaCuenta(Format, { contactoTurno: '2255 654321' }, { contacto: '' }, false), '2255654321');
  assert.equal(L.cuentaAActualizar(Format, { contactoTurno: null }, u, 'Ana', 'Paz', 'a@x.com', false), null);
  assert.deepEqual(L.cuentaAActualizar(Format, { contactoTurno: null }, u, 'Ana', 'Paz', 'b@x.com', false),
    { nombre: 'Ana', apellido: 'Paz', nacimiento: '1990-01-01', sexo: 'F', contacto: '2254123456', email: 'b@x.com' });
  const cuenta = { dni: '30', nombre: 'Ana' };
  const sinCambio = L.pacienteDelTurno({ paciente: { dni: '30', nombre: 'Viejo' }, usuario: cuenta });
  assert.equal(sinCambio.paciente, cuenta);
  assert.equal(sinCambio.adopta, true);
  const otro = { dni: '31' };
  const aparte = L.pacienteDelTurno({ paciente: otro, usuario: cuenta });
  assert.equal(aparte.paciente, otro);
  assert.equal(aparte.adopta, false);
  assert.deepEqual(L.pacienteDelTurno({}).paciente, {});
});

test('animals: questions by species and sex, first missing answer, who can be booked', () => {
  const qs = [
    { id: 'q1', especies: ['perro'], sexos: ['hembra'], opciones: ['si', 'no'] },
    { id: 'q2', opciones: ['si', 'no'] },
    { id: 'q3', especies: [], sexos: [], requerida: false, opciones: ['a'] },
  ];
  assert.deepEqual(L.preguntasDe(true, qs, { especie: 'perro', sexo: 'hembra' }).map(q => q.id), ['q1', 'q2', 'q3']);
  assert.deepEqual(L.preguntasDe(true, qs, { especie: 'gato', sexo: 'hembra' }).map(q => q.id), ['q2', 'q3']);
  assert.deepEqual(L.preguntasDe(true, qs, { especie: 'perro', sexo: 'macho' }).map(q => q.id), ['q2', 'q3']);
  assert.deepEqual(L.preguntasDe(false, qs, { especie: 'perro' }), []);
  assert.deepEqual(L.preguntasDe(true, null, { especie: 'perro' }), []);
  assert.equal(L.preguntaFaltante(qs, { q1: 'si' }).id, 'q2');
  assert.equal(L.preguntaFaltante(qs, { q1: 'si', q2: 'raro' }).id, 'q2');
  assert.equal(L.preguntaFaltante(qs, { q1: 'si', q2: 'no' }), null);
  assert.equal(L.preguntaFaltante(qs, null).id, 'q1');
  const animales = [
    { id: 1, especie: 'gato', castrado: false, servicios_abiertos: [] },
    { id: 2, especie: 'gato', castrado: true },
    { id: 3, especie: 'perro', servicios_abiertos: ['s1'] },
    { id: 4, especie: 'perro' },
  ];
  assert.deepEqual(L.animalesDelPaso(animales, 's1', true, '').map(a => a.id), [1, 4]);
  assert.deepEqual(L.animalesDelPaso(animales, 's1', false, 'gato').map(a => a.id), [1, 2]);
  assert.deepEqual(L.animalesDelPaso(null, 's1', false, ''), []);
});
