// ONE disclosure in the panel (2026-11-16, ui-expert review): the browser's
// own ▶ sat among styled screens. Every <details> summary inside the panel
// carries the shared Icons8 chevron from admin-direct.css — right while
// closed, down while open, never up — and no screen draws its own marker,
// except the triggers that are icons themselves and the report switch, a
// menu button whose ⌄ never turns.
// Second review the same day: the chevron sat right after the text, so on
// ruled rows (Usabilidad, Wiki) the arrows made a ragged column at 1440. It
// stands on the LEFT, as in the Wiki tree: one vertical line of chevrons, the
// text after it, a wrapped second line under the text, not under the arrow.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const css = readFileSync(join(ROOT, 'static', 'root', 'admin-direct.css'), 'utf8');

test('the panel hides the native marker of every summary and draws the shared chevron before the text', () => {
  assert.match(css, /:where\(\.adm5-main\) details>summary\{list-style:none;/);
  assert.match(css, /:where\(\.adm5-main\) details>summary::-webkit-details-marker\{display:none;\}/);
  assert.match(css, /:where\(\.adm5-main\) details>summary::before\{content:"";[^}]*margin-right:8px;[^}]*expand-arrow-sf-regular\.svg[^}]*transform:rotate\(-90deg\)/);
  assert.match(css, /:where\(\.adm5-main\) details\[open\]>summary::before\{transform:none;\}/);
  assert.doesNotMatch(css, /details>summary::after\{content:"";/, 'no chevron left after the text');
});

test('a wrapped summary hangs its second line under the text, not under the chevron', () => {
  assert.match(css, /\.adm5-main details:not\([^)]*\)>summary\{padding-left:20px;text-indent:-20px;\}/);
  assert.match(css, /:where\(\.adm5-main\) details>summary>\*\{text-indent:0;\}/);
});

test('only the triggers that are an icon themselves opt out of the chevron', () => {
  const optOut = css.match(/:where\(\.adm5-main\) :is\(([^)]*)\)>summary::before\{content:none;\}/);
  assert.ok(optOut, 'one opt-out rule');
  assert.deepEqual(optOut[1].split(',').sort(), ['.adm5-menu', '.cnt-tabs-more', '.kn-more', '.rep-switch']);
});

test('the report switch is a menu button: one ⌄ open or closed, the open state is its background', () => {
  const rules = css.match(/\.rep-switch[^{,]*\{[^}]*\}/g) || [];
  assert.ok(rules.length, 'the switch has its own rules');
  for (const rule of rules) assert.doesNotMatch(rule, /transform/, rule);
  assert.match(css, /\.rep-switch\[open\] summary\{background:/);
});

test('no disclosure chevron of the panel ever points up when open', () => {
  assert.doesNotMatch(css, /\[open\][^{]*summary[^{]*::(after|before)\{[^}]*rotate\(180deg\)/);
});

test('no panel screen draws its own summary marker next to the shared one', () => {
  const dirs = [join(ROOT, 'static', 'platform'), join(ROOT, 'app', 'modules', 'intake')];
  const offenders = [];
  for (const dir of dirs) {
    for (const name of readdirSync(dir)) {
      if (!/^(admin-|intake-explainer|doctor-)/.test(name) || !/\.(mjs|css)$/.test(name)) continue;
      const src = readFileSync(join(dir, name), 'utf8');
      // `summary.cnt-tab-more::after` counts too, not only `summary::after`.
      for (const m of src.matchAll(/([.\w-]+)\s*>?\s*summary(?:\.[\w-]+)*::(after|before)/g)) {
        if (!['kn-more', 'rep-switch', 'cnt-tabs-more'].some((k) => m[1].includes(k))) offenders.push(name + ': ' + m[0]);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
