// tests/e2e/booking-refusal-next-slot.spec.mjs -- a refusal that names the next free time, against the grid under it.
//
// A refusal of the time the patient picked (a time that passed, a day the agenda does not open yet) names the
// next free one. When that hour is already a chip of the grid right under the message, «El próximo libre: …»
// repeats the first button, so the message stops before it; when the hour is not on the screen, the hour is a
// plain link whose look is the theme's base link rule, nothing of the message's own (ui review, 2026-11-16).
import { test, expect, seedPatient, offeredSlots } from "./lib/journey.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_refusal_next_slot" } });

const GENERAL = { id: "medicina-general-riverside-clinic" };
const OPENS = "Ese día todavía no se puede pedir: la agenda abre el viernes 15 de enero.";
const patient = (n, nombre, apellido) => ({
  dni: `30288${String(n).padStart(3, "0")}`, nombre, apellido,
  email: `${nombre}.${apellido}`.toLowerCase() + "@example.invalid",
  contacto: `+54922543${String(n).padStart(5, "0")}`,
});

// The server's answer to a day the agenda does not open yet (booking_horizon.rejection), naming `proximo`.
function refuseWith(page, proximo) {
  return page.route("**/api/slot-hold", async (route) => {
    if (route.request().method() !== "POST") { await route.continue(); return; }
    await route.fulfill({
      status: 409, contentType: "application/json",
      body: JSON.stringify({
        error: "turno_fuera_de_anticipacion", href: `/service/${GENERAL.id}`,
        detalle: `${OPENS} El próximo libre: ${proximo.cuando}.`, detalle_corto: OPENS, proximo,
        accion: { texto: "Elegir ese horario", url: `/service/${GENERAL.id}/book?slot=${proximo.dia}T${proximo.hora}` },
      }),
    });
  });
}

async function firstChip(page) {
  const chip = page.locator(".wz-seg-opt[data-slot]").first();
  await expect(chip).toBeVisible();
  return { dia: await chip.getAttribute("data-dia"), hora: await chip.getAttribute("data-hora") };
}

test("the next free hour already on the grid: the message stops before it", async ({ app, role }) => {
  const a = await role({ session: (await seedPatient(app, patient(1, "Ana", "Grilla"))).session });
  await offeredSlots(a.page, GENERAL.id);
  const first = await firstChip(a.page);
  await refuseWith(a.page, { ...first, cuando: `hoy, ${first.hora}` });

  // A later time of the same day: the grid opens again on the lost day, with the first chip on it.
  await a.page.locator(`.wz-seg-opt[data-dia="${first.dia}"]`).last().click();
  const notice = a.page.locator(".wz-horario-aviso");
  await expect(notice).toHaveText(OPENS);
  await expect(notice.locator("a")).toHaveCount(0);
  await expect(a.page.locator(`.wz-seg-opt[data-dia="${first.dia}"][data-hora="${first.hora}"]`).first()).toBeVisible();
});

// Not only today: the rule is the hour being on the screen. The next free one on the grid's second day
// («Mañana, martes 17 · 17:20» under «El próximo libre: mañana, martes 17, 17:20») is not repeated either.
test("the next free hour on a later day of the grid (tomorrow): the message stops before it too", async ({ app, role }) => {
  const c = await role({ session: (await seedPatient(app, patient(3, "Cora", "Manana"))).session });
  await offeredSlots(c.page, GENERAL.id);
  const first = await firstChip(c.page);
  const next = c.page.locator(`.wz-seg-opt[data-slot]:not([data-dia="${first.dia}"])`).first();
  await expect(next).toBeVisible();
  const later = { dia: await next.getAttribute("data-dia"), hora: await next.getAttribute("data-hora") };
  // The server says the day the way the grid's header does («mañana, martes 17» / «jueves 19 de …»).
  const header = (await c.page.locator(".wz-day", { has: next }).locator(".wz-day-h").innerText()).trim();
  await refuseWith(c.page, { ...later, cuando: `${header.charAt(0).toLowerCase()}${header.slice(1)}, ${later.hora}` });

  // The lost time is on the first day; the next free one is a later day's first chip, under the message.
  await c.page.locator(`.wz-seg-opt[data-dia="${first.dia}"]`).last().click();
  const notice = c.page.locator(".wz-horario-aviso");
  await expect(notice).toHaveText(OPENS);
  await expect(notice.locator("a")).toHaveCount(0);
  await expect(c.page.locator(`.wz-seg-opt[data-dia="${later.dia}"][data-hora="${later.hora}"]`).first()).toBeVisible();

  // The day headers of the grid are the date of the appointment: the full text ink, not a hint's grey.
  const ink = await c.page.locator(".wz-day-h").first().evaluate((el) => {
    const dark = document.createElement("span");
    dark.style.color = "var(--text)";
    el.parentElement.appendChild(dark);
    const same = getComputedStyle(el).color === getComputedStyle(dark).color;
    dark.remove();
    return same;
  });
  expect(ink, "the day header reads in the full text colour").toBe(true);
});

test("the next free hour not on the screen: the message names it as a plain link", async ({ app, role }) => {
  const b = await role({ session: (await seedPatient(app, patient(2, "Beto", "Lejos"))).session });
  await offeredSlots(b.page, GENERAL.id);
  const far = { dia: "2099-01-05", hora: "09:00", cuando: "lunes 5 de enero de 2099, 09:00" };
  await refuseWith(b.page, far);

  await b.page.locator(".wz-seg-opt[data-slot]").first().click();
  const notice = b.page.locator(".wz-horario-aviso");
  await expect(notice).toHaveText(`${OPENS} El próximo libre: ${far.cuando}.`);
  const link = notice.locator("a");
  await expect(link).toHaveText(far.cuando);
  await expect(link).toHaveAttribute("href", `/service/${GENERAL.id}/book?slot=2099-01-05T09:00`);
  // The look is the theme's: no colour or class of the message's own over the base link rule.
  await expect(notice).not.toHaveAttribute("style");
  await expect(link).not.toHaveAttribute("style");
  await expect(link).not.toHaveAttribute("class");
  const look = await link.evaluate((el) => {
    const ref = document.createElement("a");
    ref.href = "/x";
    ref.textContent = "x";
    document.body.appendChild(ref);
    const mine = getComputedStyle(el), base = getComputedStyle(ref);
    // The refusal itself reads in the full text colour, not a hint's grey.
    const dark = document.createElement("span");
    dark.style.color = "var(--text)";
    el.parentElement.appendChild(dark);
    const out = { line: mine.textDecorationLine === base.textDecorationLine,
                  ink: getComputedStyle(el.parentElement).color === getComputedStyle(dark).color };
    dark.remove();
    ref.remove();
    return out;
  });
  expect(look.line, "the hour is underlined exactly like a link of the page").toBe(true);
  expect(look.ink, "the refusal reads in the full text colour").toBe(true);

  // A plain click stays in the wizard (what the person filled in survives): the hour goes to ?slot=, no reload.
  await b.page.evaluate(() => { window.__sameWizard = true; });
  await link.click();
  await expect(b.page).toHaveURL(/[?&]slot=2099-01-05T09(:|%3A)00/);
  expect(await b.page.evaluate(() => window.__sameWizard === true), "the click did not reload the page").toBe(true);
});
