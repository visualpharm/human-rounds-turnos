// A center with «no enviar a HSI» (Zoonosis) never reaches HSI from the desk:
// the panel marks its rows `data-hsi-off` (server render AND client render) and
// the desk extension draws no «Cargar en HSI» button on them, never reports
// them to auto mode and never answers a manual search for one.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");

test("the extension skips a row marked data-hsi-off", () => {
  const src = read("extensions/hsi-humanizador/content-turnos.js");
  const decorar = src.slice(src.indexOf("function decorar()"));
  const guard = decorar.indexOf('fila.getAttribute("data-hsi-off")');
  const button = decorar.indexOf('document.createElement("button")');
  assert.ok(guard > 0 && guard < button, "the guard comes before the button is built");
});

test("the extension never reports or finds a hsi_off turno", () => {
  const src = read("extensions/hsi-humanizador/content-turnos.js");
  const report = src.slice(src.indexOf("function reportarCola"), src.indexOf("function buscarTurno"));
  assert.match(report, /hsi_off\) continue/);
  const find = src.slice(src.indexOf("function buscarTurno"), src.indexOf("function buscarTurno") + 1500);
  assert.match(find, /if \(t\.hsi_off\) return null/);
});

test("both queue renderers carry the marker", () => {
  assert.match(read("static/platform/admin-queue.mjs"), /t\.hsi_off \? ' data-hsi-off="1"'/);
  assert.match(read("templates/admin/partials/day_queue_initial.html"), /data-hsi-off="1"/);
});

test("the panel's own HSI chips are hidden for a hsi_off turno", () => {
  assert.match(read("static/root/admin-app.js"), /s\.hsi_off/);
  assert.match(read("static/platform/admin-content.mjs"), /t\.hsi_off/);
});

test("the animal line shows in queue, calendar and card", () => {
  assert.match(read("static/platform/admin-queue.mjs"), /t\.animal_texto/);
  assert.match(read("static/platform/admin-content.mjs"), /t\.animal_texto/);
});
