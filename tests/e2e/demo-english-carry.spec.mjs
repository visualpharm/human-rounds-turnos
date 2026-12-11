// The demo opened in English stays English through every door (Ivan, 2026-11-28):
// a Spanish browser (es-AR) arriving with `?lang=en` — as from humanrounds.org — used to
// land in Spanish on the entries that have no redirect of their own (`/admin/demo-access`,
// `/account/demo-access`), and "Subí tu orden" / "Mi cuenta" / "Creá una cuenta…" appeared
// at the first login. One middleware now carries `?lang=` on every GET page.
// Real ASGI app, demo mode, synthetic example-town database.
import { test, expect } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_demo_english_carry" } });

// Words that only Spanish uses: one of them on a screen that must be English is the bug.
const SPANISH_MARKERS = [/\bSubí\b/, /\bIniciá\b/, /\bCreá\b/, /\bConfirmá\b/, /\bMis turnos\b/, /\bMi cuenta\b/,
  /\bIngresar\b/, /\bSolicitudes\b/, /\bPacientes de hoy\b/, /\bCerrar sesión\b/];

async function spanishBrowser(browser, baseURL) {
  return browser.newContext({
    baseURL, locale: "es-AR", viewport: { width: 390, height: 844 },
    extraHTTPHeaders: { "Accept-Language": "es-AR,es;q=0.9" },
  });
}

async function visibleText(page) {
  return page.evaluate(() => document.body.innerText);
}

test("a Spanish browser opening the demo with ?lang=en keeps English through the panel and the account", async ({ browser, launchApp, cleanup }) => {
  test.setTimeout(180_000);
  const fixture = await launchApp({
    dbName: "sana_turnos_test_e2e_demo_english_carry",
    env: { TURNOS_DEMO_MODE: "1", LANGUAGES: "es,en", LANG_SWITCHER_MODE: "nav" },
  });
  const context = await spanishBrowser(browser, fixture.baseUrl);
  cleanup(() => context.close());
  const page = await context.newPage();

  // The demo seeds its accounts a moment after the app starts and answers 503 until then.
  await expect.poll(async () => (await fetch(fixture.baseUrl + "/admin/demo-access", { redirect: "manual" })).status,
    { timeout: 30_000, intervals: [250] }).not.toBe(503);

  // The control: without the parameter the same browser is served Spanish.
  await page.goto("/admin/demo-access");
  await page.waitForURL((url) => url.pathname.startsWith("/admin/") && !url.pathname.includes("demo-access"));
  expect(await page.evaluate(() => document.documentElement.lang)).toBe("es");
  await context.clearCookies();

  // Admin entry, then the screens a visitor opens next.
  await page.goto("/admin/demo-access?lang=en");
  await page.waitForURL((url) => url.pathname.startsWith("/admin/") && !url.pathname.includes("demo-access"));
  for (const path of ["/admin/solicitudes", "/admin/services", "/admin/centers", "/admin/pacientes"]) {
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect.poll(async () => (await visibleText(page)).length, { timeout: 15_000 }).toBeGreaterThan(100);
    const text = await visibleText(page);
    for (const marker of SPANISH_MARKERS) expect(text, `${path}: ${marker}`).not.toMatch(marker);
  }
  // The table headers were computed before the catalog arrived: «Servicio», «Centro»…
  await page.goto("/admin/services");
  await expect.poll(() => page.locator("th.cnt-th").allTextContents(), { timeout: 15_000 })
    .toEqual(expect.arrayContaining([expect.stringMatching(/^Service/)]));
  const headers = (await page.locator("th.cnt-th").allTextContents()).join("|");
  expect(headers).not.toMatch(/Servicio|Centro|Horario|Médicos/);

  // Account entry in a fresh Spanish browser.
  await context.clearCookies();
  await page.goto("/account/demo-access?lang=en");
  await page.waitForLoadState("domcontentloaded");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect.poll(async () => (await visibleText(page)).length, { timeout: 15_000 }).toBeGreaterThan(100);
  const account = await visibleText(page);
  for (const marker of SPANISH_MARKERS) expect(account, `account: ${marker}`).not.toMatch(marker);

  // A page that does not exist answers in English too.
  const missing = await page.goto("/no-such-page-here");
  expect(missing.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "We could not find that page" })).toBeVisible();
});

