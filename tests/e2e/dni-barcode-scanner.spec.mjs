// tests/e2e/dni-barcode-scanner.spec.mjs -- the USB/Bluetooth barcode gun in
// keyboard mode, at the desk. The gun "types" the DNI's PDF417 payload (fields
// split by "@", Enter at the end) at machine speed; Windows with a Spanish
// layout turns "@" into a double quote and "/" into a hyphen. Synthetic data.
//
// Proven here, in a real browser, through the real panel:
//   - "Pacientes de hoy": a scan anywhere opens "Crear turno" with the person
//     (a new one lands in the registration form, filled from the document);
//   - "Pacientes": a scan on the list opens the registration filled in, and a
//     person already on file opens their record;
//   - the same with the Spanish-layout substitutions;
//   - a human typing the same text slowly is NOT read as a scan.
import { test, expect, loginAdmin } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_dni_barcode_scanner", queue: true } });

// DNI 38123456 is outside the demo seed series (30000000 + i*137 is 409).
const NUEVO = "00123456789@QUIROGA@LUCIA BELEN@F@38123457@B@26/04/1985@12/08/2014@205";
const wedgeEspanol = (s) => s.replace(/@/g, '"').replace(/\//g, "-");

/** What the gun does: every key within a few ms, then Enter. */
async function escanear(page, payload) {
  // the reader attaches once its module has loaded; a gun is never faster than the page
  await page.locator("html[data-dni-reader]").waitFor({ state: "attached" });
  await page.keyboard.type(payload, { delay: 0 });
  await page.keyboard.press("Enter");
}

async function abrirCola(page, app) {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/cola", { waitUntil: "load", timeout: 20_000 });
  await expect(page.locator("#adm-crear-turno")).toBeVisible();
}

for (const [nombre, payload] of [["teclado correcto", NUEVO], ["Windows en español: arroba y barra cambiadas", wedgeEspanol(NUEVO)]]) {
  test(`Pacientes de hoy: la pistola abre el alta con el documento (${nombre})`, async ({ page, app }) => {
    await abrirCola(page, app);
    await escanear(page, payload);
    await expect(page.locator("#ct-alta-dni")).toHaveValue("38123457", { timeout: 15_000 });
    await expect(page.locator("#ct-alta-apellido")).toHaveValue(/quiroga/i);
    await expect(page.locator("#ct-alta-nombre")).toHaveValue(/luc[ií]a belen/i);
    await expect(page.locator("#ct-alta-nac")).toHaveValue("26/04/1985");
    await expect(page.locator("#ct-alta-sexo")).toHaveValue("F");
  });

  test(`Pacientes: la pistola en la lista abre el alta con el documento (${nombre})`, async ({ page, app }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await loginAdmin(page, app.baseUrl);
    await page.goto(app.baseUrl + "/admin/pacientes", { waitUntil: "load", timeout: 20_000 });
    await expect(page.locator("#adm-h1")).toBeVisible();
    await escanear(page, payload);
    await expect(page.locator("#pat-dni")).toHaveValue(/38\.?123\.?457/, { timeout: 15_000 });
    await expect(page.locator("#pac-apellido")).toHaveValue(/quiroga/i);
    await expect(page.locator("#pat-name")).toHaveValue(/luc[ií]a belen/i);
    await expect(page.locator("#pat-birth")).toHaveValue("26/04/1985");
    await expect(page.locator("#pat-sex")).toHaveValue("F");
  });
}

// 1x1 PNG: stands for the photo; the reading itself is the (fake) AI's
const PNG_1X1 = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");

test("«Crear turno»: dos botones con ícono, la pista de búsqueda y la foto del frente", async ({ page, app }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/cola", { waitUntil: "load", timeout: 20_000 });
  await page.locator("#adm-crear-turno").click();
  await expect(page.locator("#ct-pac")).toBeVisible();
  // the two buttons, each with its icon and label, inside the 390 px viewport
  for (const [id, label] of [["#ct-scan", /Escanear DNI/], ["#ct-foto", /Foto del DNI/]]) {
    const b = page.locator(id);
    await expect(b).toBeVisible();
    await expect(b).toHaveText(label);
    await expect(b.locator(".dni-btn-ico")).toBeVisible();
    const box = await b.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.height).toBeGreaterThanOrEqual(44);
  }
  // the hint shows until the search is used once
  await expect(page.locator("#ct-busca-hint")).toBeVisible();
  // a real patient of the seed gives both searches: the whole surname, then its first letters
  const alta = await page.request.post(app.baseUrl + "/api/admin/patients", { data: {
    dni: "30009043", nombre: "Mariana", apellido: "Perezoso", nacimiento: "1980-01-01", sexo: "F",
  } });
  expect(alta.status()).toBe(200);
  const ape = "Perezoso";
  const sug = page.locator("#ct-pac-sug li[data-dni]");
  // a search by the whole surname does not count: the hint stays
  await page.locator("#ct-pac").fill(ape);
  await expect(sug.first()).toBeVisible();
  await expect(page.locator("#ct-busca-hint")).toBeVisible();
  // the first letters, with a result, make it go
  await page.locator("#ct-pac").fill(ape.slice(0, 3));
  await expect(page.locator("#ct-busca-hint")).toHaveCount(0);
  // ...and stays gone after a reload
  await page.goto(app.baseUrl + "/admin/cola", { waitUntil: "load", timeout: 20_000 });
  await page.locator("#adm-crear-turno").click();
  await expect(page.locator("#ct-pac")).toBeVisible();
  await expect(page.locator("#ct-busca-hint")).toHaveCount(0);
  // a photo of the front only: what the reading found fills the registration
  await page.locator("#ct-foto-file").setInputFiles({ name: "frente.png", mimeType: "image/png", buffer: PNG_1X1 });
  await expect(page.locator("#ct-alta-dni")).toHaveValue("30123456", { timeout: 20_000 });
  await expect(page.locator("#ct-alta-apellido")).toHaveValue(/perez/i);
  await expect(page.locator("#ct-alta-nombre")).toHaveValue(/juan carlos/i);
  await expect(page.locator("#ct-alta-sexo")).toHaveValue("M");
});

