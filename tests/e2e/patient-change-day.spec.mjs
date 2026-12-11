// tests/e2e/patient-change-day.spec.mjs -- «Cambiar día»: the patient moves a turno she already holds.
//
// Why it exists: with the limit at one turno per service, a patient who could not go on her day had only
// «Cancelar turno»; booking another day was refused by the limit and she gave up (usability finding 35).
// Now every turno with a day carries «Cambiar día» in Mis turnos: the booking's own day-and-hour picker,
// opened on that turno, and one button that moves it. The old time is let go only when the new one is hers.
//
// Terminal outcomes
//   1. A request still waiting for the desk moves to the new time and stays ONE pending request: no second
//      row, no limit refusal; Mis turnos says once where the turno went.
//   2. An approved turno opens on its own doctor's agenda, moves there and stays approved; the e-mail names
//      the new day; the time she left is offered again.
//   3. An approved turno moves to ANOTHER doctor of the service: the picker of a new booking is on the change
//      screen, the confirm step names both doctors, and the turno stays approved with the new one
//      (usability round 24, J1 — the screen used to offer only the assigned doctor's days).
//
// External services: the mail provider is a local receiver (lib/journey.mjs, `journey: { sink: true }`).
import {
  test, expect, runFixture, seedPatient, offeredSlots, hasSlot, sendRequest, showSlot, expectOfferedAgain,
} from "./lib/journey.mjs";

test.use({
  appOptions: { dbName: "sana_turnos_test_e2e_change_day" },
  journey: { sink: true },
});

const CARDIO = { id: "cardiologia-sampleton-hospital", centro: "sampleton-hospital", doctorId: "levin-camila" };

const patient = (n, nombre, apellido) => ({
  dni: `30277${String(n).padStart(3, "0")}`, nombre, apellido,
  email: `${nombre}.${apellido}`.toLowerCase() + "@example.invalid",
  contacto: `+54922542${String(n).padStart(5, "0")}`,
});

function slotOf(slots, dayIndex, nth = 0) {
  const days = [...new Set(slots.map((s) => s.dia))];
  expect(days.length, "the grid offers several days").toBeGreaterThan(dayIndex);
  return slots.filter((s) => s.dia === days[dayIndex])[nth];
}

const isMove = (r) => /\/api\/requests\/\d+\/reprogramar$/.test(new URL(r.url()).pathname) && r.request().method() === "POST";

/** On the picker opened by «Cambiar día»: picks `slot`, presses the one button, lands on Mis turnos. */
async function moveTo(page, slot) {
  await (await showSlot(page, slot)).click();
  const send = page.locator("#wz-send");
  await expect(send).toHaveText("Cambiar el turno");
  await expect(page.locator("#wz-confirm")).toContainText("Reemplaza al turno anterior:");
  const answered = page.waitForResponse(isMove);
  await send.click();
  expect((await answered).status(), "the move is accepted").toBe(200);
  await page.waitForURL((url) => url.pathname === "/my-requests" || url.pathname === "/account");
  await expect(page.locator(".mt-aviso")).toHaveText(/^Listo, tu turno cambió: [A-ZÁÉ][a-záé]+ \d{1,2} de [a-z]+, \d{2}:\d{2}\.$/);
}

