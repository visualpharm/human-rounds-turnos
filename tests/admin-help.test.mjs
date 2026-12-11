// The panel's «Ayuda» window (static/platform/admin-help.mjs, staff round 5
// H2): «Ayuda» opens the tips, the window sits beside the screen (no trap),
// and every way of closing it gives focus back to «Ayuda»; the support chat
// opening closes it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const { mount } = await import(join(ROOT, 'static/platform/admin-help.mjs'));

class Node {
  constructor(doc, name) { this.doc = doc; this.name = name; this.attrs = {}; this.listeners = {}; this.kids = []; this.parent = null; this.hidden = false; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(k, fn) { (this.listeners[k] ||= []).push(fn); }
  dispatchEvent(e) { let n = this; while (n) { (n.listeners[e.type] || []).forEach((fn) => fn(e)); n = e.bubbles ? n.parent : null; } }
  click() { this.dispatchEvent({ type: 'click', bubbles: true }); }
  focus() { this.doc.activeElement = this; }
  append(...kids) { kids.forEach((k) => { k.parent = this; this.kids.push(k); }); }
  contains(n) { while (n) { if (n === this) return true; n = n.parent; } return false; }
  querySelector(sel) { const walk = (n) => { for (const k of n.kids) { if (k.name === sel) return k; const f = walk(k); if (f) return f; } return null; }; return walk(this); }
}

function page(t) {
  const listeners = {};
  const doc = { activeElement: null, addEventListener(k, fn) { (listeners[k] ||= []).push(fn); } };
  const prev = Object.getOwnPropertyDescriptor(globalThis, 'document');
  globalThis.document = doc;
  t.after(() => (prev ? Object.defineProperty(globalThis, 'document', prev) : delete globalThis.document));
  const body = new Node(doc, 'body');
  const opener = new Node(doc, '[data-help-open]');
  const panel = new Node(doc, '[data-help]');
  panel.hidden = true;
  const closer = new Node(doc, '[data-help-close]');
  const chat = new Node(doc, '[data-support-chat]');
  const elsewhere = new Node(doc, 'input');
  panel.append(closer, chat);
  body.append(opener, panel, elsewhere);
  const key = (k) => { const e = { key: k, prevented: false, preventDefault() { this.prevented = true; } }; (listeners.keydown || []).forEach((fn) => fn(e)); return e; };
  doc.activeElement = body;
  return { doc, opener, panel, closer, chat, elsewhere, key, api: mount(opener, panel) };
}

test('«Ayuda» opens the window and moves focus into it', (t) => {
  const p = page(t);
  p.opener.focus(); p.opener.click();
  assert.equal(p.panel.hidden, false);
  assert.equal(p.opener.getAttribute('aria-expanded'), 'true');
  assert.equal(p.doc.activeElement, p.panel);
});

for (const [how, act] of [
  ['Escape', (p) => assert.equal(p.key('Escape').prevented, true)],
  ['«Cerrar»', (p) => p.closer.click()],
  ['«Ayuda» again', (p) => p.opener.click()],
]) {
  test(`${how} closes the window and focus returns to «Ayuda»`, (t) => {
    const p = page(t);
    p.opener.click();
    act(p);
    assert.equal(p.panel.hidden, true);
    assert.equal(p.opener.getAttribute('aria-expanded'), 'false');
    assert.equal(p.doc.activeElement, p.opener);
  });
}

test('the window is beside the screen: working elsewhere keeps it open and Escape there is not taken', (t) => {
  const p = page(t);
  p.opener.click();
  p.elsewhere.focus();
  const e = p.key('Escape');
  assert.equal(e.prevented, false, "another control's Escape is left to it");
  assert.equal(p.panel.hidden, false);
  assert.equal(p.doc.activeElement, p.elsewhere);
});

test('the chat opening closes the window', (t) => {
  const p = page(t);
  p.opener.click();
  p.chat.focus();
  p.chat.dispatchEvent({ type: 'help:close', bubbles: true });
  assert.equal(p.panel.hidden, true);
  assert.equal(p.doc.activeElement, p.opener, 'focus inside the closed window goes back to «Ayuda»');
});

test('no «Ayuda», nothing happens', () => {
  assert.equal(mount(null, null), null);
});

// «Tu opinión»: the form is loaded on the first press only, is told the screen behind it,
// and its picture leaves the floating buttons and windows out; opening it closes «Ayuda».
test('«Tu opinión» loads the form once, with the screen and a picture without the windows', async (t) => {
  const p = page(t);
  const { mountFeedback } = await import(join(ROOT, 'static/platform/admin-help.mjs'));
  const opener = new Node(p.doc, '[data-feedback-open]');
  const panel = new Node(p.doc, '[data-feedback]');
  panel.hidden = true;
  panel.dataset = { form: 'form.mjs', shot: 'shot.mjs', failed: 'No se pudo abrir.' };
  const host = new Node(p.doc, '[data-feedback-form]');
  const status = new Node(p.doc, '[data-feedback-status]');
  panel.append(host, status);
  const loads = []; const seen = {}; let focused = 0; let reopened = 0;
  const load = async (url) => {
    loads.push(url);
    if (url === 'shot.mjs') return { capture: async (o) => { seen.exclude = o.exclude; return 'data:image/jpeg;base64,AAAA'; } };
    return { mount(h, o) { seen.host = h; seen.options = o; return { focus() { focused += 1; }, reopen() { reopened += 1; } }; } };
  };
  const api = mountFeedback(opener, panel, { load, where: () => '/admin/cola?item=x', onOpen: () => p.api.close(false) });
  p.opener.click();
  opener.click();
  await new Promise((r) => setImmediate(r));
  assert.equal(p.panel.hidden, true, 'the help window closed');
  assert.equal(panel.hidden, false);
  assert.deepEqual(loads, ['form.mjs']);
  assert.equal(seen.host, host);
  assert.equal(seen.options.status, status);
  assert.equal(seen.options.page(), '/admin/cola?item=x');
  assert.equal(focused, 1);
  assert.equal(await seen.options.screenshot(), 'data:image/jpeg;base64,AAAA');
  assert.deepEqual(seen.exclude, ['.adm-float', '.adm-help']);
  api.close(true); opener.click();
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(loads, ['form.mjs', 'shot.mjs'], 'the form is not loaded twice');
  assert.equal(focused, 2);
  assert.equal(reopened, 1, 'a second opening ticks the picture again');
});

test('«Tu opinión» says so when the form cannot be loaded, and tries again on the next press', async (t) => {
  const p = page(t);
  const { mountFeedback } = await import(join(ROOT, 'static/platform/admin-help.mjs'));
  const opener = new Node(p.doc, '[data-feedback-open]');
  const panel = new Node(p.doc, '[data-feedback]');
  panel.hidden = true;
  panel.dataset = { form: 'form.mjs', shot: 'shot.mjs', failed: 'No se pudo abrir.' };
  const status = new Node(p.doc, '[data-feedback-status]');
  status.hidden = true;
  panel.append(new Node(p.doc, '[data-feedback-form]'), status);
  let tries = 0;
  const api = mountFeedback(opener, panel, { load: async () => { tries += 1; throw new Error('offline'); }, where: () => '/admin/cola' });
  opener.click();
  await new Promise((r) => setImmediate(r));
  assert.equal(status.textContent, 'No se pudo abrir.');
  assert.equal(status.hidden, false);
  api.close(true); opener.click();
  await new Promise((r) => setImmediate(r));
  assert.equal(tries, 2);
});

test('Feedback and Help sit on the bottom edge and every surface under them ends with room to clear them', async () => {
  // 2026-11-29: the two buttons covered the request card's last row («Aprobar»).
  const { readFileSync } = await import('node:fs');
  const css = readFileSync(join(ROOT, 'static/root/admin-direct.css'), 'utf8');
  const sol = readFileSync(join(ROOT, 'static/platform/admin-solicitudes.mjs'), 'utf8');
  assert.match(css, /\.adm-float\{position:fixed;right:16px;bottom:0;/);
  assert.match(css, /\.adm-support-btn\{[^}]*min-height:36px;[^}]*border-radius:10px 10px 0 0;/);
  assert.match(css, /body:has\(\.adm-support-btn:not\(\[hidden\]\)\)\{--adm-float-room:52px;\}/);
  assert.match(css, /\.adm5-main\{padding-bottom:var\(--adm-float-room\);\}/);
  assert.match(css, /\.sol-det::after\{content:"";display:block;flex:none;height:var\(--adm-float-room,0\);\}/);
  assert.ok(sol.includes('max-height:calc(100vh - 44px - var(--adm-float-room,0px))'), 'the sticky request card stops above the buttons');
});
