/* usability-round56-account.test.mjs — usability round 56, J4 and J9 («Mis datos»).

   J4 (major): in c3 the WhatsApp number failed to save on leaving the field
   and the sentence appeared only beside «Guardar cambios», a screen and a
   half below the field. Rule: every field of the editor that saves when it
   is left shows its own save error UNDER ITSELF, in a polite live region,
   marked aria-invalid; the next good save clears it. A refusal that names
   its field (`campo`, tests/test_usability_round56_account.py) lands under
   that field; a failure that names none (the network) lands under the field
   that was being saved.

   J9 (minor): the saved phone showed as «2254000001». It shows grouped by
   the shared formatter (platform/format.mjs telTexto), on load and again
   after the field is left.

   Actual shared component, synthetic fixtures, every request intercepted.
   Run:  node --test tests/usability-round56-account.test.mjs   (from the root) */
import { before, after } from "node:test";
import { test, ceil, hookOptions } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const PHONE = JSON.parse(readFileSync(new URL("../packs/ar/country.json", import.meta.url), "utf8")).phone;
globalThis.SANA_COUNTRY_PHONE = PHONE;
const Format = (await import("../static/platform/format.mjs")).default;

let browser;
before(async () => { browser = await chromium.launch({ headless: true }); }, hookOptions());
after(async () => { await browser?.close(); });

const SERVED = ["/static/platform/account-form.mjs", "/static/platform/i18n.mjs", "/static/platform/format.mjs"];

async function fixture(t, { contacto = "+542254000001", answer = null } = {}) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  ceil(page);
  t.after(() => page.close());
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const catalog = JSON.parse(readFileSync(new URL("../locales/es/account.form.json", import.meta.url), "utf8"));
  let user = { dni: "05123456", nombre: "Demo", apellido: "Prueba", email: "demo@example.invalid", contacto, cobertura: {} };
  const state = { answer };
  await page.route("**/*", async (route) => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (SERVED.includes(path)) {
      return route.fulfill({ contentType: "text/javascript", body: readFileSync(new URL(`..${path}`, import.meta.url), "utf8") });
    }
    if (path === "/account") return route.fulfill({ contentType: "text/html", body: `<!doctype html>
      <html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <script>window.SANA_I18N=${JSON.stringify({ active: "es", catalog })};
      window.SANA_COUNTRY_PHONE=${JSON.stringify(PHONE)};
      window.SANA_STATIC={"platform/i18n.mjs":"/static/platform/i18n.mjs","platform/format.mjs":"/static/platform/format.mjs"};window.done=[];</script></head>
      <body><main id="host"></main><button id="outside">Otro campo</button><script type="module">
      import {renderEditar} from '/static/platform/account-form.mjs';
      renderEditar(document.getElementById('host'),{usuario:${JSON.stringify(user)},onSave:u=>window.done.push(u)});
      document.querySelectorAll('[data-panel]').forEach(s=>s.classList.add('on'));
      </script></body></html>` });
    if (path === "/api/account/config") return route.fulfill({ json: {} });
    if (path === "/api/puco") return route.fulfill({ json: { disponible: false } });
    if (path === "/api/account/update") {
      const a = state.answer;
      if (a === "network") return route.abort("failed");
      if (a) return route.fulfill({ status: a.status || 400, json: a.json });
      user = { ...user, ...req.postDataJSON() };
      return route.fulfill({ json: { usuario: user } });
    }
    return route.fulfill({ status: 404, body: "Outside synthetic test scope" });
  });
  await page.goto("https://account.test/account");
  await page.locator("#sc-contacto").waitFor();
  t.after(() => assert.deepEqual(errors, []));
  return { page, state };
}

// The text of the live region inside the field that holds `sel` (the date's
// own spelled-out echo under «Nacimiento» is not one).
const LIVE = "[aria-live]:not(#sc-nac-echo)";
function fieldError(page, sel) {
  return page.evaluate(([sel, LIVE]) => {
    const el = document.querySelector(sel);
    const box = el && el.closest(".sc-field2");
    const live = box && box.querySelector(LIVE);
    const all = box ? Array.from(box.querySelectorAll(LIVE)).map((n) => n.textContent.trim()).join(" ").trim() : "";
    return { text: all, live: !!live, invalid: el && el.getAttribute("aria-invalid") };
  }, [sel, LIVE]);
}
async function errorUnder(page, sel) {
  await page.waitForFunction(([sel, LIVE]) => {
    const box = document.querySelector(sel)?.closest(".sc-field2");
    return box && Array.from(box.querySelectorAll(LIVE)).some((n) => n.textContent.trim());
  }, [sel, LIVE]);
  return fieldError(page, sel);
}

