// tests/e2e/booking-time-then-order.spec.mjs -- the order of a booking that
// needs a referral, when the patient arrives from a time button (the product
// owner, 2026-11-16): the ONE action button of a card or of the service band
// is the time; uploading the referral is the wizard's NEXT step, and the
// request cannot be confirmed before it.
//
// Service under test: electrocardiograma-hospital (modo solicitud_con_orden,
// real Mon-Fri agenda in packs/example-town), the same one booking.spec.mjs
// drives order-first. This file never submits: what it pins is that the time
// is kept through the upload, that «Confirm» does not exist until a referral
// is uploaded, and that after the upload the wizard goes straight to Confirmá
// with the time that was pressed (no second time grid).
import path from "node:path";
import { test, expect, patientCookie, ROOT } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_time_then_order", account: true } });

const SERVICE_ID = "electrocardiograma-hospital";

test("a time button of a «con orden» service leads to the referral step, and only then to Confirmá", async ({ app, newContext }) => {
  const { account_session } = app.fixture;
  expect(account_session, "fixture did not return a --account patient session").toBeTruthy();
  const context = await newContext();
  await context.addCookies([patientCookie(app.baseUrl, account_session)]);
  const page = await context.newPage();

  // The service band: its one filled button is the TIME (never «Subí tu
  // orden»), and it carries the chosen slot into the wizard.
  await page.goto(`/service/${SERVICE_ID}`, { waitUntil: "load", timeout: 15000 });
  const timeBtn = page.locator(".mp-band-actions a.mp-cta");
  await expect(timeBtn).toBeVisible({ timeout: 8000 });
  await expect(timeBtn).not.toHaveText(/orden/i);
  const href = await timeBtn.getAttribute("href");
  expect(href, "the band button carries the slot").toMatch(/\/book\?slot=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
  const hora = href.slice(-5);

  await timeBtn.click();
  await page.waitForURL(`**/service/${SERVICE_ID}/book?slot=*`, { timeout: 10000 });

  // Step 2 is the referral: it names the time that was pressed, and there is
  // neither a time grid nor a way to confirm without the referral.
  const title = page.locator("#svc-title");
  await expect(title).toHaveText("Subí tu orden", { timeout: 8000 });
  await expect(page.locator("#svc-sub")).toContainText("Turno elegido:", { timeout: 10000 });
  await expect(page.locator("#svc-sub")).toContainText(hora);
  await expect(page.locator("#wz-send")).toHaveCount(0);
  await expect(page.locator(".wz-seg-opt")).toHaveCount(0);
  // The service's own guide is under the upload, before anything is sent.
  await expect(page.locator("#wz-orden-prep .wz-prep-h")).toContainText("Cómo prepararte", { timeout: 8000 });

  // Upload → the reading resolves → straight to Confirmá with that time.
  const referralImage = path.join(
    ROOT, "packs/example-town/ordenes-demo/bad-handwriting-cardiologia-1.jpg",
  );
  await page.locator("#wz-file").setInputFiles(referralImage);
  const sendBtn = page.locator("#wz-send");
  await expect(sendBtn).toBeVisible({ timeout: 20000 });
  await expect(page.locator(".wz-seg-opt")).toHaveCount(0);
  await expect(page.locator("#svc-form-host")).toContainText(hora);
});
