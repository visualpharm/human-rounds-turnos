// The pages a patient opens from an email link with no session — «¿Vas a
// poder venir?» and the waitlist's «Se liberó un turno» — show the turno as
// the SAME card as «Mis turnos» (2026-11-30): the server leaves the turno as
// JSON in `data-appt-card` over a plain line, `hydrate` draws the card there.
import test from 'node:test';
import assert from 'node:assert/strict';
import { Cards, Dates, fill } from './lineage/appointment-card.mjs';

function host(json, inner = '<p class="lede">Cardiologia · martes</p>') {
  const attrs = { 'data-appt-card': json };
  const classes = new Set();
  return {
    innerHTML: inner,
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
    classList: { add: (c) => classes.add(c), has: (c) => classes.has(c) },
  };
}

function doc(hosts) {
  const styles = [];
  return {
    styles,
    head: { appendChild: (el) => styles.push(el) },
    createElement: () => ({}),
    getElementById: (id) => styles.find((s) => s.id === id) || null,
    querySelector: () => hosts[0] || null,
    querySelectorAll: () => hosts,
  };
}

const item = {
  servicio_id: 'cardio', servicio_nombre: 'Cardiologia', centro_slug: 'hospital', estado: 'aprobada',
  turno_dt: '2031-01-05T09:00:00-03:00', turno_pasado: false, medico_asignado: 'Dra. Ana Paz', medico_asignado_id: 'ana',
};
const env = { T: fill, dates: () => Dates };

test('the server turno becomes the one card, read-only, with its center and address', () => {
  const h = host(JSON.stringify({ item, center: { name: 'Hospital', address: 'Shaw 255' } }));
  const d = doc([h]);
  assert.equal(Cards.hydrate(d, env), 1);
  assert.ok(h.innerHTML.startsWith('<section class="req '), h.innerHTML.slice(0, 80));
  for (const text of ['Cardiologia', 'Dra. Ana Paz', 'Hospital', 'Shaw 255']) assert.ok(h.innerHTML.includes(text), text);
  // Read-only: the page's own question is the action — no cancel, no calendar, no «Cambiar día».
  for (const action of ['data-cancel', 'data-cambiar', 'calendar']) assert.ok(!h.innerHTML.includes(action), action);
  assert.ok(h.classList.has('mt-wrap'));
  assert.equal(d.styles.length, 1, 'the card brings its own stylesheet once');
  assert.equal(d.styles[0].textContent, Cards.css);
  Cards.hydrate(d, env);
  assert.equal(d.styles.length, 1);
  // The same stylesheet id as a card mounted in the account: never two copies.
  assert.equal(d.styles[0].id, 'pt-card-style');
  Cards.injectCss(d);
  assert.equal(d.styles.length, 1);
});

test('without the shared strings the Spanish fallback still gets its values', () => {
  const h = host(JSON.stringify({ item, center: { name: 'Hospital', address: 'Shaw 255' } }));
  assert.equal(Cards.hydrate(doc([h]), { dates: () => Dates }), 1);
  assert.ok(!/\{\w+\}/.test(h.innerHTML), h.innerHTML.match(/\{\w+\}/));
});

test('a host the card cannot read keeps its plain line', () => {
  for (const bad of ['', 'not json', '{}', '{"item": "x"}', 'null']) {
    const h = host(bad);
    assert.equal(Cards.hydrate(doc([h]), env), 0, bad);
    assert.equal(h.innerHTML, '<p class="lede">Cardiologia · martes</p>');
  }
  assert.equal(Cards.hydrate(null, env), 0);
});

test('hydratePage loads nothing on a page without a card host', async () => {
  assert.equal(await Cards.hydratePage(doc([])), 0);
});
