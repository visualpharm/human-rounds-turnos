// The floating «Tu opinión» of every panel screen (templates/admin/base.html,
// admin-help.mjs + admin-opinion.mjs + screen-shot.mjs): a second button beside
// «Ayuda», phone and desktop, that opens the staff's one form in a window. A
// message carries the screen it was written on (path and query) and, unless the
// tick is taken off, a picture of that screen drawn by the browser.
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test, expect, loginAdmin, saveShot } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_admin_feedback", requests: true } });
test.describe.configure({ mode: "serial" });

const EVIDENCE = path.join(os.homedir(), ".claude/artifacts/pinamar-turnos/feedback-btn-1129/local");
const SCREEN = "/admin/cola?item=x&dni=30123456";

async function send(page, action) {
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/api/admin/opinion") && r.request().method() === "POST"),
    action(),
  ]);
  expect(response.status()).toBe(200);
  return response.request().postDataJSON();
}

for (const size of [{ name: "390", width: 390, height: 844 }, { name: "1440", width: 1440, height: 900 }]) {
  test(`at ${size.name}px the button opens the form and the message carries the screen and its picture`, async ({ page, app }, testInfo) => {
    await page.setViewportSize({ width: size.width, height: size.height });
    await loginAdmin(page, app.baseUrl, undefined, undefined, "/admin/cola");
    await page.goto(app.baseUrl + SCREEN, { waitUntil: "load" });
    const opener = page.locator("[data-feedback-open]");
    const ayuda = page.locator("[data-help-open]");
    await expect(opener).toBeVisible();
    await expect(opener).toHaveText(/Tu opinión/);
    await expect(ayuda).toBeVisible();
    // One row in the corner: side by side, neither over the other nor off the screen.
    const a = await opener.boundingBox();
    const b = await ayuda.boundingBox();
    // A tab on the bottom edge (admin-direct.css .adm-support-btn, min-height 36px).
    expect(a.height).toBeGreaterThanOrEqual(36);
    expect(a.x).toBeGreaterThanOrEqual(8);
    expect(a.x + a.width).toBeLessThanOrEqual(b.x);
    expect(b.x + b.width).toBeLessThanOrEqual(size.width - 8);
    expect(Math.abs(a.y - b.y)).toBeLessThanOrEqual(1);
    await saveShot(testInfo, page, path.join(EVIDENCE, `buttons-${size.name}.png`));

    // One window at a time.
    await ayuda.click();
    await expect(page.locator("#adm-help")).toBeVisible();
    await opener.click();
    const win = page.locator("#adm-feedback");
    await expect(win).toBeVisible();
    await expect(page.locator("#adm-help")).toBeHidden();
    const text = win.locator("textarea");
    await expect(text).toBeFocused();
    const tick = win.locator(".op-shot input");
    await expect(tick).toBeChecked();
    const box = await win.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(size.width);
    expect(box.y).toBeGreaterThanOrEqual(0);
    await text.fill("Falta un filtro por centro en esta pantalla");
    await saveShot(testInfo, page, path.join(EVIDENCE, `form-${size.name}.png`));

    const body = await send(page, () => win.locator(".op-send").click());
    expect(body.message).toBe("Falta un filtro por centro en esta pantalla");
    expect(body.page).toBe(SCREEN);
    expect(body.screenshot).toMatch(/^data:image\/jpeg;base64,/);
    const jpeg = Buffer.from(body.screenshot.split(",")[1], "base64");
    expect(jpeg.length, "a real picture, not an empty canvas").toBeGreaterThan(8000);
    expect(jpeg.length).toBeLessThan(3 * 1024 * 1024);
    await fs.writeFile(path.join(EVIDENCE, `captured-${size.name}.jpg`), jpeg);
    await expect(win.locator(".op-thanks")).toBeVisible();
    await saveShot(testInfo, page, path.join(EVIDENCE, `thanks-${size.name}.png`));

    // «Escribir otra»: the tick is on again; taken off, the message goes without the picture.
    await win.locator(".op-again").click();
    await expect(win.locator(".op-shot input")).toBeChecked();
    await win.locator(".op-shot input").uncheck();
    await win.locator("textarea").fill("Otra idea, sin captura");
    const plain = await send(page, () => win.locator(".op-send").click());
    expect(plain).toEqual({ message: "Otra idea, sin captura", page: SCREEN });

    // «Cerrar» gives the focus back to the button.
    await win.locator("[data-help-close]").click();
    await expect(win).toBeHidden();
    await expect(opener).toBeFocused();

    // A tick left off is on again at the next opening.
    await opener.click();
    await win.locator(".op-again").click();
    await win.locator(".op-shot input").uncheck();
    await win.locator("[data-help-close]").click();
    await expect(win).toBeHidden();
    await opener.click();
    await expect(win.locator(".op-shot input")).toBeChecked();
  });
}

test("a scrolled screen is drawn as it is seen", async ({ page, app }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdmin(page, app.baseUrl, undefined, undefined, "/admin/doctors");
  await expect(page.locator(".adm5-main, main").first()).toBeVisible();
  // The server takes five messages an hour from one person and the other tests spend them:
  // this one looks only at what the browser sends.
  await page.route("**/api/admin/opinion", (route) => route.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));
  await page.evaluate(() => window.scrollTo(0, 400));
  await page.locator("[data-feedback-open]").click();
  const win = page.locator("#adm-feedback");
  await win.locator("textarea").fill("Con la pantalla desplazada");
  await page.screenshot({ path: path.join(EVIDENCE, "scrolled-real.png") });
  const body = await send(page, () => win.locator(".op-send").click());
  expect(body.page).toBe("/admin/doctors");
  expect(body.screenshot).toMatch(/^data:image\/jpeg;base64,/);
  await fs.writeFile(path.join(EVIDENCE, "scrolled-captured.jpg"), Buffer.from(body.screenshot.split(",")[1], "base64"));
});

test("the form's own screen has no floating twin, and a drawing that fails sends the words alone", async ({ page, app }) => {
  await loginAdmin(page, app.baseUrl, undefined, undefined, "/admin/opinion");
  await expect(page.locator("#sec-opinion textarea")).toBeVisible();
  await expect(page.locator("[data-feedback-open]")).toHaveCount(0);
  await expect(page.locator("#sec-opinion .op-shot")).toHaveCount(0);

  await page.route("**/screen-shot*.mjs", (route) => route.abort());
  await page.goto(app.baseUrl + "/admin/cola", { waitUntil: "load" });
  await page.locator("[data-feedback-open]").click();
  const win = page.locator("#adm-feedback");
  await win.locator("textarea").fill("Sin poder dibujar la pantalla");
  const body = await send(page, () => win.locator(".op-send").click());
  expect(body).toEqual({ message: "Sin poder dibujar la pantalla", page: "/admin/cola" });
  await expect(win.locator(".op-thanks")).toBeVisible();
});