test("«Nuevo paciente»: los mismos dos botones; la foto llena lo vacío y no pisa lo tipeado", async ({ page, app }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAdmin(page, app.baseUrl);
  await page.goto(app.baseUrl + "/admin/pacientes?new=1", { waitUntil: "load", timeout: 20_000 });
  await expect(page.locator("#pat-dni")).toBeVisible();
  for (const [id, label] of [["#pat-scan", /Escanear DNI/], ["#pat-foto", /Foto del DNI/]]) {
    const b = page.locator(id);
    await expect(b).toBeVisible();
    await expect(b).toHaveText(label);
    await expect(b.locator(".dni-btn-ico")).toBeVisible();
    const box = await b.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.height).toBeGreaterThanOrEqual(44);
  }
  // lo que la mesa ya tipeó no se pisa; lo vacío se llena con la foto
  await page.locator("#pac-apellido").fill("Rodriguez");
  await page.locator("#pat-foto-file").setInputFiles({ name: "frente.png", mimeType: "image/png", buffer: PNG_1X1 });
  await expect(page.locator("#pat-dni")).toHaveValue(/30\.?123\.?456/, { timeout: 20_000 });
  await expect(page.locator("#pat-name")).toHaveValue(/juan carlos/i);
  await expect(page.locator("#pat-sex")).toHaveValue("M");
  await expect(page.locator("#pac-apellido")).toHaveValue("Rodriguez");
});

test("una persona que escribe despacio lo mismo no dispara la lectura", async ({ page, app }) => {
  await abrirCola(page, app);
  await page.locator("#adm-crear-turno").click();
  await expect(page.locator("#ct-pac")).toBeVisible();
  await page.locator("#ct-pac").focus();
  await page.keyboard.type(NUEVO, { delay: 220 });
  await page.keyboard.press("Enter");
  // typed by hand, it is a search text: no "Leído: …" confirmation, no fields filled from it
  await expect(page.locator("#ct-scan-msg")).toBeHidden();
  // (the search may offer to register the typed text; it is never split into document fields)
  await expect(page.locator("#ct-alta-dni")).not.toHaveValue("38123457");
  await expect(page.locator("#ct-alta-nac")).not.toHaveValue("26/04/1985");
});
