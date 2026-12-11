// Hours with a start date (2026-11-27). The desk changes a doctor's (or a service's) hours «from a
// day»: until that day the old hours stay — in the editor, on the doctor's own screen and in what
// the public is offered — the record shows the scheduled change with «Cancelar cambio», and the
// turnos the new hours leave outside open the same wizard «Cerrar días» opens, already distributed.
import fs from "node:fs/promises";
import path from "node:path";
import { test, expect, signInStaff, LOGIN_PHRASE } from "./lib/journey.mjs";
import { loginAdmin } from "./lib/fixtures.mjs";

// Greco keeps her own hours at one center (Tuesday and Thursday, 10:00 to 13:00, every 30 minutes).
const GRECO = { id: "greco-milagros", name: "Milagros Greco", usuario: "e2e-dr-greco-desde", password: LOGIN_PHRASE };
const OWN_SERVICE = { nombre: "Imágenes Desde", centro: "diagnostic-center", modo: "solicitud", cluster: "diagnostico", horario: "Según el médico" };
// Cardiología owns the hours of its doctors: its record is where they change.
const SERVICE = "cardiologia-sampleton-hospital";
const SERVICE_DOCTOR = "Sergio Ruiz";
const API = "/api/admin/requests/group-reschedule";
// Evidence screenshots for a design review: only when a directory is named, never in the gate.
const SHOTS_DIR = process.env.SHOTS_DIR || "";

test.use({
  appOptions: { dbName: "sana_turnos_test_schedule_from_date" },
  journey: { staff: [{ usuario: GRECO.usuario, password: GRECO.password, rol: "medico", medico_id: GRECO.id }] },
});
test.describe.configure({ mode: "serial" });

const run = {};

/** ISO `2026-12-08` as the panel's date field is typed: `08/12/2026`. */
const typed = (iso) => iso.split("-").reverse().join("/");

async function shots(page, name, target) {
  if (!SHOTS_DIR) return;
  const before = page.viewportSize();
  await fs.mkdir(SHOTS_DIR, { recursive: true });
  for (const [width, height] of [[390, 844], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    if (target) await target.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await page.screenshot({ path: path.join(SHOTS_DIR, `${name}-${width}.png`) });
  }
  await page.setViewportSize(before);
}

/** Every free time the desk can give with that doctor, over its whole window. */
async function deskSlots(page, serviceId, doctor) {
  const r = await page.request.get(`/api/admin/appointment-slots?servicio_id=${serviceId}`
    + `&medico=${encodeURIComponent(doctor)}&calendario=1`);
  expect(r.status(), "the desk reads the agenda").toBe(200);
  return (await r.json()).libres || [];
}

/** What the public wizard of the service is offered right now (the answer its grid paints). */
async function publicSlots(page, serviceId, doctor) {
  const r = await page.request.get(`/api/service-slots/${encodeURIComponent(serviceId)}`);
  const blocks = (r.ok() ? (await r.json()).medicos : null) || [];
  const own = blocks.filter((m) => JSON.stringify(m).includes(doctor));
  return (own.length ? own : blocks).flatMap((m) => m.turnos || []);
}

async function saveRecord(page, kind) {
  const saved = page.waitForResponse((r) => new URL(r.url()).pathname.startsWith(`/api/admin/content/${kind}/`)
    && r.request().method() === "PUT" && r.status() !== 409);
  await page.locator("button.btn-accent", { hasText: "Guardar" }).click();
  return saved;
}

/** The start day typed into «Cambio válido a partir del»; the field keeps the ISO day. */
async function startFrom(page, iso) {
  const field = page.locator("input[data-horario-desde]");
  await expect(field, "the panel's typed date field is ready").toHaveAttribute("data-iso", /^\d{4}-\d\d-\d\d$/);
  await field.fill(typed(iso));
  await field.press("Tab");
  await expect(field).toHaveAttribute("data-iso", iso);
  return field;
}

test("the desk finds the doctor's service and the days of her agenda", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  // The pack's services of her center own their agendas; hers serve a service whose hours are the doctor's.
  const created = await page.request.post("/api/admin/content/services", { data: OWN_SERVICE });
  expect(created.status(), await created.text()).toBe(200);
  run.service = (await created.json()).item.id;
  const listed = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/compatible-services"));
  await page.goto(app.baseUrl + "/admin/doctors?item=" + GRECO.id, { waitUntil: "load" });
  expect((await listed).status(), "the services her hours can be tagged to").toBe(200);
  const combo =page.locator("#med-centros-editor .cmb:has(.fr-svc-sel)").first();
  await combo.locator(".cmb-in").focus();
  await combo.locator(".cmb-it", { hasText: OWN_SERVICE.nombre }).dispatchEvent("pointerdown");
  await expect(combo.locator("input.fr-svc-sel"), "her hours are tagged to the service").toHaveValue(run.service);
  expect((await saveRecord(page, "doctors")).status()).toBe(200);
  await expect(page.locator("#cnt-save-status").filter({ hasText: "Guardado." })).toBeVisible();
  await expect.poll(async () => {
    run.free = await deskSlots(page, run.service, GRECO.name);
    return run.free.some((s) => s.hora === "12:30");
  }, { message: "the service gives turnos with her, 12:30 included" }).toBe(true);
  // The days she works, in order: the change starts on the third (a week or more from now).
  const days = Array.from(new Set(run.free.filter((s) => s.hora === "12:30").map((s) => s.dia))).sort();
  expect(days.length, "her agenda reaches at least three working days").toBeGreaterThanOrEqual(3);
  run.since = days[2];
  run.turnoDay = days[3] || days[2];
});

