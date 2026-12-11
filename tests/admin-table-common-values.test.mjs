// The same value in every visible row is said once, above the table, not in
// each row (the product owner, 2026-11-18: «factor out what you can, never
// repeat one content»). The engine measures it on every fit: when the rows
// differ again the column comes back and the line goes. A value the screen
// already names (the option chosen in a filter, a heading) gets no line.
import assert from 'node:assert/strict';
import test from 'node:test';

let sequence = 0;
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(setImmediate); };
function classes() {
  const values = new Set();
  return { add: x => values.add(x), remove: x => values.delete(x), contains: x => values.has(x),
    toggle(x, on) { if (on) values.add(x); else values.delete(x); } };
}
function events() {
  return { addEventListener() {}, removeEventListener() {} };
}
function attrs(node) {
  const a = new Map();
  return Object.assign(node, {
    setAttribute: (k, v) => a.set(k, String(v)), removeAttribute: k => a.delete(k),
    hasAttribute: k => a.has(k), getAttribute: k => (a.has(k) ? a.get(k) : null),
  });
}
function element(tag) {
  return attrs({ tagName: tag, style: {}, children: [], textContent: '', parentNode: null, className: '',
    appendChild(child) { this.children.push(child); child.parentNode = this; return child; } });
}
function cell(text, { control = false, href = '' } = {}) {
  // `href`: the cell holds one link (<a href>text</a>), with markup to compare and copy.
  const link = href ? { nodeType: 1, nextSibling: null, classList: classes(), hasAttribute: () => false,
    cloneNode: () => ({ tagName: 'A', href, textContent: text }) } : null;
  return attrs({ textContent: text, style: {}, children: [], clientWidth: 0, scrollWidth: 0,
    innerHTML: href ? `<a href="${href}">${text}</a>` : undefined, firstChild: link,
    querySelector: selector => ((control || href) && /button|a\[href\]/.test(selector) && !/^input/.test(selector) ? {} : null),
    getElementsByTagName: () => [], getBoundingClientRect: () => ({ width: 0 }) });
}
const said = n => (n.children && n.children.length ? n.children.map(said).join('') : n.textContent);
// The wrap's parent: insertBefore keeps an ordered list of what sits above the table.
function holder() {
  const kids = [];
  return {
    kids,
    insertBefore(node, ref) {
      const at = kids.indexOf(node); if (at !== -1) kids.splice(at, 1);
      const i = kids.indexOf(ref); kids.splice(i === -1 ? kids.length : i, 0, node);
      node.parentNode = this;
      node.nextSibling = ref;
    },
    removeChild(node) { const i = kids.indexOf(node); if (i !== -1) kids.splice(i, 1); node.parentNode = null; },
  };
}

