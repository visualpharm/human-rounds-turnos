// Usability round 46, J5 (demo c5): a Mis turnos card of a service with no
// preparation guide (the demo's Cardiología) said nothing of what to bring.
// The patient's row now carries `llevar` — the DNI, the order when the turno
// has one or its service asks for one, and the guide's own things — the SAME
// list the WhatsApp reminder joins (`send.bring_items`, pinned by
// tests/test_usability_round46_bring.py). The card shows it on one line when
// there is nothing else to prepare, and inside «Cómo prepararte» when there is.
import test from 'node:test';
import assert from 'node:assert/strict';
import { card } from './lineage/appointment-card.mjs';

const C = card({ esc: String, centers: { hospital: { name: 'Hospital', address: 'Shaw 255' } } });
const base = {
  id: 7, servicio_id: 'cardio', servicio_nombre: 'Cardiologia', centro_slug: 'hospital',
  medico_asignado: 'Dra. Ana Paz', medico_asignado_id: 'ana',
};
const upcoming = { ...base, estado: 'aprobada', turno_dt: '2031-01-05T09:00:00-03:00', turno_pasado: false };
const pending = { ...base, estado: 'pendiente', medico_asignado: null, preferencia_horario: 'A la manana' };
const previous = { ...base, estado: 'aprobada', turno_dt: '2020-01-05T09:00:00-03:00', turno_pasado: true };
const text = (h) => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

test('a card with no guide still says what to bring, on one visible line', () => {
  for (const it of [upcoming, pending]) {
    const h = C.cardHtml({ ...it, preparacion: [], llevar: ['Tu DNI'] }, { idx: 0 });
    assert.ok(text(h).includes('Qué llevar: Tu DNI'), it.estado + ': ' + text(h));
    assert.ok(!h.includes('data-exp'), 'one line needs no «Cómo preparar» toggle');
  }
});

test('the order joins the line when the service asks for one', () => {
  const h = C.cardHtml({ ...upcoming, preparacion: [], llevar: ['Tu DNI', 'la orden médica'] }, { idx: 0 });
  assert.ok(text(h).includes('Qué llevar: Tu DNI y la orden médica'), text(h));
});

test('with a guide, «Cómo prepararte» lists the same things, the DNI first', () => {
  const prep = [{ estudio: 'Ecografía', ayuno: { required: true, horas: 8 }, traer: ['Estudios anteriores'] }];
  const h = C.cardHtml({ ...upcoming, preparacion: prep, llevar: ['Tu DNI', 'estudios anteriores'] }, { idx: 0 });
  assert.ok(h.includes('data-exp'), 'the guide stays behind its toggle');
  const box = text(h.slice(h.indexOf('mt-prepbox')));
  assert.ok(box.includes('Qué llevar Tu DNI Estudios anteriores'), box);
  assert.ok(!text(h).includes('Qué llevar: '), 'said once, inside the box');
});

// code review of round 46, N4: every upcoming card says it, also the ones
// changed elsewhere (Mis animales, `manage`) and a turno the site cannot move
test('a Mis animales card and a turno the site cannot move say what to bring too', () => {
  const h = C.cardHtml({ ...upcoming, preparacion: [], llevar: ['Tu DNI'] }, { standalone: true, manage: '/account/turnos' });
  assert.ok(text(h).includes('Qué llevar: Tu DNI'), text(h));
  const fijo = { ...upcoming, estado: 'aprobada', hsi_imported: true, puede_cambiar: false, preparacion: [], llevar: ['Tu DNI'] };
  const f = C.cardHtml(fijo, { idx: 0, actions: undefined });
  assert.ok(text(f).includes('Qué llevar: Tu DNI'), text(f));
  // a past one, changed elsewhere, still says nothing
  const p = C.cardHtml({ ...previous, preparacion: [], llevar: ['Tu DNI'] }, { standalone: true, manage: '/account/turnos' });
  assert.ok(!text(p).includes('Qué llevar'), text(p));
});

test('nothing is invented: no list, no line; a previous turno says nothing', () => {
  assert.ok(!text(C.cardHtml({ ...upcoming, preparacion: [] }, { idx: 0 })).includes('Qué llevar'));
  assert.ok(!text(C.cardHtml({ ...previous, preparacion: [], llevar: ['Tu DNI'] }, { idx: 0 })).includes('Qué llevar'));
});
