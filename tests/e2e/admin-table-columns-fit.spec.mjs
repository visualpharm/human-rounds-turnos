// Product owner, 2026-10-29 (historial audit): in «Pacientes» the «Asistencia» cell «Falta a veces»
// was cut at 1280 and, at 1100, «Asistencia» and «Estado» came out 0 px wide. The shared
// column engine (platform/admin-table.mjs) is the owner; this file measures every visible
// column of the panel's tables at 1100 / 1280 / 1440 with ALL columns switched on, so a
// column that collapses or a cell whose text is cut is caught the way R9b catches a
// clipped heading.
import { test, expect, loginAdmin, saveShot } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_admin_table_columns_fit", doctorPatients: true }, viewport: { width: 1280, height: 900 } });

const ALL_PATIENT_COLUMNS = ["nombre", "dni", "edad", "nacimiento", "sexo", "contacto", "email", "servicio",
  "localidad", "ranking", "turnos", "ultimo", "creado", "estado"];
const BANDS = [
  { banda: "viene-siempre", etiqueta: "Viene siempre", nivel: "good", puntaje: 92, hechos: 12, ultimo: "2026-10-20", motivos: ["Asistió a 11 de 12 turnos"] },
  { banda: "falta-a-veces", etiqueta: "Falta a veces", nivel: "warn", puntaje: 58, hechos: 4, ultimo: "2026-09-02", motivos: ["1 ausencia"] },
  { banda: "falta-seguido", etiqueta: "Falta seguido", nivel: "bad", puntaje: 21, hechos: 5, ultimo: "2026-08-14", motivos: ["3 ausencias"] },
  { banda: "sin-historial", etiqueta: "Sin historial", nivel: "none", puntaje: 70, hechos: 0, sin_historial: true, motivos: [] },
];
// «Servicio» principal (responsable del producto, 2026-11-04): un nombre largo, uno corto y dos celdas vacías.
const SERVICIOS = ["Cardiología", "Consulta de clínica médica y controles de salud", "", ""];
const PEOPLE = [
  ["30111222", "Varela", "Alejo", "1978-10-28", "M", "2254445566", "alejo.varela@example.test", "PAMI", "Pinamar"],
  ["28777666", "López de la Fuente", "María Josefina", "1985-03-12", "F", "2254555444", "maria.josefina.lopez.delafuente@example.test", "OSDE 210", "Ostende"],
  ["41222333", "Gómez", "Tomás", "2012-06-01", "M", "2254111222", "", "", "Valeria del Mar"],
  ["19888777", "Fernández Echeverría", "Ana", "1950-01-30", "F", "2254999000", "ana@example.test", "Sin cobertura declarada", "Cariló"],
].map(([dni, apellido, nombre, nacimiento, sexo, contacto, email, cob, localidad], i) => ({
  dni, apellido, nombre, nacimiento, sexo, contacto, email, localidad, activo: i !== 2, created: "2026-07-0" + (i + 1),
  cobertura_nombre: cob, servicio: SERVICIOS[i], ranking: BANDS[i],
}));

// 1180 (admin-1180, ui-expert): Mis pacientes went into a sideways scroll there, and
// «Servicio más usado» in Pacientes and «Cuenta» in Médicos came out cut.
const WIDTHS = [1100, 1180, 1280, 1440];
// Free text may end in an ellipsis (the cell carries the full value in its globe); a
// date, a phone, a number or a state may not — nor, in Pacientes, the patient's main
// service (`completo`: whole or dropped). Elsewhere a service may still be cut.
const FREE_TEXT = /^(nombre|email|cobertura|localidad|address|centro|modo|horario|especialidad|preparaci|en una l|se reconoce)/i;
const freeText = (col, inPatients) => FREE_TEXT.test(col) || (!inPatients && /^servicio/i.test(col));
// The engine fits columns on a rAF after the data lands; two frames are its settle point.
const frames = (page) => page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));

/** Per visible column of the table: width, and every cell whose text is wider than its box. */
const measure = (page, selector) => page.evaluate((sel) => {
  const table = document.querySelector(sel);
  const ths = [...table.tHead.rows[0].cells].filter((th) => th.offsetParent);
  const wrap = table.closest(".cnt-table-wrap") || table.parentElement;
  const out = { columns: [], clipped: [], overflowX: wrap.scrollWidth - wrap.clientWidth, wrapW: wrap.clientWidth, tableW: Math.round(table.getBoundingClientRect().width) };
  for (const th of ths) {
    const i = th.cellIndex;
    out.columns.push({ col: th.dataset.col || th.textContent.trim(), w: Math.round(th.getBoundingClientRect().width) });
    for (const row of table.tBodies[0]?.rows || []) {
      const td = row.cells[i];
      if (!td || !td.offsetParent || !td.textContent.trim()) continue;
      const boxes = [td, ...td.querySelectorAll("*")];
      const cut = boxes.find((el) => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== "inline");
      if (cut) out.clipped.push({ col: th.dataset.col || th.textContent.trim(), text: td.textContent.trim().slice(0, 40), sw: cut.scrollWidth, cw: cut.clientWidth });
    }
    if (th.scrollWidth > th.clientWidth + 1) out.clipped.push({ col: th.dataset.col || th.textContent.trim(), text: "[heading] " + th.textContent.trim(), sw: th.scrollWidth, cw: th.clientWidth });
  }
  return out;
}, selector);

