// One alignment per column, heading and cells alike, decided in the table
// engine and nowhere else (the product owner, 2026-11-30: a heading was moved
// right on one screen, stayed left on the next). A column declares it once
// (`numeric` or `align`), or a table without declared alignment carries
// `cnt-numeric` on the heading or on a cell; the engine marks the heading and
// every cell. The filler column (`relleno`) is the engine's too: the table
// spans its panel and the filler's <col> takes the spare width.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

let sequence = 0;
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(setImmediate); };
function classes(initial) {
  const values = new Set(initial || []);
  return { add: x => values.add(x), remove: x => values.delete(x), contains: x => values.has(x),
    toggle(x, on) { if (on) values.add(x); else values.delete(x); } };
}
function events() {
  return { addEventListener() {}, removeEventListener() {} };
}
function element(tag) {
  return { tagName: tag, style: {}, children: [], appendChild(child) { this.children.push(child); return child; } };
}
function cell(text, width, cls) {
  return { textContent: text, style: {}, children: [], clientWidth: 0, scrollWidth: 0, classList: classes(cls),
    querySelector() { return null; }, hasAttribute: () => false,
    getElementsByTagName: () => [], getBoundingClientRect: () => ({ width: width || 0 }) };
}

async function fixture(t, { width, labels, natural, rows, headClasses = [], cellClasses = [], stacked = false }) {
  const saved = new Map();
  const medium = { clientWidth: width };
  const headers = labels.map((label, i) => cell(label, natural[i], headClasses[i]));
  const body = { rows: rows.map(values => ({ cells: values.map((v, i) => cell(v, 0, cellClasses[i])) })) };
  let colgroup = null;
  const table = {
    style: {}, classList: classes(), tHead: { rows: [{ cells: headers }] }, tBodies: [body], parentNode: medium,
    querySelector(selector) { return selector === 'colgroup' ? colgroup : null; },
    insertBefore(node) { colgroup = node; node.parentNode = table; },
    get firstChild() { return colgroup; },
    closest(selector) { return selector === '.cnt-table-wrap' ? medium : null; },
    matches: selector => selector === '#alineada',
  };
  const document = Object.assign(events(), {
    readyState: 'loading', body: { classList: classes() },
    querySelectorAll: selector => selector === 'table' ? [table] : [],
    createElement: element,
  });
  const window = Object.assign(events(), {
    document, SANA_STATIC: {},
    sanaImportStatic: async () => ({ load: async () => ({}), get: (key, fallback) => fallback, set() {} }),
    requestAnimationFrame() { return 0; },
    cancelAnimationFrame() {},
    matchMedia: () => ({ matches: stacked }),
  });
  const replacements = { window, document,
    requestAnimationFrame: window.requestAnimationFrame,
    getComputedStyle: () => ({ position: 'relative', whiteSpace: 'nowrap' }),
  };
  for (const [key, value] of Object.entries(replacements)) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  }
  t.after(async () => {
    await settle();
    for (const [key, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  });
  const mod = await import(new URL(`../static/platform/admin-table.mjs?alineada=${++sequence}`, import.meta.url));
  await settle();
  const clave = 'alineada-' + sequence;
  const column = i => [headers[i]].concat(body.rows.map(r => r.cells[i]));
  return {
    table, headers, body,
    all: (i, cls) => column(i).every(c => c.classList.contains(cls)),
    none: (i, cls) => column(i).every(c => !c.classList.contains(cls)),
    cols: () => (colgroup ? colgroup.children : []),
    owner(cfg) {
      return mod.crear(Object.assign({ clave, selector: '#alineada', tablas: () => [table] }, cfg));
    },
  };
}

const BASE = {
  width: 1200,
  labels: ['Paciente', 'Edad', 'Estado', ''],
  natural: [220, 60, 120, 0],
  rows: [['Ana Paz', '34', 'Aprobado', ''], ['Luis Sosa', '8', 'Pendiente', '']],
};
const COLS = [
  { key: 'paciente', label: 'Paciente', min: 120, resizable: false },
  { key: 'edad', label: 'Edad', min: 50, numeric: true, resizable: false },
  { key: 'estado', label: 'Estado', min: 80, align: 'center', resizable: false },
  { key: 'relleno', label: '', min: 0, always: true, relleno: true },
];

test('a declared column marks its heading and every cell with the same alignment', async t => {
  const f = await fixture(t, BASE);
  f.owner({ cols: () => COLS, fill: false }).autoFit();
  assert.ok(f.none(0, 'tbl-al-right') && f.none(0, 'tbl-al-center'), 'text stays left');
  assert.ok(f.all(1, 'tbl-al-right'), 'numeric: heading and cells right');
  assert.ok(f.all(2, 'tbl-al-center'), 'align center: heading and cells');
  assert.ok(f.none(2, 'tbl-al-right'));
});

test('a class on only the heading, or only a cell, aligns the whole column', async t => {
  const cols = COLS.map(c => { const o = Object.assign({}, c); delete o.numeric; delete o.align; return o; });
  const onHead = await fixture(t, Object.assign({}, BASE, { headClasses: [null, ['cnt-numeric']] }));
  onHead.owner({ cols: () => cols, fill: false }).autoFit();
  assert.ok(onHead.all(1, 'tbl-al-right'), 'the cells follow their heading');
  const onCell = await fixture(t, Object.assign({}, BASE, { cellClasses: [null, ['cnt-numeric']] }));
  onCell.owner({ cols: () => cols, fill: false }).autoFit();
  assert.ok(onCell.all(1, 'tbl-al-right'), 'the heading follows its cells');
  assert.ok(onCell.none(2, 'tbl-al-right'));
});

test('an explicit left wins over a stray numeric class', async t => {
  const cols = COLS.map(c => (c.key === 'edad' ? { key: 'edad', label: 'Edad', min: 50, align: 'left', resizable: false } : c));
  const f = await fixture(t, Object.assign({}, BASE, { cellClasses: [null, ['cnt-numeric']] }));
  f.owner({ cols: () => cols, fill: false }).autoFit();
  assert.ok(f.none(1, 'tbl-al-right'));
});

test('the filler column takes the spare width: table at 100%, its <col> unsized and marked', async t => {
  const f = await fixture(t, BASE);
  f.owner({ cols: () => COLS, fill: false }).autoFit();
  assert.equal(f.table.style.width, '100%');
  const filler = f.cols()[3];
  assert.equal(filler.style.width, '', 'no fixed width on the filler <col>');
  assert.equal(filler.style.display, '', 'the filler <col> stays in the grid');
  assert.ok(f.all(3, 'tbl-relleno'));
  assert.ok(f.none(0, 'tbl-relleno'));
});

test('a table without a filler keeps its pixel width', async t => {
  const f = await fixture(t, Object.assign({}, BASE, {
    labels: BASE.labels.slice(0, 3), natural: BASE.natural.slice(0, 3), rows: BASE.rows.map(r => r.slice(0, 3)) }));
  f.owner({ cols: () => COLS.slice(0, 3) }).autoFit();
  assert.match(f.table.style.width, /^\d+px$/);
});

test('stacked rows keep the marks; the stylesheet reads them only on a grid', async t => {
  const f = await fixture(t, Object.assign({}, BASE, { stacked: true }));
  f.owner({ cols: () => COLS, fill: false }).autoFit();
  assert.ok(f.all(1, 'tbl-al-right'));
  const css = fs.readFileSync(new URL('../static/root/admin-direct.css', import.meta.url), 'utf8');
  assert.match(css, /@media\(min-width:721px\)\{\s*\.cnt-table :is\(th,td\)\.tbl-al-right\{text-align:right;\}/);
});

test('no screen owns the filler rules: they live with the engine marks', () => {
  const css = fs.readFileSync(new URL('../static/root/admin-direct.css', import.meta.url), 'utf8');
  assert.match(css, /\.cnt-table :is\(th,td\)\.tbl-relleno\{padding:0;\}/);
  for (const screen of ['#sec-mis-turnos', '#sec-mis-pacientes']) {
    assert.ok(!css.includes(screen + " .cnt-table col[data-col='relleno']"), screen + ' sizes no filler of its own');
    assert.ok(!css.includes(screen + ' .cnt-table{width:100%!important;}'), screen + ' forces no table width');
  }
});
