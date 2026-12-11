// «Copiado» after copying a DNI on the patient site (no panel toast there):
// NVDA + Chrome (2026-11-20) never announce a live region that enters the page
// already holding its text, and the old notice was rebuilt that way on every
// copy. The notice node is kept and reused; the first message follows a moment
// after the node is in the page. The real format.mjs runs against a small DOM.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("../packs/ar/country.json", import.meta.url), "utf8")).phone;

function el(tag) {
  return {
    tagName: tag.toUpperCase(), id: "", textContent: "", style: {}, attrs: {}, parentNode: null,
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    remove() { if (this.parentNode) this.parentNode.removeChild(this); },
  };
}
const body = { children: [],
  appendChild(n) { n.parentNode = body; body.children.push(n); return n; },
  removeChild(n) { body.children = body.children.filter((c) => c !== n); n.parentNode = null; } };
const listeners = {};
globalThis.document = {
  body, head: { appendChild() {} },
  createElement: el,
  getElementById: (id) => body.children.find((n) => n.id === id) || null,
  addEventListener: (type, fn) => { listeners[type] = fn; },
};
globalThis.window = globalThis;
const timers = [];
let nextTimer = 0;
globalThis.setTimeout = (fn, ms) => { nextTimer += 1; timers.push({ id: nextTimer, fn, ms }); return nextTimer; };
globalThis.clearTimeout = (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); };
Object.defineProperty(globalThis, "navigator", { configurable: true,
  value: { clipboard: { writeText: () => Promise.resolve() } } });
const fire = () => timers.splice(0).forEach((t) => t.fn());

const F = await import("../static/platform/format.mjs");
const copiar = async () => {
  const target = { closest: (s) => (s === "[data-copy-dni]" ? { getAttribute: () => "30123456" } : null) };
  listeners.click({ target });
  await Promise.resolve(); await Promise.resolve();
};

test("the copy notice enters the page empty, then says «Copiado»; the next copy reuses it", async () => {
  assert.match(F.dniHtml("30123456"), /data-copy-dni/);   // installs the copy handler
  await copiar();
  const aviso = document.getElementById("dni-cp-aviso");
  assert.ok(aviso, "the notice is in the page");
  assert.equal(aviso.getAttribute("role"), "status");
  assert.equal(aviso.textContent, "", "the live region is in the page before its first message");
  fire();
  assert.equal(aviso.textContent, "Copiado");
  fire();                                               // the notice goes away …
  assert.equal(aviso.textContent, "");
  assert.equal(document.getElementById("dni-cp-aviso"), aviso, "… but its live region stays");
  await copiar();
  fire();
  assert.equal(document.getElementById("dni-cp-aviso"), aviso, "the second copy reuses the same live region");
  assert.equal(aviso.textContent, "Copiado");
  // A copy while «Copiado» is still up clears it and writes it again: the same
  // text rewritten over itself is not announced. A double click writes once.
  await copiar();
  assert.equal(aviso.textContent, "", "a repeated notice clears the region first");
  await copiar();
  const escrituras = timers.filter((t) => t.ms === 150).length;
  assert.equal(escrituras, 1, "two quick copies wait for one write");
  fire();
  assert.equal(aviso.textContent, "Copiado");
});