const SCREENS = ["solicitudes", "pacientes", "preparations", "services", "centers", "doctors", "roles", "hsi", "knowledge", "prompts", "users", "reportes"];
const sweep = (page) => page.evaluate(() => {
  const out = [];
  for (const table of document.querySelectorAll("table")) {
    if (!table.offsetParent || !table.tHead || !table.tBodies[0]?.rows.length) continue;
    const ths = [...table.tHead.rows[0].cells].filter((th) => th.offsetParent);
    const cols = ths.map((th) => ({ col: (th.dataset.col || th.textContent).trim().slice(0, 24), w: Math.round(th.getBoundingClientRect().width) }));
    const clipped = [];
    for (const th of ths) {
      for (const row of table.tBodies[0].rows) {
        const td = row.cells[th.cellIndex];
        if (!td || !td.offsetParent || !td.textContent.trim()) continue;
        const cut = [td, ...td.querySelectorAll("*")].find((el) => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== "inline");
        if (cut) clipped.push((th.dataset.col || th.textContent.trim()).slice(0, 24) + "=" + td.textContent.trim().slice(0, 30));
      }
      if (th.scrollWidth > th.clientWidth + 1) clipped.push((th.dataset.col || th.textContent.trim()).slice(0, 24) + "=[heading]");
    }
    const wrap = table.closest(".cnt-table-wrap") || table.parentElement;
    out.push({ id: table.id || table.className, rows: table.tBodies[0].rows.length, cols, clipped: [...new Set(clipped)],
      overflowX: wrap.scrollWidth - wrap.clientWidth, patients: !!table.closest("#pat-table") });
  }
  return out;
});
for (const width of WIDTHS) {
  test(`sweep ${width}px`, async ({ page, app }) => {
    test.setTimeout(120_000);
    await loginAdmin(page, app.baseUrl);
    await page.setViewportSize({ width, height: 900 });
    for (const screen of SCREENS) {
      await page.goto(`/admin/${screen}`, { waitUntil: "load" });
      // Measure once the doctors' account state is written into its cells:
      // a blank column fits anywhere and never shows «Sin cuenta» cut at 1100
      // (pinamar-turnos 16.11).
      if (screen === "doctors") await expect(page.locator('.cnt-table--medicos tbody td[data-col="cuenta"]').filter({ hasText: /\S/ }).first()).toBeVisible({ timeout: 15_000 });
      // Rows arrive from the API and the engine fits after them: wait until two
      // measurements two frames apart agree, never a fixed pause.
      let last = "";
      await expect.poll(async () => { const now = JSON.stringify(await sweep(page)); await frames(page); const same = now === last; last = now; return same; }, { timeout: 15_000 }).toBe(true);
      for (const table of await sweep(page)) {
        const where = `${screen} (${table.id}) at ${width}px, columns ${table.cols.map((c) => c.col + ":" + c.w).join(" ")}`;
        expect.soft(table.cols.filter((c) => c.w < 40), `a column collapsed in ${where}`).toEqual([]);
        expect.soft(table.overflowX, `sideways scroll in ${where}`).toBe(0);
        expect.soft(table.clipped.filter((c) => !freeText(c, table.patients)), `fixed text cut in ${where}`).toEqual([]);
      }
    }
  });
}

test.describe("tables of the panel keep every column open and its text whole", () => {
  for (const width of WIDTHS) {
    test(`Pacientes, all columns, ${width}px`, async ({ page, app }, testInfo) => {
      await loginAdmin(page, app.baseUrl);
      for (const [key, value] of [["table.columns.patients", ALL_PATIENT_COLUMNS], ["table.widths.st_adm_anchos-pacientes", {}]]) {
        expect((await page.request.put("/api/admin/preferences", { data: { key, value } })).status()).toBe(200);
      }
      const reply = (route) => route.fulfill({ json: { items: PEOPLE, total: PEOPLE.length, offset: 0, limit: 200, modo: "recientes", medicos: [] } });
      await page.route("**/api/admin/patients?**", reply);
      await page.route("**/api/admin/patients", reply);
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/admin/pacientes", { waitUntil: "load" });
      await expect(page.locator("#pat-table table tbody tr")).toHaveCount(PEOPLE.length, { timeout: 15_000 });
      await page.evaluate(() => document.fonts.ready);
      await saveShot(testInfo, page.locator("#sec-pacientes"), testInfo.outputPath(`pacientes-${width}.png`));
      await frames(page);
      const m = await measure(page, "#pat-table table");
      expect.soft(m.columns.filter((c) => c.w < 40), "a column collapsed").toEqual([]);
      expect.soft(m.clipped.filter((c) => !freeText(c.col, true)), "fixed text cut").toEqual([]);
    });
  }
});

