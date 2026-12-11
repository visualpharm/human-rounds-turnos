// Review of round 6 (2026-11-27): a center's `jobs_servicios` runs parallel to
// `jobs`, and the panel rewrites `jobs` from a textarea that knows no
// reference. The collected center keeps each reference with its bullet's TEXT
// (twin of catalog.realign_job_refs), so adding, removing or reordering a line
// never moves a link onto another bullet.
import test from 'node:test';
import assert from 'node:assert/strict';
import {realignJobRefs} from '../static/platform/admin-content.mjs';

const jobs = ['Vacunas', 'Control de embarazo', 'Guardia'];
const refs = ['vacunacion', null, 'guardia'];
const plain = value => JSON.parse(JSON.stringify(value));

test('a line added first leaves every reference on its own bullet', () => {
  assert.deepEqual(plain(realignJobRefs(jobs, refs, ['Nuevo'].concat(jobs))), [null, 'vacunacion', null, 'guardia']);
});

test('a removed line takes its reference with it', () => {
  assert.deepEqual(plain(realignJobRefs(jobs, refs, ['Control de embarazo', 'Guardia'])), [null, 'guardia']);
});

test('reordered lines keep their references', () => {
  assert.deepEqual(plain(realignJobRefs(jobs, refs, ['Guardia', 'Vacunas', 'Control de embarazo'])), ['guardia', 'vacunacion', null]);
});

test('an edited line has no reference', () => {
  assert.deepEqual(plain(realignJobRefs(jobs, refs, ['Vacunas y refuerzos', 'Control de embarazo', 'Guardia'])), [null, null, 'guardia']);
});

test('no reference left, or stored lists out of step: nothing to send', () => {
  assert.equal(realignJobRefs(jobs, refs, ['Otra cosa']), null);
  assert.equal(realignJobRefs(jobs, ['vacunacion'], jobs), null);
  assert.equal(realignJobRefs(jobs, undefined, jobs), null);
  assert.equal(realignJobRefs(jobs, refs, []), null);
});

test('the same text twice keeps both references in order', () => {
  assert.deepEqual(plain(realignJobRefs(['A', 'A'], ['x', 'y'], ['A', 'B', 'A'])), ['x', null, 'y']);
});
