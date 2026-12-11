// The shared keyboard layer (static/platform/a11y.mjs): one helper for every
// modal window (Tab stays inside, focus goes in on open and back to the opener
// on close, Escape presses the window's own close control) and one «Saltar al
// contenido» link as the first Tab stop of every page.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const { focusables, wrapTarget, openModals, installModals, installSkipLink } =
  await import(join(ROOT, 'static/platform/a11y.mjs'));

const FOCUS_TAGS = ['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY', 'IFRAME', 'EMBED'];
const MATCH = {
  'a[href], button, input, select, textarea, summary, iframe, embed, object, audio[controls], video[controls], [tabindex], [contenteditable]':
    (n) => (n.tagName === 'A' ? n.hasAttribute('href') : FOCUS_TAGS.includes(n.tagName)) || n.hasAttribute('tabindex'),
  '[role="dialog"], [role="listbox"], [role="menu"], .df-pop': (n) => ['dialog', 'listbox', 'menu'].includes(n.getAttribute('role')) || n.className === 'df-pop',
  ':disabled': (n) => { let p = n; while (p) { if (p.tagName === 'FIELDSET' && p.hasAttribute('disabled')) return true; p = p.parent; } return false; },
  '[role="dialog"][aria-modal="true"]': (n) => n.getAttribute('role') === 'dialog' && n.getAttribute('aria-modal') === 'true',
  '[hidden], [inert], [aria-hidden="true"]': (n) => n.hasAttribute('hidden') || n.hasAttribute('inert') || n.getAttribute('aria-hidden') === 'true',
  '[data-modal-close], .solmod-x, .pz-close, .hr-x': (n) => n.hasAttribute('data-modal-close') || /\b(solmod-x|pz-close|hr-x)\b/.test(n.className),
  '[autofocus]': (n) => n.hasAttribute('autofocus'),
  'a.hr-skip': (n) => n.tagName === 'A' && n.className === 'hr-skip',
  'main, [role=main]': (n) => n.tagName === 'MAIN' || n.getAttribute('role') === 'main',
  h1: (n) => n.tagName === 'H1',
};

