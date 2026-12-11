// nav-inline-catalog.test.mjs — before platform/i18n.mjs arrives, nav.mjs
// translates its bar from the catalog the server inlines in <head>
// (window.SANA_I18N.catalog) so the whole menu paints at once (demo review
// 2026-11-16). That first paint and every later one must read the same: the
// bar rendered through the inline lookup equals the bar rendered through the
// real i18n.mjs t(), with the real English nav catalog, a present "" key and
// a missing key, across pages and session states.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const english = JSON.parse(readFileSync(new URL("../locales/en/nav.json", import.meta.url), "utf8"));
delete english._comment;
const catalog = { ...english, "nav.studies": "" };
delete catalog["nav.centers"];

const STATES = [
  { loggedIn: false, hasSolicitudes: false, iaDown: false, iniciales: "", authMode: "password" },
  { loggedIn: true, hasSolicitudes: true, iaDown: false, iniciales: "AP", authMode: "password" },
  { loggedIn: false, hasSolicitudes: false, iaDown: true, iniciales: "", authMode: "portal" },
];
const PATHS = ["/", "/doctors", "/centers", "/account", "/privacy.html"];
const renderAll = nav => PATHS.flatMap(p => STATES.map(s => nav.html(p, "", s)));

test("the inline-catalog bar equals the i18n.mjs bar", async () => {
  globalThis.window = { SANA_I18N: { lang: "en", active: "en", catalog } };
  const inlineNav = await import("../static/platform/nav.mjs?inline");
  const inline = renderAll(inlineNav);

  const i18nUrl = new URL("../static/platform/i18n.mjs?parity", import.meta.url).href;
  globalThis.window = { SANA_STATIC: { "platform/i18n.mjs": i18nUrl }, SANA_I18N: { lang: "en", active: "en", catalog } };
  const moduleNav = await import("../static/platform/nav.mjs?module");
  await import(i18nUrl);
  await new Promise(resolve => setImmediate(resolve));
  // Without the inline catalog only the module can still say «Doctors»:
  // proof the second render really went through i18n.mjs t().
  window.SANA_I18N = { lang: "en", active: "en" };
  const viaModule = renderAll(moduleNav);

  assert.ok(viaModule[0].includes(">Doctors<"), "the module path is in use");
  assert.ok(inline[0].includes(">Doctors<") && inline[0].includes(">Centros<"),
    "a present key is translated, a missing one keeps the Spanish label");
  assert.deepEqual(inline, viaModule);
});

test("without an inline catalog the bar keeps the Spanish labels", async () => {
  globalThis.window = { SANA_I18N: { lang: "es", active: "es" } };
  const nav = await import("../static/platform/nav.mjs?bare");
  const html = nav.html("/doctors", "", STATES[0]);
  assert.ok(html.includes(">Médicos<"));
});
