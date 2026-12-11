// Usability round 55, J2 (2026-12-08): a short suggestion list shows whole.
//
// The «Localidad» picker of the sign-up (the same step the booking wizard's
// Domicilio asks) opened 6 of Pinamar's 8 towns and hid the other two behind an
// inner scroll with nothing to say they were there: the list's 264px window
// ended on an almost whole sixth row. Now a list of up to 10 choices opens
// whole, and a longer one ends its window through the middle of a row, so the
// half row says there is more. One rule in wireCombo/comboHtml for every
// picker built on them: Localidad in the sign-up and in «Mis datos», and the
// coverage picker. Real component and CSS at 390px, synthetic towns, every
// request intercepted.
import { test, hookOptions, openPage } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

let browser;
test.before(async () => { browser = await chromium.launch({ headless: true }); }, hookOptions());
test.after(async () => { await browser?.close(); });

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const towns = (n) => Array.from({ length: n }, (_, i) => ({ nombre: `Villa Ejemplo ${i + 1}`, cp: String(7100 + i) }));

// The phone keyboard as the page sees it (review of round 55, R2): the visible
// part of a 390x844 phone shrinks to about 420px. `keyboard` opens the page
// with it already up; `keyboard(page, h)` brings it up (or down, h = 844)
// later, and the browser fires the real visualViewport resize.
const PHONE = { width: 390, height: 844 };
const keyboardTo = (page, h) => page.setViewportSize({ width: PHONE.width, height: h });
// The resize event has been handled: two frames after the viewport changed.
const settled = (page) => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

async function form(t, { mode, localidades, keyboard = null }) {
  const page = await openPage(browser, { viewport: { width: PHONE.width, height: keyboard || PHONE.height }, isMobile: true, hasTouch: true });
  t.after(() => page.context().close());
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const catalog = JSON.parse(read("locales/es/account.form.json"));
  const user = { dni: "05123456", nombre: "Demo", apellido: "Prueba", email: "demo@example.invalid", cobertura: {}, domicilio: {} };
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (["/static/platform/account-form.mjs", "/static/platform/i18n.mjs"].includes(path)) {
      return route.fulfill({ contentType: "text/javascript", body: read(path.replace("/static/", "static/")) });
    }
    // The site's own stylesheet (and the tokens it imports): its border-box
    // box model is what the list's window is sized against (review R1).
    if (["/static/root/human-rounds.css", "/static/root/tokens.css"].includes(path)) {
      return route.fulfill({ contentType: "text/css", body: read(path.replace("/static/", "static/")) });
    }
    if (path === "/account") return route.fulfill({ contentType: "text/html", body: `<!doctype html>
      <html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/static/root/human-rounds.css">
      <style>body{font-family:Arial,sans-serif;margin:16px;--fs-body:16px}</style>
      <script>window.SANA_I18N=${JSON.stringify({ active: "es", catalog })};
      window.SANA_STATIC={"platform/i18n.mjs":"/static/platform/i18n.mjs"};</script></head>
      <body><main id="host"></main><script type="module">
      import {renderAuth,renderEditar} from '/static/platform/account-form.mjs';
      ${mode === "editor"
        ? `renderEditar(document.getElementById('host'),{usuario:${JSON.stringify(user)},onSave:()=>{}});`
        : "renderAuth(document.getElementById('host'),{onDone:()=>{}});"}
      </script></body></html>` });
    if (path === "/api/account/config") return route.fulfill({ json: { auth_mode: "password", localidades, telefono_pista: "" } });
    if (path === "/api/ai-status") return route.fulfill({ json: { disponible: false } });
    if (path === "/api/puco") return route.fulfill({ json: { disponible: false } });
    return route.fulfill({ status: 404, body: "Outside synthetic test scope" });
  });
  await page.goto("https://combo.test/account");
  await page.locator("#sc-dom-loc").waitFor({ state: "attached" });
  // Unfold the card or sign-up step the field lives in (these tests are about
  // the list, not the stepper).
  await page.evaluate(() => {
    const at = (sel) => document.querySelector(sel)?.closest(".sc-step, .sc-card");
    for (const s of [at("#sc-dom-loc"), at("#sc-os-0")]) if (s) s.classList.add("is-open", "on");
  });
  // The towns arrive with the configuration; the arrow shows once they do.
  await page.waitForFunction(() => getComputedStyle(document.querySelector("#sc-dom-loc-btn")).display !== "none");
  t.after(() => assert.deepEqual(errors, []));
  return page;
}

// Opens the list from the field and measures it against its options.
async function opened(page, id) {
  await page.locator(`#${id}`).focus();
  await page.locator(`#${id}-list [role=option]`).first().waitFor();
  return page.evaluate((id) => {
    const list = document.getElementById(`${id}-list`);
    const box = list.getBoundingClientRect();
    const inner = { top: box.top + list.clientTop, bottom: box.top + list.clientTop + list.clientHeight };
    const options = [...list.querySelectorAll("[role=option]")].map((o) => {
      const r = o.getBoundingClientRect();
      return { name: o.textContent, top: r.top, bottom: r.bottom, height: r.height };
    });
    const view = window.visualViewport.offsetTop + window.visualViewport.height;
    return {
      scrolls: list.scrollHeight > list.clientHeight + 1, inner, options, view, bottom: box.bottom,
      boxSizing: getComputedStyle(list).boxSizing,
    };
  }, id);
}

