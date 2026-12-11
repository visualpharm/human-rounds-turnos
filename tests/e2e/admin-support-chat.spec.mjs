// The panel's «Ayuda» (admin-help.mjs) and its «Escribir a soporte» chat
// (admin_panel/support_chat.py + support-chat.mjs): «Ayuda» shows on every
// panel screen, phone and desktop, without covering the screen's own
// controls, and opens the tips first; the Chatwoot SDK is not requested
// until «Escribir a soporte» is pressed; a press opens the chat with the staff
// member's role, installation, language and screen — the path only, never
// the query. Chatwoot itself is a stub served by the browser (no network).
import os from "node:os";
import path from "node:path";
import { test, expect, loginAdmin, saveShot } from "./lib/fixtures.mjs";

const CHAT = "https://chat.example.org";
test.use({ appOptions: { dbName: "sana_turnos_test_e2e_admin_support_chat", requests: true,
  env: { TURNOS_SUPPORT_CHAT_URL: CHAT, TURNOS_SUPPORT_CHAT_TOKEN: "e2eWebsite" + "Token0123" } } });
test.describe.configure({ mode: "serial" });

const EVIDENCE = path.join(os.homedir(), ".claude/artifacts/pinamar-turnos/support-chat-1124");

// A Chatwoot SDK stand-in: records what the page hands it.
const SDK_STUB = `
  window.__cw = { calls: [] };
  window.chatwootSDK = { run(opts) {
    const rec = (name) => (...args) => window.__cw.calls.push([name, args]);
    window.$chatwoot = { hasLoaded: true, setUser: rec("setUser"), setCustomAttributes: rec("setCustomAttributes"),
      setConversationCustomAttributes: rec("setConversationCustomAttributes"), setLocale: rec("setLocale"),
      toggle: rec("toggle") };
    window.__cw.run = opts;
    setTimeout(() => window.dispatchEvent(new Event("chatwoot:ready")), 10);
  } };`;

async function stubChatwoot(page) {
  const requests = [];
  await page.route(CHAT + "/**", (route) => {
    requests.push(route.request().url());
    route.fulfill({ status: 200, contentType: "application/javascript", body: SDK_STUB });
  });
  return requests;
}

for (const size of [{ name: "390", width: 390, height: 844 }, { name: "1440", width: 1440, height: 900 }]) {
  test(`the button shows at ${size.name}px and opens the chat`, async ({ page, app }, testInfo) => {
    await page.setViewportSize({ width: size.width, height: size.height });
    const sdk = await stubChatwoot(page);
    await loginAdmin(page, app.baseUrl, undefined, undefined, "/admin/cola");
    await page.goto(app.baseUrl + "/admin/cola?item=x&dni=30123456", { waitUntil: "load" });
    // «Ayuda» opens the tips first; the chat is «Escribir a soporte» after them.
    const ayuda = page.locator("[data-help-open]");
    await expect(ayuda).toBeVisible();
    await expect(ayuda).toHaveText(/Ayuda/);
    const abox = await ayuda.boundingBox();
    expect(abox.x + abox.width).toBeLessThanOrEqual(size.width - 8);
    // A tab on the bottom edge (admin-direct.css .adm-support-btn, min-height 36px).
    expect(abox.height).toBeGreaterThanOrEqual(36);
    await saveShot(testInfo, page, path.join(EVIDENCE, `panel-${size.name}.png`));
    await ayuda.click();
    await expect(page.locator("#adm-help .adm-help-tips li").first()).toBeVisible();
    const button = page.locator("[data-support-chat]");
    await expect(button).toBeVisible();
    await expect(button).toHaveText(/Escribir a soporte/);
    expect(sdk, "no Chatwoot request before the press").toEqual([]);
    const box = await button.boundingBox();
    expect(box.height).toBeGreaterThanOrEqual(44);
    // It stays in sight under the tips: nobody scrolls six tips to reach a person.
    const win = await page.locator("#adm-help").boundingBox();
    expect(box.y + box.height, "inside the window without scrolling").toBeLessThanOrEqual(win.y + win.height);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    await saveShot(testInfo, page, path.join(EVIDENCE, `ayuda-${size.name}.png`));
    // At the end of the tips the button and its white band (14px) stay clear of the last
    // line: with one tip only (a doctor's window) that end is what the window shows.
    const gap = await page.evaluate(() => {
      const win = document.querySelector("#adm-help");
      win.scrollTop = win.scrollHeight;
      const last = win.querySelector(".adm-help-tips li:last-child").lastElementChild.getBoundingClientRect();
      return win.querySelector("[data-support-chat]").getBoundingClientRect().top - last.bottom;
    });
    expect(gap, "the last tip line is not under the button").toBeGreaterThanOrEqual(14);

    await button.click();
    await expect.poll(() => page.evaluate(() => (window.__cw?.calls || []).some(([n]) => n === "toggle"))).toBe(true);
    const cw = await page.evaluate(() => window.__cw);
    expect(cw.run).toEqual({ websiteToken: "e2eWebsite" + "Token0123", baseUrl: CHAT });
    const attrs = cw.calls.find(([n]) => n === "setCustomAttributes")[1][0];
    // No public origin here: an anonymous contact, the name as an attribute, no setUser.
    expect(attrs).toEqual({ role: "admin", installation: "127.0.0.1", ui_language: "es", screen: "/admin/cola", staff_name: "admin" });
    expect(cw.calls.some(([n]) => n === "setUser")).toBe(false);
    expect(JSON.stringify(cw.calls)).not.toContain("30123456");
    // The chat opening closes the «Ayuda» window, so the two never stack.
    await expect(page.locator("#adm-help")).toBeHidden();
  });
}

test("without the settings «Ayuda» is the tips alone", async ({ page, launchApp }) => {
  const other = await launchApp({ dbName: "sana_turnos_test_e2e_admin_support_chat_off", requests: true,
    env: { TURNOS_SUPPORT_CHAT_URL: CHAT, TURNOS_SUPPORT_CHAT_TOKEN: "" } });
  await loginAdmin(page, other.baseUrl, undefined, undefined, "/admin/cola");
  await expect(page.locator(".adm5-main, main").first()).toBeVisible();
  await expect(page.locator("[data-support-chat]")).toHaveCount(0);
  await page.locator("[data-help-open]").click();
  await expect(page.locator("#adm-help .adm-help-tips li").first()).toBeVisible();
});
