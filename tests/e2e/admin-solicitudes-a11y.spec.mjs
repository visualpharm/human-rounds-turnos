// /admin/solicitudes with a screen reader (hospital accessibility notes,
// 2026-11-18: an administrator who is blind works the queue by keyboard).
// What she reported, one test each:
// - how many requests wait is said first: in the «Estado» option and in a
//   polite live line that speaks again when the number changes;
// - every pending request is on the page at once, no «Cargar más», with a
//   remembered «Más recientes / Más antiguas primero» choice;
// - focus never falls to the page: opening a request lands on its name,
//   Escape returns to its row, an approval lands on its «Cargar en HSI»
//   (or on the next request);
// - «Derivar» is a combobox she can filter by service, centre or doctor,
//   walk with the arrows, pick with Enter and leave with Escape.
// Playwright's role/name locators are the assertion: what they find is what
// the accessibility tree hands a screen reader.
import { test, expect, loginAdmin, ADMIN_USER, ADMIN_PASS } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_admin_solicitudes_a11y", requests: 30, queue: true } });
// The approval of the last test leaves one request fewer for any test after it.
test.describe.configure({ mode: "serial" });

async function openPending(page, baseUrl) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAdmin(page, baseUrl, ADMIN_USER, ADMIN_PASS, "/admin/cola");
  await page.goto("/admin/solicitudes", { waitUntil: "load", timeout: 20000 });
  await expect(page.locator("#list [data-sol-row]").first()).toBeVisible({ timeout: 15000 });
  if (await page.locator("#f-estado").inputValue() !== "pendiente") await page.locator("#f-estado").selectOption("pendiente");
}

const pendientes = async (page) => {
  const txt = await page.locator('#f-estado option[value="pendiente"]').textContent();
  const m = /\((\d+)\)/.exec(txt || "");
  expect(m, `the option says how many wait: «${txt}»`).toBeTruthy();
  return Number(m[1]);
};

test("the count of pending requests is said first, and every one of them is on the page", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const n = await pendientes(page);
  expect(n).toBeGreaterThanOrEqual(30);
  await expect(page.locator("#sol-pend-live")).toHaveAttribute("aria-live", "polite");
  await expect(page.locator("#sol-pend-live")).toHaveText(new RegExp(`\\b${n}\\b`));
  await expect(page.locator("#list [data-sol-row]")).toHaveCount(n);
  await expect(page.locator("#list").getByRole("button", { name: /Cargar/ })).toHaveCount(0);
});

test("on a wide desk the first request opens by itself, unarmed; once closed it stays closed; a phone opens none", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const n = await pendientes(page);
  // closed, the pane stays in the markup as a hidden empty aside without an id
  const detail = page.locator("aside.sol-det[data-id]");
  await expect(detail).toBeVisible();
  const id = await detail.getAttribute("data-id");
  await expect(page.locator(`#list [data-sol-row="${id}"]`)).toHaveClass(/sol-row-on/);
  // a stray «a» decides nothing on a request nobody opened
  await page.locator("body").press("a");
  await expect(page.locator(`aside.sol-det[data-id="${id}"]`)).toBeVisible();
  await expect(page.locator("#list [data-sol-row]")).toHaveCount(n);
  expect(await pendientes(page)).toBe(n);
  // a click on its row keeps it open (it does not toggle shut)
  await page.locator(`#list [data-sol-row="${id}"] .sol-open`).click();
  await expect(page.locator(`aside.sol-det[data-id="${id}"]`)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(detail).toHaveCount(0);
  const orden = page.getByRole("combobox", { name: "Ordenar" });
  await orden.selectOption("antiguas");
  await orden.selectOption("recientes");
  await expect(page.locator("#list [data-sol-row]")).toHaveCount(n);
  await expect(detail).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#list [data-sol-row]").first()).toBeVisible({ timeout: 15000 });
  await expect(detail).toHaveCount(0);
});

test("«Ordenar» is a labelled select whose choice survives a reload", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const orden = page.getByRole("combobox", { name: "Ordenar" });
  await expect(orden).toBeVisible();
  await expect(orden.locator("option")).toHaveText(["Más recientes primero", "Más antiguas primero"]);
  const first = await page.locator("#list [data-sol-row]").first().getAttribute("data-sol-row");
  await orden.selectOption("antiguas");
  await expect(page.locator("#list [data-sol-row]").first()).not.toHaveAttribute("data-sol-row", first);
  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#list [data-sol-row]").first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole("combobox", { name: "Ordenar" })).toHaveValue("antiguas");
  await orden.selectOption("recientes");
});

test("opening a request lands on its name; Escape returns to its row", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const row = page.locator("#list [data-sol-row]").nth(2);
  const id = await row.getAttribute("data-sol-row");
  await row.locator(".sol-open").focus();
  await page.keyboard.press("Enter");
  const detail = page.locator(`aside.sol-det[data-id="${id}"]`);
  await expect(detail).toBeVisible();
  const name = detail.getByRole("heading", { level: 2 }).first();
  await expect(name).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(detail).toHaveCount(0);
  await expect(page.locator(`#list [data-sol-row="${id}"] .sol-open`)).toBeFocused();
});