// After the keyboard came up: the list measured again, without reopening it.
async function measured(page, id) {
  return page.evaluate((id) => {
    const list = document.getElementById(`${id}-list`);
    const box = list.getBoundingClientRect();
    const inner = { top: box.top + list.clientTop, bottom: box.top + list.clientTop + list.clientHeight };
    const options = [...list.querySelectorAll("[role=option]")].map((o) => {
      const r = o.getBoundingClientRect();
      return { name: o.textContent, top: r.top, bottom: r.bottom, height: r.height };
    });
    const view = window.visualViewport.offsetTop + window.visualViewport.height;
    return { scrolls: list.scrollHeight > list.clientHeight + 1, inner, options, view, bottom: box.bottom, hidden: list.hidden };
  }, id);
}

// The whole list box sits above the keyboard; what does not fit scrolls inside
// with a half row as the cue, what fits shows whole.
function assertAboveKeyboard(m, n, what) {
  assert.ok(m.bottom <= m.view + 0.5, `${what}: the list ends at ${Math.round(m.bottom)}px, above the keyboard at ${Math.round(m.view)}px`);
  assert.equal(m.options.length, n, `${what}: all ${n} choices are in the list`);
  if (m.scrolls) assertCue(m, what);
  else assertWhole(m, n, what);
}

function assertWhole({ scrolls, inner, options }, n, what) {
  assert.equal(options.length, n, `${what}: all ${n} choices are in the list`);
  assert.equal(scrolls, false, `${what}: a list of ${n} has no inner scroll`);
  for (const o of options) {
    assert.ok(o.top >= inner.top - 0.5 && o.bottom <= inner.bottom + 0.5, `${what}: «${o.name}» is in view without scrolling`);
  }
}

// The row the window's lower edge crosses is cut near its middle: half a row
// says "there is more" where an almost whole one reads as the end.
function assertCue({ scrolls, inner, options }, what) {
  assert.equal(scrolls, true, `${what}: a long list scrolls inside`);
  const cut = options.find((o) => o.top < inner.bottom - 0.5 && o.bottom > inner.bottom + 0.5);
  assert.ok(cut, `${what}: the window's edge crosses a row`);
  const shown = (inner.bottom - cut.top) / cut.height;
  assert.ok(shown >= 0.3 && shown <= 0.7, `${what}: «${cut.name}» shows ${Math.round(shown * 100)}% of itself, not a clear half`);
}

for (const mode of ["sign-up", "editor"]) {
  test(`J2 ${mode}: the eight towns of the Localidad picker open whole at 390px`, async (t) => {
    const page = await form(t, { mode, localidades: towns(8) });
    assertWhole(await opened(page, "sc-dom-loc"), 8, `${mode} Localidad`);
  });

  test(`J2 ${mode}: ten towns still open whole; fourteen scroll with a half row as the cue`, async (t) => {
    const ten = await form(t, { mode, localidades: towns(10) });
    assertWhole(await opened(ten, "sc-dom-loc"), 10, `${mode} Localidad (10)`);
    const many = await form(t, { mode, localidades: towns(14) });
    const long = await opened(many, "sc-dom-loc");
    assert.equal(long.boxSizing, "border-box", "the test page has the site's box model");
    assertCue(long, `${mode} Localidad (14)`);
  });

  // Review R2: the list opens on focus, and focus brings the phone keyboard up.
  // 390x844 with the keyboard up leaves about 420px of visible page.
  test(`R2 ${mode}: with the keyboard up, ten towns stay above it (the field focused with the keyboard already up)`, async (t) => {
    const page = await form(t, { mode, localidades: towns(10), keyboard: 420 });
    assertAboveKeyboard(await opened(page, "sc-dom-loc"), 10, `${mode} Localidad (10), keyboard up`);
  });

  test(`R2 ${mode}: the keyboard coming up after the list opened shrinks it to the visible part`, async (t) => {
    const page = await form(t, { mode, localidades: towns(10) });
    assertWhole(await opened(page, "sc-dom-loc"), 10, `${mode} Localidad (10), no keyboard yet`);
    await keyboardTo(page, 420);
    await page.waitForFunction(() => window.visualViewport.height <= 420);
    await settled(page);
    const after = await measured(page, "sc-dom-loc");
    assert.equal(after.hidden, false, "the list stays open");
    assertAboveKeyboard(after, 10, `${mode} Localidad (10), keyboard came up`);
    // The keyboard going down gives the whole list back.
    await keyboardTo(page, PHONE.height);
    await page.waitForFunction((h) => window.visualViewport.height >= h, PHONE.height);
    await settled(page);
    assertWhole(await measured(page, "sc-dom-loc"), 10, `${mode} Localidad (10), keyboard down again`);
  });
}

test("R2 editor: the coverage picker's long window also stays above the keyboard", async (t) => {
  const page = await form(t, { mode: "editor", localidades: towns(8), keyboard: 420 });
  const list = await opened(page, "sc-os-0");
  assert.ok(list.bottom <= list.view + 0.5, `the coverage list ends at ${Math.round(list.bottom)}px, above the keyboard at ${Math.round(list.view)}px`);
  assertCue(list, "coverage, keyboard up");
});

test("J2 editor: the coverage picker's long list shows the same half-row cue", async (t) => {
  const page = await form(t, { mode: "editor", localidades: towns(8) });
  const list = await opened(page, "sc-os-0");
  assert.ok(list.options.length > 10, `the coverage list is a long one (${list.options.length})`);
  assertCue(list, "coverage");
});
