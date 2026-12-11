// «Otras fechas» in the wizard opens on the week of the first free day, not on
// the 1st of the month with every past day greyed out first (usability, «Cambiar día»).
import test from 'node:test';
import assert from 'node:assert/strict';
import { gridHtml } from '../static/platform/calendar-grid.mjs';

const days = ['2026-11-27', '2026-11-30', '2026-12-02'].map(dia => ({ dia, className: 'medcal-libre' }));
const buttons = html => [...html.matchAll(/data-slot-date="(\d{4}-\d{2}-\d{2})"/g)].map(m => m[1]);

test('trimLeading starts the first month on the Monday of its first listed day', () => {
  const html = gridHtml(days, { dateAttr: 'data-slot-date', disableMissing: true, trimLeading: true, today: '2026-11-27' });
  const shown = buttons(html);
  assert.equal(shown[0], '2026-11-23'); // 27 Nov 2026 is a Friday
  assert.ok(!shown.includes('2026-11-01') && shown.includes('2026-11-30') && shown.includes('2026-12-02'));
});

test('without trimLeading the month keeps starting on the 1st', () => {
  const html = gridHtml(days, { dateAttr: 'data-slot-date', disableMissing: true, today: '2026-11-27' });
  assert.equal(buttons(html)[0], '2026-11-01');
});