// Cold translation cache (a fresh demo, or a cache the sweep has not reached): the pack ships its own
// English set (`packs/example-town/l10n.en.json`), so catalog names, preparations, specialties, news and
// center pages read in English from the very first request. The fixture database starts empty.
test("a cold translation cache still shows the demo's catalog in English on public pages and the panel", async ({ browser, launchApp, cleanup }) => {
  test.setTimeout(240_000);
  const fixture = await launchApp({
    dbName: "sana_turnos_test_e2e_demo_english_carry",
    env: { TURNOS_DEMO_MODE: "1", LANGUAGES: "es,en", LANG_SWITCHER_MODE: "nav" },
  });
  const context = await spanishBrowser(browser, fixture.baseUrl);
  cleanup(() => context.close());
  const page = await context.newPage();
  const settle = async () => {
    let text = "";
    await expect.poll(async () => { const now = await visibleText(page); const same = now === text; text = now; return same && now.length > 100; },
      { timeout: 25_000, intervals: [700] }).toBe(true);
    return text;
  };

  for (const path of ["/news?lang=en", "/zoonosis?lang=en", "/blood-donation?lang=en"]) {
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    const text = await settle();
    for (const marker of SPANISH_MARKERS) expect(text, `${path}: ${marker}`).not.toMatch(marker);
    expect(text, path).not.toMatch(/Castración|Papanicolaou|Lunes a|Servicio de imágenes/);
  }

  await expect.poll(async () => (await fetch(fixture.baseUrl + "/admin/demo-access", { redirect: "manual" })).status,
    { timeout: 30_000, intervals: [250] }).not.toBe(503);
  await page.goto("/admin/demo-access?lang=en");
  await page.waitForURL((url) => url.pathname.startsWith("/admin/") && !url.pathname.includes("demo-access"));
  const SPANISH_NAMES = /Papanicolaou \(PAP\)(?! test)|Urgencias|Las 24 horas|Tomografía con contraste|Glucemia|Dermatología|Traumatología|Odontología|Oftalmología|Ginecología|Pediatría/;
  for (const path of ["/admin/services", "/admin/doctors", "/admin/preparations", "/admin/entrevistas", "/admin/pacientes", "/admin/cola"]) {
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    const text = await settle();
    for (const marker of SPANISH_MARKERS) expect(text, `${path}: ${marker}`).not.toMatch(marker);
    expect(text, `${path}: Spanish catalog name`).not.toMatch(SPANISH_NAMES);
  }
});

// The patient account in English, every tab (Ivan, 2026-11-29: «My animals» showed «Común europeo»
// and «Mestizo»). The heuristic sweeps only look for Spanish function words, so a catalog name such
// as a breed slipped through; this one takes the names from the locale files themselves: every
// `animal.breed.*` entry whose Spanish text differs from its English one must never reach the page.
test("the patient account in English shows no Spanish catalog name on any tab", async ({ browser, launchApp, cleanup }) => {
  test.setTimeout(240_000);
  const fs = await import("node:fs");
  const read = (lang) => JSON.parse(fs.readFileSync(new URL(`../../locales/${lang}/animal.json`, import.meta.url), "utf8"));
  const es = read("es"), en = read("en");
  const spanishOnly = Object.keys(es).filter((k) => k.startsWith("animal.breed.") && es[k] !== en[k]).map((k) => es[k]);
  expect(spanishOnly.length).toBeGreaterThan(20);
  const fixture = await launchApp({
    dbName: "sana_turnos_test_e2e_demo_english_carry",
    env: { TURNOS_DEMO_MODE: "1", LANGUAGES: "es,en", LANG_SWITCHER_MODE: "nav" },
  });
  const context = await spanishBrowser(browser, fixture.baseUrl);
  cleanup(() => context.close());
  const page = await context.newPage();
  // The demo seeds its patient a moment after the app starts (about 0.3-0.6 s) and answers 503
  // `demo_patient_not_seeded` until then; a visitor arrives after the deploy has settled.
  await expect.poll(async () => (await fetch(fixture.baseUrl + "/account/demo-access", { redirect: "manual" })).status,
    { timeout: 30_000, intervals: [250] }).not.toBe(503);
  await page.goto("/account/demo-access?lang=en");
  await page.waitForLoadState("domcontentloaded");
  await expect(page.locator("html")).toHaveAttribute("lang", "en", { timeout: 60_000 });
  for (const tab of ["turnos", "datos", "cobertura", "contacto", "labs", "deps", "animales", "mcp"]) {
    await page.goto(`/account#${tab}`);
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect.poll(async () => (await visibleText(page)).length, { timeout: 15_000 }).toBeGreaterThan(100);
    // The tab fills in after the page: wait until the text stops changing.
    let text = "";
    await expect.poll(async () => { const now = await visibleText(page); const same = now === text; text = now; return same; },
      { timeout: 20_000, intervals: [700] }).toBe(true);
    for (const marker of SPANISH_MARKERS) expect(text, `${tab}: ${marker}`).not.toMatch(marker);
    for (const name of spanishOnly) expect(text, `${tab}: ${name}`).not.toContain(name);
  }
});
