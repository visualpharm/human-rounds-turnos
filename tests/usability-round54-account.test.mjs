/* usability-round54-account.test.mjs — usability round 54, J2, the form's half.

   On the demo (Sampleton) the sign-up's «Localidad» suggested «Pinamar,
   Cariló…» and the postcode field showed 7167: the towns and their codes
   were written into the shared form. Rule: the form takes them from
   GET /api/account/config (`localidades`, the installation's own data —
   site_identity.localities()); with none it is a free text field with no
   town and no code of another installation.

   The same form serves the sign-up (renderAuth) and «Datos personales»
   (renderEditar), so both are checked. Each case imports its own copy of
   the module: the form asks for the configuration once per page.

   Run:  node --test tests/usability-round54-account.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as I18n from "../static/platform/i18n.mjs";

const SRC = readFileSync(new URL("../static/platform/account-form.mjs", import.meta.url), "utf8");
const DEMO = [{ nombre: "Sampleton", cp: "" }, { nombre: "Riverside", cp: "" }, { nombre: "Lakeview", cp: "" }];
const PINAMAR = [{ nombre: "Pinamar", cp: "7167" }, { nombre: "Ostende", cp: "7167" },
  { nombre: "Valeria del Mar", cp: "7167" }, { nombre: "Cariló", cp: "7167" }];
const OTHER = /Pinamar|Caril|Ostende|7167/;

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

let copy = 0;
async function rendered(localidades, run) {
  I18n.setCatalog({});
  const saved = ["window", "document", "fetch"].map((k) => [k, Object.getOwnPropertyDescriptor(globalThis, k)]);
  const byId = {};
  const document = {
    getElementById: (id) => byId[id] || null, createElement: () => ({}),
    head: { appendChild: (el) => { byId[el.id] = el; } }, documentElement: { lang: "es" },
    querySelector: () => null,
  };
  globalThis.window = { document, location: { pathname: "/service/x", search: "", hash: "" },
    SANA_STATIC: { "platform/i18n.mjs": new URL("../static/platform/i18n.mjs", import.meta.url).href } };
  globalThis.document = document;
  globalThis.fetch = (url) => Promise.resolve({ ok: true, json: () => Promise.resolve(
    url === "/api/account/config" ? (localidades ? { auth_mode: "password", localidades } : { auth_mode: "password" }) : {}) });
  try {
    copy += 1;
    const mod = await import("../static/platform/account-form.mjs?r54-" + copy);
    const host = fakeHost();
    await run(mod, host);
    for (let i = 0; i < 6; i += 1) await new Promise((r) => setImmediate(r));
    return host.innerHTML;
  } finally {
    for (const [k, d] of saved) { if (d) Object.defineProperty(globalThis, k, d); else delete globalThis[k]; }
  }
}
const signUp = (localidades) => rendered(localidades, (mod, host) => mod.renderAuth(host, {}));
const placeholderOf = (html, id) => (html.match(new RegExp('id="' + id + '" [^>]*placeholder="([^"]*)"')) ||
  html.match(new RegExp('placeholder="([^"]*)"[^>]*id="' + id + '"')) || [])[1];

test("J2: the demo's sign-up suggests Sampleton's towns, never Pinamar's, and no postcode", async () => {
  const html = await signUp(DEMO);
  assert.match(html, /id="sc-dom-loc"/);
  assert.doesNotMatch(html, OTHER, "another installation's town or code in the demo's form");
  assert.match(placeholderOf(html, "sc-dom-loc") || "", /^Sampleton, Riverside/);
  assert.equal(placeholderOf(html, "sc-dom-cp"), "");
});

test("J2: Pinamar's sign-up still suggests its own towns and its postcode", async () => {
  const html = await signUp(PINAMAR);
  assert.match(placeholderOf(html, "sc-dom-loc") || "", /^Pinamar, Ostende/);
  assert.equal(placeholderOf(html, "sc-dom-cp"), "7167");
});

test("J2: an installation that names no town gets a free text field, no town and no code", async () => {
  const html = await signUp(null);
  assert.match(html, /id="sc-dom-loc"/);
  assert.doesNotMatch(html, OTHER, html.slice(0, 200));
  assert.equal(placeholderOf(html, "sc-dom-loc"), "");
});

test("J2: «Datos personales» takes the same towns, never the hard-coded ones", async () => {
  const html = await rendered(DEMO, (mod, host) => mod.renderEditar(host, {
    usuario: { dni: "90000054", nombre: "Prueba", apellido: "Cincuenta", domicilio: {} }, onSave() {} }));
  assert.match(html, /id="sc-dom-loc"/);
  assert.doesNotMatch(html, OTHER);
});

test("J2: the shared form holds no town list of its own", () => {
  assert.doesNotMatch(SRC, /Caril[oó]|Valeria del Mar|Villa Gesell|7167/);
});
