// The home search never paints an intermediate «No encontramos nada»: a
// query is drawn once every list it searches has arrived (Ivan, 2026-11-19:
// clicking an example first said nothing was found, then loaded). The doctors
// list is held on purpose, so the doctor example («Karam») is exactly the
// query that used to come out empty; a MutationObserver installed before the
// page's own scripts records every moment the empty state, the examples or
// the directory were on screen while a query was in the field.
import { test, expect, holdGate } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_home_search_no_flash" } });

const DOCTOR = "Karam";
const DOCTOR_ROW = "#resultados .lst-name";

async function holdDoctors(page, cleanup) {
  const gate = holdGate(cleanup);
  let seen = false;
  await page.route("**/api/doctors", async (route) => {
    seen = true;
    await gate.held;
    await route.continue();
  });
  return { release: gate.release, requested: () => seen };
}

async function watchHome(page) {
  await page.addInitScript(() => {
    const log = [];
    window.__homeFlash = log;
    const shown = (el) => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
    const look = () => {
      const q = document.getElementById("q");
      if (!q || !q.value.trim()) return;
      const res = document.getElementById("resultados");
      if (res && shown(res.querySelector(".empty"))) log.push("empty: " + res.innerText.trim().slice(0, 80));
      if (shown(document.querySelector("#ejemplos a"))) log.push("examples");
      if (shown(document.querySelector("#directorio-host > *"))) log.push("directory");
      // The cards below the results standing where the results will arrive:
      // they jump down when the results are drawn above them.
      if (!shown(res) && !shown(document.getElementById("directorio-host"))
          && shown(document.querySelector(".citizen"))) log.push("cards");
      // A results table painted before listing.css: its «Sacar…» a bare link.
      const table = res && res.querySelector(".lst-table");
      if (table && shown(table)) {
        const links = [...document.querySelectorAll("link[data-lst-css]")];
        const styled = links.length > 0 && links.every((l) => {
          try { return !!(l.sheet && l.sheet.cssRules.length); } catch (e) { return false; }
        });
        if (!styled) log.push("unstyled results");
      }
    };
    new MutationObserver(look).observe(document, {
      childList: true, subtree: true, characterData: true, attributes: true,
      attributeFilter: ["style", "class", "hidden"],
    });
    // Bubbling: what the page shows once it handled the keystroke, as painted.
    document.addEventListener("input", look);
  });
}

// A marker on `window` survives the address-bar update (replaceState) and
// disappears only when the document is really reloaded.
async function markDocument(page) {
  await page.evaluate(() => { window.__sameDocument = true; });
  return async () => page.evaluate(() => window.__sameDocument === true);
}

async function waitDrawn(page) {
  await expect(page.locator(DOCTOR_ROW).filter({ hasText: DOCTOR }).first()).toBeVisible({ timeout: 15000 });
}

test("an example clicked before the doctors list arrives waits for it, never says nothing was found", async ({ page, cleanup }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await watchHome(page);
  const held = await holdDoctors(page, cleanup);
  await page.goto("/", { waitUntil: "load" });
  await expect.poll(held.requested, { message: "/api/doctors was not requested", timeout: 15000 }).toBe(true);
  const sameDocument = await markDocument(page);

  await page.locator("#ejemplos a", { hasText: DOCTOR }).click();
  await expect(page.locator("#q")).toHaveValue(DOCTOR);
  await expect.poll(() => new URL(page.url()).searchParams.get("q")).toBe(DOCTOR);
  expect(await sameDocument(), "an example fills the field, it does not reload the page").toBe(true);
  await expect(page.locator("#resultados .empty")).toHaveCount(0);
  // What the results replace goes the moment the example fills the field.
  await expect(page.locator("#ejemplos")).toBeHidden();
  await expect(page.locator("#directorio-host")).toBeHidden();

  held.release();
  await waitDrawn(page);
  expect(await page.evaluate(() => window.__homeFlash)).toEqual([]);
  expect(await sameDocument()).toBe(true);
});

test("typing a doctor's surname before the doctors list arrives shows no empty state", async ({ page, cleanup }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await watchHome(page);
  const held = await holdDoctors(page, cleanup);
  await page.goto("/", { waitUntil: "load" });
  await expect.poll(held.requested, { message: "/api/doctors was not requested", timeout: 15000 }).toBe(true);
  await page.locator("#q").pressSequentially(DOCTOR, { delay: 40 });
  await expect(page.locator("#resultados .empty")).toHaveCount(0);
  await expect(page.locator("#ejemplos")).toBeHidden();
  await expect(page.locator("#directorio-host")).toBeHidden();

  held.release();
  await waitDrawn(page);
  expect(await page.evaluate(() => window.__homeFlash)).toEqual([]);
});

test("a cold load with ?q= shows neither the examples, the directory, the cards below nor an empty state before its results, drawn styled", async ({ page, cleanup }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await watchHome(page);
  const held = await holdDoctors(page, cleanup);
  await page.goto("/?q=" + DOCTOR, { waitUntil: "load" });
  await expect(page.locator("#q")).toHaveValue(DOCTOR);
  await expect.poll(held.requested, { message: "/api/doctors was not requested", timeout: 15000 }).toBe(true);
  await expect(page.locator("#ejemplos")).toBeHidden();
  await expect(page.locator("#directorio-host")).toBeHidden();
  await expect(page.locator(".citizen")).toBeHidden();
  await expect(page.locator(".info-links")).toBeHidden();

  held.release();
  await waitDrawn(page);
  expect(await page.evaluate(() => window.__homeFlash)).toEqual([]);

  // Clearing the field brings the examples and the directory back.
  // With the results drawn the cards stay away (round 10 J5, templates/index.html .home-res).
  await expect(page.locator(".citizen")).toBeHidden();
  await page.locator("#q").fill("");
  await expect(page.locator(".citizen")).toBeVisible();
  await expect(page.locator("#ejemplos a").first()).toBeVisible();
  await expect(page.locator("#resultados")).toBeHidden();
});

test("a listing stylesheet still on its way keeps the results unpainted, never bare links", async ({ page, cleanup }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await watchHome(page);
  const gate = holdGate(cleanup);
  await page.route(/\/static\/platform\/listing\.[^/]*css(\?.*)?$/, async (route) => {
    await gate.held;
    await route.continue();
  });
  await page.goto("/?q=" + DOCTOR, { waitUntil: "domcontentloaded" });
  const row = page.locator(DOCTOR_ROW).filter({ hasText: DOCTOR }).first();
  await expect(row).toBeAttached({ timeout: 15000 });
  await expect(row).toBeHidden();

  gate.release();
  await waitDrawn(page);
  expect(await page.evaluate(() => window.__homeFlash)).toEqual([]);
});

test("a doctors list that never answers holds the search for a while, not forever", async ({ page, cleanup }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await holdDoctors(page, cleanup);
  await page.goto("/?q=zzqxw", { waitUntil: "load" });
  await expect(page.locator("#resultados .empty")).toBeVisible({ timeout: 25000 });
});

test("a query that really finds nothing still says so once the search is done", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?q=zzqxw", { waitUntil: "load" });
  await expect(page.locator("#resultados .empty")).toBeVisible({ timeout: 15000 });
});