test("hours saved from a future day: today's hours stay, the change is listed, the public keeps the old hours until then", async ({ page, app, role }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/doctors?item=" + GRECO.id, { waitUntil: "load" });
  const until = page.locator("#med-centros-editor [data-franja-hasta]").first();
  await expect(until).toHaveValue("13:00");
  // The field starts on today; she has one center, so it is one.
  const field = page.locator("input[data-horario-desde]");
  await expect(field).toHaveCount(1);
  await expect(page.locator('label[for="hor-rigen-desde"]')).toHaveText("Cambio válido a partir del");
  // Right under the hours it dates, above the booking limits.
  const below = async (sel) => (await page.locator(sel).first().boundingBox()).y;
  expect(await below("input[data-horario-desde]"), "the start day sits under the hours")
    .toBeLessThan(await below("#med-dias-anticipacion"));
  await expect(field).toHaveAttribute("data-iso", /^\d{4}-\d\d-\d\d$/);
  const today = await field.getAttribute("data-iso");
  expect(today < run.since, "the field starts on today").toBe(true);

  await until.fill("12:00");
  await until.press("Tab");
  await startFrom(page, run.since);
  await shots(page, "editor-desde", field);
  expect((await saveRecord(page, "doctors")).status()).toBe(200);
  await expect(page.locator("#cnt-save-status").filter({ hasText: "Guardado." })).toBeVisible();
  // Nobody has a turno in the hour that goes away: no wizard, no line about turnos.
  await expect(page.locator("dialog.cw-dialog")).toHaveCount(0);

  // Cold reload: the editor still shows today's hours, and the change waits with its day in words.
  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#med-centros-editor [data-franja-hasta]").first()).toHaveValue("13:00");
  await expect(page.locator("#med-centros-editor .cnt-franja-row")).toHaveCount(1);
  const line = page.locator("p.hor-cambio");
  await expect(line).toHaveCount(1);
  await expect(line.locator("span")).toHaveText(/^Desde el (martes|jueves) \d{1,2} de \w+: .*10.*12/);
  await expect(line).not.toContainText(run.since);
  // Never the service's key in a sentence for the desk.
  await expect(line.locator("span")).not.toContainText(run.service);
  await expect(line.locator("[data-cancel-change]")).toHaveText("Cancelar cambio");
  await expect(page.locator("input[data-horario-desde]")).toHaveAttribute("data-iso", today);
  await shots(page, "cambio-programado", line);

  // What can be booked follows the hours of each day: 12:30 before the start day, never from it.
  await expect.poll(async () => {
    const free = await deskSlots(page, run.service, GRECO.name);
    return { before: free.some((s) => s.dia < run.since && s.hora === "12:30"),
      after: free.some((s) => s.dia >= run.since && s.hora >= "12:00"),
      kept: free.some((s) => s.dia >= run.since && s.hora === "11:30") };
  }, { message: "the desk's free times follow the hours of each day" }).toEqual({ before: true, after: false, kept: true });
  await expect.poll(async () => {
    const offered = await publicSlots(page, run.service, GRECO.name);
    return { before: offered.some((s) => s.dia < run.since && s.hora === "12:30"),
      after: offered.some((s) => s.dia >= run.since && s.hora >= "12:00") };
  }, { message: "the public is offered the old hours until the start day" }).toEqual({ before: true, after: false });

  // The doctor reads the change on her own screen, in words, with nothing to press on it.
  const doctor = await role({ viewport: { width: 1280, height: 800 } });
  await signInStaff(doctor.page, GRECO.usuario, GRECO.password);
  await doctor.page.goto("/admin/my-schedules", { waitUntil: "load" });
  const card = doctor.page.locator(".dw-agendas .dw-card").first();
  await expect(card.locator(".dw-summary").first()).toContainText("13");
  const change = card.locator("[data-schedule-change]");
  await expect(change).toHaveText(/^Desde el (martes|jueves) \d{1,2} de \w+: .*10.*12/);
  await expect(card.locator("[data-cancel-change]")).toHaveCount(0);
  await shots(doctor.page, "medico-pantalla", change);
  expect(doctor.errors, "no page errors on the doctor's screen").toEqual([]);
});

