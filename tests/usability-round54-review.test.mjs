/* usability-round54-review.test.mjs — code review of usability round 54, the front end's half.

   R2: «Localidad» drawn while its list is still empty (no town, or «Datos
   personales» painted before /api/account/config answered) showed the list's
   arrow over nothing. It is hidden while the list is empty and shown once the
   configuration brings towns.
   R3: a typed town matched by «contains» took the first town holding it even
   when that one had no code, so a later town with a code never filled it.
   R4: the joined-rows pass of the home search had a fallback to every word
   that could never run (no key word → nothing joined), and read the key words
   twice.
   Phone hint: the sign-up's «Teléfono» and «Datos personales»' «WhatsApp»
   showed Pinamar's «2254 550000» on every installation, the demo too. The
   hint is the installation's own (`telefono_pista` of /api/account/config),
   none when it has no number.

   Each case imports its own copy of the module: the form asks for the
   configuration once per page.

   Run:  node --test tests/usability-round54-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as I18n from "../static/platform/i18n.mjs";

const SRC = readFileSync(new URL("../static/platform/account-form.mjs", import.meta.url), "utf8");
const SEARCH = readFileSync(new URL("../static/platform/search.mjs", import.meta.url), "utf8");
const DEMO = [{ nombre: "Sampleton", cp: "" }, { nombre: "Riverside", cp: "" }, { nombre: "Lakeview", cp: "" }];

function element(id) {
  const attrs = {};
  return {
    id, value: "", style: {}, _combo: false,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return k in attrs ? attrs[k] : null; },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener() {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    attrs,
  };
}

function fakeHost(live) {
  return {
    _innerHTML: "",
    get innerHTML() { return this._innerHTML; },
    set innerHTML(v) { this._innerHTML = v; },
    querySelector(sel) { return (live && live[sel]) || null; },
    querySelectorAll() { return []; },
    addEventListener() {},
  };
}

let copy = 0;
async function rendered(cfg, run, live) {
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
    url === "/api/account/config" ? Object.assign({ auth_mode: "password" }, cfg) : {}) });
  try {
    copy += 1;
    const mod = await import("../static/platform/account-form.mjs?r54r-" + copy);
    const host = fakeHost(live);
    await run(mod, host);
    for (let i = 0; i < 6; i += 1) await new Promise((r) => setImmediate(r));
    return host.innerHTML;
  } finally {
    for (const [k, d] of saved) { if (d) Object.defineProperty(globalThis, k, d); else delete globalThis[k]; }
  }
}
const signUp = (cfg) => rendered(cfg, (mod, host) => mod.renderAuth(host, {}));
const editar = (cfg, live) => rendered(cfg, (mod, host) => mod.renderEditar(host, {
  usuario: { dni: "90000054", nombre: "Prueba", apellido: "Cincuenta", domicilio: {} }, onSave() {} }), live);
const arrowOf = (html) => (html.match(/<button[^>]*id="sc-dom-loc-btn"[^>]*>/) || [""])[0];
const placeholderOf = (html, id) => (html.match(new RegExp('id="' + id + '" [^>]*placeholder="([^"]*)"')) ||
  html.match(new RegExp('placeholder="([^"]*)"[^>]*id="' + id + '"')) || [])[1];

test("R2: with no town the list's arrow is drawn hidden", async () => {
  const html = await signUp({});
  assert.match(arrowOf(html), /display:\s*none/);
});

test("R2: with towns the sign-up draws the arrow", async () => {
  const html = await signUp({ localidades: DEMO });
  assert.ok(arrowOf(html), "the arrow is there");
  assert.doesNotMatch(arrowOf(html), /display:\s*none/);
});

test("R2 + phone: «Datos personales» painted before the configuration shows no arrow, then takes the towns and the hint", async () => {
  const live = { "#sc-dom-loc": element("sc-dom-loc"), "#sc-dom-loc-btn": element("sc-dom-loc-btn"),
    "#sc-dom-cp": element("sc-dom-cp"), "#sc-contacto": element("sc-contacto") };
  const html = await editar({ localidades: DEMO, telefono_pista: "11 55000000" }, live);
  assert.match(arrowOf(html), /display:\s*none/, "painted before the list arrived");
  assert.equal(live["#sc-dom-loc-btn"].style.display, "", "shown once the towns arrived");
  assert.equal(live["#sc-contacto"].getAttribute("placeholder"), "11 55000000");
});

test("R3: a typed town takes the code of the town that has one", () => {
  const from = SRC.indexOf("function _sinAcento(");
  const to = SRC.indexOf("function wireLocalidad(");
  assert.ok(from > 0 && to > from);
  const cpDeLocalidad = new Function("LOCALIDADES", SRC.slice(from, to) + "; return cpDeLocalidad;")([
    { n: "Pinamar", cp: "" }, { n: "Cariló", cp: "7167" }, { n: "Mar", cp: "" }, { n: "Villa Gesell", cp: "7165" }]);
  assert.equal(cpDeLocalidad("CARILÓ - PINAMAR"), "7167");
  assert.equal(cpDeLocalidad("Villa Gesell"), "7165");
  assert.equal(cpDeLocalidad("Pinamar"), "", "the exact town without a code gives none");
  assert.equal(cpDeLocalidad("Mar de las Pampas, Villa Gesell"), "7165");
});

test("R4: the joined rows read the key words once and have no dead fallback", () => {
  const from = SEARCH.indexOf("function sinTurnoNoTapa(");
  const body = SEARCH.slice(from, SEARCH.indexOf("\n  }\n", from));
  assert.equal(body.split("palabrasQueDicen(").length - 1, 1, "read once");
  assert.doesNotMatch(body, /\.length \? dicen : words/);
});

test("phone: Pinamar's sign-up keeps 2254, the demo gets its own hint, none without a number", async () => {
  assert.equal(placeholderOf(await signUp({ telefono_pista: "2254 550000" }), "sc-contacto"), "2254 550000");
  assert.equal(placeholderOf(await signUp({ telefono_pista: "11 55000000" }), "sc-contacto"), "11 55000000");
  const none = await signUp({});
  assert.equal(placeholderOf(none, "sc-contacto"), "");
  assert.doesNotMatch(none, /2254/);
});

test("phone: the shared form holds no area code of its own", () => {
  assert.doesNotMatch(SRC, /placeholder="2254/);
});
