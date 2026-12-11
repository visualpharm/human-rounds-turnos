// The desk closes a doctor's day from the doctor's own record: the wizard opens in place with the
// turnos of that day already distributed, one press moves them all, and a second press on the same
// button moves nothing twice. Nobody goes to Solicitudes to look for them.
import { test, expect, loginAdmin } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_close_wizard" } });

const DOCTOR = { name: "Sergio Ruiz" };
const SERVICE = "cardiologia-sampleton-hospital";
const API = "/api/admin/requests/group-reschedule";

test("cerrar un día del médico abre el asistente, mueve sus turnos de una vez y no los mueve dos veces", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);

  // Two turnos of the doctor on one future day of the agenda (never today: its hours may have passed).
  const free = (await (await page.request.get(app.baseUrl
    + `/api/admin/appointment-slots?servicio_id=${SERVICE}&medico=${encodeURIComponent(DOCTOR.name)}`)).json()).libres;
  const days = Array.from(new Set(free.map((s) => s.dia)));
  const day = days[2];
  const taken = free.filter((s) => s.dia === day).slice(0, 2);
  expect(taken.length, "the agenda has two free times that day").toBe(2);
  for (const [i, slot] of taken.entries()) {
    const made = await page.request.post(app.baseUrl + "/api/admin/appointments", {
      data: { nota: "Cierre Paciente" + (i + 1), servicio_id: SERVICE, dia: slot.dia, hora: slot.hora, medico: DOCTOR.name },
      failOnStatusCode: false });
    expect(made.status(), "the desk books the turno").toBe(200);
  }

  // The service owns the schedule of its doctors here, so its record is where the days are closed.
  await page.goto(app.baseUrl + "/admin/services?item=" + SERVICE, { waitUntil: "load" });
  await page.locator('[data-close-days="svc"]').click();
  const wizard = page.locator("dialog.cw-dialog");
  await expect(wizard.locator(".cw-title")).toContainText("Cerrar días de ");
  await wizard.locator('input[name="cw-desde"]').fill(day);
  await wizard.locator('select[name="cw-motivo"]').selectOption("enfermedad");

  const proposed = page.waitForResponse((r) => new URL(r.url()).pathname === API && r.request().method() === "GET"
    && r.url().includes("propuesta=1"));
  await wizard.locator('[data-cw="cerrar"]').click();
  // The record's own save asks its usual question the first time (the pack's doctors still carry
  // hours of their own); the wizard waits for the answer.
  await page.locator('dialog.cnt-schedule-confirm button[value="accept"]').click();
  const proposal = await (await proposed).json();

  // The same screen now shows both turnos with their new place, no search, no conflict.
  await expect(wizard.locator(".cw-title")).toHaveText("2 turnos para reprogramar");
  await expect(wizard.locator("tbody tr")).toHaveCount(2);
  expect(proposal.turnos.every((t) => t.nuevo && t.nuevo.dia !== day), "every turno has a place on another day").toBe(true);
  const minutes = proposal.turnos.map((t) => [t.nuevo.medico, t.nuevo.dia, t.nuevo.hora].join(" "));
  expect(new Set(minutes).size, "two patients never get the same minute").toBe(2);

  let posts = 0;
  page.on("request", (r) => { if (new URL(r.url()).pathname === API && r.method() === "POST") posts += 1; });
  const confirm = wizard.locator('[data-cw="confirmar"]');
  await expect(confirm).toHaveText("Mover 2 turnos");
  // Before the button the desk reads who hears and how: these desk-made turnos have no contact
  // (call them), and this installation has no WhatsApp, which the admin is told with the link.
  const notice = wizard.locator(".cw-notice");
  // No number either, and no person on file (the desk typed only a name): nothing says «llamar».
  await expect(notice.locator(".cw-avisos-none")).toContainText("Sin aviso ni teléfono:");
  await expect(notice).not.toContainText("llamar");
  await expect(notice.locator(".adm-wa-notice")).toContainText("Los avisos por WhatsApp no funcionan");
  await expect(notice.locator('.adm-wa-notice a[href^="/admin/settings"]')).toHaveCount(1);
  await confirm.dblclick();

  await expect(wizard.locator(".cw-title")).toHaveText("Listo");
  await expect(wizard.locator(".cw-body")).toContainText("2 turnos movidos");
  // Nobody was written to: the last step says so and lists both patients with their new day and hour.
  await expect(wizard.locator(".cw-call-title")).toHaveText("2 pacientes sin aviso ni teléfono");
  await expect(wizard.locator(".cw-done tbody tr")).toHaveCount(2);
  await expect(wizard.locator(".cw-body")).not.toContainText("avisados");
  expect(posts, "one confirmation, one request").toBe(1);

  const left = await (await page.request.get(app.baseUrl + API + "?solo=total&servicio_id=" + SERVICE)).json();
  expect(left.total, "nothing is left on the closed day").toBe(0);

  await wizard.locator('[data-cw="listo"]').click();
  await expect(wizard).toHaveCount(0);
  // The closure itself was saved with the record: it is there after a cold reload.
  await page.reload({ waitUntil: "load" });
  // The panel's date field is a typed DD/MM/AAAA text that keeps the ISO date in data-iso (date-field.mjs).
  await expect(page.locator("#svc-excepciones .cnt-exc-row input[data-date-field]").first()).toHaveAttribute("data-iso", day);
});

test("un servicio cuyo horario definen los médicos lleva a cerrar los días del médico", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  // The service hands the hours back to its one doctor: it has no closures of its own to offer.
  await page.goto(app.baseUrl + "/admin/services?item=medicina-general-maternity", { waitUntil: "load" });
  const link = page.locator("#svc-closures-doctors a");
  await expect(link).toBeHidden();
  await page.locator("#svc-schedule-owner").uncheck();
  const saved = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().includes("/api/admin/content/services/"));
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  expect((await saved).status()).toBe(200);
  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#svc-schedule-owner")).not.toBeChecked();
  await expect(page.locator("#svc-closures")).toBeHidden();
  await expect(link).toHaveText("Cerrar días de Andrea Olmedo");
  await link.click();
  // The doctor's record opens with the wizard already on screen, and the address is the record's own.
  await expect(page.locator("dialog.cw-dialog .cw-title")).toHaveText("Cerrar días de Andrea Olmedo");
  await expect(page).toHaveURL(/\/admin\/doctors\?item=olmedo-andrea$/);
});
