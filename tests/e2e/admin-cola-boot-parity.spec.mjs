// The list does not jump when the screen's module answers (2026-11-16). On «Pacientes de
// hoy» the server's first rows are the table engine's own markup (admin_cola_initial.py +
// partials/day_queue_initial.html): same columns, widths, header, controls row and HSI line
// as the table admin-queue.mjs draws over them. Before, the server table had other columns
// and the controller's redraw moved the list by ~64 px at 1440 and ~76 px at 390.
//
// Pacientes de hoy: the controller module is held at the network, the server's rows are
// measured, the module is released and the same row and the same header cells are measured
// again on the controller's table. Solicitudes and Pacientes have no server rows: their first
// painted row and header must hold their place while the screen finishes loading.
import { test, expect, holdGate, holdsFor } from "./lib/fixtures.mjs";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_cola_boot_parity", requests: 7, queue: true, queueLater: true },
});

const MOUNTED = "#sec-cola #cola-live:not([data-queue-server-rendered])";
const WIDTHS = [
  { width: 390, height: 844 },
  { width: 1440, height: 900 },
];

// Where the first row and every header cell of the first table under `root` sit.
async function layout(page, root, rowSelector) {
  return page.evaluate(({ root, rowSelector }) => {
    const host = document.querySelector(root);
    const row = host && host.querySelector(rowSelector);
    if (!row) return null;
    const table = row.closest("table");
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.left), y: Math.round(r.top + window.scrollY), w: Math.round(r.width), h: Math.round(r.height) };
    };
    return {
      key: row.getAttribute("data-cola-row") || row.getAttribute("data-sol-row") || row.textContent.trim().slice(0, 40),
      row: box(row),
      cells: [...(table ? table.querySelectorAll("thead th") : [])]
        .filter((th) => th.getBoundingClientRect().width > 0)
        .map((th) => ({ text: th.textContent.trim(), ...box(th) })),
    };
  }, { root, rowSelector });
}

function expectSame(after, before, label) {
  expect(after, label + ": a row is there").not.toBeNull();
  label += " (before " + JSON.stringify(before) + " after " + JSON.stringify(after) + ")";
  expect(after.key, label + ": the same first row").toBe(before.key);
  expect(Math.abs(after.row.y - before.row.y), label + ": first row top").toBeLessThanOrEqual(1);
  expect(Math.abs(after.row.x - before.row.x), label + ": first row left").toBeLessThanOrEqual(1);
  expect(after.cells.map((c) => c.text), label + ": the same header").toEqual(before.cells.map((c) => c.text));
  after.cells.forEach((cell, i) => {
    expect(Math.abs(cell.x - before.cells[i].x), label + ": «" + cell.text + "» left").toBeLessThanOrEqual(1);
    expect(Math.abs(cell.w - before.cells[i].w), label + ": «" + cell.text + "» width").toBeLessThanOrEqual(1);
  });
}

for (const size of WIDTHS) {
  test(`Pacientes de hoy at ${size.width}: the server's first row and columns are where the module draws them`, async ({ adminPage: page, cleanup }) => {
    await page.setViewportSize(size);
    const gate = holdGate(cleanup);
    // The controller is held: «before» is the server's table as the width
    // engine fitted it on the first paint (cola.html bootFit).
    let released = false;
    await page.route(/\/static\/platform\/admin-queue\.[a-f0-9]+\.mjs/, async (route) => {
      if (released) return route.continue();
      gate.arrive();
      await gate.held;
      released = true;
      await route.continue();
    });
    await page.goto("/admin/cola", { waitUntil: "load" });
    await gate.arrived;
    const row = "tr[data-cola-row]";
    await expect(page.locator("#sec-cola " + row).first()).toBeVisible();
    // The boot fit is done (inline widths on the desktop table; a phone's table
    // is stacked and gets none) and the fonts settled.
    if (size.width > 1024) await expect(page.locator("#sec-cola table.queue-table[style]")).toBeAttached();
    // The engine refits when a face lands, in the next frame (admin-table.mjs
    // refitAlCargar): two frames after the fonts settle, that refit is painted.
    await page.evaluate(() => document.fonts.ready.then(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))));
    await expect(page.locator(MOUNTED)).toHaveCount(0);
    const before = await layout(page, "#sec-cola", row);
    gate.release();
    await expect(page.locator(MOUNTED)).toBeAttached({ timeout: 15_000 });
    await expect(page.locator(`#sec-cola tr[data-cola-row="${before.key}"]`)).toBeVisible();
    await expect(page.locator("#sec-cola")).not.toHaveAttribute("aria-busy", "true");
    // The module's rows may ask for a face the server's did not; the engine
    // refits when it lands, so compare after that refit too.
    await page.evaluate(() => document.fonts.ready.then(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))));
    expectSame(await layout(page, "#sec-cola", row), before, "cola " + size.width);
  });

  for (const screen of [
    { path: "/admin/solicitudes", root: "#sec-solicitudes", row: "[data-sol-row]" },
    { path: "/admin/pacientes", root: "#sec-pacientes", row: "#pat-table tbody tr" },
  ]) {
    test(`${screen.path} at ${size.width}: the first row and columns hold their place while the screen loads`, async ({ adminPage: page }) => {
      if (screen.path === "/admin/pacientes") {
        // The fixture seeds no patient account: one, so the list has a first row (409 = already there).
        const made = await page.request.post("/api/admin/patients", { data: {
          dni: "30444555", nombre: "Elsa", apellido: "Quieta", nacimiento: "1975-04-04", sexo: "F", contacto: "2254333444",
        } });
        expect([200, 201, 409], "a patient to list").toContain(made.status());
      }
      await page.setViewportSize(size);
      await page.goto(screen.path, { waitUntil: "load" });
      await expect(page.locator(screen.root + " " + screen.row).first()).toBeVisible({ timeout: 15_000 });
      const before = await layout(page, screen.root, screen.row);
      await holdsFor(async () => expectSame(await layout(page, screen.root, screen.row), before, screen.path + " " + size.width), { during: 1500, every: 100 });
    });
  }
}
