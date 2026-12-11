// tests/e2e/visual-baseline-public.spec.mjs -- reference screenshots of the patient site's key screens
// at 390 and 1440 (home, Servicios, Centros, Médicos, a service page, the booking wizard's first step,
// Confirmá, Mis turnos) and the ui-design-polish layout rules over them. Why and how to update:
// tests/e2e/lib/visual.mjs, docs/architecture/entorno-y-pruebas.md#visual-baselines.
//
// Deterministic: its own app whose clock (`core.clock`) is pinned (`clockAt`), so the hours it offers
// do not depend on the day the suite runs; the synthetic example-town pack and the fixture's fictional
// people are the fixed seed. Mis turnos shows rows dated by the machine's clock (fixture.py), so
// its dates and hours are frozen to fixed text before the picture.
import fs from "node:fs";
import path from "node:path";
import { test, expect, patientCookie, ROOT } from "./lib/fixtures.mjs";
import { CLOCK_AT, pinBrowserClock, WIDTHS, HEIGHT, shoot, runRules, ratchet, rulesHelpersMissing } from "./lib/visual.mjs";

const SERVICE_ID = "medicina-general-riverside-clinic";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_visual_public", account: true, waitlist: true, clockAt: CLOCK_AT, clockFrozen: true },
  reducedMotion: "reduce",
  timezoneId: "America/Argentina/Buenos_Aires",
});
test.describe.configure({ retries: 0 });

const SCREENS = [
  { name: "home", path: "/" },
  { name: "servicios", path: "/services" },
  { name: "centros", path: "/centers" },
  { name: "medicos", path: "/doctors" },
  { name: "servicio", path: `/service/${SERVICE_ID}` },
  { name: "reserva-paso-1", path: `/service/${SERVICE_ID}/book`, ready: ".wz-seg-opt" },
  { name: "confirma", path: `/service/${SERVICE_ID}/book`, ready: ".wz-seg-opt", session: "account",
    after: async (page) => {
      await page.locator(".wz-seg-opt").first().click();
      await expect(page.locator("#wz-send")).toBeVisible({ timeout: 15_000 });
    } },
  { name: "mis-turnos", path: "/account#turnos", session: "waitlist", volatile: true },
];

// The server's clock is pinned (`clockAt`); the browser's is pinned too, or the walk-in windows
// ("Hoy de 7 a 10" / "Mañana de 7 a 10") and the weekday signs follow the day the suite runs.
test.beforeEach(async ({ page }) => {
  await pinBrowserClock(page);
});

for (const width of WIDTHS) {
  test.describe(`patient site ${width}`, () => {
    test.use({ viewport: { width, height: HEIGHT[width] }, deviceScaleFactor: 1, isMobile: width < 600, hasTouch: width < 600 });
    for (const screen of SCREENS) {
      test(`${screen.name} ${width}`, async ({ page, context, app }) => {
        if (screen.session) {
          const session = screen.session === "waitlist" ? app.fixture.waitlist_session : app.fixture.account_session;
          expect(session, `fixture session ${screen.session}`).toBeTruthy();
          await context.addCookies([patientCookie(app.baseUrl, session)]);
        }
        await page.goto(app.baseUrl + screen.path, { waitUntil: "load", timeout: 30_000 });
        await shoot(page, screen, width, { volatile: !!screen.volatile });
      });
    }
  });
}

test("patient site: layout rules (ui-layout-check, ui-repeat-check)", async ({ app, context }) => {
  test.skip(!!rulesHelpersMissing(), rulesHelpersMissing());
  test.setTimeout(600_000);
  const storage = path.join(ROOT, "test-results", "visual-patient-storage.json");
  fs.mkdirSync(path.dirname(storage), { recursive: true });
  await context.addCookies([patientCookie(app.baseUrl, app.fixture.account_session)]);
  await context.storageState({ path: storage });
  ratchet("patient", await runRules(app, SCREENS.filter((s) => s.name !== "confirma" && s.name !== "mis-turnos"), storage, "patient"));
});
