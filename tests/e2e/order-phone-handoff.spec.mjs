// «Sacale una foto con el celular» (usability finding 19, app/modules/turnos/order_pairing.py):
// a computer on «Subí tu orden» shows a code; the phone opens it, photographs the paper order
// through the same upload zone, and the computer moves on by itself, with no click. The phone
// takes no slot hold, asks for no login and draws no step counter. Run with the AI off: the
// handoff must not depend on the reader.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test, expect, saveShot, artifactPath } from "./lib/fixtures.mjs";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_order_phone_handoff", env: { TURNOS_FAKE_AI: "", OPENROUTER_API_KEY: "" } },
});
test.describe.configure({ mode: "serial" });

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const REFERRAL = path.join(ROOT, "packs/example-town/ordenes-demo/bad-handwriting-cardiologia-1.jpg");
const EVIDENCE = artifactPath("pinamar-turnos", path.join("ux-public2-1127", "local", "orden-phone"));
const REVIEW = artifactPath("pinamar-turnos", path.join("ux-public2-1127", "local", "review-fixes"));
const BOOK ="/service/electrocardiograma-hospital/book";

test("the phone photographs the order and the computer goes on by itself", async ({ newContext }) => {
  test.setTimeout(120_000);
  const desk = await (await newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  await desk.goto(BOOK, { waitUntil: "load" });
  await expect(desk.locator("#svc-title")).toHaveText("Subí tu orden");
  await expect(desk.locator(".wz-pair-qr svg")).toBeVisible();
  await expect(desk.getByText("Si la tenés en papel, sacale una foto con el celular: apuntá la cámara a este código.")).toBeVisible();
  await expect(desk.getByText("O abrí este enlace en el celular:")).toBeVisible();
  const link = desk.locator(".wz-pair-link");
  await expect(link).toBeVisible();
  await expect(link).not.toContainText("://");
  await saveShot(test.info(), desk, path.join(EVIDENCE, "desktop-1440-code.png"));
  const code = /\/photo\/([A-Z0-9]+)$/.exec(await link.getAttribute("href"))[1];

  const phoneContext = await newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const phone = await phoneContext.newPage();
  const holds = [];
  phone.on("request", (r) => { if (r.url().includes("/api/slot-hold")) holds.push(r.url()); });
  await phone.goto(`/photo/${code}`, { waitUntil: "load" });
  await expect(phone).toHaveURL(new RegExp(`/service/electrocardiograma-hospital/book\\?pair=${code}$`));
  await expect(phone.locator("#svc-title")).toHaveText("Subí tu orden");
  await expect(phone.locator("#wz-file")).toHaveCount(1);
  // Only the photo: no code to scan, no «no tengo la orden», no counter.
  await expect(phone.locator("#wz-pair")).toHaveCount(0);
  await expect(phone.locator("#wz-noorden")).toHaveCount(0);
  await expect(phone.locator(".wz-stepper")).toHaveCount(0);
  await saveShot(test.info(), phone, path.join(EVIDENCE, "phone-390-upload.png"));

  await phone.locator("#wz-file").setInputFiles(REFERRAL);
  await expect(phone.locator("#svc-title")).toHaveText("Listo — seguí en la computadora", { timeout: 30_000 });
  await expect(phone.locator(".wz-cta-lg")).toHaveCount(0);
  await saveShot(test.info(), phone, path.join(EVIDENCE, "phone-390-done.png"));

  // The computer advances with no click, to the step its own upload would have led to.
  await expect(desk.locator(".wz-seg-opt").first()).toBeVisible({ timeout: 30_000 });
  await expect(desk.locator("#wz-pair")).toHaveCount(0);
  await saveShot(test.info(), desk, path.join(EVIDENCE, "desktop-1440-next.png"));
  expect(holds).toEqual([]);

  // The used code no longer opens the step.
  await phone.goto(`/photo/${code}`, { waitUntil: "load" });
  await expect(phone.getByText("Volvé a la computadora y escaneá el nuevo.")).toBeVisible();
  await saveShot(test.info(), phone, path.join(EVIDENCE, "phone-390-expired.png"));
});

test("the order that arrives while the computer is on another screen is taken when it comes back", async ({ newContext }) => {
  test.setTimeout(120_000);
  for (const vp of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    const shot = await (await newContext({ viewport: vp })).newPage();
    await shot.goto(BOOK, { waitUntil: "load" });
    await expect(shot.locator(".wz-pair-qr svg")).toBeVisible();
    await saveShot(test.info(), shot, path.join(REVIEW, `pair-${vp.width}.png`));
    await shot.context().close();
  }
  const desk = await (await newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  await desk.goto(BOOK, { waitUntil: "load" });
  await expect(desk.locator(".wz-pair-qr svg")).toBeVisible();
  const code = /\/photo\/([A-Z0-9]+)$/.exec(await desk.locator(".wz-pair-link").getAttribute("href"))[1];
  await desk.locator("#wz-noorden").click();
  await expect(desk.locator("#wz-hasorden")).toBeVisible();

  const phone = await (await newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })).newPage();
  await phone.goto(`/photo/${code}`, { waitUntil: "load" });
  await phone.locator("#wz-file").setInputFiles(REFERRAL);
  await expect(phone.locator("#svc-title")).toHaveText("Listo — seguí en la computadora", { timeout: 30_000 });

  // The computer was not on the step: nothing moved under the person.
  await expect(desk.locator("#wz-hasorden")).toBeVisible();
  await desk.locator("#wz-hasorden").click();
  await expect(desk.locator(".wz-seg-opt").first()).toBeVisible({ timeout: 30_000 });
  await expect(desk.locator("#wz-pair")).toHaveCount(0);
});

test("a touch device shows no code on «Subí tu orden»", async ({ newContext }) => {
  const phone = await (await newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })).newPage();
  await phone.goto(BOOK, { waitUntil: "load" });
  await expect(phone.locator("#svc-title")).toHaveText("Subí tu orden");
  await expect(phone.locator("#wz-noorden")).toBeVisible();
  await expect(phone.locator("#wz-pair")).toHaveCount(0);
});
