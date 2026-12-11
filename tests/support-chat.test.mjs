// The panel's «Ayuda» button (static/platform/support-chat.mjs): what the
// browser adds to the conversation is the screen's path only — never a query,
// a hash or an id that could name a patient.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const { screenOf, attributesFor, mount, sameOwner, freshMark, forgetSession, userFor } = await import(join(ROOT, 'static/platform/support-chat.mjs'));

test('the screen is the /admin/<screen> path only', () => {
  assert.equal(screenOf('/admin/pacientes'), '/admin/pacientes');
  assert.equal(screenOf('/admin/pacientes/30123456'), '/admin/pacientes');
  assert.equal(screenOf('/admin'), '/admin');
  assert.equal(screenOf('/admin/'), '/admin');
  assert.equal(screenOf('/admin/30123456'), '/admin');
  assert.equal(screenOf('/somewhere'), '/admin');
  assert.equal(screenOf(undefined), '/admin');
});

test('the attributes are the server\'s plus the screen', () => {
  const cfg = { attributes: { role: 'medico', installation: 'pinamar.humanrounds.org', ui_language: 'es' } };
  assert.deepEqual(attributesFor(cfg, '/admin/agenda'), { ...cfg.attributes, screen: '/admin/agenda' });
  assert.deepEqual(attributesFor({}, '/admin/cola'), { screen: '/admin/cola' });
});

test('setUser gets the identifier_hash only when the server sent one', () => {
  assert.deepEqual(userFor({ name: 'Ana', identifier_hash: 'abc' }), { name: 'Ana', identifier_hash: 'abc' });
  assert.deepEqual(userFor({ name: 'Ana', identifier_hash: null }), { name: 'Ana' });
  assert.deepEqual(userFor({ name: 'Ana' }), { name: 'Ana' });
});

test('another staff member\'s Chatwoot session is not reused', () => {
  assert.equal(sameOwner(null, { identifier: 'a1' }), true);
  assert.equal(sameOwner({ id: 'a1', at: 1 }, { identifier: 'a1' }), true);
  assert.equal(sameOwner({ id: 'a1', at: 1 }, { identifier: 'b2' }), false);
  assert.equal(sameOwner({ id: '', at: 1 }, { identifier: null }), true);
  assert.equal(sameOwner({ id: 'a1', signed: true, at: 1 }, { identifier: 'a1', identifier_hash: 'h' }), true);
  assert.equal(sameOwner({ id: 'a1', at: 1 }, { identifier: 'a1', identifier_hash: 'h' }), false);
  assert.equal(sameOwner({ id: 'a1', signed: true, at: 1 }, { identifier: 'a1' }), false);
  assert.equal(sameOwner({ id: 'a1', at: 1 }, { identifier: null }), false);
});

test('the SDK preloads only within 2 hours of the last press', () => {
  const now = 10 * 60 * 60 * 1000;
  assert.equal(freshMark(null, now), false);
  assert.equal(freshMark({ id: 'a', at: now - 60 * 1000 }, now), true);
  assert.equal(freshMark({ id: 'a', at: now - 3 * 60 * 60 * 1000 }, now), false);
  assert.equal(freshMark({ id: 'a', at: now + 60 * 1000 }, now), false);
});

test('another person\'s Chatwoot cookies are dropped', () => {
  const written = [];
  const doc = { set cookie(v) { written.push(v); } };
  forgetSession({ website_token: 'tok123456' }, doc);
  assert.deepEqual(written.map(v => v.split('=')[0]), ['cw_conversation', 'cw_user_tok123456']);
  assert.ok(written.every(v => v.includes('Max-Age=0') && v.includes('path=/')));
});

test('no button, nothing happens', () => {
  assert.equal(mount(null), null);
});

test('the SDK is not loaded with the page, only on press or for a running conversation', () => {
  const src = readFileSync(join(ROOT, 'static/platform/support-chat.mjs'), 'utf8');
  const mountBody = src.slice(src.indexOf('export function mount'));
  assert.match(mountBody, /addEventListener\("click"/);
  assert.match(mountBody, /cw_conversation=/);
  assert.match(src, /hideMessageBubble: true/);
});

test('while Chatwoot loads «Escribir a soporte» stays enabled, and the chat opening closes «Ayuda»', () => {
  const src = readFileSync(join(ROOT, 'static/platform/support-chat.mjs'), 'utf8');
  const click = src.slice(src.indexOf('button.addEventListener("click"'), src.indexOf('button.hidden = false;'));
  assert.match(click, /if \(busy\) return;[\s\S]*setAttribute\("aria-busy", "true"\)/);
  assert.match(click, /cw\.toggle\(\);\s*done\(\);[\s\S]*new CustomEvent\("help:close", \{ bubbles: true \}\)/);
  assert.doesNotMatch(src, /disabled = true/, 'never a greyed-out button while it loads');
  assert.doesNotMatch(src, /inert|aria-modal="true"|showModal/, 'nothing blocks the screen while it loads');
  assert.match(click, /button\.textContent = button\.dataset\.connecting/, 'it says «Conectando…» while it loads');
  assert.match(src, /if \(label !== null\) \{ button\.textContent = label; label = null; \}/, 'and gets its name back after');
});