test("J9: the saved phone shows grouped by the shared formatter", async (t) => {
  const { page } = await fixture(t);
  const shown = await page.locator("#sc-contacto").inputValue();
  assert.equal(shown, Format.telTexto("+542254000001"));
  assert.match(shown, /^\+54 2254 /, "grouped, not «2254000001»");
});

test("J9: a phone saved as bare digits shows grouped too, and again after the field is left", async (t) => {
  const { page } = await fixture(t, { contacto: "2254000001" });
  assert.equal(await page.locator("#sc-contacto").inputValue(), Format.telTexto("2254000001"));
  await page.locator("#sc-contacto").fill("2254 000002");
  const saved = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/account/update");
  await page.locator("#outside").click();
  await saved;
  assert.equal(await page.locator("#sc-contacto").inputValue(), Format.telTexto("2254000002"));
});

test("J4: a phone the server refuses says so under the WhatsApp field, live, and the next good save clears it", async (t) => {
  const sentence = "Revisá el teléfono: escribí el código de área y el número una sola vez.";
  const { page, state } = await fixture(t, { answer: { json: { error: sentence, campo: "contacto" } } });
  await page.locator("#sc-contacto").fill("2254");
  await page.locator("#outside").click();
  const e = await errorUnder(page, "#sc-contacto");
  assert.equal(e.text, sentence);
  assert.equal(e.live, true, "the error is in an aria-live region");
  assert.equal(e.invalid, "true");
  state.answer = null;
  await page.locator("#sc-contacto").fill("2254 000003");
  await page.locator("#outside").click();
  await page.waitForFunction(() => window.done.length > 0);
  const after = await fieldError(page, "#sc-contacto");
  assert.equal(after.text, "");
  assert.notEqual(after.invalid, "true");
});

test("J4: a refusal naming another field lands under that field, not under the one that was left", async (t) => {
  const { page } = await fixture(t, { answer: { json: { error: "email inválido", campo: "email" } } });
  await page.locator("#sc-nombre").fill("Demos");
  await page.locator("#outside").click();
  const e = await errorUnder(page, "#sc-email");
  assert.ok(e.text, "the email error is under the email");
  assert.equal((await fieldError(page, "#sc-nombre")).text, "");
});

test("J4: «Dejá al menos un teléfono o un email» goes under the WhatsApp field", async (t) => {
  const { page } = await fixture(t, { answer: { json: { error: "contacto_o_email_requerido", campo: "contacto" } } });
  await page.locator("#sc-contacto").fill("");
  await page.locator("#outside").click();
  const e = await errorUnder(page, "#sc-contacto");
  assert.match(e.text, /teléfono o un email/);
});

const FIELDS = [
  ["#sc-dni", "05.123.457"], ["#sc-nombre", "Demox"], ["#sc-apellido", "Pruebax"],
  ["#sc-nac", "02/03/1980"], ["#sc-dom-calle", "Calle 1 123"], ["#sc-dom-loc", "Sampleton"],
  ["#sc-dom-cp", "1234"], ["#sc-contacto", "2254 000004"], ["#sc-email", "otro@example.invalid"],
];
for (const [sel, value] of FIELDS) {
  test(`J4: a save of ${sel} that cannot reach the server says so under ${sel}`, async (t) => {
    const { page } = await fixture(t, { answer: "network" });
    await page.locator(sel).fill(value);
    await page.locator("#outside").click();
    const e = await errorUnder(page, sel);
    assert.match(e.text, /red/i);
    assert.equal(e.invalid, "true");
  });
}

test("J4: a sex choice that cannot be saved says so under «Sexo»", async (t) => {
  const { page } = await fixture(t, { answer: "network" });
  await page.locator("#sc-sexo-seg label").nth(1).click();
  const e = await errorUnder(page, "#sc-sexo-seg");
  assert.match(e.text, /red/i);
});