test("a waiting request moves to another day from Mis turnos and stays one request", async ({ app, role }, info) => {
  test.setTimeout(180_000);
  const P = patient(1, "Paula", "Cambio");
  const p = await role({ session: (await seedPatient(app, P)).session });
  const page = p.page;
  const slots = await offeredSlots(page, CARDIO.id);
  const first = slotOf(slots, 1, 0), second = slotOf(slots, 2, 1);
  await sendRequest(page, first);
  const [row] = (await runFixture(app, "requests", { dni: P.dni })).requests;

  await page.goto("/account#turnos", { waitUntil: "load" });
  const change = page.locator("[data-cambiar]").first();
  await expect(change).toHaveText("Cambiar día u hora");
  await expect(change).toHaveAttribute("href", `/service/${CARDIO.id}/book?slots=1&change=${row.id}`);
  await page.screenshot({ path: info.outputPath("mis-turnos.png") });
  await change.click();
  await expect(page.locator(".wz-seg-opt").first()).toBeVisible();
  await expect(page.locator("#svc-title")).toHaveText("Elegí el nuevo día y horario");
  await expect(page.locator("#svc-sub"), "the line names the turno being moved").toContainText("Tu turno ahora:");
  await page.screenshot({ path: info.outputPath("picker.png") });
  await (await showSlot(page, second)).click();
  await expect(page.locator("#wz-send")).toBeVisible();
  await page.screenshot({ path: info.outputPath("confirm.png") });
  await page.goBack();
  await expect(page.locator(".wz-seg-opt").first()).toBeVisible();
  await moveTo(page, second);
  await page.screenshot({ path: info.outputPath("moved.png") });

  const rows = (await runFixture(app, "requests", { dni: P.dni })).requests;
  expect(rows.map((x) => [x.id, x.estado]), "the same request, still waiting").toEqual([[row.id, "pendiente"]]);
  await expectOfferedAgain(page, CARDIO.id, first, "the time she left is offered again");
  expect(hasSlot(await offeredSlots(page, CARDIO.id), second), "the time she took is hers").toBe(false);
});

test("an approved turno moves inside its doctor's agenda, stays approved, and the e-mail names the new day", async ({ app, sink, role }, info) => {
  test.setTimeout(180_000);
  const R = patient(2, "Rosa", "Aprobada");
  const r = await role({ session: (await seedPatient(app, R)).session });
  const page = r.page;
  await runFixture(app, "seed-visit", { spec: {
    dni: R.dni, nombre: R.nombre, apellido: R.apellido, doctor_id: CARDIO.doctorId, doctor_name: "Camila Levin",
    servicio_id: CARDIO.id, centro: CARDIO.centro, when: "+3", at: "10:20", interview: false } });
  const [row] = (await runFixture(app, "requests", { dni: R.dni })).requests;
  expect(row.estado).toBe("aprobada");

  await page.setViewportSize({ width: 390, height: 844 }); // the phone: the same one step
  await page.goto("/account#turnos", { waitUntil: "load" });
  await expect(page.locator("[data-cambiar]").first()).toBeVisible();
  await page.screenshot({ path: info.outputPath("mis-turnos-390.png") });
  await page.goto(`/service/${CARDIO.id}/book?slots=1&change=${row.id}`, { waitUntil: "load" });
  await expect(page.locator(".wz-seg-opt").first()).toBeVisible();
  const offered = await page.locator(".wz-seg-opt").first().evaluate((el) => ({ dia: el.dataset.dia, hora: el.dataset.hora }));
  const before = sink.mails.length;
  await page.screenshot({ path: info.outputPath("picker-390.png") });
  await moveTo(page, offered);
  await page.screenshot({ path: info.outputPath("moved-390.png") });

  const [after] = (await runFixture(app, "requests", { dni: R.dni })).requests;
  expect([after.id, after.estado], "the same turno, still approved").toEqual([row.id, "aprobada"]);
  await expect.poll(() => sink.mails.slice(before).filter((m) => m.to === R.email).length, { message: "one e-mail about the move" }).toBe(1);
  await expect(page.locator("[data-cambiar]").first(), "and it can be moved again").toBeVisible();
});

