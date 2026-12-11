// tests/e2e/admin-doctor-tabs.spec.mjs -- a doctor's panel is the same side column as everyone's.
//
// Demo check 07.11 gave the doctor's phone a row of tabs; the product owner replaced it on
// 2026-11-29 with the one side column for every role: one untitled group with one word per
// screen (Hoy · Turnos · Pacientes · Agendas; the full name stays the link's accessible name)
// at every width, «Novedades» and Account at the column's foot, Account showing the doctor's
// name, and «Cerrar sesión» in the Account page header, never in the column. On a phone the
// column opens from the «Menú» button as a drawer, the same for the doctor as for the front
// desk (templates/admin/base.html, admin-direct.css).
import { test, expect, signInStaff, DESK, LOGIN_PHRASE } from "./lib/journey.mjs";

const MEDICO = { usuario: "e2e-dr-tabs", password: LOGIN_PHRASE, rol: "medico", medico_id: "levin-camila" };
const SCREENS = ["/admin/cola", "/admin/mis-turnos", "/admin/my-patients", "/admin/my-schedules"];
const SHORT = ["Hoy", "Turnos", "Pacientes", "Agendas"];
const FULL = ["Pacientes de hoy", "Mis turnos", "Mis pacientes", "Mis agendas"];

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_admin_doctor_tabs" },
  journey: { staff: [DESK, MEDICO] },
});

/** Where each link of the column sits, and whether the page itself scrolls sideways. */
async function layout(page) {
  return page.evaluate(() => {
    const box = (a) => {
      const r = a.getBoundingClientRect();
      return {
        path: new URL(a.href).pathname, top: Math.round(r.top), left: Math.round(r.left),
        width: Math.round(r.width), height: Math.round(r.height), shown: r.width > 0 && r.height > 0,
        on: a.classList.contains("on"), current: a.getAttribute("aria-current"),
        text: a.innerText.trim(), name: a.getAttribute("aria-label") || a.innerText.trim(),
        wraps: a.scrollWidth > a.clientWidth + 1,
      };
    };
    const logout = document.getElementById("adm-logout");
    return {
      list: [...document.querySelectorAll(".adm5-list a[data-nav]")].map(box),
      foot: [...document.querySelectorAll(".adm5-foot a[data-nav]")].map(box),
      logoutIn: logout ? (logout.closest(".adm5-side") ? "side" : logout.closest(".adm-h1row") ? "header" : "main") : null,
      summaryShown: getComputedStyle(document.querySelector(".adm5-menu > summary")).display !== "none",
      pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      groups: document.querySelectorAll(".adm5-list .adm5-nav-group").length,
      titles: document.querySelectorAll(".adm5-nav-group-title").length,
    };
  });
}

function expectDoctorColumn(shape, path) {
  expect(shape.groups, `${path}: one group`).toBe(1);
  expect(shape.titles, `${path}: untitled`).toBe(0);
  const screens = shape.list.filter((l) => SCREENS.includes(l.path));
  expect(screens.map((l) => l.path), `${path}: every screen is listed`).toEqual(SCREENS);
  expect(screens.map((l) => l.text), `${path}: one word per screen`).toEqual(SHORT);
  expect(screens.map((l) => l.name), `${path}: the full name stays the link's name`).toEqual(FULL);
  expect(shape.foot.map((l) => l.path), `${path}: the foot`).toEqual(["/admin/novedades", "/admin/account"]);
  const account = shape.foot[1];
  expect(account.text, `${path}: Account shows the doctor's name`).not.toBe("Cuenta");
  expect(account.name).toBe("Cuenta: " + account.text);
  expect(shape.list.some((l) => l.path === "/admin/opinion"), `${path}: «Tu opinión» is not in the column`).toBe(false);
}

test("a doctor at desktop width sees the same column, one word per screen, the foot by name", async ({ role }, testInfo) => {
  const { page, context, errors } = await role({ viewport: { width: 1440, height: 900 } });
  await signInStaff(page, MEDICO.usuario, MEDICO.password);
  for (const path of [...SCREENS, "/admin/account"]) {
    await page.goto(path, { waitUntil: "load" });
    await expect(page.locator("#adm-nav")).toBeVisible();
    const shape = await layout(page);
    expectDoctorColumn(shape, path);
    expect(shape.summaryShown, `${path}: no «Menú» button at desktop width`).toBe(false);
    const links = [...shape.list, ...shape.foot];
    expect(links.every((l) => l.shown && !l.wraps), `${path}: every link shown on one line`).toBe(true);
    expect(new Set(shape.list.map((l) => l.left)).size, `${path}: one left edge`).toBe(1);
    const current = links.filter((l) => l.on);
    expect(current.map((l) => l.path), `${path}: the current screen is marked`).toEqual([path]);
    expect(current[0].current).toBe("page");
    expect(shape.logoutIn, `${path}: sign-out only in the Account header`).toBe(path === "/admin/account" ? "header" : null);
  }
  await page.screenshot({ path: testInfo.outputPath("doctor-account-1440.png") });
  expect(errors).toEqual([]);
  await context.close();
});

test("a doctor on a phone opens the same column as a drawer; sign-out sits in the Account header", async ({ role }) => {
  const { page, context, errors } = await role({ viewport: { width: 390, height: 844 } });
  await signInStaff(page, MEDICO.usuario, MEDICO.password);
  for (const path of [...SCREENS, "/admin/account"]) {
    await page.goto(path, { waitUntil: "load" });
    const summary = page.locator(".adm5-menu > summary");
    await expect(summary).toBeVisible();
    expect(await page.locator(".adm5-menu").getAttribute("open"), `${path}: the drawer starts closed`).toBeNull();
    expect((await layout(page)).pageOverflow, `${path}: the page does not scroll sideways`).toBeLessThanOrEqual(1);
    await summary.click();
    await expect(page.locator("#adm5-drawer")).toHaveAttribute("aria-modal", "true");
    const shape = await layout(page);
    expectDoctorColumn(shape, path);
    for (const l of [...shape.list, ...shape.foot]) {
      expect(l.height, `${path}: ${l.path} is a 44px target`).toBeGreaterThanOrEqual(44);
      expect(l.left >= 0 && l.left + l.width <= 390, `${path}: ${l.path} is whole on screen`).toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(summary).toHaveAttribute("aria-expanded", "false");
  }
  // On Account the sign-out is a header button, not a row of the column.
  expect((await layout(page)).logoutIn).toBe("header");
  const logout = await page.locator("#adm-logout").boundingBox();
  expect(logout.x + logout.width, "sign-out fits the phone's header").toBeLessThanOrEqual(390);
  expect(Math.round(logout.height)).toBeGreaterThanOrEqual(44);
  expect(errors).toEqual([]);
  await context.close();
});

test("the front desk on a phone gets the same «Menú» drawer, with titled groups", async ({ role }) => {
  const { page, context } = await role({ viewport: { width: 390, height: 844 } });
  await signInStaff(page, DESK.usuario, DESK.password);
  await page.goto("/admin/cola", { waitUntil: "load" });
  const summary = page.locator(".adm5-menu > summary");
  await expect(summary).toBeVisible();
  expect(await page.locator(".adm5-menu").getAttribute("open")).toBeNull();
  await summary.click();
  await expect(page.locator("#adm-nav")).toBeVisible();
  const shape = await layout(page);
  expect(shape.titles, "the desk's groups keep their titles").toBeGreaterThan(0);
  expect(shape.foot.map((l) => l.path)).toEqual(["/admin/novedades", "/admin/account"]);
  expect(shape.logoutIn).toBe(null);
  await context.close();
});
