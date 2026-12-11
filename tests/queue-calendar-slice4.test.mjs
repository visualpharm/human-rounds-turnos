import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { nextAppointmentDay, gridHtml } from '../static/platform/calendar-grid.mjs';
import { fixture, click, flush } from './helpers/queue-runtime-fixture.mjs';

test('calendar navigation skips empty days, deduplicates and crosses month/year boundaries', () => {
  const days = ['2027-01-04', '2026-12-30', '2026-12-30', '2027-01-02'];
  assert.equal(nextAppointmentDay(days, '2026-12-30', 1), '2027-01-02');
  assert.equal(nextAppointmentDay(days, '2027-01-02', -1), '2026-12-30');
  assert.equal(nextAppointmentDay(days, '2026-12-31', 1), '2027-01-02');
  assert.equal(nextAppointmentDay(days, '2026-12-29', -1), null);
  assert.equal(nextAppointmentDay([], '2027-01-01', 1), null);
});
test('the actual shared month grid highlights occupied days but keeps empty days selectable', () => {
  const html = gridHtml([{ dia: '2026-10-14', className: 'queue-calendar-occupied' }],
    { from: '2026-10-01', to: '2026-10-31', selected: '2026-10-13', dateAttr: 'data-cola-calendar-date' });
  assert.match(html, /class="medcal-dia queue-calendar-occupied(?: medcal-hoy)?" data-cola-calendar-date="2026-10-14"/);
  assert.match(html, /data-cola-calendar-date="2026-10-15"/);
  assert.doesNotMatch(html, / disabled/);
});
async function mounted(t) {
  const f = fixture(t, { queueDom: true, holdCalendar: true, initialData: {
    dia: '2026-10-13', hoy: true, grupos: [{ medico_id: 'doctor', medico: 'Doctor Example', turnos: [], libres: [] }]
  } });
  const owner = f.mount(); f.readyTable(); await owner.ready;
  assert.equal(f.calendarRequests.length, 1);
  return { f, owner };
}
function calendar(request, values = {}) {
  request.resolve(new Response(JSON.stringify({ dia: '2026-10-13', dias: ['2026-10-14'], anterior: '2026-09-01', siguiente: '2026-10-14', ...values }), { status: 200 }));
}
test('real queue arrows use occupied-day neighbors from the server, never current day plus one', async t => {
  const { f } = await mounted(t);
  calendar(f.calendarRequests[0], { siguiente: '2026-10-19' }); await flush(); await flush();
  click(f, '[data-cola-nav]', { 'data-cola-nav': '1' });
  assert.equal(f.requests.length, 1);
  assert.equal(f.requests[0].url, '/api/admin/day-queue?dia=2026-10-19');
});
// Review K6 (2026-11-27): on a phone the stepper read as dead whenever the calendar's answer
// was missing. Without it the arrows stay live and step one plain day.
// Review K7 (2026-11-27): a search that finds nobody on the day shown asks where that person's
// turno is; the answer is a link to the day.
test('a search with nobody that day names the person\'s turno on another day', async t => {
  const { f } = await mounted(t);
  const input = { value: 'marco perez', closest(selector) { return selector === '[data-cola-buscar]' ? input : null; } };
  f.doc.activeElement = input;
  // The first paint is the server's own markup, which carries the list's host.
  if (!f.nodes.get('cola-results')) f.nodes.set('cola-results', { innerHTML: '' });
  f.doc.emit('input', { target: input });
  assert.doesNotMatch(f.nodes.get('cola-results').innerHTML, /data-cola-calendar-date/);
  f.tick(350);
  const asked = new URL(f.calendarRequests[1].url, 'https://test.invalid').searchParams;
  assert.equal(asked.get('q'), 'marco perez');
  assert.equal(asked.get('dia'), '2026-10-13');
  f.calendarRequests[1].resolve(new Response(JSON.stringify({ dia: '2026-10-13', dias: [], otros_dias: [
    { dia: '2026-10-19', hora: '09:00', paciente: 'Marco Pérez', animal_texto: 'Gato · <Nina>' },
    { dia: 'mal', hora: '09:00', paciente: 'X' }] }), { status: 200 }));
  await flush(); await flush();
  const html = f.nodes.get('cola-results').innerHTML;
  assert.match(html, /No se encontraron turnos para «marco perez»\./);
  assert.match(html, /<button type="button" class="queue-show-empty queue-other-day" data-cola-calendar-date="2026-10-19">Marco Pérez \(Gato · &lt;Nina&gt;\) tiene un turno .* a las 09:00<\/button>/);
  assert.equal(html.match(/data-cola-calendar-date/g).length, 1);
  // the name goes through the one formatter (a shouted «MARCO PEREZ» reads as in the table)
  assert.match(fs.readFileSync(new URL('../static/platform/admin-queue.mjs', import.meta.url), 'utf8'),
    /var nombre = nombrePropio\(t\.paciente\);/);
  // a live update of the day repaints the list: the answer stays, no second question
  const questions = f.calendarRequests.length;
  f.doc.emit('input', { target: input });
  f.tick(350);
  assert.equal(f.calendarRequests.length, questions);
  assert.match(f.nodes.get('cola-results').innerHTML, /data-cola-calendar-date="2026-10-19"/);
});
test('with no calendar answer the arrows stay live and step one day', async t => {
  const { f } = await mounted(t);
  click(f, '[data-cola-nav]', { 'data-cola-nav': '1' });
  assert.equal(f.requests[0].url, '/api/admin/day-queue?dia=2026-10-14');
  // a second tap before the day lands steps from the day asked for, not the one still shown
  click(f, '[data-cola-nav]', { 'data-cola-nav': '1' });
  assert.equal(f.requests[1].url, '/api/admin/day-queue?dia=2026-10-15');
});
test('a failed calendar read leaves the arrows working', async t => {
  const { f } = await mounted(t);
  f.calendarRequests[0].resolve(new Response('{}', { status: 500 })); await flush(); await flush();
  click(f, '[data-cola-nav]', { 'data-cola-nav': '-1' });
  assert.equal(f.requests[0].url, '/api/admin/day-queue?dia=2026-10-12');
});
test('a late calendar response cannot navigate after a center-filter change', async t => {
  const { f } = await mounted(t);
  const center = { value: 'Hospital', closest: selector => selector === '[data-cola-centrofiltro]' ? center : null };
  f.doc.emit('change', { target: center });
  assert.equal(f.calendarRequests[0].options.signal.aborted, true);
  assert.equal(new URL(f.calendarRequests[1].url, 'https://test.invalid').searchParams.get('centro'), 'Hospital');
  calendar(f.calendarRequests[1], { siguiente: '2026-10-21' }); await flush(); await flush();
  calendar(f.calendarRequests[0], { siguiente: '2026-10-14' }); await flush(); await flush();
  click(f, '[data-cola-nav]', { 'data-cola-nav': '1' });
  assert.equal(f.requests[0].url, '/api/admin/day-queue?dia=2026-10-21');
});
test('calendar read is aborted on disposal and its late result cannot revive navigation', async t => {
  const { f, owner } = await mounted(t);
  owner();
  assert.equal(f.calendarRequests[0].options.signal.aborted, true);
  calendar(f.calendarRequests[0]); await flush(); await flush();
  click(f, '[data-cola-nav]', { 'data-cola-nav': '1' });
  assert.equal(f.requests.length, 0);
});


test('the shared grid renders actual counts with accessible labels and escapes day metadata',()=>{
  const html=gridHtml([{dia:'2026-10-14',className:'queue-calendar-occupied',count:8,title:'<unsafe>'}],{from:'2026-10-01',to:'2026-10-31',today:'2026-10-15'});
  assert.match(html,/title="&lt;unsafe&gt;" aria-label="Día 14: 8 turnos"/);
  assert.match(html,/>14<span class="medcal-count">8<\/span><\/button>/);
  assert.doesNotMatch(gridHtml([{dia:'2026-10-14'}]),/medcal-count/);
});