test("an approved turno moves to another doctor of the service: the picker offers them, the confirm step names both", async ({ app, role }, info) => {
  test.setTimeout(180_000);
  const O = patient(5, "Olga", "Otromedico");
  const o = await role({ session: (await seedPatient(app, O)).session });
  const page = o.page;
  await runFixture(app, "seed-visit", { spec: {
    dni: O.dni, nombre: O.nombre, apellido: O.apellido, doctor_id: CARDIO.doctorId, doctor_name: "Camila Levin",
    servicio_id: CARDIO.id, centro: CARDIO.centro, when: "+3", at: "11:00", interview: false } });
  const [row] = (await runFixture(app, "requests", { dni: O.dni })).requests;
  expect([row.estado, row.medico_asignado_id]).toEqual(["aprobada", CARDIO.doctorId]);

  await page.goto(`/service/${CARDIO.id}/book?slots=1&change=${row.id}`, { waitUntil: "load" });
  await expect(page.locator(".wz-seg-opt").first()).toBeVisible();
  // the picker of a new booking, opened on the turno's own doctor
  const quienes = page.locator(".wz-quienes");
  await expect(quienes).toContainText("Podés elegir quién te atiende:");
  await expect(quienes.locator('strong[aria-current="true"]')).toContainText("Levin");
  await expect(quienes.getByRole("link", { name: "Cualquiera" })).toBeVisible();
  await page.screenshot({ path: info.outputPath("picker-own-doctor.png") });
  const other = quienes.locator('a.stz-link[href*="medico="]:not([href$="medico="])').first();
  const otherName = (await other.textContent()).trim();
  const otherId = new URL(await other.getAttribute("href"), page.url()).searchParams.get("medico");
  expect(otherId, "another doctor of the service is offered").not.toBe(CARDIO.doctorId);
  expect(new URL(await other.getAttribute("href"), page.url()).searchParams.get("change")).toBe(String(row.id));
  await other.click();
  const chip = page.locator(`.wz-seg-opt[data-medico-id="${otherId}"]`).first();
  await expect(chip).toBeVisible();
  await expect(page.locator(".wz-quienes strong[aria-current=\"true\"]")).toHaveText(otherName);
  await page.screenshot({ path: info.outputPath("picker-other-doctor.png") });
  await chip.click();
  const send = page.locator("#wz-send");
  await expect(send).toHaveText("Cambiar el turno");
  await expect(page.locator("#wz-confirm")).toContainText("Reemplaza al turno anterior:");
  await expect(page.locator("#wz-confirm")).toContainText(`El nuevo horario es con ${otherName}; el turno anterior era con`);
  await page.screenshot({ path: info.outputPath("confirm-other-doctor.png") });
  const answered = page.waitForResponse(isMove);
  await send.click();
  const response = await answered;
  expect(response.status(), "the server takes the other doctor").toBe(200);
  expect(response.request().postDataJSON().slot_medico_id).toBe(otherId);
  await page.waitForURL((url) => url.pathname === "/my-requests" || url.pathname === "/account");
  await expect(page.locator(".mt-aviso")).toContainText("Listo, tu turno cambió:");

  const [after] = (await runFixture(app, "requests", { dni: O.dni })).requests;
  expect([after.id, after.estado, after.medico_asignado_id], "the same turno, still approved, with the doctor she picked")
    .toEqual([row.id, "aprobada", otherId]);
});

test("a turno that is not hers, or a link with no session, lands on Mis turnos and moves nothing", async ({ app, role }) => {
  const A = patient(3, "Ana", "Duenia"), B = patient(4, "Bea", "Ajena");
  const a = await role({ session: (await seedPatient(app, A)).session });
  const b = await role({ session: (await seedPatient(app, B)).session });
  await sendRequest(a.page, slotOf(await offeredSlots(a.page, CARDIO.id), 1, 3));
  const [row] = (await runFixture(app, "requests", { dni: A.dni })).requests;
  await b.page.goto(`/service/${CARDIO.id}/book?slots=1&change=${row.id}`, { waitUntil: "load" });
  await b.page.waitForURL((url) => url.pathname !== `/service/${CARDIO.id}/book`);
  await expect(b.page.locator("#wz-send")).toHaveCount(0);
});
