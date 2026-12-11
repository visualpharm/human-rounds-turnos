// Panel rules that keep key text whole and dark (review 08.11, themes 6 and
// 15; the product owner R25/R26: «text is seen whole», key text dark grey). A conflict
// resolution in another slice once dropped them all without a red test, so
// each one is pinned here by its selector and the declaration that matters.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const css = fs.readFileSync(new URL('../static/root/admin-direct.css', import.meta.url), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, ' ');

// The body of the rule whose selector list is exactly `sel` (first match).
function body(sel) {
  const i = css.indexOf(sel + '{');
  assert.notEqual(i, -1, 'missing rule ' + sel);
  const start = i + sel.length + 1;
  return css.slice(start, css.indexOf('}', start));
}

test("a row's name in a resizable table wraps instead of ending in an ellipsis (A9)", () => {
  const b = body('.tbl-anchos td.cnt-td-link');
  assert.match(b, /white-space:normal/);
  assert.match(b, /text-overflow:clip/);
});

// One card rule of the table engine (`tbl-cards`) for every table that reads
// as cards on a phone: the catalogs and «Consultas por especialidad» (E1).
// The card answers to the list's own width (container `tbl-card`, named by the engine's
// switch in admin-table.mjs), not to the window (ui-expert, 2026-11-30).
test('the table engine owns ONE card rule, keyed to the list width (E1, catalogs)', () => {
  const at = css.indexOf('table.cnt-table.tbl-cards thead,table.cnt-table.tbl-cards colgroup{display:none;}');
  assert.notEqual(at, -1, 'the engine card rule is missing');
  const block = css.lastIndexOf('@container tbl-card (min-width:0){', at);
  assert.ok(block !== -1 && at - block < 400, 'the card rule must sit inside the tbl-card container block');
  assert.match(body('table.cnt-table.tbl-cards tr'), /display:flex/);
  // The comma stands between text items only: never before a group of icons (a second selector of the same rule).
  // Icon-like = contact icons, WhatsApp, the history bars (ui-expert, 2026-12-02: a comma hung before the bars).
  const iconLike = ':not(:has(>:is(.cnt-ico-link,.cnt-wa-link,.forecast-bars-btn,.dp-asis)))';
  assert.match(body('table.cnt-table.tbl-cards td[data-card=break]:not(:empty) ~ td[data-card=break]' + iconLike + '::after'),/content:","/);
  assert.ok(css.includes('table.cnt-table.tbl-cards td[data-col]:not([data-col=nombre]):not([data-card=title]):not([data-card=end]):not([data-card=line]):not([data-card=label]):not([data-card=break])' + iconLike + '::after'));
  assert.match(body('table.cnt-table.tbl-cards .tbl-card-only'), /display:inline/);
  assert.match(body('.tbl-card-only'), /display:none/);
  assert.equal(css.indexOf('rep-esp-table thead'), -1, 'no second card layout for one report table');
});

test('report figures are dark, their axis captions use --hint-ink (B6, E14)', () => {
  assert.match(body('.rep-bar-num'), /color:var\(--text\)/);
  assert.match(body('.rep-mini-axis'), /color:var\(--hint-ink/);
});

// Eleven report names never fit a row: at every width the list opens from the
// report's name in the breadcrumb as a column, so no row of links sits above
// the report or scrolls sideways with its end cut by the right edge
// (the product owner, 2026-11-08 and 2026-11-10). The breadcrumb stays, thumb-sized.
test('a report page has no row of other reports: the list is a column opened from the breadcrumb', () => {
  const nav = body('.rep-nav');
  assert.match(nav, /position:absolute/);
  assert.match(nav, /flex-direction:column/);
  assert.match(nav, /max-width:calc\(100vw - 32px\)/);
  assert.doesNotMatch(nav, /overflow-x:auto/, 'the list must not scroll sideways');
  assert.match(body('#rep-body .cnt-crumb a,.rep-switch summary'), /min-height:44px/);
});
