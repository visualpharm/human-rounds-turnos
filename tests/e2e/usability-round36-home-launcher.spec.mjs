// Usability round 36, J5 (c5, c6): on a phone the home's chat button was the
// floating one, which steps aside (opacity 0, no pointer events) whenever
// content sits under it. c5 saw it over the loading cards and tapped it as the
// cards arrived: the tap timed out on a hidden button. c6 did not see it at
// all until two scrolls down. The home now gives the button its room under the
// search (the booking page's anchor): it is in the page at the first paint,
// stays visible after the cards arrive, and the first tap opens the chat.
import { test, expect } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_r36_home_launcher" } });

test("phone home: the chat button is in the page at first paint and the first tap opens the chat", async ({ page, app }) => {
  test.setTimeout(45_000);
  await page.setViewportSize({ width: 390, height: 844 });
  // The first paint: read the button the moment the document is parsed, before
  // any module, font or card has arrived.
  await page.goto(app.baseUrl + "/", { waitUntil: "commit", timeout: 20_000 });
  await page.waitForFunction(() => document.getElementById("directorio-host"), null, { timeout: 10_000 });
  const parsed = await page.evaluate(() => {
    const b = document.getElementById("stz-chat-launcher");
    return { parent: b?.parentElement?.id || "", inline: !!b?.classList.contains("stzc-booking-inline") };
  });
  expect(parsed.parent, "the button is moved under the search as soon as its room is parsed").toBe("stzc-booking-launcher-anchor");
  expect(parsed.inline).toBe(true);

  // The cards arrive under it; it never steps aside.
  await page.waitForLoadState("load");
  await expect(page.locator("#directorio-host a").first()).toBeVisible({ timeout: 15_000 });
  const launcher = page.locator("#stz-chat-launcher");
  await expect(launcher).toBeVisible();
  const settled = await page.evaluate(() => {
    const b = document.getElementById("stz-chat-launcher");
    const r = b.getBoundingClientRect();
    const s = getComputedStyle(b);
    return { aside: b.classList.contains("stzc-launcher--aside"), opacity: s.opacity, pointer: s.pointerEvents,
             inFirstScreen: r.top >= 0 && r.bottom <= window.innerHeight };
  });
  expect(settled.aside).toBe(false);
  expect(settled.opacity).toBe("1");
  expect(settled.pointer).not.toBe("none");
  expect(settled.inFirstScreen, "the button stands in the first screen, under the search").toBe(true);

  // One tap, no retry.
  await launcher.click({ timeout: 3_000 });
  await expect(page.locator("#stz-chat-panel")).toBeVisible({ timeout: 10_000 });
});
