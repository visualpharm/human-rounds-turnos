// TASK-44 (26.10, product owner): a cancelled request reads by who cancelled — «Cancelada por vos» when the
// patient did, «Cancelada por el centro» when the desk did, «Cancelada» when the data does not say.
// The key (not the text) comes from the locale catalog; the server's `cancelada_por` picks it.
// The card is the real one (static/platform/appointment-card.mjs).
import test from 'node:test';
import assert from 'node:assert/strict';
import {card} from './lineage/appointment-card.mjs';

const cardWith = T => card({T, dates: null, esc: String, serviceName: () => 'Servicio sintético'});

const keyAndFallback = (key, _vars, fallback) => `${key}=${fallback}`;

test('the card says who cancelled, from the server field', () => {
  const c = cardWith(keyAndFallback);
  const html = por => c.cardHtml({estado: 'cancelada', cancelada_por: por}, {idx: 0});
  assert.match(html('paciente'), /status_cancelled_by_patient=Cancelada por vos</);
  assert.match(html('centro'), /status_cancelled_by_center=Cancelada por el centro</);
});

test('no recorded actor reads «Cancelada» alone — never a guess', () => {
  const c = cardWith(keyAndFallback);
  for (const row of [{estado: 'cancelada'}, {estado: 'cancelada', cancelada_por: null}, {estado: 'cancelado', cancelada_por: ''}]) {
    const html = c.cardHtml(row, {idx: 0});
    assert.match(html, /status_cancelled=Cancelada</);
    assert.doesNotMatch(html, /por vos|por el centro/);
  }
});

test('the text itself comes from the catalog: a translation reaches the card', () => {
  const c = cardWith((key, _vars, fallback) => ({
    'account.mine.requests.status_cancelled_by_patient': 'Cancelled by you',
    'account.mine.requests.status_cancelled_by_center': 'Cancelled by the center',
    'account.mine.requests.status_cancelled': 'Cancelled',
  })[key] || fallback);
  const line = row => /<div class="req-status req-status-off">([^<]*)<\/div>/.exec(c.cardHtml({estado: 'cancelada', ...row}, {idx: 0}))[1];
  assert.equal(line({cancelada_por: 'paciente'}), 'Cancelled by you');
  assert.equal(line({cancelada_por: 'centro'}), 'Cancelled by the center');
  assert.equal(line({}), 'Cancelled');
});
