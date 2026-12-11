// A `:has()` inside another `:has()` is not valid CSS: the browser drops the
// WHOLE rule without a word, so a test that reads the rule's text stays green
// while the screen never gets it (2026-11-30: the card's «break» line in the
// panel's tables never opened, ui-expert measured the doctor on the DNI
// line). This test finds a nested `:has(` in every stylesheet and every
// inline style the product ships.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const DIRS = ['static', 'templates', 'app'];
const EXT = /\.(css|mjs|js|html)$/;
const SKIP = /node_modules|\/vendor\/|\.min\./;

function files(dir, out) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (SKIP.test(p)) continue;
    const st = statSync(p);
    if (st.isDirectory()) files(p, out);
    else if (EXT.test(name)) out.push(p);
  }
  return out;
}

// Offsets of every `:has(` that opens inside another `:has(`'s parentheses.
export function nestedHas(src) {
  const found = [];
  const open = ':has(';
  let i = src.indexOf(open);
  while (i !== -1) {
    let depth = 1;
    let j = i + open.length;
    while (j < src.length && depth > 0) {
      if (src.startsWith(open, j)) { found.push(j); j += open.length; depth += 1; continue; }
      const c = src[j];
      if (c === '(') depth += 1;
      else if (c === ')') depth -= 1;
      else if (c === '{' || c === ';' || c === '\n') break;
      j += 1;
    }
    i = src.indexOf(open, j);
  }
  return found;
}

test('the detector sees a nested :has and leaves siblings alone', () => {
  assert.equal(nestedHas('tr:has(>td:not(:has(>.x))){}').length, 1);
  assert.equal(nestedHas('tr:has(>td):has(>th){} a:not(:has(b)){}').length, 0);
});

test('no stylesheet nests a :has() inside a :has()', () => {
  const bad = [];
  for (const d of DIRS) {
    for (const f of files(join(ROOT, d), [])) {
      const src = readFileSync(f, 'utf8');
      for (const at of nestedHas(src)) {
        const line = src.slice(0, at).split('\n').length;
        bad.push(relative(ROOT, f) + ':' + line);
      }
    }
  }
  assert.deepEqual(bad, [], 'a nested :has() drops the whole rule in the browser');
});