class Node {
  constructor(doc, tag, attrs = {}) {
    this.doc = doc; this.tagName = tag.toUpperCase(); this.nodeType = 1; this.attrs = {}; this.kids = []; this.parent = null;
    this.listeners = {}; this.className = ''; this.textContent = ''; this.clicks = 0;
    Object.entries(attrs).forEach(([k, v]) => (k === 'class' ? (this.className = v) : this.setAttribute(k, v)));
  }
  get id() { return this.attrs.id || ''; }
  set id(v) { this.attrs.id = v; }
  get href() { return this.attrs.href; }
  set href(v) { this.attrs.href = v; }
  get firstChild() { return this.kids[0] || null; }
  get isConnected() { let n = this; while (n.parent) n = n.parent; return n === this.doc.documentElement; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  hasAttribute(k) { return k in this.attrs; }
  removeAttribute(k) { delete this.attrs[k]; }
  matches(sel) { if (!MATCH[sel]) throw new Error('stub: selector ' + sel); return MATCH[sel](this); }
  closest(sel) { let n = this; while (n) { if (n.matches(sel)) return n; n = n.parent; } return null; }
  contains(n) { while (n) { if (n === this) return true; n = n.parent; } return false; }
  querySelectorAll(sel) { const out = []; const walk = (n) => n.kids.forEach((k) => { if (k.matches(sel)) out.push(k); walk(k); }); walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  append(...kids) { kids.forEach((k) => { k.parent = this; this.kids.push(k); }); return this; }
  appendChild(k) { this.append(k); return k; }
  insertBefore(k, ref) { k.parent = this; const at = ref ? this.kids.indexOf(ref) : this.kids.length; this.kids.splice(at, 0, k); return k; }
  remove() { if (this.parent) this.parent.kids = this.parent.kids.filter((k) => k !== this); this.parent = null; }
  addEventListener(k, fn) { (this.listeners[k] ||= []).push(fn); }
  focus() { this.doc.activeElement = this; this.doc.fire('focusin', { target: this }); }
  click() { this.clicks += 1; const e = { type: 'click', prevented: false, preventDefault() { this.prevented = true; } }; (this.listeners.click || []).forEach((fn) => fn(e)); return e; }
  scrollIntoView() { this.scrolled = true; }
}

function page() {
  const listeners = {};
  const doc = {
    activeElement: null, readyState: 'complete',
    addEventListener(k, fn) { (listeners[k] ||= []).push(fn); },
    removeEventListener(k, fn) { listeners[k] = (listeners[k] || []).filter((f) => f !== fn); },
    fire(k, e) { (listeners[k] || []).forEach((fn) => fn(e)); },
    createElement(tag) { return new Node(doc, tag); },
    querySelectorAll(sel) { return doc.documentElement.querySelectorAll(sel); },
    querySelector(sel) { return doc.documentElement.querySelector(sel); },
    getElementById(id) { const walk = (n) => { for (const k of n.kids) { if (k.id === id) return k; const f = walk(k); if (f) return f; } return null; }; return walk(doc.documentElement); },
  };
  const el = (tag, attrs) => new Node(doc, tag, attrs);
  doc.documentElement = el('html');
  doc.head = el('head');
  doc.body = el('body');
  doc.documentElement.append(doc.head, doc.body);
  doc.activeElement = doc.body;
  const key = (k, shiftKey = false) => {
    const e = { key: k, shiftKey, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    doc.fire('keydown', e);
    return e;
  };
  return { doc, el, key };
}

function withModal() {
  const p = page();
  const opener = p.el('button');
  const other = p.el('input');
  const modal = p.el('div', { role: 'dialog', 'aria-modal': 'true' });
  const close = p.el('button', { class: 'solmod-x hr-x' });
  const field = p.el('input');
  const off = p.el('button', { tabindex: '-1' });
  const save = p.el('button');
  modal.append(close, field, off, save);
  p.doc.body.append(opener, other);
  const api = installModals(p.doc);
  const open = () => { opener.focus(); p.doc.body.append(modal); api.sync(); };
  const shut = () => { modal.remove(); api.sync(); };
  return { ...p, opener, other, modal, close, field, save, api, open, shut };
}

test('wrapTarget turns only at the two ends of the window', () => {
  const [a, b, c] = ['a', 'b', 'c'];
  assert.equal(wrapTarget([a, b, c], c, false), a);
  assert.equal(wrapTarget([a, b, c], a, true), c);
  assert.equal(wrapTarget([a, b, c], b, false), null, 'a middle stop is the browser\'s own move');
  assert.equal(wrapTarget([a, b, c], b, true), null);
  assert.equal(wrapTarget([a, b, c], 'outside', false), a, 'focus outside the window comes back in');
  assert.equal(wrapTarget([a, b, c], 'outside', true), c);
  assert.equal(wrapTarget([], a, false), undefined);
});

test('a window that opens takes focus and one that closes gives it back to its opener', () => {
  const p = withModal();
  p.open();
  assert.deepEqual(openModals(p.doc), [p.modal]);
  assert.equal(p.doc.activeElement, p.close, 'the first control of the window');
  p.shut();
  assert.equal(p.doc.activeElement, p.opener);
});

test('a window with nothing to focus takes focus itself', () => {
  const p = page();
  const modal = p.el('div', { role: 'dialog', 'aria-modal': 'true' });
  const api = installModals(p.doc);
  p.doc.body.append(modal); api.sync();
  assert.equal(p.doc.activeElement, modal);
  assert.equal(modal.getAttribute('tabindex'), '-1');
});

test('Tab never leaves an open window, in either direction', () => {
  const p = withModal();
  p.open();
  assert.deepEqual(focusables(p.modal), [p.close, p.field, p.save], 'tabindex=-1 is not a stop');
  p.save.focus();
  assert.equal(p.key('Tab').defaultPrevented, true);
  assert.equal(p.doc.activeElement, p.close);
  assert.equal(p.key('Tab', true).defaultPrevented, true);
  assert.equal(p.doc.activeElement, p.save);
  p.field.focus();
  assert.equal(p.key('Tab').defaultPrevented, false, 'inside, the browser moves');
  p.doc.activeElement = p.other;
  p.key('Tab');
  assert.equal(p.doc.activeElement, p.close, 'focus that escaped is brought back');
});

test('with no window open Tab and Escape are nobody\'s business', () => {
  const p = withModal();
  p.other.focus();
  assert.equal(p.key('Tab').defaultPrevented, false);
  assert.equal(p.key('Escape').defaultPrevented, false);
  assert.equal(p.close.clicks, 0);
});

test('Escape presses the close control of a window that did not close by itself', async () => {
  const p = withModal();
  p.open();
  p.key('Escape');
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(p.close.clicks, 1);
});

test('a window that closed itself on Escape is not closed twice', async () => {
  const p = withModal();
  p.open();
  p.key('Escape');
  p.shut();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(p.close.clicks, 0);
  assert.equal(p.doc.activeElement, p.opener);
});

test('Escape taken by a list inside the window does not close the window', async () => {
  const p = withModal();
  p.open();
  const e = p.key('Escape');
  e.defaultPrevented = true; // the list's own handler, later in the same dispatch
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(p.close.clicks, 0);
});

test('a list or a picker the window opened beside itself keeps its own Tab', () => {
  const p = withModal();
  p.open();
  const list = p.el('div', { role: 'listbox' });
  const option = p.el('button');
  list.append(option);
  p.doc.body.append(list);
  option.focus();
  assert.equal(p.key('Tab').defaultPrevented, false);
  assert.equal(p.doc.activeElement, option);
});

test('the window opened last is on top, wherever it sits in the page', () => {
  const p = withModal();
  const viewer = p.el('div', { role: 'dialog', 'aria-modal': 'true', hidden: '' });
  const zoom = p.el('button');
  viewer.append(zoom);
  p.doc.body.insertBefore(viewer, p.opener); // built once, early in the page
  p.open();
  viewer.removeAttribute('hidden'); p.api.sync();
  assert.equal(p.doc.activeElement, zoom);
  assert.equal(p.key('Tab').defaultPrevented, true);
  assert.equal(p.doc.activeElement, zoom, 'Tab turns inside the viewer, not the window under it');
});

test('a press that focuses nothing still names the opener, and a press on the page forgets the old one', () => {
  const p = withModal();
  p.other.focus();
  p.doc.activeElement = p.doc.body; // Safari: the pressed button takes no focus
  p.doc.fire('pointerdown', { target: p.opener });
  p.doc.body.append(p.modal); p.api.sync();
  p.shut();
  assert.equal(p.doc.activeElement, p.opener, 'not the field used before');

  const q = withModal();
  q.other.focus();
  q.doc.activeElement = q.doc.body;
  q.doc.fire('pointerdown', { target: q.doc.body });
  q.doc.body.append(q.modal); q.api.sync();
  q.shut();
  assert.notEqual(q.doc.activeElement, q.other, 'no control is given a focus it never had');
});

test('a window that can hold focus is read by its name first', () => {
  const p = page();
  const modal = p.el('div', { role: 'dialog', 'aria-modal': 'true', tabindex: '-1' });
  modal.append(p.el('button', { class: 'solmod-x' }));
  const api = installModals(p.doc);
  p.doc.body.append(modal); api.sync();
  assert.equal(p.doc.activeElement, modal, 'not its close button: a second Enter would close it');
});

test('the stops are the ones Tab really makes', () => {
  const p = page();
  const root = p.el('div');
  const a = p.el('input'); a.type = 'radio'; a.name = 'g';
  const b = p.el('input'); b.type = 'radio'; b.name = 'g'; b.checked = true;
  const set = p.el('fieldset', { disabled: '' });
  const dead = p.el('button');
  set.append(dead);
  const pdf = p.el('embed');
  root.append(a, b, set, pdf);
  p.doc.body.append(root);
  assert.deepEqual(focusables(root), [b, pdf]);
  b.checked = false;
  assert.deepEqual(focusables(root), [a, pdf], 'no radio checked: the first of the group');
});

test('a window that only stopped being modal keeps the focus it has', () => {
  const p = withModal();
  p.open();
  p.field.focus();
  p.modal.setAttribute('aria-modal', 'false'); p.api.sync();
  assert.equal(p.doc.activeElement, p.field);
});

test('a window that already sent focus somewhere live keeps its choice', () => {
  const p = withModal();
  p.open();
  p.modal.remove();
  p.other.focus();
  p.api.sync();
  assert.equal(p.doc.activeElement, p.other);
});

test('a native <dialog> and a non-modal panel are left alone', () => {
  const p = page();
  const native = p.el('dialog', { role: 'dialog', 'aria-modal': 'true' });
  const beside = p.el('div', { role: 'dialog', 'aria-modal': 'false' });
  const hidden = p.el('div', { role: 'dialog', 'aria-modal': 'true', hidden: '' });
  p.doc.body.append(native, beside, hidden);
  assert.deepEqual(openModals(p.doc), []);
});

test('«Saltar al contenido» is the first element of the page and moves focus to <main>', () => {
  const p = page();
  const nav = p.el('a', { href: '/' });
  const main = p.el('main');
  p.doc.body.append(nav, main);
  const link = installSkipLink(p.doc, 'Saltar al contenido');
  assert.equal(p.doc.body.firstChild, link);
  assert.equal(link.textContent, 'Saltar al contenido');
  assert.equal(link.href, '#contenido');
  assert.equal(main.id, 'contenido');
  assert.ok(p.doc.getElementById('hr-skip-styles'), 'its own style travels with it');
  const e = link.click();
  assert.equal(e.prevented, true, 'the address keeps its hash');
  assert.equal(p.doc.activeElement, main);
  assert.equal(main.getAttribute('tabindex'), '-1');
  assert.equal(installSkipLink(p.doc, 'x'), link, 'one link per page');
});

test('a page without <main> skips to its title; a page with neither gets no link', () => {
  const p = page();
  const h1 = p.el('h1', { id: 'titulo' });
  p.doc.body.append(h1);
  assert.equal(installSkipLink(p.doc, 'Saltar al contenido').href, '#titulo');
  const empty = page();
  assert.equal(installSkipLink(empty.doc, 'x'), null);
});

test('the link is hidden until focused and both surfaces load the one module', () => {
  const src = fs.readFileSync(join(ROOT, 'static/platform/a11y.mjs'), 'utf8');
  assert.match(src, /\.hr-skip\{[^}]*transform:translateY\(-200%\)/);
  assert.match(src, /\.hr-skip:focus,\.hr-skip:focus-visible\{transform:none/);
  assert.match(fs.readFileSync(join(ROOT, 'templates/admin/base.html'), 'utf8'), /static\('platform\/a11y\.mjs'\)/);
  assert.match(fs.readFileSync(join(ROOT, 'static/platform/nav.mjs'), 'utf8'), /SANA_STATIC\["platform\/a11y\.mjs"\]/);
  assert.equal(JSON.parse(fs.readFileSync(join(ROOT, 'locales/es/nav.json'), 'utf8'))['nav.skip_to_content'], 'Saltar al contenido');
});

test('the calendar\'s card is a named modal window like the queue\'s', () => {
  const src = fs.readFileSync(join(ROOT, 'static/platform/admin-content.mjs'), 'utf8');
  assert.match(src, /class="solmod" role="dialog" aria-modal="true" tabindex="-1" aria-label="/);
});

test('«Subí tu orden» shows this service\'s «Cómo prepararte» only when there is a guide', () => {
  const src = fs.readFileSync(join(ROOT, 'app/modules/turnos/service.mjs'), 'utf8');
  assert.match(src, /\(PAIR \? "" : '<div id="wz-orden-prep" style="margin-top:24px;"><\/div>'\)/);
  assert.match(src, /function ordenPrep\(\) \{\s*loadPrep\(\)\.then\(function \(\) \{[\s\S]{0,200}currentStep !== "orden"\) return;[\s\S]{0,220}if \(entry\) box\.innerHTML = prepCardHtml\(/);
});
