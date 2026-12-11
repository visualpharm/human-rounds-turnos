// Every browser tab of the demo keeps its own role (Ivan, 2026-11-29, recording the demo: the
// last role opened used to replace the session of every other tab). One browser context, so
// one cookie jar: a patient tab, a doctor tab and an admin tab side by side, each still its
// own role after a reload, a fetch and a new tab opened from the strip.
// Real ASGI app, demo mode, synthetic example-town database.
import { test, expect } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_demo_tab_roles" } });

const whoami = (page) => page.evaluate(async () => {
  const r = await fetch("/api/admin/whoami", { credentials: "same-origin" });
  return r.ok ? (await r.json()).rol : r.status;
});
const patientMe = (page) => page.evaluate(async () => {
  const r = await fetch("/api/account/me", { credentials: "same-origin" });
  return r.ok ? "patient" : r.status;
});
// The demo seeds its people in the background at boot: an entry answers 503 until it ran.
const seeded = async (browser, baseURL) => {
  const probe = await browser.newContext({ baseURL });
  try {
    for (const path of ["/account/demo-access", "/admin/demo-doctor-access", "/admin/demo-access"]) {
      await expect.poll(async () => (await probe.request.get(path, { maxRedirects: 0 })).status(),
        { timeout: 90_000, intervals: [1000] }).not.toBe(503);
    }
  } finally { await probe.close(); }
};
const settled =(page, prefix) => page.waitForURL((u) => u.pathname.startsWith(prefix) && !u.pathname.includes("demo-"));

test("three tabs of one browser are a patient, a doctor and an admin, and stay so", async ({ browser, launchApp, cleanup }) => {
  test.setTimeout(240_000);
  const fixture = await launchApp({
    dbName: "sana_turnos_test_e2e_demo_tab_roles",
    env: { TURNOS_DEMO_MODE: "1", LANGUAGES: "es,en" },
  });
  await seeded(browser, fixture.baseUrl);
  const context = await browser.newContext({ baseURL: fixture.baseUrl, viewport: { width: 1280, height: 800 } });
  cleanup(() => context.close());

  const patient = await context.newPage();
  await patient.goto("/account/demo-access");
  await settled(patient, "/account");
  const doctor = await context.newPage();
  await doctor.goto("/admin/demo-doctor-access");
  await settled(doctor, "/admin/");
  const admin = await context.newPage();
  await admin.goto("/admin/demo-access");
  await settled(admin, "/admin/");

  const check = async (label) => {
    expect(await whoami(doctor), `${label}: doctor tab`).toBe("medico");
    expect(await whoami(admin), `${label}: admin tab`).toBe("admin");
    expect(await patientMe(patient), `${label}: patient tab`).toBe("patient");
    expect(await whoami(patient), `${label}: patient tab has no staff session`).toBe(401);
    expect(await patientMe(doctor), `${label}: doctor tab has no patient session`).not.toBe("patient");
  };
  await check("after opening");

  // A reload is a plain navigation: the page keeps its role through the cookie the tab rewrote.
  for (const page of [patient, doctor, admin]) {
    await page.bringToFront();
    await page.reload();
    await page.waitForLoadState("domcontentloaded");
  }
  await check("after reload");
  expect(new URL(doctor.url()).pathname).not.toContain("login");
  expect(new URL(admin.url()).pathname).not.toContain("login");

  // Moving inside a tab (a link, a typed address) keeps the role of that tab, whichever was used last.
  await admin.bringToFront();
  await admin.goto("/admin/services");
  await doctor.bringToFront();
  await doctor.goto("/admin/account");
  await admin.bringToFront();
  await admin.reload();
  await check("after moving around");

  // Part two, a second browser: a role link opened in a new tab (middle click) is that role at
  // once and leaves the other tab alone.
  const context2 = await browser.newContext({ baseURL: fixture.baseUrl, viewport: { width: 1280, height: 800 } });
  cleanup(() => context2.close());
  const first = await context2.newPage();
  await first.goto("/admin/demo-doctor-access");
  await settled(first, "/admin/");
  expect(await whoami(first)).toBe("medico");
  await first.goto("/");  // the strip lives on the public pages
  expect(await whoami(first)).toBe("medico");

  const opened = context2.waitForEvent("page");
  await first.locator('.demo-installation a[data-demo-destination="admin"]').click({ button: "middle" });
  const second = await opened;
  await second.waitForLoadState("domcontentloaded");
  await settled(second, "/admin/");
  expect(await whoami(second)).toBe("admin");

  // The first tab is still the doctor, also after a reload; the new one is still the admin.
  await first.bringToFront();
  await first.reload();
  await first.waitForLoadState("domcontentloaded");
  expect(await whoami(first)).toBe("medico");
  await second.bringToFront();
  await second.reload();
  await second.waitForLoadState("domcontentloaded");
  expect(await whoami(second)).toBe("admin");

  // A plain click on the strip turns THIS tab into that role and only this one.
  await first.bringToFront();
  await first.locator('.demo-installation a[data-demo-destination="patient"]').click();
  await first.waitForURL((u) => u.pathname.startsWith("/account"));
  expect(await patientMe(first)).toBe("patient");
  await second.bringToFront();
  await second.reload();
  await second.waitForLoadState("domcontentloaded");
  expect(await whoami(second)).toBe("admin");
});
