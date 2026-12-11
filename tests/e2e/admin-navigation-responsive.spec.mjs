// Direct admin shell regression: a native <details> menu closed for a phone
// must become open again when the same document returns to desktop width.
//
// Port of tests/e2e/admin-navigation-responsive.e2e.mjs (1 test, same title).
//
// Differences from the node:test original:
// - The app comes from the worker-scoped `app` fixture (test.use({ appOptions })); the runner's
//   page replaces the hand-made context (phone viewport 360x844 via test.use) and the sign-in
//   is the shared loginAdmin() helper landing on /admin/solicitudes.
// - The two `waitForFunction(menu.open === ..., { timeout: 3000 })` waits are retrying
//   `toHaveJSProperty("open", ...)` expects with the same 3 s timeout. The state snapshots
//   (navState) stay point-in-time reads taken after that wait, as in the original.
// - Locators left as CSS: `.adm5-menu` / `#adm-nav` (the native <details> menu and its nav
//   are the markup contract under test).
import { test, expect, loginAdmin, ADMIN_USER, ADMIN_PASS } from "./lib/fixtures.mjs";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_admin_navigation_responsive" },
  viewport: { width: 360, height: 844 },
});

async function navState(page) {
  return page.evaluate(() => {
    const menu = document.querySelector(".adm5-menu");
    const nav = document.getElementById("adm-nav");
    return {
      open: !!(menu && menu.open),
      visible: !!(nav && nav.getClientRects().length),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    };
  });
}

test("the direct navigation reopens on desktop after a compact viewport", async ({ page, app }) => {
  await loginAdmin(page, app.baseUrl, ADMIN_USER, ADMIN_PASS, "/admin/solicitudes");
  await expect(page.locator(".adm5-menu")).toBeVisible();
  expect((await navState(page)).open, "phone starts with its menu closed").toBe(false);

  await page.setViewportSize({ width: 1440, height: 960 });
  await expect(page.locator(".adm5-menu")).toHaveJSProperty("open", true, { timeout: 3000 });
  const desktop = await navState(page);
  expect(desktop.open, "desktop restores the native disclosure").toBe(true);
  expect(desktop.visible, "desktop shows every navigation destination").toBe(true);
  expect(desktop.overflow, `desktop overflows by ${desktop.overflow}px`).toBeLessThanOrEqual(1);

  await page.setViewportSize({ width: 360, height: 844 });
  await expect(page.locator(".adm5-menu")).toHaveJSProperty("open", false, { timeout: 3000 });
  expect((await navState(page)).open, "returning to phone closes the menu again").toBe(false);
});

/** Where the foot (Novedades, Cuenta) and the last link of the scrolling list sit in the column. */
async function sideState(page) {
  return page.evaluate(() => {
    const side = document.querySelector(".adm5-side");
    const list = document.querySelector(".adm5-list");
    const foot = document.querySelector(".adm5-foot");
    const links = [...list.querySelectorAll("a")];
    const box = (el) => { const r = el.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left }; };
    return {
      listTop: list.scrollTop,
      listScrolls: list.scrollHeight - list.clientHeight,
      sideScrolls: side.scrollHeight - side.clientHeight,
      foot: box(foot), list: box(list), last: box(links[links.length - 1]),
      news: box(foot.querySelector('a[data-nav="novedades"]')),
      account: box(foot.querySelector('a[data-nav="cuenta"]')),
      vh: window.innerHeight,
    };
  });
}

