// Solicitudes, the product owner 2026-11-18: «factor out what you can, never
// repeat one content». A plain column that reads the same in every visible
// row leaves the rows and is said once above the list; measured on every
// render, so rows that differ bring it back; a filter that already names the
// value leaves no line.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("../packs/ar/country.json", import.meta.url), "utf8")).phone;
const Sol = await import("../static/platform/admin-solicitudes.mjs");
const APP = readFileSync(new URL("../static/root/admin-app.js", import.meta.url), "utf8");

const COLS = Sol.columns().filter((c) => ["paciente", "servicio", "centro", "cuando"].includes(c.key));
const row = (id, paciente, servicio, centro, cuando) => ({ id, paciente, servicio, centro, cuando, checkbox: false, dot: "", veredicto: "" });
const grupo = (filas, extra) => Object.assign({ titulo: "Aprobadas", total: filas.length, filas, colapsable: false, colapsado: false }, extra);

test("a service shared by every visible row is said once above the list, not in each row", () => {
  const html = Sol.queueHtml({ cols: COLS, grupos: [grupo([
    row(1, "Ana Delhoy", "Cardiología", "CAPS Norte", "hoy 09:00"),
    row(2, "Bruno Paz", "Cardiología", "Hospital", "hoy 10:00"),
  ])] });
  assert.match(html, /<p class="tbl-comun sol-comun">Cardiología<\/p>/);
  assert.doesNotMatch(html, /sol-cell-servicio/, "the rows no longer repeat it");
  assert.doesNotMatch(html, /sol-ch-servicio/, "nor the header");
  assert.match(html, /sol-cell-centro/, "a column whose rows differ stays");
  assert.ok(html.indexOf("tbl-comun") < html.indexOf("sol-cols"), "the line sits above the column header");
  assert.match(html, /class="sol-queue sol-q-sinsvc"/, "the fixed layouts drop the Servicio track with it");
  assert.match(Sol.css, /\.sol-q-sinsvc \.sol-cols,\.sol-q-sinsvc \.sol-row\{grid-template-columns:var\(--sol-head,44px 140px\) minmax\(150px,1fr\) 140px !important;\}/);
});

test("two shared columns share the one line; rows that differ keep their column", () => {
  const both = Sol.queueHtml({ cols: COLS, grupos: [grupo([
    row(1, "Ana Delhoy", "Cardiología", "CAPS Norte", "hoy 09:00"),
    row(2, "Bruno Paz", "Cardiología", "CAPS Norte", "hoy 10:00"),
  ])] });
  assert.match(both, />Cardiología, CAPS Norte</, "the values say what they are, no labels");
  const differ = Sol.queueHtml({ cols: COLS, grupos: [grupo([
    row(1, "Ana Delhoy", "Cardiología", "CAPS Norte", "hoy 09:00"),
    row(2, "Bruno Paz", "Clínica", "Hospital", "hoy 10:00"),
  ])] });
  assert.doesNotMatch(differ, /tbl-comun/);
  assert.match(differ, /sol-cell-servicio/);
});

test("one row, a collapsed group, filler and a naming filter give no line", () => {
  const one = Sol.queueHtml({ cols: COLS, grupos: [grupo([row(1, "Ana", "Cardiología", "CAPS", "hoy")])] });
  assert.doesNotMatch(one, /tbl-comun/, "one row repeats nothing");
  assert.match(one, /sol-cell-servicio/);
  const folded = Sol.queueHtml({ cols: COLS, grupos: [
    grupo([row(1, "Ana", "Cardiología", "CAPS", "hoy"), row(2, "Bruno", "Cardiología", "Hospital", "hoy")]),
    grupo([], { titulo: "Rechazadas", colapsable: true, colapsado: true, id: "rechazada", total: 3 }),
  ] });
  assert.doesNotMatch(folded, /tbl-comun/, "a folded group with rows could differ");
  const two = [row(1, "Ana", "Cardiología", "CAPS", "hoy"), row(2, "Bruno", "Cardiología", "Hospital", "hoy")];
  const paged = Sol.queueHtml({ cols: COLS, pie: { mostrando: 2, total: 40 }, grupos: [grupo(two)] });
  assert.doesNotMatch(paged, /tbl-comun/, "rows still to load could differ");
  assert.match(paged, /sol-cell-servicio/);
  const filler = Sol.queueHtml({ cols: COLS, grupos: [grupo([row(1, "Ana", "—", "CAPS", "hoy"), row(2, "Bruno", "—", "Hospital", "hoy")])] });
  assert.doesNotMatch(filler, /tbl-comun/);
  const named = Sol.queueHtml({ cols: COLS, nombrados: { servicio: true }, grupos: [grupo([
    row(1, "Ana", "Cardiología", "CAPS", "hoy"), row(2, "Bruno", "Cardiología", "Hospital", "hoy"),
  ])] });
  assert.doesNotMatch(named, /tbl-comun/, "the service filter already says it");
  assert.doesNotMatch(named, /sol-cell-servicio/, "and the column still leaves the rows");
});

test("a shared person keeps the column's label: the name alone would not say who", () => {
  const cols = Sol.columns().filter((c) => ["paciente", "resuelta_por", "cuando"].includes(c.key));
  const html = Sol.queueHtml({ cols, grupos: [grupo([
    Object.assign(row(1, "Ana Delhoy", "", "", "hoy 09:00"), { resuelta_por: "Marta Gil" }),
    Object.assign(row(2, "Bruno Paz", "", "", "hoy 10:00"), { resuelta_por: "Marta Gil" }),
  ])] });
  assert.match(html, />Resuelta por: Marta Gil</);
});

test("the panel tells the list which values its filters already name", () => {
  assert.match(APP, /nombrados: \{servicio: !!FILTERS\.servicio, centro: !!FILTERS\.centro, medico: !!FILTERS\.medico\}/);
});
