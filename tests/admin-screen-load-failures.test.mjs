// A panel screen whose modules fail to load (a dropped connection, Safari's
// «A network error occurred.») shows its own failure copy and leaves nothing
// for Sentry: no unhandled rejection, no reported error. Each screen boots the
// way its template does — admin-shell.js first, then the real controller
// through screen-boot.mjs (the bell through base.html's own loader) — and
// every platform module it loads at start is aborted, so a load nobody
// listens to shows up here whatever its order.
import { test, ceil, hookOptions } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { stays } from "./helpers/wait.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ORIGIN = "https://screen-loads.test";
const PLATFORM = path.join(ROOT, "static/platform");
const STATIC = Object.fromEntries(
  fs.readdirSync(PLATFORM).filter((f) => /\.(mjs|css)$/.test(f)).map((f) => ["platform/" + f, "/static/platform/" + f]),
);

const FAILED = '<p data-load-failed>No pudimos cargar esta pantalla.</p>';
const bootScreen = (module, mount, { body = '<div id="host"></div>', host = "host", status = null } = {}) => ({
  module,
  body: body + `<template id="rec">${FAILED}</template>`,
  script: `
    import { bootScreen } from "/static/platform/screen-boot.mjs";
    const host = document.getElementById(${JSON.stringify(host)});
    const status = ${status ? `document.getElementById(${JSON.stringify(status)})` : "null"};
    bootScreen({
      host, recovery: "rec", ...(status ? { slowIn: status, failedIn: status } : {}),
      load: () => import("/static/platform/${module}.mjs"),
      mount: ${mount},
    });`,
});

const SCREENS = {
  "Pacientes de hoy": bootScreen("admin-queue", "(Queue, onError, context) => Queue.mount(document, { initialData: context.first })", {
    body: '<section id="sec-cola"></section><div id="queue-load-status"></div>', host: "sec-cola", status: "queue-load-status",
  }),
  ...Object.fromEntries([["Servicios", "servicios"], ["Centros", "centros"], ["Médicos", "medicos"]].map(([name, id]) => [name, {
    ...bootScreen("admin-content", "(Content) => Content.mount(document)", {
      body: `<section id="sec-${id}"></section><div id="content-status"></div>`, host: `sec-${id}`, status: "content-status",
    }),
    adminScreen: id,
  }])),
  "Mis pacientes": bootScreen("admin-doctor-patients", '(mod) => mod.mountDoctorPatients({ root: host, role: "medico" })'),
  "Mis turnos": bootScreen("admin-my-appointments", "(mod) => mod.mountMyAppointments({ root: host })"),
  "Apariencia": bootScreen("admin-appearance", '(Appearance, onError) => Appearance.mount(host, { status: document.getElementById("appearance-status"), onError })', {
    body: '<div id="host"></div><p id="appearance-status"></p>',
  }),
  "Reportes": bootScreen("admin-reports", '(Reports, onError) => Reports.mountReports({ root: host, onError, currency: { code: "ARS", symbol: "$" } })'),
  "Ajustes": bootScreen("admin-settings", "(Settings, onError) => Settings.mount(host, { onError })"),
  "Sistema": bootScreen("admin-system", "(System, onError) => System.mount(host, { onError })"),
  "Plan": bootScreen("admin-roadmap", "(Roadmap, onError) => Roadmap.mount(host, { emrSync: false, onError })"),
  "Mi cuenta": bootScreen("admin-account", "(Account, onError) => Account.mount(host, { onError })"),
  "HSI": bootScreen("admin-hsi", '(Hsi, onError) => Hsi.mount(host, { status: document.getElementById("hsi-status"), onError })', {
    body: '<div id="host"></div><p id="hsi-status"></p>',
  }),
  "Pacientes": bootScreen("admin-patients", "(Patients) => Patients.mount(host)"),
  "Preparaciones": bootScreen("admin-preparations", '(Preparations, onError) => Preparations.mount(host, { titleElement: document.getElementById("adm-h1"), onError })', {
    body: '<h1 id="adm-h1"></h1><div id="host"></div>',
  }),
  "Mi perfil": bootScreen("doctor-workspace", '(module) => module.mount(host, { doctors: [{ id: "d1", nombre: "Ana" }] })'),
  // The bell of every screen: templates/admin/base.html's own loader.
  "Alertas": {
    module: "admin-alerts",
    body: '<div class="adm-h1row"></div>',
    script: `
      import("/static/platform/admin-alerts.mjs")
        .then((mod) => mod.mountAlerts({ root: document, role: "admin" }).ready)
        .catch(() => { document.querySelector(".adm-h1row").insertAdjacentHTML("beforeend", ${JSON.stringify(FAILED)}); });`,
  },
};

const page = (screen) => `<!doctype html><html lang="es"><head><meta charset="utf-8">
<script>window.SANA_STATIC = ${JSON.stringify(STATIC)}; window.SANA_ADMIN_SCREEN = ${JSON.stringify(screen.adminScreen || "")};</script>
<script src="/static/root/admin-shell.js"></script></head>
<body>${screen.body}<script type="module">${screen.script}</script></body></html>`;

let browser;
test.before(async () => { browser = await chromium.launch(); }, hookOptions());
test.after(async () => { await browser?.close(); });

for (const [name, screen] of Object.entries(SCREENS)) {
  test(`${name}: modules that fail to load show the failure and leave nothing unhandled`, async () => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    try {
      const tab = await context.newPage();
      ceil(tab);
      // What Sentry's browser SDK listens to: unhandled rejections and errors.
      await tab.addInitScript(() => {
        window.__unhandled = [];
        const note = (kind, value) => window.__unhandled.push(kind + ": " + String((value && value.message) || value));
        window.addEventListener("unhandledrejection", (event) => note("rejection", event.reason));
        window.addEventListener("error", (event) => note("error", event.error || event.message));
      });
      const aborted = [];
      await tab.route(`${ORIGIN}/**`, (route) => {
        const { pathname } = new URL(route.request().url());
        if (pathname === "/") return route.fulfill({ contentType: "text/html", body: page(screen) });
        if (pathname === "/static/root/admin-shell.js") return route.fulfill({ contentType: "text/javascript", path: path.join(ROOT, "static/root/admin-shell.js") });
        if (pathname.startsWith("/static/platform/")) {
          const file = pathname.slice("/static/platform/".length);
          if (file.endsWith(".mjs") && file !== "screen-boot.mjs" && file !== screen.module + ".mjs") {
            aborted.push(file);
            return route.abort("failed");
          }
          const full = path.join(PLATFORM, file);
          if (!fs.existsSync(full)) return route.fulfill({ status: 404, body: "" });
          return route.fulfill({ contentType: file.endsWith(".css") ? "text/css" : "text/javascript", path: full });
        }
        return route.fulfill({ contentType: "application/json", body: "{}" });
      });
      await tab.goto(ORIGIN + "/", { waitUntil: "load" });
      await tab.locator("[data-load-failed]").first().waitFor({ state: "visible" });
      await tab.waitForLoadState("networkidle");
      assert.ok(aborted.length > 0, "the screen loaded no platform module");
      await stays(() => tab.evaluate(() => window.__unhandled.length === 0), "nothing unhandled", 300)
        .catch(async (error) => { throw new Error(error.message + " — " + JSON.stringify(await tab.evaluate(() => window.__unhandled))); });
    } finally {
      await context.close();
    }
  });
}
