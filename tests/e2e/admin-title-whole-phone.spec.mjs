// The title of every panel screen is WHOLE at 390px, measured on the rendered page (not on the CSS
// text): Pacientes lost its title under «Nuevo paciente» because a per-screen `min-width:0`
// beat the shared header rule (2026-12-02), and a source-text test never saw it.
// One test() per screen. Whole = the h1 does not scroll sideways, no word of it is cut by its own
// box, it stays inside the header row, and no action of the row is drawn over it.
import { test, expect, loginAdmin } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_admin_title_whole_phone", requests: true, queue: true } });

const SCREENS = ["solicitudes", "cola", "pacientes", "doctors", "services", "centers", "preparations", "knowledge",
  "prompts", "chats", "reportes", "appearance", "settings", "legal", "entrevistas", "system", "users", "roles",
  "ai-register", "novedades", "account", "mis-turnos", "pacientes?new=1", "doctors?item=new", "roles?new=1"];

async function titleFindings(page) {
  return page.evaluate(() => {
    const h = document.getElementById("adm-h1") || document.querySelector(".adm-h1row .adm-h1, h1");
    const row = h && h.closest(".adm-h1row");
    if (!h || getComputedStyle(h).display === "none") return { skip: true };
    const out = [];
    const r = h.getBoundingClientRect();
    if (h.scrollWidth > h.clientWidth + 1) out.push(`title scrolls sideways (${h.scrollWidth} > ${h.clientWidth})`);
    if (r.width < 40) out.push(`title is ${Math.round(r.width)}px wide`);
    if (r.left < -0.5 || r.right > document.documentElement.clientWidth + 0.5) out.push("title leaves the screen");
    if (row) {
      const box = row.getBoundingClientRect();
      if (r.right > box.right + 1) out.push("title leaves its row");
      for (const e of row.children) {
        if (e === h || e.contains(h) || getComputedStyle(e).display === "none" || e.hidden) continue;
        const a = e.getBoundingClientRect();
        if (a.width < 1 || a.height < 1) continue;
        const overlap = Math.min(r.right, a.right) - Math.max(r.left, a.left) > 1 && Math.min(r.bottom, a.bottom) - Math.max(r.top, a.top) > 1;
        if (overlap) out.push(`<${e.tagName.toLowerCase()} class="${String(e.className).slice(0, 30)}"> is drawn over the title`);
      }
    }
    // A line of the title drawn past its own box is a clipped word.
    const range = document.createRange();
    range.selectNodeContents(h);
    for (const q of range.getClientRects()) if (q.right > r.right + 1) { out.push("a line of the title runs past its box"); break; }
    // One wrap rule: the title never breaks onto a second line while a button or
    // the badge sits beside it; those drop to their own line instead.
    const tops = new Set();
    for (const q of range.getClientRects()) if (q.width > 0.5 && q.height > 0.5) tops.add(Math.round(q.top / 4));
    if (row && tops.size > 1) {
      for (const e of row.children) {
        if (e === h || e.contains(h) || getComputedStyle(e).display === "none" || e.hidden) continue;
        const a = e.getBoundingClientRect();
        if (a.width < 1 || a.height < 1) continue;
        if (a.left >= r.right - 1 && Math.min(r.bottom, a.bottom) - Math.max(r.top, a.top) > 1) {
          out.push(`the title wraps while <${e.tagName.toLowerCase()} class="${String(e.className).slice(0, 30)}"> sits beside it`);
        }
      }
    }
    return { out };
  });
}

for (const screen of SCREENS) {
  test(`the title of /admin/${screen} is whole at 390px`, async ({ page, app }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await loginAdmin(page, app.baseUrl);
    await page.goto(`/admin/${screen}`, { waitUntil: "load" });
    if (screen.endsWith("new=1") && screen.startsWith("pacientes")) await expect(page.locator("#pat-dni")).toBeVisible();
    await expect(page.locator("#adm-h1, .adm-h1row h1").first()).toBeAttached();
    await page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => {});
    // A hidden or missing title is a failure too: every screen listed has a visible one.
    await expect.poll(async () => {
      const found = await titleFindings(page);
      return found.skip ? ["title missing or hidden"] : found.out;
    }, { timeout: 6000, intervals: [200, 400, 800], message: `/admin/${screen}` }).toEqual([]);
  });
}

// The phone's filter icon sits in the search's own row on every list (Entrevista previa put it
// alone on the line under the search). Measured only where the screen offers a filter.
test("the filter icon of /admin/entrevistas shares the search row at 390px", async ({ page, app }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAdmin(page, app.baseUrl);
  await page.goto("/admin/entrevistas", { waitUntil: "load" });
  const search = page.locator("#ent-search");
  await expect(search).toBeVisible();
  const toggle = page.locator("#sec-entrevistas [data-filter-toggle]:visible").first();
  test.skip(await toggle.count() === 0, "this fixture lists no state filter");
  await expect.poll(async () => {
    const a = await search.boundingBox(), b = await toggle.boundingBox();
    return a && b ? Math.abs((a.y + a.height / 2) - (b.y + b.height / 2)) < 12 : false;
  }, { timeout: 6000 }).toBe(true);
});
