/* usability-round35-signup.test.mjs — usability round 35, F10: the sign-up
   inside a veterinary booking asked for the owner's coverage and affiliate
   number («Domicilio y cobertura», the PUCO lookup). An animal has no
   coverage: the wizard of a centre that sees animals opens the sign-up
   without it, the same way the post-booking coverage step is already skipped
   there (`centroAnimales()`).

   Run:  node --test tests/usability-round35-signup.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as I18n from "../static/platform/i18n.mjs";
import * as Account from "../static/platform/account-form.mjs";

function fakeHost() {
  return {
    _innerHTML: "",
    get innerHTML() { return this._innerHTML; },
    set innerHTML(v) { this._innerHTML = v; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
  };
}

async function registro(opts) {
  const prev = { w: global.window, d: global.document, f: global.fetch };
  const byId = {};
  const document = {
    getElementById: (id) => byId[id] || null,
    createElement: () => ({}),
    head: { appendChild: (el) => { byId[el.id] = el; } },
    documentElement: { lang: "es" },
  };
  global.window = { document };
  global.document = document;
  global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
  I18n.setCatalog({});
  try {
    const host = fakeHost();
    await Account.renderAuth(host, opts || {});
    await new Promise((r) => setImmediate(r));
    return host.innerHTML;
  } finally {
    global.window = prev.w; global.document = prev.d; global.fetch = prev.f;
  }
}

test("a person's sign-up keeps «Domicilio y cobertura»", async () => {
  const html = await registro({});
  assert.ok(html.includes("Domicilio y cobertura"), html);
  assert.ok(html.includes('id="sc-os-sec"'));
});

test("the sign-up of an animal's booking asks no coverage: «Dónde vivís», no insurer block", async () => {
  const html = await registro({ sinCobertura: true });
  assert.ok(!html.includes("Domicilio y cobertura"), "no coverage step title");
  assert.ok(!html.includes('id="sc-os-sec"'), "no insurer / affiliate block");
  assert.ok(html.includes("Dónde vivís"), html);
  // the owner is still a person with a DNI: only the coverage goes
  assert.ok(html.includes('id="sc-dni"'), "the DNI stays");
});

test("the wizard opens its sign-up without coverage for a centre that sees animals", () => {
  const src = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
  const call = src.slice(src.indexOf("mod.renderAuth(authHost, {"), src.indexOf("mod.renderAuth(authHost, {") + 400);
  assert.match(call, /sinCobertura:\s*centroAnimales\(\)/);
});
