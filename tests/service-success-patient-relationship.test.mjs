// Usability round 6 (2026-11-27), #41: the receipt after booking names a
// person in care with the relationship, the way Confirmá did — «Elsa Prueba ·
// Madre» — and the account holder's own booking by name alone.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runtime} from './lineage/runtime.mjs';

globalThis.SANA_COUNTRY_PHONE ??= JSON.parse(readFileSync(new URL('../packs/ar/country.json', import.meta.url), 'utf8')).phone;

const file = 'app/modules/turnos/service.mjs';
// The one name formatter, the real one.
const Format = await import('../static/platform/format.mjs');
// The receipt draws the turno with THE appointment card (the real module).
const Cards = await import('../static/platform/appointment-card.mjs');

function summary(paciente, usuario) {
  const c = runtime(file, ['successSummaryHtml', 'pacienteDelTurno', 'profesionalDelTurno', 'turnoFila', 'Card'], {
    T: (_key, _vars, fallback) => fallback, Dates: null, Prep: null, Format, esc: String,
    Cards, cardApi: null, MEDICO_FOTO: {},
    servicioNombre: () => 'Cardiología', centroNombre: 'Hospital', centro: {}, data: {}, servicio: {modo: 'turnos'}, centroAnimales: () => false,
    personName: p => [p && p.nombre, p && p.apellido].filter(Boolean).join(' '),
    vinculoDe: p => ({madre: 'Madre'})[p && p.vinculo] || '',
    wiz: {paciente, usuario, preferencia: 'Lunes'},
  });
  const html = c.successSummaryHtml();
  assert.match(html, /^<div class="wz-success-turno mt-wrap"><section class="req req-rich/, 'the turno is the shared card');
  return html;
}

const laura = {dni: '30111222', nombre: 'Laura', apellido: 'Prueba'};

test('a person in care: name and relationship', () => {
  const html = summary({dni: '20555666', nombre: 'Elsa', apellido: 'Prueba', vinculo: 'madre'}, laura);
  assert.match(html, /<div class="wz-success-val">Elsa Prueba, Madre<\/div>/);
});

test('a name saved in capitals reads in normal capitalization', () => {
  const html = summary({dni: '20555666', nombre: 'ELSA', apellido: 'PRUEBA', vinculo: 'madre'}, laura);
  assert.match(html, /<div class="wz-success-val">Elsa Prueba, Madre<\/div>/);
});

test('the account holder: the name alone', () => {
  const html = summary(laura, laura);
  assert.match(html, /<div class="wz-success-val">Laura Prueba<\/div>/);
});

test('«otro» or no relationship: the name alone', () => {
  const html = summary({dni: '20555777', nombre: 'Marta', apellido: 'Vecina', vinculo: 'otro'}, laura);
  assert.match(html, /<div class="wz-success-val">Marta Vecina<\/div>/);
});
