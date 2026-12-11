// The desk closes every day the service still offers: no turno has a place of its own, so the wizard
// shows each one as a conflict and the desk settles them in their own rows — two cancelled, one kept as
// an overbooking — with one confirmation. The preview is the cancellation the reached patient gets; the
// last step says who heard and lists whom nothing reached.
import { test, expect, seedPatient, ADMIN_USER, ADMIN_PASS } from "./lib/journey.mjs";
import { loginAdmin } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_close_wizard_conflicts" } });

const DOCTOR = { name: "Sergio Ruiz" };
const SERVICE = "cardiologia-sampleton-hospital";
const API = "/api/admin/requests/group-reschedule";

test("cerrar todos los días deja los turnos en conflicto y cada uno se resuelve en su fila", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl, ADMIN_USER, ADMIN_PASS);
  // The third turno is of a patient with an account and an email: the one a notice reaches.
  const reached = { dni: "30277914", nombre: "Lucía", apellido: "Vera", contacto: "", email: "lucia.vera@example.org" };
  await seedPatient(app, reached);

  const free = (await (await page.request.get(app.baseUrl
    + `/api/admin/appointment-slots?servicio_id=${SERVICE}&medico=${encodeURIComponent(DOCTOR.name)}`)).json()).libres;
  const days = Array.from(new Set(free.map((s) => s.dia))).sort();
  const day = days[2];
  const taken = free.filter((s) => s.dia === day).slice(0, 3);
  expect(taken.length, "the agenda has three free times that day").toBe(3);
  for (const [i, slot] of taken.entries()) {
    const who = i === 2 ? { dni: reached.dni } : { nota: "Conflicto Paciente" + (i + 1) };
    const made = await page.request.post(app.baseUrl + "/api/admin/appointments", {
      data: { ...who, servicio_id: SERVICE, dia: slot.dia, hora: slot.hora, medico: DOCTOR.name },
      failOnStatusCode: false });
    expect(made.status(), "the desk books the turno").toBe(200);
  }

  await page.goto(app.baseUrl + "/admin/services?item=" + SERVICE, { waitUntil: "load" });
  await page.locator('[data-close-days="svc"]').click();
  const wizard = page.locator("dialog.cw-dialog");
  // The whole period the agenda offers, and well past it: nothing of this service is left to move to.
  const last = new Date(days[days.length - 1] + "T12:00:00Z");
  last.setUTCDate(last.getUTCDate() + 400);
  await wizard.locator('input[name="cw-desde"]').fill(days[0]);
  await wizard.locator('input[name="cw-hasta"]').fill(last.toISOString().slice(0, 10));
  // The button names what it closes, never a bare «Cerrar» next to the window's own close.
  await expect(wizard.locator('[data-cw="cerrar"]')).toHaveText(/^Cerrar \d+ días$/);

  const proposed = page.waitForResponse((r) => new URL(r.url()).pathname === API && r.request().method() === "GET"
    && r.url().includes("propuesta=1"));
  await wizard.locator('[data-cw="cerrar"]').click();
  await page.locator('dialog.cnt-schedule-confirm button[value="accept"]').click();
  const proposal = await (await proposed).json();
  const mine = proposal.turnos.filter((t) => t.dia === day);
  expect(mine.length).toBe(3);
  expect(mine.every((t) => t.conflicto), "with every day closed each turno is a conflict").toBe(true);

  // The list names the conflicts and its one button leads to them; nothing can be confirmed blind.
  await expect(wizard.locator(".cw-flag")).toHaveCount(3);
  await expect(wizard.locator('[data-cw="confirmar"]')).toHaveCount(0);
  await wizard.locator('[data-cw="conflictos"]').click();
  await expect(wizard.locator(".cw-title")).toHaveText("3 turnos para resolver");
  const choices = wizard.locator("select[data-cw-choice]");
  await expect(choices).toHaveCount(3);
  await choices.nth(0).selectOption("cancelar");
  await choices.nth(1).selectOption("dejar");
  // A cancellation no notice carries has no preview: nobody would get that message.
  await expect(wizard.locator('[data-cw="confirmar"]')).toBeEnabled();
  await expect(wizard.locator(".cw-sample")).toHaveCount(0);
  await choices.nth(2).selectOption("cancelar");
  // The preview is the message of what the desk chose (round 5, 2026-11-27): the cancellation, of
  // the patient it reaches.
  const sample = wizard.locator('.cw-sample[data-cw-sample="cancelar"]');
  await sample.locator("summary").click();
  await expect(sample.locator(".cw-sample-who")).toContainText("A Lucía Vera: se cancela el turno del");
  await expect(sample.locator(".cw-sample-subject").first()).toContainText("Se canceló tu turno");

  const confirm = wizard.locator('[data-cw="confirmar"]');
  await expect(confirm).toBeEnabled();
  await confirm.click();
  await expect(wizard.locator(".cw-title")).toHaveText("Listo");
  const body = wizard.locator(".cw-body");
  await expect(body).toContainText("2 turnos cancelados");
  await expect(body).toContainText("1 queda como sobreturno");
  await expect(body).toContainText("Se avisó por email a 1 paciente.");
  // The other cancelled patient got no notice and has no number: nothing says «llamar».
  await expect(body).toContainText("1 paciente sin aviso ni teléfono");
  await expect(body).not.toContainText("llamar");
  // The list names the turno that is gone, with its day and hour.
  await expect(body.locator(".cw-done th").last()).toHaveText("Turno cancelado");
  await expect(body.locator(".cw-new")).toHaveText(/\d\d:\d\d$/);
  await expect(body).not.toContainText("avisados");

  const left = await (await page.request.get(app.baseUrl + API + "?solo=total&servicio_id=" + SERVICE)).json();
  expect(left.total, "the cancelled and the overbooked turno no longer wait").toBe(0);
});