test("«Cancelar cambio» drops the scheduled hours and today's go on", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/doctors?item=" + GRECO.id, { waitUntil: "load" });
  const saved = page.waitForResponse((r) => new URL(r.url()).pathname.startsWith("/api/admin/content/doctors/")
    && r.request().method() === "PUT");
  await page.locator("p.hor-cambio [data-cancel-change]").click();
  expect((await saved).status()).toBe(200);
  // Its own request: the line goes away right there, nothing else of the record is touched.
  await expect(page.locator("p.hor-cambio")).toHaveCount(0);

  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#med-centros-editor [data-franja-hasta]").first()).toHaveValue("13:00");
  await expect(page.locator("p.hor-cambio")).toHaveCount(0);
  await expect.poll(async () => (await deskSlots(page, run.service, GRECO.name))
    .some((s) => s.dia >= run.since && s.hora === "12:30"), { message: "12:30 is bookable again after the day" }).toBe(true);
});

test("a turno the new hours leave outside opens the wizard, already placed, and one press moves it", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  const made = await page.request.post("/api/admin/appointments", {
    data: { nota: "Horario Paciente", servicio_id: run.service, dia: run.turnoDay, hora: "12:30", medico: GRECO.name },
    failOnStatusCode: false });
  expect(made.status(), "the desk books the turno at 12:30 after the start day").toBe(200);

  await page.goto(app.baseUrl + "/admin/doctors?item=" + GRECO.id, { waitUntil: "load" });
  const until = page.locator("#med-centros-editor [data-franja-hasta]").first();
  await until.fill("12:00");
  await until.press("Tab");
  await startFrom(page, run.since);
  const proposed = page.waitForResponse((r) => new URL(r.url()).pathname === API && r.request().method() === "GET"
    && r.url().includes("propuesta=1"));
  expect((await saveRecord(page, "doctors")).status()).toBe(200);

  const wizard = page.locator("dialog.cw-dialog");
  await expect(wizard.locator(".cw-title")).toHaveText("1 turno queda fuera del nuevo horario");
  const proposal = await (await proposed).json();
  expect(proposal.turnos.length).toBe(1);
  const [turno] = proposal.turnos;
  expect(turno.causa, "the turno is there because the hours changed").toBe("horario");
  expect([turno.dia, turno.hora]).toEqual([run.turnoDay, "12:30"]);
  expect(turno.nuevo, "it comes with a new place").toBeTruthy();
  expect(turno.nuevo.dia < run.since || turno.nuevo.hora < "12:00", "the new place is inside the hours of its day").toBe(true);
  await expect(wizard.locator("tbody tr")).toHaveCount(1);
  await expect(wizard.locator("tbody tr")).toContainText("Horario Paciente");
  const confirm = wizard.locator('[data-cw="confirmar"]');
  await expect(confirm).toHaveText(/^Mover 1 turno( y avisar)?$/);
  // A turno the desk wrote by hand has no phone and no record: the wizard says so, and never «llamar»
  // by a name with no number.
  await expect(wizard.locator(".cw-avisos-none")).toHaveText(/^Sin aviso ni teléfono:\s*Horario Paciente$/);
  await expect(wizard.locator(".cw-avisos-call")).toHaveCount(0);
  await shots(page, "wizard-fuera", null);

  await confirm.click();
  await expect(wizard.locator(".cw-title")).toHaveText("Listo");
  await expect(wizard.locator(".cw-body")).toContainText("1 turno movido");
  const left = await (await page.request.get(API + "?solo=total&medico_id=" + GRECO.id)).json();
  expect(left.total, "nothing is left outside the new hours").toBe(0);
  await wizard.locator('[data-cw="listo"]').click();
  await expect(wizard).toHaveCount(0);

  // The change itself was saved with the record; the place the turno left is not offered again.
  await page.reload({ waitUntil: "load" });
  await expect(page.locator("#med-centros-editor [data-franja-hasta]").first()).toHaveValue("13:00");
  await expect(page.locator("p.hor-cambio")).toHaveCount(1);
  const free = await deskSlots(page, run.service, GRECO.name);
  expect(free.some((s) => s.dia === turno.nuevo.dia && s.hora === turno.nuevo.hora), "the new place is taken").toBe(false);
});

