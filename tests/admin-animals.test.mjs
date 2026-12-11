// Animales (Zoonosis' table of animals + the castration questions its admin edits): the template goes through
// the shared shell, the controller exports an explicit mount, and a mount asks for the two documents and
// shows the rows. The browser layout is proven by the real-browser frames, not here.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { assertSharedShellContract } from "./shared-shell-contract.mjs";

const root = new URL("../", import.meta.url);
const template = readFileSync(new URL("templates/admin/animales.html", root), "utf8");
const data = (src) => "data:text/javascript," + encodeURIComponent(src);

test("the Animales template loads the native entry through the shared shell", () => {
  assertSharedShellContract(assert, template, ["platform/admin-animals.mjs"]);
});

test("the controller exports an explicit mount", async () => {
  const module = await import("../static/platform/admin-animals.mjs");
  assert.equal(typeof module.mount, "function");
});

test("mount asks for the animals and the questions, and draws one row per animal", async (t) => {
  const { mount } = await import("../static/platform/admin-animals.mjs");
  const calls = [];
  const styles = new Map();
  const host = { isConnected: true, html: "", listeners: [], set innerHTML(v) { this.html = v; }, get innerHTML() { return this.html },
    addEventListener(k, fn) { this.listeners.push(k); }, removeEventListener() {}, querySelector(sel) {
      return sel === "#an-table" ? { set innerHTML(v) { host.table = v; }, get innerHTML() { return host.table || ""; } } : null;
    }, querySelectorAll() { return []; } };
  const doc = { head: { appendChild(e) { styles.set(e.id, e); } }, getElementById: (id) => styles.get(id) || null, createElement: () => ({}),
    addEventListener() {} };
  const old = ["window", "document", "fetch", "SANA_COUNTRY_PHONE"].map((k) => [k, Object.getOwnPropertyDescriptor(globalThis, k)]);
  t.after(() => old.forEach(([k, d]) => (d ? Object.defineProperty(globalThis, k, d) : delete globalThis[k])));
  globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("packs/ar/country.json", root), "utf8")).phone;
  globalThis.document = doc;
  globalThis.window = { document: doc, SANA_STATIC: {
    "platform/i18n.mjs": data("export const t=(k,v,f)=>f||k"),
    "platform/admin-session.mjs": data("export const confirmar=()=>Promise.resolve(false)"),
    "platform/admin-table.mjs": data("export const crear=()=>({programarFit(){},dispose(){}})"),
    // the real formatter: the owner's DNI and name are the panel's, not this screen's own
    "platform/format.mjs": new URL("static/platform/format.mjs", root).href,
    // the real dates module: the visit's day is the panel's short date
    "platform/dates.mjs": new URL("static/platform/dates.mjs", root).href,
    // the real Toolbar: the search row is the panel's one row, not this screen's own
    "platform/admin-filter-controls.mjs": new URL("static/platform/admin-filter-controls.mjs", root).href,
    // the real Title block: the questions' heading is the panel's one group heading
    "platform/admin-title.mjs": new URL("static/platform/admin-title.mjs", root).href,
  } };
  const reply = (body) => Promise.resolve({ status: 200, ok: true, json: () => Promise.resolve(body) });
  globalThis.fetch = (url) => {
    calls.push(url);
    return url === "/api/admin/animals"
      ? reply({ animales: [{ id: 1, nombre: "Rocky", especie: "perro", raza: "mestizo", sexo: "macho", castrado: false, edad_anios: 3,
        dueno: { dni: "30111222", nombre: "Sofía Herrera", contacto: "" }, visitas: [{ fecha: "2026-11-20T12:00:00", servicio: "Castración de perro", estado: "aprobada", asistencia: null }] }] })
      : reply({ preguntas: [], editable: false });
  };
  const dispose = mount(host, {});
  await dispose.ready;
  assert.deepEqual(calls.sort(), ["/api/admin/animal-questions", "/api/admin/animals"]);
  assert.match(host.table, /Rocky/);
  assert.match(host.table, /Sofía Herrera/);
  assert.match(host.table, /1 visita/);
  assert.match(host.table, /30\.111\.222/, "the owner's DNI as the shared formatter writes it");
  assert.doesNotMatch(host.table, /30111222</, "never the bare digits as text");
  assert.match(host.table, /<td>No<\/td>/, "an animal that is not neutered says «No», not an empty cell");
  assert.match(host.table, /<span>20 nov( 2026)?<\/span>/, "the visit's day as the panel's short date: lowercase month, no weekday");
  assert.doesNotMatch(host.table, /20 Nov/, "never the capitalised month of the long formatter");
  // Phone (390px: Nombre, Dueño, Visitas): «1 visita · 27 nov» is one line in a 140px column, and
  // the name wraps inside its own instead of being cut.
  const src = readFileSync(new URL("static/platform/admin-animals.mjs", root), "utf8");
  assert.match(src, /key: "visitas",[^}]*min: 140,/, "the visits column holds the count and the date in one line");
  assert.match(src, /key: "nombre",[^}]*min: 96,/, "the name column gave the room");
  assert.match(host.table, /<td class="an-name">Rocky<\/td>/);
  assert.match(src, /td:is\(\.an-name,\.an-owner,\.an-visits\)\{white-space:normal;/, "name, owner and visits wrap inside their columns");
  // The appointment card: a several-line value (the animal with its answers) keeps its label on the first line.
  const queue = readFileSync(new URL("static/platform/admin-queue.mjs", root), "utf8");
  assert.match(queue, /datoHtml\(T\("admin\.queue\.table\.animal"[\s\S]{0,420}\.join\(""\) : "", true\)/, "the Animal row asks for the top-aligned label");
  assert.match(queue, /'<div class="solmod-row' \+ \(arriba \? " solmod-row--top" : ""\)/);
  assert.match(readFileSync(new URL("static/platform/admin-queue.css", root), "utf8"), /\.queue-card-datos \.solmod-row--top\{align-items:baseline;\}/);
  assert.doesNotMatch(host.html + host.table, /Guardar/, "a desk account without the permission gets no editor");
  dispose();
});
