// tests/e2e/visual-baseline-panel.spec.mjs -- reference screenshots of the staff panel screens edited
// most (Solicitudes, Pacientes de hoy, Pacientes) at 390 and 1440, and the ui-design-polish layout
// rules over them. Why and how to update: tests/e2e/lib/visual.mjs,
// docs/architecture/entorno-y-pruebas.md#visual-baselines.
//
// The app's clock and the fixture's "today" are pinned (`clockAt`, the same instant as the public spec);
// requests are still stamped by Postgres' now(), so every date, time and age on these screens is
// rewritten to fixed text before the picture is taken: what is compared is the layout, the words
// and the controls.
import fs from "node:fs";
import path from "node:path";
import { test, loginAdmin, ROOT } from "./lib/fixtures.mjs";
import { CLOCK_AT, pinBrowserClock, WIDTHS, HEIGHT, shoot, runRules, ratchet, rulesHelpersMissing } from "./lib/visual.mjs";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_visual_panel", requests: 7, queue: true, doctorPatients: true, clockAt: CLOCK_AT, clockFrozen: true },
  reducedMotion: "reduce",
  timezoneId: "America/Argentina/Buenos_Aires",
});
test.describe.configure({ retries: 0 });

const SCREENS = [
  { name: "panel-solicitudes", path: "/admin/solicitudes" },
  { name: "panel-pacientes-de-hoy", path: "/admin/cola" },
  { name: "panel-pacientes", path: "/admin/pacientes" },
];

// The app's clock and the queue's seed are pinned (`clockAt`); the browser's is pinned too.
test.beforeEach(async ({ page }) => {
  await pinBrowserClock(page);
});

for (const width of WIDTHS) {
  for (const screen of SCREENS) {
    test(`${screen.name} ${width}`, async ({ page, app }) => {
      await page.setViewportSize({ width, height: HEIGHT[width] });
      await loginAdmin(page, app.baseUrl, undefined, undefined, screen.path);
      await shoot(page, screen, width, { volatile: true });
    });
  }
}

test("staff panel: layout rules (ui-layout-check, ui-repeat-check)", async ({ page, app }) => {
  test.skip(!!rulesHelpersMissing(), rulesHelpersMissing());
  test.setTimeout(600_000);
  const storage = path.join(ROOT, "test-results", "visual-panel-storage.json");
  fs.mkdirSync(path.dirname(storage), { recursive: true });
  await loginAdmin(page, app.baseUrl, undefined, undefined, "/admin/solicitudes");
  await page.context().storageState({ path: storage });
  ratchet("panel", await runRules(app, SCREENS, storage, "panel"));
});