test("a service that owns its hours: the change from a day is listed and its turno opens the wizard", async ({ page, app }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/services?item=" + SERVICE, { waitUntil: "load" });
  const until = page.locator('[data-agenda-hasta="svc"]');
  const closes = await until.inputValue();
  // The last time of a day inside the service's own band, on a day after the start day.
  const free = await deskSlots(page, SERVICE, SERVICE_DOCTOR);
  const days = Array.from(new Set(free.map((s) => s.dia))).sort();
  expect(days.length, "the agenda reaches at least five days").toBeGreaterThanOrEqual(5);
  const since = days[3];
  const day = days[4];
  const last = free.filter((s) => s.dia === day && s.hora < closes).map((s) => s.hora).sort().pop();
  expect(last, "that day has a time inside the service's hours").toBeTruthy();
  const made = await page.request.post("/api/admin/appointments", {
    data: { nota: "Servicio Paciente", servicio_id: SERVICE, dia: day, hora: last, medico: SERVICE_DOCTOR },
    failOnStatusCode: false });
  expect(made.status(), "the desk books the last turno of the day").toBe(200);

  await expect(page.locator("#svc-schedule-editor input[data-horario-desde]")).toHaveCount(1);
  await until.fill(last);
  await until.press("Tab");
  await startFrom(page, since);
  await page.locator("button.btn-accent", { hasText: "Guardar" }).click();
  // The record's own save asks its usual question when the pack's doctors still carry hours of their own.
  const wizard = page.locator("dialog.cw-dialog");
  const ask = page.locator('dialog.cnt-schedule-confirm button[value="accept"]');
  await expect(ask.or(wizard.locator(".cw-title")).first()).toBeVisible();
  if (await ask.isVisible()) await ask.click();

  await expect(wizard.locator(".cw-title")).toHaveText("1 turno queda fuera del nuevo horario");
  await expect(wizard.locator("tbody tr")).toHaveCount(1);
  await expect(wizard.locator("tbody tr")).toContainText("Servicio Paciente");
  await wizard.locator('[data-cw="confirmar"]').click();
  await expect(wizard.locator(".cw-title")).toHaveText("Listo");
  const left = await (await page.request.get(API + "?solo=total&servicio_id=" + SERVICE)).json();
  expect(left.total, "nothing is left outside the new hours").toBe(0);
  await wizard.locator('[data-cw="listo"]').click();

  await page.reload({ waitUntil: "load" });
  await expect(page.locator('[data-agenda-hasta="svc"]')).toHaveValue(closes);
  const line = page.locator("#svc-schedule-editor p.hor-cambio");
  await expect(line).toHaveCount(1);
  await expect(line.locator("span")).toHaveText(/^Desde el \p{L}+ \d{1,2} de \p{L}+: /u);
  await expect(line.locator('[data-cancel-change^="svc:"]')).toHaveText("Cancelar cambio");
});