// Usability round 2026-11-26: an administrator's menu is taller than a 1366x800 window and «Novedades» (with its
// unread count) sat below the fold. Since the one-size column (the product owner, 2026-11-29) «Novedades» and Account
// are the column's foot: only the list above them scrolls.
test("the foot stays at the bottom of a tall desktop column, and only the list above it scrolls", async ({ page, app }) => {
  await page.setViewportSize({ width: 1366, height: 800 });
  await loginAdmin(page, app.baseUrl, ADMIN_USER, ADMIN_PASS, "/admin/solicitudes");
  await expect(page.locator('.adm5-foot a[data-nav="novedades"]')).toBeVisible();
  const atTop = await sideState(page);
  expect(atTop.listScrolls, "an administrator's list is taller than the window (else this test proves nothing)").toBeGreaterThan(0);
  expect(atTop.sideScrolls, "the column itself never scrolls").toBeLessThanOrEqual(0);
  expect(atTop.foot.bottom, "the foot sits on the window's bottom edge").toBeCloseTo(atTop.vh, 0);
  expect(atTop.news.bottom).toBeLessThanOrEqual(atTop.account.top + 0.5);
  expect(atTop.list.bottom, "the list ends where the foot starts").toBeLessThanOrEqual(atTop.foot.top + 0.5);

  // Scrolled to its end, the last link is fully above the foot; the foot did not move.
  await page.locator(".adm5-list").evaluate((list) => { list.scrollTop = list.scrollHeight; });
  await expect.poll(async () => (await sideState(page)).listTop).toBeGreaterThan(0);
  const atEnd = await sideState(page);
  expect(atEnd.last.bottom, `the last link ends above the foot: ${JSON.stringify(atEnd)}`).toBeLessThanOrEqual(atEnd.foot.top + 0.5);
  expect(atEnd.foot.top).toBeCloseTo(atTop.foot.top, 0);

  // A window that fits the list: the foot still sits at the bottom, nothing scrolls.
  await page.setViewportSize({ width: 1366, height: 1400 });
  await expect.poll(async () => (await sideState(page)).listScrolls).toBeLessThanOrEqual(0);
  const fits = await sideState(page);
  expect(fits.foot.bottom).toBeCloseTo(fits.vh, 0);
});

// The phone (every role): a 56px bar with the menu button; the button opens the column as a drawer over the page.
test("the phone's menu opens a drawer that closes on the button, Escape, the scrim and a link", async ({ page, app }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAdmin(page, app.baseUrl, ADMIN_USER, ADMIN_PASS, "/admin/solicitudes");
  const button = page.locator(".adm5-menu > summary");
  const drawer = page.locator("#adm5-drawer");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toHaveAttribute("aria-controls", "adm5-drawer");
  const bar = await page.locator(".adm5-side").boundingBox();
  expect(Math.round(bar.height), "the phone's bar is 56px").toBe(56);
  const target = await button.boundingBox();
  expect(Math.round(target.width)).toBe(44);
  expect(Math.round(target.height)).toBe(44);

  const opened = async () => {
    await button.click();
    await expect(button).toHaveAttribute("aria-expanded", "true");
    await expect(drawer).toHaveAttribute("aria-modal", "true");
    await expect(page.locator(".adm5-close")).toBeFocused();
    await expect(page.locator(".adm5-main")).toHaveAttribute("inert", "");
  };
  const closed = async () => {
    await expect(button).toHaveAttribute("aria-expanded", "false");
    await expect(page.locator(".adm5-main")).not.toHaveAttribute("inert", "");
    await expect(drawer).toBeHidden();
  };

  await opened();
  const box = await drawer.boundingBox();
  expect(Math.round(box.x)).toBe(0);
  expect(Math.round(box.width), "300px, never wider than 84% of the window").toBe(Math.min(300, Math.floor(390 * 0.84)));
  await expect(page.locator('.adm5-foot a[data-nav="cuenta"]')).toBeVisible();
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow), "the page behind does not scroll").toBe("hidden");
  const rows = await page.locator("#adm5-drawer .adm5-nav a").evaluateAll((links) => links.map((a) => a.getBoundingClientRect().height));
  expect(Math.min(...rows), "44px rows to the finger").toBeGreaterThanOrEqual(44);
  await page.locator(".adm5-close").click();
  await closed();
  await expect(button).toBeFocused();

  await opened();
  await page.keyboard.press("Escape");
  await closed();
  await expect(button).toBeFocused();

  await opened();
  await page.mouse.click(385, 400);  // the scrim, right of the drawer
  await closed();

  await opened();
  await Promise.all([page.waitForURL(/\/admin\/cola/), page.locator('#adm5-drawer a[data-nav="cola"]').click()]);
  await expect(button).toHaveAttribute("aria-expanded", "false");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