test("«Derivar» filters by doctor and centre, walks with the arrows, picks with Enter, keeps focus", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const row = page.locator("#list [data-sol-row]").first();
  const id = await row.getAttribute("data-sol-row");
  await row.locator(".sol-open").click();
  const detail = page.locator(`aside.sol-det[data-id="${id}"]`);
  await expect(detail).toBeVisible();
  // A doctor who attends ONE service other than the request's, and a centre.
  const target = await page.evaluate((rid) => {
    const s = ALL.find((x) => String(x.id) === String(rid));
    const count = {};
    SVC_LIST.forEach((v) => medicosDe(v.id).forEach((m) => { count[m.nombre] = (count[m.nombre] || 0) + 1; }));
    for (const v of SVC_LIST) {
      if (v.id === s.servicio_id) continue;
      const m = medicosDe(v.id).find((d) => count[d.nombre] === 1);
      if (m) return { svc: v.nombre, medico: m.nombre };
    }
    return null;
  }, id);
  expect(target, "the seed has a doctor who attends one service only").toBeTruthy();
  const derivar = detail.getByRole("button", { name: "Cambiar", exact: true });
  await derivar.click();
  await expect(derivar).toHaveAttribute("aria-expanded", "true");
  const field = detail.getByRole("combobox", { name: "Derivar a" });
  await expect(field).toBeFocused();
  await field.fill(target.medico);
  const list = detail.getByRole("listbox", { name: "Derivar a" });
  await expect(list).toBeVisible();
  await expect(detail.locator(".svc-edit .cmb-count")).toHaveText(/1 resultado/);
  const active = async () => page.locator(`[id="${await field.getAttribute("aria-activedescendant")}"]`);
  await expect(await active()).toContainText(target.svc);
  // Escape closes the list only: the field keeps focus, the request stays open.
  await page.keyboard.press("Escape");
  await expect(list).toBeHidden();
  await expect(field).toBeFocused();
  await expect(detail).toBeVisible();
  // The arrow reopens it filtered by what is typed; ↓ ↑ move the active option.
  await page.keyboard.press("ArrowDown");
  await expect(list).toBeVisible();
  await page.keyboard.press("ArrowUp");
  await expect(await active()).toContainText(target.svc);
  await page.keyboard.press("Enter");
  await expect(derivar).toBeFocused();
  await expect(derivar).toHaveAttribute("aria-expanded", "false");
  await expect(detail.locator(".sol-pide-line1 a")).toHaveText(target.svc);
  await expect(page.locator("#toast")).toContainText(target.svc);
  // A centre's name finds the services held there.
  const centro = await page.evaluate(() => {
    const v = SVC_LIST.find((x) => x.centro);
    return v ? { cen: cenNombre(v.centro), n: SVC_LIST.filter((x) => x.centro === v.centro).length } : null;
  });
  expect(centro).toBeTruthy();
  await derivar.click();
  await field.fill(centro.cen);
  await expect(list.getByRole("option").first()).toBeVisible();
  expect(await list.getByRole("option").count()).toBeGreaterThanOrEqual(Math.min(centro.n, 200));
});

test("after an approval the focus lands on its «Cargar en HSI», never on the page", async ({ page, app }) => {
  await openPending(page, app.baseUrl);
  const before = await pendientes(page);
  const row = page.locator("#list [data-sol-row]").first();
  await row.locator(".sol-open").click();
  const detail = page.locator("aside.sol-det[data-id]");
  await expect(detail).toBeVisible();
  const id = await detail.getAttribute("data-id");
  // The doctor's real agenda replaces the suggested time a moment later: wait for it, take a later day.
  const select = detail.locator("select.turno-sel");
  await expect.poll(() => select.locator("option").count(), { message: "the doctor's agenda is loaded" }).toBeGreaterThan(2);
  const values = await select.locator("option").evaluateAll((os) => os.map((o) => o.value).filter((v) => v && v !== "__otro"));
  const days = [...new Set(values.map((v) => v.slice(0, 10)))];
  const mine = values.find((v) => v.slice(0, 10) >= days[Math.min(2, days.length - 1)]);
  await select.selectOption(mine);
  const approved = page.waitForResponse((r) => /\/api\/admin\/requests\/[^/]+\/approve$/.test(new URL(r.url()).pathname) && r.request().method() === "POST");
  await detail.locator('[data-act="aprobar"]').focus();
  await page.keyboard.press("Enter");
  expect((await approved).status(), "the approval is accepted").toBe(200);
  await expect(page.locator('#f-estado option[value="pendiente"]')).toHaveText(new RegExp(`\\(${before - 1}\\)`));
  await expect(page.locator("#sol-pend-live")).toHaveText(new RegExp(`\\b${before - 1}\\b`));
  const hsi = page.locator(`#hsi-recientes [data-hr-hsi="${id}"]`);
  // The test site serves the extension's store page and has no server push: «Recién aprobadas» shows.
  await expect(page.locator("#hsi-recientes")).toBeVisible();
  await expect(hsi).toBeFocused();
  await expect(hsi).toHaveAttribute("aria-describedby", `hsi-rq-${id}`);
  await expect(page.locator(`#hsi-rq-${id}`)).toContainText(/\S/);
  expect(await page.evaluate(() => document.activeElement === document.body), "focus is not on the page").toBe(false);
});
