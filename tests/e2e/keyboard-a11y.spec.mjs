// tests/e2e/keyboard-a11y.spec.mjs -- the shared keyboard layer
// (static/platform/a11y.mjs) in a real browser, on a phone and on a desktop:
//   - «Saltar al contenido» is the first Tab stop of a public page and of a
//     panel screen, visible while focused, and Enter moves focus to <main>;
//   - a modal window of the panel («Crear turno») keeps Tab inside it in both
//     directions, Escape closes it and focus returns to the button that
//     opened it.
// The node suite (tests/a11y.test.mjs) covers the helper's rules; this file
// proves the two surfaces really load it.
import { test, expect, loginAdmin, ADMIN_USER, ADMIN_PASS, saveShot, artifactPath } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_keyboard_a11y", queue: true } });

const SIZES = [{ name: "390", width: 390, height: 844 }, { name: "1440", width: 1440, height: 900 }];
const shot = (name) => artifactPath("pinamar-turnos", "a11y-1127", name);

async function firstTabIsSkipLink(page, testInfo, file) {
  const skip = page.locator("a.hr-skip");
  await expect(skip).toHaveCount(1, { timeout: 15000 });
  await expect(skip).toHaveText("Saltar al contenido");
  await expect(skip, "hidden until focused").not.toBeInViewport();
  await page.keyboard.press("Tab");
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await saveShot(testInfo, page, shot(file));
  await page.keyboard.press("Enter");
  await expect(page.locator("main").first()).toBeFocused();
}

for (const size of SIZES) {
  test(`${size.name}: «Saltar al contenido» is the first Tab stop of a public page`, async ({ page }, testInfo) => {
    await page.setViewportSize(size);
    await page.goto("/doctors", { waitUntil: "load", timeout: 20000 });
    await firstTabIsSkipLink(page, testInfo, `skip-public-${size.name}.png`);
  });

  test(`${size.name}: «Saltar al contenido» is the first Tab stop of a panel screen, and «Crear turno» holds Tab`, async ({ page, app }, testInfo) => {
    await page.setViewportSize(size);
    await loginAdmin(page, app.baseUrl, ADMIN_USER, ADMIN_PASS, "/admin/cola");
    const crear = page.locator("#adm-crear-turno");
    await expect(crear).toBeVisible({ timeout: 15000 });
    await page.reload({ waitUntil: "load" });
    await expect(crear).toBeVisible({ timeout: 15000 });
    await firstTabIsSkipLink(page, testInfo, `skip-panel-${size.name}.png`);

    await crear.focus();
    await page.keyboard.press("Enter");
    const modal = page.locator('#ct-modal[role="dialog"][aria-modal="true"]');
    await expect(modal).toBeVisible({ timeout: 10000 });
    const inside = () => page.evaluate(() => {
      const m = document.querySelector("#ct-modal");
      return !!m && m.contains(document.activeElement);
    });
    await expect.poll(inside, "focus goes into the window").toBe(true);
    for (let i = 0; i < 14; i += 1) {
      await page.keyboard.press("Tab");
      expect(await inside(), `Tab #${i + 1} stays in the window`).toBe(true);
    }
    for (let i = 0; i < 14; i += 1) {
      await page.keyboard.press("Shift+Tab");
      expect(await inside(), `Shift+Tab #${i + 1} stays in the window`).toBe(true);
    }
    await saveShot(testInfo, page, shot(`modal-panel-${size.name}.png`));
    await page.keyboard.press("Escape");
    await expect(page.locator("#ct-modal")).toHaveCount(0);
    await expect(crear).toBeFocused();
  });
}