async function fixture(t, { labels, rows, controls = [], links = {}, selects = [], headings = [] }) {
  const saved = new Map();
  const parent = holder();
  const medium = { clientWidth: 1200 };
  parent.insertBefore(medium, null);
  const headers = labels.map(label => cell(label));
  const body = { rows: rows.map((values, row) => ({ cells: values.map((v, i) => cell(v, {
    control: controls.includes(i), href: links[i] ? links[i](v, row) : '' })) })) };
  const root = {
    querySelectorAll: selector => (selector === 'select' ? selects
      : selector.startsWith('h1') ? headings.map(text => ({ textContent: text })) : []),
  };
  let colgroup = null;
  const table = {
    style: {}, classList: classes(), tHead: { rows: [{ cells: headers }] }, tBodies: [body], parentNode: medium,
    querySelector(selector) { return selector === 'colgroup' ? colgroup : null; },
    insertBefore(node) { colgroup = node; node.parentNode = table; },
    get firstChild() { return colgroup; },
    closest(selector) { return selector === '.cnt-table-wrap' ? medium : selector === 'section' ? root : null; },
    matches: selector => selector === '#comunes',
  };
  const document = Object.assign(events(), {
    readyState: 'loading', body: { classList: classes() },
    querySelectorAll: selector => selector === 'table' ? [table] : [],
    createElement: element,
    createTextNode: text => ({ textContent: text }),
  });
  const window = Object.assign(events(), {
    document, SANA_STATIC: {},
    sanaImportStatic: async () => ({ load: async () => ({}), get: (key, fallback) => fallback, set() {} }),
    requestAnimationFrame() { return 0; },
    cancelAnimationFrame() {},
    matchMedia: () => ({ matches: false }),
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
  const mod = await import(new URL(`../static/platform/admin-table.mjs?comunes=${++sequence}`, import.meta.url));
  await settle();
  return {
    mod, headers, body, parent, medium,
    hidden: i => [headers[i]].concat(body.rows.map(r => r.cells[i])).every(c => c.style.display === 'none'),
    shown: i => [headers[i]].concat(body.rows.map(r => r.cells[i])).every(c => !c.style.display),
    line: () => parent.kids.find(k => k.className === 'tbl-comun') || null,
    owner(cols, extra) {
      return mod.crear(Object.assign({ clave: 'comunes-' + sequence, selector: '#comunes', tablas: () => [table], cols: () => cols }, extra));
    },
  };
}

const COLS = [
  { key: 'nombre', label: 'Paciente', min: 120, flex: 2, resizable: false },
  { key: 'fecha', label: 'Fecha', min: 80, resizable: false },
  { key: 'cobertura', label: 'Cobertura', min: 80, flex: 1, resizable: false },
];
const DAY = {
  labels: ['Paciente', 'Fecha', 'Cobertura'],
  rows: [
    ['Ana Delhoy', 'Mié 18 nov', 'PAMI'],
    ['Bruno Paz', 'Mié 18 nov', 'IOMA'],
    ['Carla Ruiz', 'Mié 18 nov', 'PAMI'],
  ],
};

test('a column with one value in every row leaves the rows and is said once above the table', async t => {
  const f = await fixture(t, DAY);
  f.owner(COLS).autoFit();
  assert.ok(f.hidden(1), 'the date of a one-day list leaves every row');
  assert.ok(f.shown(0) && f.shown(2), 'columns whose rows differ stay');
  const line = f.line();
  assert.ok(line, 'one line above the table');
  assert.equal(line.textContent, 'Fecha: Mié 18 nov');
  assert.equal(f.parent.kids.indexOf(line), f.parent.kids.indexOf(f.medium) - 1, 'right above the table wrap');
  assert.equal(f.headers[1].hasAttribute('data-tbl-comun'), true, 'the export still keeps the column');
});

test('the rule is measured again on every fit: rows that differ again bring the column back', async t => {
  const f = await fixture(t, DAY);
  const owner = f.owner(COLS);
  owner.autoFit();
  assert.ok(f.hidden(1));
  f.body.rows[2].cells[1].textContent = 'Jue 19 nov';
  owner.autoFit();
  assert.ok(f.shown(1), 'the column is back');
  assert.equal(f.line(), null, 'and the line is gone');
  assert.equal(f.headers[1].hasAttribute('data-tbl-comun'), false);
});

test('two shared values share the one line', async t => {
  const f = await fixture(t, Object.assign({}, DAY, { rows: DAY.rows.map(r => [r[0], r[1], 'PAMI']) }));
  f.owner(COLS).autoFit();
  assert.ok(f.hidden(1) && f.hidden(2));
  assert.equal(f.line().textContent, 'Fecha: Mié 18 nov, Cobertura: PAMI');
});

test('the line says the values; the label stays only where the value needs it', async t => {
  const f = await fixture(t, Object.assign({}, DAY, { rows: DAY.rows.map(r => [r[0], r[1], 'Traumatología']) }));
  f.owner(COLS).autoFit();
  assert.equal(f.line().textContent, 'Fecha: Mié 18 nov, Traumatología', 'a date needs its label, a specialty says itself');
  const short = await fixture(t, Object.assign({}, DAY, { rows: DAY.rows.map(r => [r[0], 'Hoy', 'PAMI']) }));
  short.owner(COLS).autoFit();
  assert.equal(short.line().textContent, 'Fecha: Hoy, Cobertura: PAMI', 'one short word says nothing on its own');
  const forced = await fixture(t, Object.assign({}, DAY, { rows: DAY.rows.map(r => [r[0], r[1], 'Traumatología']) }));
  forced.owner([COLS[0], Object.assign({ comunEtiqueta: false }, COLS[1]), Object.assign({ comunEtiqueta: true }, COLS[2])]).autoFit();
  assert.equal(forced.line().textContent, 'Mié 18 nov, Cobertura: Traumatología', 'a column can decide it');
});

test('a value the screen already names gets no line, but still leaves the rows', async t => {
  const chosen = { selectedIndex: 1, options: [{ value: '', textContent: 'Todas' }, { value: 'pami', textContent: 'PAMI' }] };
  const f = await fixture(t, Object.assign({}, DAY, {
    rows: DAY.rows.map(r => [r[0], r[1], 'PAMI']), selects: [chosen], headings: ['Turnos del mié 18 nov'],
  }));
  f.owner(COLS).autoFit();
  assert.ok(f.hidden(1) && f.hidden(2));
  assert.equal(f.line(), null, 'the filter says PAMI and the heading says the day');
});

test('a one-word value inside a longer heading is not named; a whole part of a heading is', async t => {
  const rows = DAY.rows.map(r => [r[0], '1', r[2]]);
  const inside = await fixture(t, Object.assign({}, DAY, { rows, headings: ['Turnos del 1 de diciembre'] }));
  inside.owner(COLS).autoFit();
  assert.ok(inside.hidden(1));
  assert.equal(inside.line().textContent, 'Fecha: 1', 'the «1» of the heading is another 1');
  const part = await fixture(t, Object.assign({}, DAY, {
    rows: DAY.rows.map(r => [r[0], r[1], 'Cardiología']), headings: ['Ana Rojas · Cardiología:'],
  }));
  part.owner(COLS).autoFit();
  assert.equal(part.line().textContent, 'Fecha: Mié 18 nov', 'the service is a part of the heading, said once');
});

test('a column the person switched on stays in the rows', async t => {
  const f = await fixture(t, DAY);
  f.owner(COLS, { elegida: k => k === 'fecha' }).autoFit();
  assert.ok(f.shown(1), 'chosen in «Elegir columnas»');
  assert.equal(f.line(), null);
});

test('a single row, a cell with a control, `always` and `repite` columns are not factored', async t => {
  const one = await fixture(t, Object.assign({}, DAY, { rows: [DAY.rows[0]] }));
  one.owner(COLS).autoFit();
  assert.ok(one.shown(1), 'one row repeats nothing');
  assert.equal(one.line(), null);

  const links = await fixture(t, Object.assign({}, DAY, { controls: [1] }));
  links.owner(COLS).autoFit();
  assert.ok(links.shown(1), 'a link or a button belongs to its row');

  const kept = await fixture(t, DAY);
  kept.owner([COLS[0], Object.assign({ always: true }, COLS[1]), COLS[2]]).autoFit();
  assert.ok(kept.shown(1), '`always` stays');

  const repeated = await fixture(t, DAY);
  repeated.owner([COLS[0], Object.assign({ repite: true }, COLS[1]), COLS[2]]).autoFit();
  assert.ok(repeated.shown(1), '`repite` stays');

  const off = await fixture(t, DAY);
  off.owner(COLS, { sinComunes: true }).autoFit();
  assert.ok(off.shown(1), 'a screen can switch the rule off');
});

test('the same link in every row is said once, and the line keeps it a link', async t => {
  const center = v => '/admin/centers?item=' + v.toLowerCase().replace(/ /g, '-');
  const same = await fixture(t, Object.assign({}, DAY, {
    rows: DAY.rows.map(r => [r[0], r[1], 'Sampleton Hospital']), links: { 2: center },
  }));
  same.owner(COLS).autoFit();
  assert.ok(same.hidden(1) && same.hidden(2));
  const line = same.line();
  assert.equal(said(line), 'Fecha: Mié 18 nov, Sampleton Hospital');
  const copy = line.children.find(k => k.tagName === 'span').children[0];
  assert.equal(copy.href, '/admin/centers?item=sampleton-hospital', 'a copy of the link, not its text');

  const two = await fixture(t, Object.assign({}, DAY, {
    rows: DAY.rows.map(r => [r[0], r[1], 'Hospital']), links: { 2: (v, row) => '/admin/centers?item=h' + row },
  }));
  two.owner(COLS).autoFit();
  assert.ok(two.shown(2), 'the same words behind different links stay in their rows');
});

test('a cell spelled out again for the card layout counts once', async t => {
  const f = await fixture(t, DAY);
  const owner = f.owner(COLS);
  // «23 h» for the table and «23 h por semana» for the card, in one cell.
  const card = { nodeType: 1, nextSibling: null, classList: { contains: x => x === 'tbl-card-only' }, hasAttribute: () => false };
  const desk = { nodeType: 1, classList: classes(), hasAttribute: () => false, firstChild: { nodeType: 3, nodeValue: '23 h', nextSibling: null }, nextSibling: card };
  f.body.rows.forEach(r => Object.assign(r.cells[1], { nodeType: 1, firstChild: desk, textContent: '23 h23 h por semana' }));
  owner.autoFit();
  assert.equal(f.line().textContent, 'Fecha: 23 h');
});

test('filler cells are not a shared value', async t => {
  const f = await fixture(t, Object.assign({}, DAY, { rows: DAY.rows.map(r => [r[0], '—', r[2]]) }));
  f.owner(COLS).autoFit();
  assert.ok(f.hidden(1), 'an all-filler column hides as an empty one');
  assert.equal(f.line(), null, 'and says nothing');
});

test('disposing the table takes its line away', async t => {
  const f = await fixture(t, DAY);
  const owner = f.owner(COLS);
  owner.autoFit();
  assert.ok(f.line());
  owner.dispose();
  assert.equal(f.line(), null);
});