// Mis pacientes (admin-1180): at 1180 the roster ran into a sideways scroll, and a width
// saved by hand («Última entrevista» at 294 px on the demo's doctor) overrode the layout.
// The real roster, with demo-length names and summaries, an interview and a next turn on
// every row; the saved preferences are answered here so a stored width never masks the
// engine — except in the case that stores one on purpose.
// The demo's longest names (a name wider than the table can give at 1100 is cut by design).
const NAMES = ["Alejandro Etchegoyen", "Guadalupe Maldonado", "Maximiliano Núñez", "Florencia Hoffmann"];
const RESUMEN = "Paciente con diabetes tipo 2 e hipertensión arterial, consulta por control de glucemia y cefalea de tres días.";
// The demo's lines, one at the seed's limit (30 characters, `_PERFIL_LARGO_MAX`).
const SALUD = ["Mild back pain, comes and goes", "Type 2 diabetes, on metformin", "Asthmatic, under control"];
// Dates counted from today in Buenos Aires, so the run does not age: «tomorrow» is the
// longest date the roster writes («Mañana, miércoles 18, 19:20»), the rest are full dates
// a week back (the interview) and two weeks ahead (the turn).
const day = (n) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Argentina/Buenos_Aires" }).format(new Date(Date.now() + n * 86_400_000));
const nextTurn = (i) => i % 2 ? `${day(14 + i)}T14:20:00-03:00` : `${day(1)}T19:20:00-03:00`;
// `recent`: every interview a few hours old, as on the demo («hace 4 horas», short values
// only — nothing longer holds the column wide, so they must stay whole on their own).
const lastInterview = (i, recent) => recent ? new Date(Date.now() - (i + 2) * 3_600_000).toISOString() : `${day(i - 8)}T14:20:00-03:00`;
// Lines a date cell takes: the distinct line tops of its text (ui-expert: never three — a
// third line doubles the height of every row). Text nodes only, not the link's own box.
const dateLines = (page) => page.evaluate(() => {
  const table = document.querySelector("#dp-table table");
  const ths = [...table.tHead.rows[0].cells];
  const out = [];
  for (const label of ["Próximo turno", "Última entrevista"]) {
    const th = ths.find((h) => h.textContent.trim() === label && h.offsetParent);
    if (!th) continue;
    for (const row of table.tBodies[0].rows) {
      const td = row.cells[th.cellIndex];
      if (!td || !td.textContent.trim()) continue;
      const tops = new Set();
      const walker = document.createTreeWalker(td, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const range = document.createRange();
        range.selectNodeContents(n);
        for (const r of range.getClientRects()) if (r.width > 0) tops.add(Math.round(r.top));
      }
      out.push({ col: label, text: td.textContent.trim(), lines: tops.size });
    }
  }
  return out;
});
// 250: wider than the column lays itself at 1440 (245) and still inside the row.
for (const saved of [null, 250]) {
  for (const width of WIDTHS) {
    // 2026-11-29: the stored width is «Próximo turno»'s (the row at 1440 has no 294 px to
    // spare for «Última entrevista» next to the line about the person). With the attendance
    // bars staying at 1440 the row of longest dates is full: the stored width gives back
    // what it has over the engine's own (245), never more.
    test(`Mis pacientes, ${width}px${saved ? `, «Próximo turno» saved at ${saved}px` : ""}`, async ({ page, app }) => {
      await page.route("**/api/admin/preferences", (route) => route.request().method() === "GET"
        ? route.fulfill({ json: { items: saved ? { "table.widths.st_adm_anchos:mis-pacientes": { turno: saved } } : {} } })
        : route.fulfill({ json: { ok: true } }));
      await page.route("**/api/admin/doctor-patients?**", async (route) => {
        const body = await (await route.fetch()).json();
        const items = body.items.length ? body.items : [{ dni: "30111222", nombre: null, contacto: null }];
        body.entrevista_activa = true;
        body.items = Array.from({ length: 8 }, (_, i) => ({ ...items[i % items.length], dni: String(30111222 + i * 137),
          nombre: NAMES[i % NAMES.length],
          // The widest contact the roster draws, as on the demo: phone, WhatsApp and the
          // account's email (with the long dates too, 1100 has no room left for two lines).
          ...(i || saved ? {} : { contacto: "2254 123456", contacto_de: "paciente", contacto_cuenta: "paciente@example.com" }),
          // 2026-11-29: the summary column is the line about the person (the health
          // profile), in the demo's lengths; one row has none, as on the demo.
          salud: i % 4 === 3 ? null : { tipo: "condiciones", items: [SALUD[i % SALUD.length]] }, ranking: BANDS[i % BANDS.length],
          nacimiento: `19${50 + i * 5}-03-12`,
          ultima_entrevista: { id: "iv" + i, triage: ["ROJO", "NARANJA", "AMARILLO", "VERDE"][i % 4], estado: "completa", resumen: RESUMEN,
            fecha: lastInterview(i, !saved) },
          proximo_turno: { fecha: nextTurn(i) } }));
        await route.fulfill({ json: body });
      });
      await loginAdmin(page, app.baseUrl);
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/admin/my-patients?doctor=${app.fixture.doctor_patients.juan_id}`, { waitUntil: "load" });
      await expect(page.locator("#dp-table table tbody tr")).toHaveCount(8, { timeout: 15_000 });
      await page.evaluate(() => document.fonts.ready);
      let last = "";
      await expect.poll(async () => { const now = JSON.stringify(await measure(page, "#dp-table table")); await frames(page); const same = now === last; last = now; return same; }, { timeout: 15_000 }).toBe(true);
      const m = await measure(page, "#dp-table table");
      const where = `at ${width}px, columns ${m.columns.map((c) => c.col + ":" + c.w).join(" ")}`;
      expect.soft(m.overflowX, `sideways scroll ${where}`).toBe(0);
      expect.soft(m.columns.filter((c) => c.w < 40), `a column collapsed ${where}`).toEqual([]);
      // Only the summary is there to be cut (`clip`); dates and headings stay whole. At 1100,
      // with the longest names and dates on every row, the name yields to the date's second
      // line (ui-expert 17.11: the room comes from Paciente) — by a few letters, never under
      // its 160 px min.
      // (The headings carry their column key since 2026-11-29, as in Mis turnos.)
      const nameMayYield = (c) => width === 1100 && c.col === "paciente" && c.sw - c.cw <= 32;
      expect.soft(m.clipped.filter((c) => c.col !== "resumen" && !nameMayYield(c)), `text cut ${where}`).toEqual([]);
      expect.soft(m.columns.find((c) => c.col === "paciente")?.w, `the name under its min ${where}`).toBeGreaterThanOrEqual(160);
      // The line about the person is what the roster is read for: it is never the column that falls.
      // (A width the doctor stored for another column is taken from it, the one `clip` column.)
      expect.soft(m.columns.find((c) => c.col === "resumen")?.w, `the summary under its min ${where}`).toBeGreaterThanOrEqual(saved ? 120 : 200);
      const lines = await dateLines(page);
      expect.soft(lines.length, `no date cells measured ${where}`).toBeGreaterThan(0);
      expect.soft(lines.filter((d) => d.lines > 2), `a date in more than two lines ${where}`).toEqual([]);
      // A short value (up to three words: «hace 4 horas», «Hoy, 14:40») is never split
      // (ui-expert 17.11: at 1100 «hace 4 / horas»); the room comes from DNI and the name.
      const short = lines.filter((d) => d.text.split(/\s+/).length <= 3);
      // «Última entrevista» falls on the narrow widths (2026-11-29: the line about the person
      // keeps its room); its short values are measured wherever it is drawn.
      if (!saved && m.columns.some((c) => c.col === "entrevista")) expect.soft(short.length, `no short date measured ${where}`).toBeGreaterThan(0);
      expect.soft(short.filter((d) => d.lines > 1), `a short date split ${where}`).toEqual([]);
      if (!saved && width === 1440) {
        // The recording width (2026-11-29): the attendance bars keep their narrow column
        // and a line of the demo's length is read whole, with no ellipsis.
        expect.soft(m.columns.find((c) => c.col === "asistencia")?.w, `the attendance bars fell ${where}`).toBeGreaterThanOrEqual(40);
        // Its header is the glyph: the word would hold the column at 75 px.
        expect.soft(m.columns.find((c) => c.col === "asistencia")?.w, `the attendance column is not narrow ${where}`).toBeLessThanOrEqual(48);
        expect.soft(m.clipped.filter((c) => c.col === "resumen"), `a line about the person cut ${where}`).toEqual([]);
        await expect.soft(page.locator("#dp-table td[data-col='asistencia'] .queue-forecast").first()).toBeVisible();
      }
      if (saved && width === 1440) {
        const kept = m.columns.find((c) => c.col === "turno");
        expect.soft(kept && kept.w, `the saved width fell under the engine's own ${where}`).toBeGreaterThanOrEqual(saved - 5);
      }
    });
  }
}
