// The public catalog listings keep their first paint when no slot is left today — every
// evening, when each time cell reads «Sacar mañana, 08:00 · Más horarios» instead of a short
// «hoy». The defect (2026-11-17, 19:11): on /d/trauma-kine at 1280 the server's table had its
// place column on one line and «Más horarios» under the button (rows 121px); listing.mjs then
// measured, narrowed the gutters with a class the server never set (`lst-nw-tight`) and the rows
// fell to 73px — CLS 0.0675, 3 of 3 runs in the evening, green all day. The gutters are now the
// table's own on a desktop window, never a measured class, so the server's table is the final one.
// The second half (2026-11-18, same page, same hours): the server still guessed the place column's
// one-line class from the names' length alone, the time cell then wrapped «Más horarios» and
// listing.mjs dropped the class (rows 121 → 80px). The server now runs listing.mjs's own
// `fitPlaceCols` right after its table, before the first paint.
//
// Not tied to the hour the suite runs: today is made a site holiday (Settings → Feriados), so no
// service offers a slot today and every time cell names a later day, as after the last slot of
// the day. The clock is not frozen. Same contract as catalog-listing-layout-shift.spec.mjs
// (lib/listing-shift.mjs): module and /api/ held, no layout shift at any phase, the server's
// table adopted.
import { test, expect, note, ADMIN_USER, ADMIN_PASS } from "./lib/fixtures.mjs";
import { artParts } from "./lib/journey.mjs";
import { expectNoListingShift, resolveCatalogPath } from "./lib/listing-shift.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_catalog_no_slots_today" } });

// The day made a holiday; a run that crosses midnight (the night builds do) marks the new today too.
let holiday = "";
async function markToday(app, browser) {
  const today = artParts(new Date().toISOString()).date;
  if (today === holiday) return;
  const context = await browser.newContext({ baseURL: app.baseUrl });
  try {
    const page = await context.newPage();
    await page.goto("/admin/login?next=%2Fadmin%2Fsolicitudes", { waitUntil: "load" });
    await page.fill("#gate-user", ADMIN_USER);
    await page.fill("#gate-pass", ADMIN_PASS);
    await page.click("#gate-btn");
    await page.waitForURL(/\/admin\/solicitudes/, { waitUntil: "commit", timeout: 15000 });
    const response = await page.request.post("/api/admin/settings", { data: {
      grupo: "feriados", valores: { items: [{ fecha: today, nombre: "E2E no slots today" }] },
    } });
    expect(response.status(), await response.text()).toBe(200);
    holiday = today;
  } finally { await context.close(); }
}
test.beforeAll(async ({ app, browser }) => { await markToday(app, browser); });
test.beforeEach(async ({ app, browser }) => { await markToday(app, browser); });

const PAGES = [
  // services above doctors, the page of the defect
  { path: "/d/trauma-kine" },
  { path: "/doctors" },
  { find: { from: "/centers", prefix: "/center/" } },
];
const VIEWPORTS = [
  { width: 390, height: 844 },
  { width: 1180, height: 900 },
  { width: 1280, height: 900 },
  { width: 1440, height: 900 },
];

for (const target of PAGES) {
  for (const viewport of VIEWPORTS) {
    const name = target.path || `${target.find.prefix}* (linked from ${target.find.from})`;
    test(`${name} with no slot left today keeps its first paint at ${viewport.width}px`, async ({ page, app, cleanup }, testInfo) => {
      const path = await resolveCatalogPath(page.request, app.baseUrl, target);
      // the evening shape: the server's time cells name a later day, none today
      const html = await (await page.request.get(app.baseUrl + path)).text();
      expect(html).toContain("lst-col-proximo");
      // (a walk-in still reads «Hoy de 8 a 12» before it opens: its sign's hours
      // keep only the national holidays, so a run before 08:00 shows it)
      expect(html).not.toMatch(/\bSacar hoy\b/);
      await expectNoListingShift({ page, cleanup, url: `${app.baseUrl}${path}`, viewport });
      note(testInfo, `${path} ${viewport.width}px, no slot today: no layout shift`);
    });
  }
}
